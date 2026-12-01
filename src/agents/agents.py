import json
import os
import re
from typing import Dict, List, Optional
from dotenv import load_dotenv
from google import genai
from google.genai import types

from src.api_clients.football_data_client import FootballDataClient
from src.api_clients.api_football_client import ApiFootballClient
from src.database.repository import MatchRepository
from src.models.predictor import PredictionStrategy, PoissonPredictionStrategy
from src.prompts.explanation_prompt import EXPLANATION_SYSTEM_PROMPT

load_dotenv()


def _normalize_team_name(name: str) -> str:
    cleaned = name.lower()
    for token in ["fc", "afc", "& hove albion", "united", "city", "wanderers", "albion", "hotspur", "town", "athletic"]:
        cleaned = cleaned.replace(token, " ")
    return re.sub(r"[^a-z0-9]+", " ", cleaned).strip()


class DataAgent:
    """Agente encargado de sincronizar APIs y extraer variables desde la BD histórica."""

    def __init__(
        self,
        repo: MatchRepository,
        primary_api: Optional[FootballDataClient] = None,
        secondary_api: Optional[ApiFootballClient] = None,
    ):
        self.repo = repo
        self.primary_api = primary_api
        self.secondary_api = secondary_api or ApiFootballClient()

    def sync_league_matches(self, competition_code: str = "PL", seasons: Optional[List[int]] = None) -> int:
        if not self.primary_api:
            return 0
        seasons = seasons or [2024, 2025, 2026]
        total = 0
        for season in seasons:
            try:
                matches = self.primary_api.get_matches(competition_code=competition_code, season=season)
                total += self.repo.upsert_matches(matches)
            except PermissionError:
                continue
        return total

    def get_secondary_teams_map(self, season: int = 2024) -> Dict[str, Dict]:
        """Consulta API-Football y devuelve un diccionario indexado por nombre normalizado."""
        if not self.secondary_api or not self.secondary_api.is_configured():
            return {}
        try:
            teams = self.secondary_api.get_teams_metadata(season=season)
        except Exception:
            return {}

        mapping: Dict[str, Dict] = {}
        for t in teams:
            norm = _normalize_team_name(t.get("team_name", ""))
            if norm:
                mapping[norm] = t
        return mapping

    def match_secondary_team(self, team_name: str, secondary_map: Dict[str, Dict]) -> Optional[Dict]:
        if not secondary_map:
            return None
        norm = _normalize_team_name(team_name)
        if norm in secondary_map:
            return secondary_map[norm]
        for key, val in secondary_map.items():
            if norm and (norm in key or key in norm):
                return val
        return None

    def build_match_features(
        self,
        league: str,
        home_team: str,
        away_team: str,
        match_date: Optional[str] = None,
        secondary_map: Optional[Dict[str, Dict]] = None,
    ) -> Dict:
        home_profile = self.repo.get_team_profile(home_team, league, before_date=match_date)
        away_profile = self.repo.get_team_profile(away_team, league, before_date=match_date)
        league_avgs = self.repo.get_league_averages(league, before_date=match_date)
        h2h = self.repo.get_head_to_head(home_team, away_team, league, before_date=match_date)

        sec_map = secondary_map if secondary_map is not None else self.get_secondary_teams_map()
        home_meta = self.match_secondary_team(home_team, sec_map)
        away_meta = self.match_secondary_team(away_team, sec_map)

        missing_data = []
        if not home_profile.get("has_data"):
            missing_data.append(f"Datos históricos insuficientes para {home_team}")
        if not away_profile.get("has_data"):
            missing_data.append(f"Datos históricos insuficientes para {away_team}")
        if h2h.get("matches_played", 0) == 0:
            missing_data.append("Sin enfrentamientos directos previos registrados")
        if not home_meta or not away_meta:
            missing_data.append("Metadatos complementarios de API-Football parcialmente disponibles")
        missing_data.append("No se incluyen datos de lesiones, alineaciones ni xG")

        return {
            "home_profile": home_profile,
            "away_profile": away_profile,
            "league_averages": league_avgs,
            "head_to_head": h2h,
            "secondary_metadata": {
                "home_team": home_meta,
                "away_team": away_meta,
            },
            "missing_data": missing_data,
        }


