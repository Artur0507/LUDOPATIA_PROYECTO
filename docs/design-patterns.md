# Patrones de Diseño
- **Repository (`MatchRepository`):** abstrae SQLite, upserts, filtros `before_date` y orden numérico de jornadas.
- **Strategy (`PredictionStrategy` / `PoissonPredictionStrategy`):** permite intercambiar modelos de predicción `1X2`.
- **Adapter (`FootballDataClient`, `ApiFootballClient`):** normaliza respuestas de ambas APIs.
- **Facade / Orchestrator (`MatchOrchestrator`):** coordina el flujo completo en `predict_match`.
- **Dependency Injection:** inyección de dependencias por constructor en agentes y orquestador.
