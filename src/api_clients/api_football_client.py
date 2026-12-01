import os
from typing import Dict, List, Optional
import requests
from dotenv import load_dotenv

load_dotenv()


class ApiFootballClient:
    """Patrón Adapter para API-Football (API-Sports v3) enfocado en Premier League."""

    BASE_URL = "https://v3.football.api-sports.io"
    PREMIER_LEAGUE_ID = 39

    def __init__(self, api_key: Optional[str] = None, timeout: int = 15):
        self.api_key = api_key or os.getenv("API_FOOTBALL_KEY")
        self.timeout = timeout
        self.headers = {
            "x-apisports-key": self.api_key or "",
            "Accept": "application/json",
        }

    def is_configured(self) -> bool:
        return bool(self.api_key and not self.api_key.startswith("tu_"))

    def _get(self, endpoint: str, params: Optional[Dict] = None) -> Dict:
        if not self.is_configured():
            raise ValueError("Falta API_FOOTBALL_KEY en el archivo .env")

        url = f"{self.BASE_URL}{endpoint}"
        try:
            response = requests.get(url, headers=self.headers, params=params, timeout=self.timeout)
            response.raise_for_status()
            data = response.json()
        except requests.RequestException as exc:
            raise ConnectionError(f"Error al consultar API-Football ({endpoint}): {exc}") from exc

        errors = data.get("errors")
        if errors:
            raise RuntimeError(f"API-Football devolvió errores: {errors}")

        return data

    def get_teams_metadata(self, season: int = 2024) -> List[Dict]:
        """Obtiene estadio, ciudad, año de fundación y escudo de equipos de Premier League."""
        data = self._get("/teams", params={"league": self.PREMIER_LEAGUE_ID, "season": season})
        teams: List[Dict] = []

        for item in data.get("response") or []:
            team_info = item.get("team") or {}
            venue_info = item.get("venue") or {}
            teams.append({
                "team_id": team_info.get("id"),
                "team_name": team_info.get("name", ""),
                "code": team_info.get("code"),
                "country": team_info.get("country"),
                "founded": team_info.get("founded"),
                "logo_url": team_info.get("logo"),
                "stadium": venue_info.get("name"),
                "city": venue_info.get("city"),
                "capacity": venue_info.get("capacity"),
            })

        return teams
