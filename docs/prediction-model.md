# Modelo de Predicción (Poisson)
Calcula goles esperados de local y visitante a partir de promedios de la liga, rendimiento local/visitante y forma reciente (últimos 5 partidos), o usa promedios de la liga marcando `insufficient_data = True` cuando faltan datos (sin porcentajes fijos 40/30/30). Genera matriz de probabilidades Poisson y normaliza `1X2` a 100%.
Backtest Premier League (704 train / 176 test): Accuracy `47.73%`, Log Loss `1.0524`, Brier Score `0.6309`.
