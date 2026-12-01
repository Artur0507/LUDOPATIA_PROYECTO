# Diccionario de Datos
Liga: `Premier League` (`PL` / `league=39`). Base `data/football.db`, tabla `matches` (`match_id`, `league`, `season`, `round`, `date`, `home_team`, `away_team`, `home_score`, `away_score`, `result`, `status`). Carga inicial: 880 finalizados y 260 próximos. Evita *data leakage* filtrando `date < before_date` y excluye partidos cancelados/suspendidos en próximos.
