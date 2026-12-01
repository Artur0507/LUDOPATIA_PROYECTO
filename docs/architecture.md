# Arquitectura del Sistema
Flujo: `Football-Data.org` y `API-Football` -> `DataAgent` -> `MatchRepository` (SQLite) -> `AnalysisAgent` (`PoissonPredictionStrategy`) -> `ExplanationAgent` (`Gemini` + validación) -> `MatchOrchestrator` -> `app.py` (Streamlit).
Cada agente tiene responsabilidad única: `DataAgent` (datos/APIs/BD), `AnalysisAgent` (probabilidades deterministas), `ExplanationAgent` (explicación y validación de porcentajes), `MatchOrchestrator` (coordinación).
