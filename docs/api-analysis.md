# Análisis de APIs
- **Football-Data.org (v4):** `https://api.football-data.org/v4`, header `X-Auth-Token`, endpoint `/competitions/PL/matches` (`season`). Maneja rate-limit (`X-Requests-Available-Minute`, `429`) y permisos (`403`).
- **API-Football (v3):** `https://v3.football.api-sports.io`, header `x-apisports-key`, endpoint `/teams?league=39&season=2024` (plan gratuito limitado a temporadas `2022–2024`). Entrega estadio, ciudad, escudo y datos del club.
