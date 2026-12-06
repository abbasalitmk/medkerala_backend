# AGENTS.md – medkerala-backend

Repo-specific rules. The workspace-level rules in `../AGENTS.md` also apply. Read both.

## 1. What this repo is
Django 5 + DRF + PostGIS + Channels + Celery backend **and** the server-rendered web dashboard (admin, hospital, provider portals) for Med Kerala. It is a **separate git repository** (`medkerala-backend`).

## 2. Where to look
| Need | File |
|---|---|
| Your task list & status | `TASK_TRACKER.md` |
| Backend task specs (`BE-*`) | `docs/BACKEND_IMPLEMENTATION_PLAN.md` |
| Dashboard task specs (`DSH-*`) | `docs/DASHBOARD_IMPLEMENTATION_PLAN.md` |
| Data model contract | `../docs/03_DATABASE_SCHEMA.md` |
| API / WS / push contract | `../docs/04_API_SPECIFICATION.md` |
| Architecture & algorithms | `../docs/02_SYSTEM_ARCHITECTURE.md` |
| Dashboard screens & tokens | `../docs/05_UI_UX_DESIGN_SYSTEM.md` |
| Conventions | `../docs/09_CONVENTIONS.md` |

If `../docs/` is missing, the repo was cloned outside the workspace. Clone it into `medkerala/backend` next to the workspace docs (see `../README.md`).

## 3. Workflow
1. Pick and claim a task in `TASK_TRACKER.md` (lowest `TODO` with all deps `DONE`).
2. Implement following the task steps; business logic goes in `services.py`/`selectors.py` only.
3. Verify: `make lint && make test` and `python manage.py makemigrations --check --dry-run`.
4. Set `DONE`, fill dates, update the phase summary counts, add an entry to `PROGRESS_LOG.md`.
5. Commit **in this repo only**: `feat(<app>): <summary> [BE-x.y]`.
6. If you changed a contract doc in `../docs/`, also log it in `../PROGRESS_LOG.md` → "Contract changes".

## 4. Local environment
- Prefer Docker (`make up`). GeoDjango needs GDAL/GEOS/PROJ; on macOS without Docker: `brew install gdal geos proj`.
- Never commit `.env`, Firebase service-account JSON, or `.mcp.json`.
- Tests run against PostGIS (no SQLite – geo queries need PostGIS).

## 5. Non-negotiables
- Every endpoint has explicit permissions and an OpenAPI schema (`@extend_schema`).
- Push notifications and dispatch are Celery tasks enqueued with `transaction.on_commit`.
- Donor phone numbers only in responses allowed by API spec §6.
- SOS / ambulance failure responses must be explicit error codes (the app shows 108/112 on them).
