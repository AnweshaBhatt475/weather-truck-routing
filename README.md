# Weather-Aware Truck Routing

A React + Django web application that helps commercial truck drivers choose the safest and most practical route by evaluating forecasted weather along each candidate route at checkpoint ETAs, applying load-weight wind escalation rules, and visualizing a 48-hour corridor weather risk heatmap.

## Features

- **Route Comparison (Up to 3 Alternatives)**: Fetches alternative driving routes via Mapbox Directions v5 and compares travel time, distance, arrival ETA, and segment-by-segment weather exposure.
- **ETA-Aware Weather Sampling**: Places checkpoints every `10`, `25`, or `50` miles along each route, interpolates checkpoint ETAs from step-level durations, and queries Open-Meteo hourly forecasts (`wind_speed_10m`, `rain`, `snowfall`) in batched, cached requests.
- **Risk & Heavy-Load Rules**:
  - **Wind**: `<25` mph Low, `25–34` Moderate, `35–44` High, `45–54` Severe, `≥55` No Travel
  - **Rain**: `<0.10` in/hr Low, `0.10–0.25` Moderate, `0.25–0.50` High, `0.50–1.00` Severe, `>1.00` No Travel
  - **Snow**: `<0.5` in/hr Low, `0.5–1.0` Moderate, `1.0–2.0` High, `2.0–3.0` Severe, `>3.0` No Travel
  - **Load Escalations**:
    - Wind `≥55 mph` → **No Travel** for any load
    - Wind `45–54 mph` with load `> 30,000 lb` → **No Travel**
    - Wind `35–44 mph` with load `> 40,000 lb` → **Severe**
- **Safety-First Ranking**: Ranks routes by:
  1. Fewest **No Travel** miles (5-mile rounding bucket)
  2. Fewest **Severe** miles (5-mile rounding bucket)
  3. Fewest **High** miles (5-mile rounding bucket)
  4. Lowest distance-weighted **average risk** (0.1 bucket width)
  5. Shortest **travel duration**
- **Interactive Map & 0–48h Corridor Heatmap**: Built with MapLibre GL JS (`react-map-gl`), featuring clickable route polylines, risk-colored checkpoints with ETA/weather popups, and a corridor risk heatmap layer driven by a 0–48 hour forecast slider.

## Architecture

- **`backend/`** — Django 6 + Django REST Framework API (`routing_app`)
  - `clients/`: HTTP retry/backoff client (`http.py`), Mapbox Geocoding (`geocoding.py`), Mapbox Directions (`routing.py`), and batched/cached Open-Meteo forecast client (`weather.py`).
  - `services/`: Great-circle geometry & polyline helpers (`geometry.py`), step-interpolated checkpoint builder (`checkpoints.py`), weather/load risk engine (`risk.py`), route scoring & explanation (`scoring.py`), trip orchestration (`analyze.py`), and 48-hour corridor heatmap generator (`heatmap.py`).
  - `api/`: Serializers, thin API views, and URL routes (`/api/health/`, `/api/geocode/`, `/api/analyze/`, `/api/heatmap/`).
  - `tests/`: Unit and API integration tests with mocked external HTTP calls.
- **`frontend/`** — React 19 + TypeScript + Vite SPA
  - `src/api/client.ts`: Typed fetch client with 60s timeout and structured `ApiError`.
  - `src/hooks/`: `useAnalyze`, `useGeocode` (300 ms debounce), and `useHeatmap`.
  - `src/components/`: `TripForm`, `RouteList`, `RouteMap`, `HeatmapLayer`, `TimeSlider`, `CheckpointPopup`, `Legend`, `ErrorBanner`.

## Local Setup

### Prerequisites

- Python 3.12+
- Node.js 20+
- A Mapbox access token (for Directions & Geocoding)

### 1. Backend

```bash
cd backend
python -m venv venv
# Windows: venv\Scripts\activate
# macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit backend/.env and set ROUTING_API_KEY and GEOCODE_KEY
python manage.py runserver
```

### 2. Frontend

```bash
cd frontend
npm install
cp .env.example .env
npm run dev
```

Open `http://localhost:5173`.

## Running Tests & Checks

### Backend (`pytest`)

```bash
cd backend
pytest
```

### Frontend (TypeScript + Vite build + ESLint)

```bash
cd frontend
npm run build
npm run lint
```

## API Endpoints

| Method | Path | Description |
| --- | --- | --- |
| `GET` | `/api/health/` | Health check (`{"status": "ok"}`) |
| `GET` | `/api/geocode/?q=...` | US place autocomplete (`{ "results": [...] }`) |
| `POST` | `/api/analyze/` | Analyze up to 3 routes for weather/load risk and rank them |
| `POST` | `/api/heatmap/` | Generate a 48-hour GeoJSON corridor weather risk heatmap |

## Deployment Notes

- Set `DEBUG=False`, a strong `DJANGO_SECRET_KEY`, `ALLOWED_HOSTS`, `ALLOWED_ORIGINS`, `ROUTING_API_KEY`, and `GEOCODE_KEY` in the backend environment.
- Run the backend with Gunicorn (`gunicorn config.wsgi:application`) and collect static files (`python manage.py collectstatic --noinput`) for WhiteNoise.
- Set `VITE_API_URL` to the deployed backend URL and `VITE_MAP_STYLE` in the frontend build environment before running `npm run build`.
