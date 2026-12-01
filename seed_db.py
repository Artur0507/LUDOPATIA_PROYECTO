import os
from dotenv import load_dotenv
from src.api_clients.football_data_client import FootballDataClient
from src.database.repository import MatchRepository
from src.models.predictor import PoissonPredictionStrategy, evaluate_backtest

load_dotenv()


def main():
    league_code = "PL"
    seasons_to_try = [2024, 2025, 2026]

    client = FootballDataClient()
    repo = MatchRepository(os.getenv("DATABASE_PATH", "data/football.db"))

    total_saved = 0
    for season in seasons_to_try:
        try:
            print(f"Descargando {league_code} temporada {season}...")
            matches = client.get_matches(competition_code=league_code, season=season)
            saved = repo.upsert_matches(matches)
            total_saved += saved
            print(f"  -> {saved} partidos guardados en SQLite.")
        except PermissionError as e:
            print(f"  -> Temporada {season} omitida ({e})")

    completed = repo.get_completed_matches(league="Premier League")
    upcoming = repo.get_upcoming_matches(league="Premier League")
    print(f"\nResumen en data/football.db:")
    print(f"  - Partidos históricos finalizados: {len(completed)}")
    print(f"  - Partidos próximos por jugar: {len(upcoming)}")

    if len(completed) >= 30:
        metrics = evaluate_backtest(repo, "Premier League", PoissonPredictionStrategy())
        print(f"  - Métricas del modelo Poisson: {metrics}")


if __name__ == "__main__":
    main()
