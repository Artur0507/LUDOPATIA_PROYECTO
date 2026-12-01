# Prompts y Agentes
- **Deterministas (sin prompt):** `DataAgent` y `AnalysisAgent`.
- **LLM (`ExplanationAgent`):** usa `gemini-2.5-flash` con `EXPLANATION_SYSTEM_PROMPT` (rol analista objetivo, JSON con estadísticas/probabilidades, prohibido inventar o alterar porcentajes, aclara estimación estadística y datos faltantes como lesiones/alineaciones/xG, 1-2 párrafos cortos en español). `validate_explanation` verifica que no se alteren porcentajes.
