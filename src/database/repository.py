import os
import re
import sqlite3
from typing import Dict, List, Optional
import pandas as pd


class MatchRepository:
    """Patrón Repository para gestionar el acceso a datos históricos en SQLite."""

    EXCLUDED_UPCOMING_STATUSES = (
        "FINISHED",
        "PST",
        "CANC",
        "ABD",
        "SUSP",
        "AWD",
        "WO",
        "POSTPONED",
        "CANCELLED",
        "SUSPENDED",
    )

    def __init__(self, db_path: str = "data/football.db"):
        self.db_path = db_path
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self.create_tables()

    def _get_connection(self) -> sqlite3.Connection:
        return sqlite3.connect(self.db_path)

    def create_tables(self) -> None:
        query = """
        CREATE TABLE IF NOT EXISTS matches (
            match_id TEXT PRIMARY KEY,
            league TEXT NOT NULL,
            season TEXT NOT NULL,
            round TEXT,
            date TEXT NOT NULL,
            home_team TEXT NOT NULL,
            away_team TEXT NOT NULL,
            home_score INTEGER,
            away_score INTEGER,
            result TEXT,
            status TEXT DEFAULT 'FINISHED'
        );
        """
        with self._get_connection() as conn:
            conn.execute(query)
            conn.commit()

    @staticmethod
    def extract_round_number(round_label: Optional[str]) -> int:
        if not round_label:
            return 9999
        match = re.search(r"(\d+)", str(round_label))
        return int(match.group(1)) if match else 9999

    def upsert_matches(self, matches: List[Dict]) -> int:
        query = """
        INSERT INTO matches (
            match_id, league, season, round, date,
            home_team, away_team, home_score, away_score, result, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(match_id) DO UPDATE SET
            home_score=excluded.home_score,
            away_score=excluded.away_score,
            result=excluded.result,
            status=excluded.status,
            round=excluded.round,
            date=excluded.date;
        """
        rows = []
        for m in matches:
            hs = m.get("home_score")
            as_ = m.get("away_score")
            if hs is not None and as_ is not None:
                result = "H" if hs > as_ else ("A" if as_ > hs else "D")
            else:
                result = None

            rows.append((
                str(m["match_id"]),
                m["league"],
                str(m["season"]),
                str(m.get("round", "")),
                m["date"],
                m["home_team"],
                m["away_team"],
                hs,
                as_,
                result,
                m.get("status", "FINISHED"),
            ))

        with self._get_connection() as conn:
            conn.executemany(query, rows)
            conn.commit()
        return len(rows)

    def get_completed_matches(self, league: Optional[str] = None, before_date: Optional[str] = None) -> pd.DataFrame:
        query = "SELECT * FROM matches WHERE status = 'FINISHED' AND home_score IS NOT NULL"
        params = []
        if league:
            query += " AND league = ?"
            params.append(league)
        if before_date:
            query += " AND date < ?"
            params.append(before_date)
        query += " ORDER BY date ASC"

        with self._get_connection() as conn:
            return pd.read_sql_query(query, conn, params=params)

    def get_upcoming_matches(self, league: Optional[str] = None, round_name: Optional[str] = None) -> pd.DataFrame:
        placeholders = ",".join("?" for _ in self.EXCLUDED_UPCOMING_STATUSES)
        query = f"SELECT * FROM matches WHERE UPPER(COALESCE(status, '')) NOT IN ({placeholders})"
        params: List = list(self.EXCLUDED_UPCOMING_STATUSES)

        if league:
            query += " AND league = ?"
            params.append(league)
        if round_name:
            query += " AND round = ?"
            params.append(round_name)
        query += " ORDER BY date ASC"

        with self._get_connection() as conn:
            df = pd.read_sql_query(query, conn, params=params)

        if df.empty:
            return df

        df = df.copy()
        df["_round_num"] = df["round"].apply(self.extract_round_number)
        df = df.sort_values(by=["_round_num", "date", "match_id"], ascending=[True, True, True])
        return df.drop(columns=["_round_num"]).reset_index(drop=True)

    def get_league_averages(self, league: str, before_date: Optional[str] = None) -> Dict[str, float]:
        df = self.get_completed_matches(league=league, before_date=before_date)
        if df.empty:
            return {"avg_home_goals": 1.45, "avg_away_goals": 1.15, "total_matches": 0}
        return {
            "avg_home_goals": round(float(df["home_score"].mean()), 3),
            "avg_away_goals": round(float(df["away_score"].mean()), 3),
            "total_matches": int(len(df)),
        }

    def get_team_profile(self, team: str, league: str, before_date: Optional[str] = None) -> Dict:
        df = self.get_completed_matches(league=league, before_date=before_date)
        team_df = df[(df["home_team"] == team) | (df["away_team"] == team)].copy()

        if team_df.empty:
            return {"team": team, "has_data": False, "played": 0}

        home_df = team_df[team_df["home_team"] == team]
        away_df = team_df[team_df["away_team"] == team]

        wins = int(((team_df["home_team"] == team) & (team_df["result"] == "H")).sum() +
                   ((team_df["away_team"] == team) & (team_df["result"] == "A")).sum())
        draws = int((team_df["result"] == "D").sum())
        played = int(len(team_df))
        losses = played - wins - draws

        gf = int(home_df["home_score"].sum() + away_df["away_score"].sum())
        ga = int(home_df["away_score"].sum() + away_df["home_score"].sum())

        h_played = int(len(home_df))
        h_gf = int(home_df["home_score"].sum())
        h_ga = int(home_df["away_score"].sum())

        a_played = int(len(away_df))
        a_gf = int(away_df["away_score"].sum())
        a_ga = int(away_df["home_score"].sum())

        last5 = team_df.tail(5)
        f_wins, f_draws, f_losses, f_gf, f_ga = 0, 0, 0, 0, 0
        streak = []
        for _, row in last5.iterrows():
            is_home = row["home_team"] == team
            t_goals = int(row["home_score"] if is_home else row["away_score"])
            o_goals = int(row["away_score"] if is_home else row["home_score"])
            f_gf += t_goals
            f_ga += o_goals
            if t_goals > o_goals:
                f_wins += 1
                streak.append("G")
            elif t_goals == o_goals:
                f_draws += 1
                streak.append("E")
            else:
                f_losses += 1
                streak.append("P")

        return {
            "team": team,
            "has_data": True,
            "played": played,
            "wins": wins,
            "draws": draws,
            "losses": losses,
            "goals_for": gf,
            "goals_against": ga,
            "home_stats": {
                "played": h_played,
                "goals_for": h_gf,
                "goals_against": h_ga,
                "avg_gf": round(h_gf / h_played, 2) if h_played else 1.35,
                "avg_ga": round(h_ga / h_played, 2) if h_played else 1.25,
            },
            "away_stats": {
                "played": a_played,
                "goals_for": a_gf,
                "goals_against": a_ga,
                "avg_gf": round(a_gf / a_played, 2) if a_played else 1.10,
                "avg_ga": round(a_ga / a_played, 2) if a_played else 1.40,
            },
            "recent_form_5": {
                "played": len(last5),
                "wins": f_wins,
                "draws": f_draws,
                "losses": f_losses,
                "goals_for": f_gf,
                "goals_against": f_ga,
                "streak": "-".join(streak),
            },
        }

    def get_head_to_head(self, home_team: str, away_team: str, league: str, before_date: Optional[str] = None) -> Dict:
        df = self.get_completed_matches(league=league, before_date=before_date)
        h2h = df[
            ((df["home_team"] == home_team) & (df["away_team"] == away_team)) |
            ((df["home_team"] == away_team) & (df["away_team"] == home_team))
        ].tail(5)

        if h2h.empty:
            return {"matches_played": 0, "home_team_wins": 0, "away_team_wins": 0, "draws": 0}

        ht_wins, at_wins, draws = 0, 0, 0
        for _, row in h2h.iterrows():
            if row["result"] == "D":
                draws += 1
            elif (row["home_team"] == home_team and row["result"] == "H") or (
                row["away_team"] == home_team and row["result"] == "A"
            ):
                ht_wins += 1
            else:
                at_wins += 1

        return {
            "matches_played": int(len(h2h)),
            "home_team_wins": ht_wins,
            "away_team_wins": at_wins,
            "draws": draws,
        }
