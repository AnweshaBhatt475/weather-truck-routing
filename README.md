# Weather-Aware Truck Routing

A React + Django web application that helps commercial truck drivers choose the safest and most practical route by evaluating forecasted weather along each candidate route at checkpoint ETAs, applying load-weight wind escalation rules, and visualizing a 48-hour corridor weather risk heatmap.

## Live Demo

- App: https://weather-truck-routing-nu.vercel.app
- API health: https://weather-truck-routing-k0p3.onrender.com/api/health/
- Walkthrough video: https://www.loom.com/share/539f6f5e15e24f69b48b2b8b03bdb26f

The backend runs on Render's free tier, so the first request after idle can take about a minute while it wakes up.

## Features

- **Route Comparison (3 Alternatives)**: Fetches alternative driving routes via Mapbox Directions v5. If Mapbox returns fewer than 3, via-waypoints are added at the primary route's midpoint (offset 15 to 80 miles to each side). Near-duplicate routes (90% of sampled points within 2 miles of an existing route) and detours over 1.6x the primary distance are discarded, and a failed via-request never fails the whole call.
- **ETA-Aware Weather Sampling**: Places checkpoints every `10`, `25`, or `50` miles along each route and computes each checkpoint's ETA from the routing API's step-level durations. Weather comes from Open-Meteo hourly forecasts (`wind_speed_10m`, `rain`, `snowfall`) in batched, cached requests, linearly interpolated to the ETA. If Open-Meteo returns HTTP 429 or a 5xx error, the backend falls back to the US National Weather Service (`api.weather.gov` grid forecasts) on a coarser grid, caches it, and remembers the rate limit for a few minutes.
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
- **Interactive Map & 0-48h Corridor Heatmap**: Built with MapLibre GL JS (`react-map-gl`). Routes are clickable lines and checkpoints are risk-colored map layers with ETA and weather popups. The heatmap samples points along each route plus lateral offsets, computes the risk for each of the next 48 hours (`h0` to `h47`), and is loaded once as GeoJSON. The slider only changes which `h{n}` property colors the points, so it makes no network calls.

## External Services

| Purpose | Service |
| --- | --- |
| Geocoding and autocomplete | Mapbox Geocoding |
| Driving routes and step durations | Mapbox Directions v5 |
| Weather forecast (primary) | Open-Meteo |
| Weather forecast (fallback, US only) | National Weather Service, `api.weather.gov` |
| Map rendering and basemap | MapLibre GL JS with CARTO basemap (OpenStreetMap data) |
| Hosting | Render (backend), Vercel (frontend) |

API keys live only in backend environment variables. The browser talks only to this project's API.

## Assumptions and Decisions

- **Boundaries**: Each band includes its lower bound. Rain of exactly 0.25 in/hr is High, exactly 1.00 in/hr is Severe, and above 1.00 is No Travel. Snow of exactly 3.0 in/hr is Severe, and above 3.0 is No Travel. Wind of 55 mph or more is No Travel.
- **Load rules** only escalate the weather level and never lower it. A load of exactly 30,000 lb or 40,000 lb is not "over" the threshold.
- **Ranking** puts No Travel miles before Severe on purpose: a route that cannot be driven must never win. Miles are rounded to the nearest 5 and average risk to 0.1, so near-ties go to the faster route.
- **Wind** is sustained 10 m wind speed, not gusts. Rain and snowfall are hourly totals in inches, treated as in/hr.
- **ETAs** come from Mapbox step durations with a truck multiplier of `1.0` (no truck speed profile), so they are optimistic for loaded trucks. All times are UTC internally and shown in local time in the UI.
- **Forecast horizon** is about 16 days. A checkpoint beyond it is marked "forecast unavailable" and excluded from average risk. The app never invents data.
- **Heatmap vs checkpoints**: the heatmap shows the whole corridor at one chosen hour, while checkpoint risk uses the forecast at the truck's arrival time, so they can differ.
- **Weather fallback**: the National Weather Service fallback covers US routes only and uses a coarser grid than Open-Meteo.

## Architecture

- **`backend/`** — Django 6 + Django REST Framework API (`routing_app`)
  - `clients/`: HTTP retry/backoff client (`http.py`), Mapbox Geocoding (`geocoding.py`), Mapbox Directions with via-waypoint fallback (`routing.py`), and the batched, cached weather client with Open-Meteo primary and National Weather Service fallback (`weather.py`).
  - `services/`: Great-circle geometry & polyline helpers (`geometry.py`), step-interpolated checkpoint builder (`checkpoints.py`), weather/load risk engine (`risk.py`), route scoring & explanation (`scoring.py`), trip orchestration (`analyze.py`), and 48-hour corridor heatmap generator (`heatmap.py`).
  - `api/`: Serializers, thin API views, and URL routes (`/api/health/`, `/api/geocode/`, `/api/analyze/`, `/api/heatmap/`).
  - `tests/`: Unit and API integration tests with mocked external HTTP calls.
- **`frontend/`** — React 19 + TypeScript + Vite SPA
  - `src/api/client.ts`: Typed fetch client with 60s timeout and structured `ApiError`.
  - `src/hooks/`: `useAnalyze`, `useGeocode` (300 ms debounce), and `useHeatmap`. All cancel stale requests with `AbortController`.
  - `src/components/`: `TripForm`, `RouteList`, `RouteMap`, `HeatmapLayer`, `TimeSlider`, `CheckpointPopup`, `Legend`, `ErrorBanner`.

```
Browser (React + MapLibre)
        |
        v
Django REST API  --->  Mapbox Geocoding / Directions
   (views -> services -> clients)
        |
        +------------>  Open-Meteo (primary weather)
        |
        +------------>  api.weather.gov (fallback on 429 / 5xx)
```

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
- Hosted on Render (backend, root directory `backend`, Python 3.12) and Vercel (frontend, root directory `frontend`). `ALLOWED_HOSTS` is the Render hostname without `https://`, and `ALLOWED_ORIGINS` is the exact Vercel URL with no trailing slash. Vercel bakes `VITE_*` variables in at build time, so redeploy after changing them.

## Known Limitations

- The free-tier backend sleeps when idle, so the first request can be slow.
- The National Weather Service fallback is US-only and coarser than Open-Meteo.
- ETAs use a truck multiplier of 1.0 and are optimistic for heavily loaded trucks.
- Forecasts only extend about 16 days ahead.