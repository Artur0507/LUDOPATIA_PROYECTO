import os
import time
from typing import Dict, List, Optional
import requests
from dotenv import load_dotenv

load_dotenv()


class FootballDataClient:
    """Patrón Adapter para football-data.org v4 con throttling automático por headers."""

    BASE_URL = "https://api.football-data.org/v4"

    LEAGUE_NAMES = {
        "PL": "Premier League",
        "PD": "LaLiga",
        "BL1": "Bundesliga",
        "SA": "Serie A",
        "FL1": "Ligue 1",
    }

    def __init__(self, api_key: Optional[str] = None):
        self.api_key = api_key or os.getenv("FOOTBALL_DATA_API_KEY")
        if not self.api_key:
            raise ValueError("Falta FOOTBALL_DATA_API_KEY en el archivo .env")
        self.headers = {"X-Auth-Token": self.api_key}

    def _respect_rate_limit(self, headers: Dict) -> None:
        available = headers.get("X-Requests-Available-Minute")
        reset_seconds = headers.get("X-RequestCounter-Reset")

        if available is not None and int(available) <= 1:
            wait_time = int(reset_seconds) + 1 if reset_seconds is not None else 60
            print(f"Límite de API cercano ({available} disponibles). Esperando {wait_time}s...")
            time.sleep(wait_time)

    def _get(self, endpoint: str, params: Optional[Dict] = None) -> Dict:
        url = f"{self.BASE_URL}{endpoint}"
        response = requests.get(url, headers=self.headers, params=params, timeout=15)

        if response.status_code == 429:
            reset_seconds = response.headers.get("X-RequestCounter-Reset")
            wait_time = int(reset_seconds) + 1 if reset_seconds else 60
            print(f"HTTP 429 Rate Limit alcanzado. Reintentando en {wait_time}s...")
            time.sleep(wait_time)
            response = requests.get(url, headers=self.headers, params=params, timeout=15)

        if response.status_code == 403:
            raise PermissionError("Token inválido o temporada/liga no incluida en el plan gratuito.")

        response.raise_for_status()
        self._respect_rate_limit(response.headers)
        return response.json()

    def get_matches(self, competition_code: str = "PL", season: Optional[int] = None) -> List[Dict]:
        params = {}
        if season:
            params["season"] = season

        data = self._get(f"/competitions/{competition_code}/matches", params=params)
        league_name = self.LEAGUE_NAMES.get(competition_code, competition_code)
        normalized = []

        for m in data.get("matches", []):
            start_date = m.get("season", {}).get("startDate", "")
            season_year = start_date[:4] if start_date else str(season or "")
            full_time = m.get("score", {}).get("fullTime", {})
            matchday = m.get("matchday")

            normalized.append({
                "match_id": f"fd_{m['id']}",
                "league": league_name,
                "season": season_year,
                "round": f"Jornada {matchday}" if matchday is not None else "Sin jornada",
                "date": m.get("utcDate", ""),
                "home_team": m.get("homeTeam", {}).get("name", "Desconocido"),
                "away_team": m.get("awayTeam", {}).get("name", "Desconocido"),
                "home_score": full_time.get("home"),
                "away_score": full_time.get("away"),
                "status": "FINISHED" if m.get("status") == "FINISHED" else m.get("status", "SCHEDULED"),
            })

        return normalized
