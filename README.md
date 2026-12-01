# Asistente de Análisis de Partidos de Fútbol — Premier League

Aplicación en **Python** y **Streamlit** enfocada en la **Premier League** (`PL`), usando **Football-Data.org (v4)** para partidos históricos y próximos, **API-Football (v3)** para metadatos de clubes (temporadas `2022–2024` en plan gratuito), **SQLite** (`data/football.db`), modelo **Poisson** y **Google Gemini** (`google-genai`) para explicaciones responsables.

## Instalación y ejecución
1. Clonar repositorio y activar `venv`.
2. `pip install -r requirements.txt`
3. Copiar `.env.example` a `.env` y llenar `GEMINI_API_KEY`, `FOOTBALL_DATA_API_KEY`, `API_FOOTBALL_KEY` y `DATABASE_PATH`.
4. `python seed_db.py` (880 partidos finalizados y 260 próximos; backtest: 704 train / 176 test, 47.73% Accuracy, 1.0524 Log Loss, 0.6309 Brier Score).
5. `streamlit run app.py`

## Estructura principal
- `app.py`, `seed_db.py`, `requirements.txt`, `.env.example`, `.gitignore`
- `src/` (`agents/`, `api_clients/`, `database/`, `models/`, `prompts/`)
- `docs/` (`api-analysis.md`, `architecture.md`, `design-patterns.md`, `data-dictionary.md`, `prediction-model.md`, `prompts.md`, `technologies.md`)
- `tests/` y `evidence/`