class AnalysisAgent:
    """Agente que calcula probabilidades reproducibles mediante una estrategia estadística."""

    def __init__(self, strategy: Optional[PredictionStrategy] = None):
        self.strategy = strategy or PoissonPredictionStrategy()

    def analyze(self, features: Dict) -> Dict:
        return self.strategy.predict(
            home_profile=features["home_profile"],
            away_profile=features["away_profile"],
            league_avgs=features["league_averages"],
        )


class ExplanationAgent:
    """Agente que utiliza Gemini para explicar resultados ya calculados y valida coherencia."""

    def __init__(self, model_name: str = "gemini-2.5-flash"):
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key.startswith("tu_") or api_key.startswith("TU_"):
            self.client = None
        else:
            self.client = genai.Client(api_key=api_key)
        self.model_name = model_name

    @staticmethod
    def validate_explanation(text: str, probabilities: Dict) -> str:
        """Garantiza que los porcentajes oficiales del modelo aparezcan intactos y sin alterar."""
        expected_probs = {
            probabilities["home_win"],
            probabilities["draw"],
            probabilities["away_win"],
        }
        pct_matches = re.findall(r"(\d+(?:\.\d+)?)\s*%", text)
        found_vals = {float(val) for val in pct_matches}

        # Si el LLM mencionó porcentajes distintos a los del modelo, anexamos la referencia exacta
        if found_vals and not found_vals.issubset(expected_probs):
            summary = (
                f"Probabilidades oficiales del modelo: Local {probabilities['home_win']}%, "
                f"Empate {probabilities['draw']}%, Visitante {probabilities['away_win']}%."
            )
            return f"{text.strip()} ({summary})"
        return text.strip()

    def explain(self, match_info: Dict, features: Dict, probabilities: Dict) -> str:
        payload = {
            "match": match_info,
            "probabilities": probabilities,
            "home_team_stats": features["home_profile"],
            "away_team_stats": features["away_profile"],
            "head_to_head": features["head_to_head"],
            "secondary_metadata": features.get("secondary_metadata", {}),
            "missing_or_unavailable_data": features["missing_data"],
        }

        fallback_text = (
            f"Con base en el modelo {probabilities['method']}, {match_info['home_team']} registra "
            f"{probabilities['home_win']}% de probabilidad de victoria, el empate {probabilities['draw']}% "
            f"y {match_info['away_team']} {probabilities['away_win']}% (Confianza: {probabilities['confidence']}). "
            f"Nota: son estimaciones estadísticas y no incluyen lesiones, alineaciones ni xG."
        )

        if not self.client:
            return fallback_text

        try:
            response = self.client.models.generate_content(
                model=self.model_name,
                contents=json.dumps(payload, ensure_ascii=False, indent=2),
                config=types.GenerateContentConfig(
                    system_instruction=EXPLANATION_SYSTEM_PROMPT,
                    temperature=0.2,
                ),
            )
            raw_text = (response.text or "").strip()
            if not raw_text:
                return fallback_text
            return self.validate_explanation(raw_text, probabilities)
        except Exception:
            return fallback_text


class MatchOrchestrator:
    """Fachada/Orquestador que coordina DataAgent, AnalysisAgent y ExplanationAgent."""

    def __init__(
        self,
        repo: MatchRepository,
        primary_api: Optional[FootballDataClient] = None,
        secondary_api: Optional[ApiFootballClient] = None,
        strategy: Optional[PredictionStrategy] = None,
    ):
        self.data_agent = DataAgent(repo=repo, primary_api=primary_api, secondary_api=secondary_api)
        self.analysis_agent = AnalysisAgent(strategy=strategy)
        self.explanation_agent = ExplanationAgent()

    def predict_match(self, match_info: Dict, secondary_map: Optional[Dict[str, Dict]] = None) -> Dict:
        features = self.data_agent.build_match_features(
            league=match_info["league"],
            home_team=match_info["home_team"],
            away_team=match_info["away_team"],
            match_date=match_info.get("date"),
            secondary_map=secondary_map,
        )
        probabilities = self.analysis_agent.analyze(features)
        explanation = self.explanation_agent.explain(match_info, features, probabilities)

        return {
            "match": match_info,
            "probabilities": probabilities,
            "features": features,
            "explanation": explanation,
        }
