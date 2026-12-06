# medkerala-backend

Backend API, realtime server, background jobs and web dashboard for **Med Kerala – Emergency Healthcare Assistance Platform**.

| | |
|---|---|
| Stack | Python 3.12 · Django 5.2 · DRF · PostgreSQL 16 + PostGIS · Channels (WebSocket) · Celery + Redis · Firebase Admin (Auth + FCM) |
| Dashboard | Django templates · HTMX · Alpine.js · Tailwind CSS · Chart.js · Google Maps JS |
| API docs | `/api/docs/` (Swagger) · `/api/schema/` (OpenAPI) |
| Dashboard | `/dashboard/` (admin, hospital, provider portals) |
| Django admin | `/admin/` |

## Docs
- Task plan: [docs/BACKEND_IMPLEMENTATION_PLAN.md](docs/BACKEND_IMPLEMENTATION_PLAN.md), [docs/DASHBOARD_IMPLEMENTATION_PLAN.md](docs/DASHBOARD_IMPLEMENTATION_PLAN.md)
- Status: [TASK_TRACKER.md](TASK_TRACKER.md) · Log: [PROGRESS_LOG.md](PROGRESS_LOG.md)
- Contracts (workspace): `../docs/03_DATABASE_SCHEMA.md`, `../docs/04_API_SPECIFICATION.md`

## Layout (target – created by BE-0.1)
```
backend/
├── config/            settings/{base,dev,test,prod}.py, urls.py, api_urls.py, asgi.py, celery.py
├── apps/              core, accounts, locations, hospitals, donors, ambulances, emergencies,
│                      notifications, realtime, dashboard, audit
├── templates/dashboard/   layouts, components, auth, admin, hospital, provider
├── static/            src/ (tailwind + js), vendor/, img/, dist/ (built)
├── fixtures/          districts, facilities, specialties, emergency_types, helplines, sample_hospitals.csv
├── requirements/      base.txt, dev.txt, prod.txt
├── docker/ scripts/ tests/
├── Dockerfile  docker-compose.yml  Makefile  pyproject.toml  .env.example
```

## Getting started (after BE-0.3)
```bash
cp .env.example .env              # fill values
make up                           # docker compose: db, redis, web, worker, beat
make migrate && make seed         # schema + master data + demo hospitals
make createsuperuser
open http://localhost:8000/api/docs/
```

## Git
This folder is its own repository (`medkerala-backend`). Keep it inside the `medkerala/` workspace so `../docs/` is available.
