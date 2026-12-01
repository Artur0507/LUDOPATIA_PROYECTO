import os
from dotenv import load_dotenv
import streamlit as st

from src.api_clients.football_data_client import FootballDataClient
from src.api_clients.api_football_client import ApiFootballClient
from src.database.repository import MatchRepository
from src.models.predictor import PoissonPredictionStrategy, evaluate_backtest
from src.agents.agents import MatchOrchestrator

load_dotenv()

LEAGUE_CODE = "PL"
LEAGUE_NAME = "Premier League"

st.set_page_config(page_title="Asistente de Análisis — Premier League", page_icon="⚽", layout="wide")


def get_primary_client():
    key = os.getenv("FOOTBALL_DATA_API_KEY")
    if key and not key.startswith("tu_") and key != "pendiente":
        return FootballDataClient(api_key=key)
    return None


def get_secondary_client():
    key = os.getenv("API_FOOTBALL_KEY")
    if key and not key.startswith("tu_") and key != "pendiente":
        return ApiFootballClient(api_key=key)
    return None


def main():
    st.title("⚽ Asistente de Análisis de Fútbol — Premier League")
    st.caption(
        "Fuentes: Football-Data.org + API-Football | Probabilidades: Modelo Poisson | Explicaciones: Gemini"
    )

    db_path = os.getenv("DATABASE_PATH", "data/football.db")
    repo = MatchRepository(db_path=db_path)
    primary_api = get_primary_client()
    secondary_api = get_secondary_client()
    orchestrator = MatchOrchestrator(
        repo=repo,
        primary_api=primary_api,
        secondary_api=secondary_api,
        strategy=PoissonPredictionStrategy(),
    )

    st.sidebar.header("Configuración — Premier League")
    st.sidebar.info("Liga activa: **Premier League (PL)**")

    if st.sidebar.button("🔄 Sincronizar partidos desde API"):
        if not primary_api:
            st.sidebar.error("Configura FOOTBALL_DATA_API_KEY en tu archivo .env para sincronizar.")
        else:
            with st.sidebar.spinner("Consultando Football-Data.org y actualizando SQLite..."):
                count = orchestrator.data_agent.sync_league_matches(competition_code=LEAGUE_CODE)
            st.sidebar.success(f"Sincronización completada ({count} registros procesados).")
            st.rerun()

    completed_df = repo.get_completed_matches(league=LEAGUE_NAME)
    upcoming_df = repo.get_upcoming_matches(league=LEAGUE_NAME)
    secondary_map = orchestrator.data_agent.get_secondary_teams_map(season=2024)

    st.sidebar.markdown("---")
    st.sidebar.markdown("### Estado de Fuentes y BD")
    st.sidebar.write(f"API-Football: **{'Conectada' if secondary_api else 'No configurada'}**")
    st.sidebar.write(f"Partidos finalizados: **{len(completed_df)}**")
    st.sidebar.write(f"Partidos próximos: **{len(upcoming_df)}**")

    if len(completed_df) >= 30:
        metrics = evaluate_backtest(repo, LEAGUE_NAME, PoissonPredictionStrategy())
        st.sidebar.markdown("### Evaluación Histórica (Poisson)")
        st.sidebar.write(f"Accuracy: **{metrics['accuracy']}%**")
        st.sidebar.write(f"Log Loss: **{metrics['log_loss']}**")
        st.sidebar.write(f"Brier Score: **{metrics['brier_score']}**")

    st.subheader(f"Próximos Partidos — {LEAGUE_NAME}")

    if not upcoming_df.empty:
        rounds = list(dict.fromkeys(upcoming_df["round"].dropna().tolist()))
        selected_round = st.selectbox("Selecciona una jornada", options=rounds)
        matches_to_show = upcoming_df[upcoming_df["round"] == selected_round]

        for _, row in matches_to_show.iterrows():
            match_info = {
                "match_id": row["match_id"],
                "league": row["league"],
                "round": row["round"],
                "date": row["date"],
                "home_team": row["home_team"],
                "away_team": row["away_team"],
            }
            result = orchestrator.predict_match(match_info, secondary_map=secondary_map)
            probs = result["probabilities"]
            sec_meta = result["features"].get("secondary_metadata", {})
            home_meta = sec_meta.get("home_team") or {}
            away_meta = sec_meta.get("away_team") or {}

            with st.container(border=True):
                h_col, title_col, a_col = st.columns([1, 8, 1])
                if home_meta.get("logo_url"):
                    h_col.image(home_meta["logo_url"], width=48)
                with title_col:
                    st.markdown(f"### {row['home_team']} vs {row['away_team']}")
                    venue_txt = home_meta.get("stadium") or "Estadio no disponible"
                    city_txt = home_meta.get("city") or ""
                    st.caption(f"Fecha: {row['date']} | {row['round']} | Sede: {venue_txt} ({city_txt})")
                if away_meta.get("logo_url"):
                    a_col.image(away_meta["logo_url"], width=48)

                if probs.get("insufficient_data"):
                    st.warning(
                        "Datos históricos insuficientes para uno o ambos equipos; se estima con promedios históricos de la liga."
                    )

                c1, c2, c3, c4 = st.columns(4)
                c1.metric("Local gana", f"{probs['home_win']}%")
                c2.metric("Empate", f"{probs['draw']}%")
                c3.metric("Visitante gana", f"{probs['away_win']}%")
                c4.metric("Confianza", probs["confidence"])

                st.markdown("**Explicación:**")
                st.write(result["explanation"])

                with st.expander("Ver variables históricas, segunda API y cálculo paso a paso"):
                    st.json({
                        "metodo": probs["method"],
                        "goles_esperados": {
                            "local": probs["expected_home_goals"],
                            "visitante": probs["expected_away_goals"],
                        },
                        "forma_reciente_local": result["features"]["home_profile"].get("recent_form_5"),
                        "forma_reciente_visitante": result["features"]["away_profile"].get("recent_form_5"),
                        "metadatos_api_football": sec_meta,
                        "datos_faltantes_o_no_incluidos": result["features"]["missing_data"],
                    })
    else:
        st.info("No hay partidos próximos activos en la base de datos para Premier League.")

    st.markdown("---")
    st.subheader("Simulador rápido de partido — Premier League")
    teams = (
        sorted(list(set(completed_df["home_team"].tolist() + completed_df["away_team"].tolist())))
        if not completed_df.empty
        else []
    )

    if len(teams) >= 2:
        col_a, col_b, col_btn = st.columns([2, 2, 1])
        home_sel = col_a.selectbox("Equipo local", options=teams, index=0)
        away_sel = col_b.selectbox("Equipo visitante", options=teams, index=1)
        if col_btn.button("Calcular pronóstico") and home_sel != away_sel:
            match_info = {
                "match_id": "manual_sim",
                "league": LEAGUE_NAME,
                "round": "Simulación",
                "date": "2026-12-01",
                "home_team": home_sel,
                "away_team": away_sel,
            }
            res = orchestrator.predict_match(match_info, secondary_map=secondary_map)
            p = res["probabilities"]
            st.success(
                f"**{home_sel} vs {away_sel}** → Local: **{p['home_win']}%** | "
                f"Empate: **{p['draw']}%** | Visitante: **{p['away_win']}%** (Confianza: {p['confidence']})"
            )
            st.write(res["explanation"])


if __name__ == "__main__":
    main()
