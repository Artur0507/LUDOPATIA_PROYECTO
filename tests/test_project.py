import pytest
import requests

from src.api_clients.api_football_client import ApiFootballClient
from src.api_clients.football_data_client import FootballDataClient
from src.database.repository import MatchRepository
from src.models.predictor import PoissonPredictionStrategy
from src.agents.agents import DataAgent, AnalysisAgent, ExplanationAgent, MatchOrchestrator


class _DummyResponse:
    def __init__(self, status_code=200, payload=None, headers=None, should_raise=False):
        self.status_code = status_code
        self._payload = payload or {}
        self.headers = headers or {}
        self._should_raise = should_raise

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self._should_raise or self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")


def test_probabilities_sum_and_range():
    strategy = PoissonPredictionStrategy()
    home_prof = {
        "has_data": True,
        "played": 12,
        "home_stats": {"played": 6, "avg_gf": 2.0, "avg_ga": 0.8},
        "away_stats": {"played": 6, "avg_gf": 1.2, "avg_ga": 1.1},
        "recent_form_5": {"played": 5, "goals_for": 9},
    }
    away_prof = {
        "has_data": True,
        "played": 12,
        "home_stats": {"played": 6, "avg_gf": 1.5, "avg_ga": 1.0},
        "away_stats": {"played": 6, "avg_gf": 1.1, "avg_ga": 1.4},
        "recent_form_5": {"played": 5, "goals_for": 6},
    }
    avgs = {"avg_home_goals": 1.5, "avg_away_goals": 1.2}

    pred = strategy.predict(home_prof, away_prof, avgs)
    probs = [pred["home_win"], pred["draw"], pred["away_win"]]

    assert abs(sum(probs) - 100.0) <= 0.2
    for p in probs:
        assert 0.0 <= p <= 100.0


def test_missing_data_uses_league_averages_without_fixed_40_30_30():
    strategy = PoissonPredictionStrategy()
    missing_home = {"team": "Nuevo FC", "has_data": False, "played": 0}
    valid_away = {
        "team": "Arsenal",
        "has_data": True,
        "played": 10,
        "home_stats": {"played": 5, "avg_gf": 2.0, "avg_ga": 0.6},
        "away_stats": {"played": 5, "avg_gf": 1.6, "avg_ga": 0.8},
        "recent_form_5": {"played": 5, "goals_for": 8},
    }
    avgs = {"avg_home_goals": 1.5, "avg_away_goals": 1.2}

    pred = strategy.predict(missing_home, valid_away, avgs)
    assert pred["insufficient_data"] is True
    assert pred["confidence"] == "Sin datos suficientes"
    assert not (pred["home_win"] == 40.0 and pred["draw"] == 30.0 and pred["away_win"] == 30.0)
    assert abs((pred["home_win"] + pred["draw"] + pred["away_win"]) - 100.0) <= 0.2


def test_repository_store_query_and_round_order(tmp_path):
    db_file = tmp_path / "test_football.db"
    repo = MatchRepository(db_path=str(db_file))

    matches = [
        {
            "match_id": "m_10",
            "league": "Premier League",
            "season": "2025",
            "round": "Jornada 10",
            "date": "2026-02-10T15:00:00Z",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
            "home_score": None,
            "away_score": None,
            "status": "SCHEDULED",
        },
        {
            "match_id": "m_2",
            "league": "Premier League",
            "season": "2025",
            "round": "Jornada 2",
            "date": "2026-02-01T15:00:00Z",
            "home_team": "Liverpool",
            "away_team": "Everton",
            "home_score": None,
            "away_score": None,
            "status": "SCHEDULED",
        },
        {
            "match_id": "m_post",
            "league": "Premier League",
            "season": "2025",
            "round": "Jornada 3",
            "date": "2026-02-05T15:00:00Z",
            "home_team": "Fulham",
            "away_team": "Wolves",
            "home_score": None,
            "away_score": None,
            "status": "POSTPONED",
        },
    ]
    repo.upsert_matches(matches)

    upcoming = repo.get_upcoming_matches(league="Premier League")
    assert upcoming["match_id"].tolist() == ["m_2", "m_10"]
    assert "m_post" not in upcoming["match_id"].tolist()


def test_api_clients_handle_connection_and_invalid_responses(monkeypatch):
    fd_client = FootballDataClient(api_key="test_fd_key")
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: (_ for _ in ()).throw(requests.ConnectionError("Sin red")),
    )
    with pytest.raises(requests.ConnectionError):
        fd_client.get_matches("PL", season=2024)

    apif_client = ApiFootballClient(api_key="test_af_key")
    monkeypatch.setattr(
        requests,
        "get",
        lambda *args, **kwargs: _DummyResponse(
            status_code=200,
            payload={"errors": {"plan": "Free plans do not have access to this season"}},
        ),
    )
    with pytest.raises(RuntimeError):
        apif_client.get_teams_metadata(season=2025)


def test_agents_communication_and_llm_validation():
    class _StubRepo:
        def get_team_profile(self, team, league, before_date=None):
            return {
                "team": team,
                "has_data": True,
                "played": 8,
                "home_stats": {"played": 4, "avg_gf": 1.8, "avg_ga": 0.9},
                "away_stats": {"played": 4, "avg_gf": 1.4, "avg_ga": 1.0},
                "recent_form_5": {"played": 5, "goals_for": 7},
            }

        def get_league_averages(self, league, before_date=None):
            return {"avg_home_goals": 1.5, "avg_away_goals": 1.2, "total_matches": 80}

        def get_head_to_head(self, home_team, away_team, league, before_date=None):
            return {"matches_played": 2, "home_team_wins": 1, "away_team_wins": 1, "draws": 0}

    orchestrator = MatchOrchestrator(
        repo=_StubRepo(),
        primary_api=None,
        secondary_api=None,
        strategy=PoissonPredictionStrategy(),
    )
    res = orchestrator.predict_match(
        {
            "match_id": "m_test",
            "league": "Premier League",
            "round": "Jornada 5",
            "date": "2026-03-01T15:00:00Z",
            "home_team": "Arsenal",
            "away_team": "Chelsea",
        },
        secondary_map={},
    )
    assert "probabilities" in res and "explanation" in res
    probs = res["probabilities"]

    altered = ExplanationAgent.validate_explanation(
        "El local tiene 99.9% de probabilidad de ganar.",
        probs,
    )
    assert f"Local {probs['home_win']}%" in altered


def test_no_data_leakage_before_match_date(tmp_path):
    db_file = tmp_path / "leakage_test.db"
    repo = MatchRepository(db_path=str(db_file))

    repo.upsert_matches([
        {
            "match_id": "past_1",
            "league": "Premier League",
            "season": "2025",
            "round": "Jornada 1",
            "date": "2026-01-10T15:00:00Z",
            "home_team": "Team A",
            "away_team": "Team B",
            "home_score": 1,
            "away_score": 0,
            "status": "FINISHED",
        },
        {
            "match_id": "future_2",
            "league": "Premier League",
            "season": "2025",
            "round": "Jornada 2",
            "date": "2026-02-10T15:00:00Z",
            "home_team": "Team A",
            "away_team": "Team C",
            "home_score": 5,
            "away_score": 0,
            "status": "FINISHED",
        },
    ])

    target_date = "2026-01-20T00:00:00Z"
    profile_before = repo.get_team_profile("Team A", "Premier League", before_date=target_date)
    avgs_before = repo.get_league_averages("Premier League", before_date=target_date)

    assert profile_before["played"] == 1
    assert profile_before["goals_for"] == 1
    assert avgs_before["total_matches"] == 1
