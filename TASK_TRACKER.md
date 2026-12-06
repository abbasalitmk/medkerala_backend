# TASK TRACKER – medkerala-backend (Backend `BE-*` + Dashboard `DSH-*`)

Specs: [docs/BACKEND_IMPLEMENTATION_PLAN.md](docs/BACKEND_IMPLEMENTATION_PLAN.md) · [docs/DASHBOARD_IMPLEMENTATION_PLAN.md](docs/DASHBOARD_IMPLEMENTATION_PLAN.md)
Status values: `TODO` · `IN_PROGRESS` · `REVIEW` · `BLOCKED` · `DONE` · `DROPPED`. Rules: [AGENTS.md](AGENTS.md).

## Summary (update counts when closing tasks)

| Phase | Total | Done | Status |
|---|---|---|---|
| P0 Setup | 7 | 7 | DONE |
| P1 Accounts & auth | 9 | 0 | TODO |
| P2 Hospitals | 7 | 0 | TODO |
| P3 Blood donors | 10 | 0 | TODO |
| P4 Ambulance | 7 | 0 | TODO |
| P5 Emergency | 7 | 0 | TODO |
| P6 Realtime & notifications | 6 | 0 | TODO |
| P7 Hardening | 6 | 0 | TODO |
| D0 Dashboard foundation | 3 | 0 | TODO |
| D1 Admin portal | 9 | 0 | TODO |
| D2 Hospital portal | 6 | 0 | TODO |
| D3 Provider portal | 5 | 0 | TODO |
| D4 Dashboard quality | 2 | 0 | TODO |
| **Total** | **84** | **7** | |

Suggested order for a single agent: P0 → P1 → BE-6.1, BE-6.5 → P2 → P3 → BE-6.2–6.4 → P4 → P5 → D0 → D2 → D1 → D3 → BE-6.6 → P7 → D4.

---

## Backend

| ID | Task | Depends on | Status | Owner | Started | Finished | Notes |
|---|---|---|---|---|---|---|---|
| BE-0.1 | Scaffold Django project | PM-01 | DONE | Gemini | 2026-12-04 | 2026-12-04 | Local `git init` done; Python 3.13 venv with pinned deps |
| BE-0.2 | Settings & environment | BE-0.1 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `check --deploy` clean |
| BE-0.3 | Docker Compose & dev services | BE-0.2 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `Dockerfile`, `docker-compose.yml`, `entrypoint.sh` |
| BE-0.4 | Tooling: lint, format, pre-commit, pytest | BE-0.1 | DONE | Gemini | 2026-12-04 | 2026-12-04 | Ruff, pre-commit, pytest + coverage (93.10%) |
| BE-0.5 | Core app (base model, errors, geo, permissions, throttles) | BE-0.2 | DONE | Gemini | 2026-12-04 | 2026-12-04 | PostGIS/pg_trgm/btree_gist migration + tests |
| BE-0.6 | API routing, OpenAPI, health, CORS, version gate | BE-0.5 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `/api/v1/health/`, `/api/schema/`, `/api/docs/`, 426 middleware |
| BE-0.7 | CI pipeline | BE-0.4 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `.github/workflows/ci.yml` |
| BE-1.1 | Custom User model | BE-0.5 | TODO | | | | |
| BE-1.2 | Districts | BE-0.5 | TODO | | | | |
| BE-1.3 | Firebase auth → JWT | BE-1.1 | TODO | | | | needs OPS-02 for real tokens (mock in tests) |
| BE-1.4 | Dev OTP login | BE-1.3 | TODO | | | | |
| BE-1.5 | Me profile endpoints | BE-1.2, BE-1.3 | TODO | | | | |
| BE-1.6 | Emergency contacts | BE-1.5 | TODO | | | | |
| BE-1.7 | Device registration | BE-1.3 | TODO | | | | |
| BE-1.8 | Account deletion & anonymisation | BE-1.5 | TODO | | | | |
| BE-1.9 | Role & object permissions | BE-1.1 | TODO | | | | |
| BE-2.1 | Hospital models | BE-1.2 | TODO | | | | |
| BE-2.2 | Master data seed & CSV import | BE-2.1 | TODO | | | | |
| BE-2.3 | Hospital geo search selector | BE-2.1 | TODO | | | | |
| BE-2.4 | Public hospital APIs | BE-2.3 | TODO | | | | |
| BE-2.5 | Hospital staff update APIs | BE-2.4, BE-1.9 | TODO | | | | |
| BE-2.6 | Blood stock & blood banks | BE-2.5 | TODO | | | | |
| BE-2.7 | Hospitals test pass | BE-2.2 … BE-2.6 | TODO | | | | |
| BE-3.1 | Donor models | BE-1.5 | TODO | | | | |
| BE-3.2 | Eligibility service | BE-3.1 | TODO | | | | |
| BE-3.3 | Donor registration & availability APIs | BE-3.2 | TODO | | | | |
| BE-3.4 | Blood request & response models | BE-3.1, BE-2.1 | TODO | | | | |
| BE-3.5 | Compatibility & matching service | BE-3.2, BE-3.4 | TODO | | | | |
| BE-3.6 | Blood request APIs | BE-3.5 | TODO | | | | |
| BE-3.7 | Donor respond, nearby feed, responses | BE-3.6 | TODO | | | | |
| BE-3.8 | Donor search (privacy-safe) | BE-3.5 | TODO | | | | |
| BE-3.9 | Blood notifications & expiry jobs | BE-3.6, BE-6.5 | TODO | | | | |
| BE-3.10 | Blood module test pass (UJ-3) | BE-3.1 … BE-3.9 | TODO | | | | |
| BE-4.1 | Ambulance models + demo seed | BE-2.1 | TODO | | | | |
| BE-4.2 | Nearby ambulances API | BE-4.1 | TODO | | | | |
| BE-4.3 | ETA / routes / reverse geocode service | BE-0.5 | TODO | | | | needs OPS-03 key (mock in tests) |
| BE-4.4 | Trip booking & dispatch | BE-4.2, BE-4.3, BE-6.1 | TODO | | | | |
| BE-4.5 | Driver APIs & trip state machine | BE-4.4 | TODO | | | | |
| BE-4.6 | Cancel, rating, cleanup jobs | BE-4.5 | TODO | | | | |
| BE-4.7 | Ambulance module test pass (UJ-4) | BE-4.1 … BE-4.6, BE-6.3 | TODO | | | | |
| BE-5.1 | Emergency types, first aid, helplines | BE-2.2 | TODO | | | | first-aid text needs medical advisor review (PM-03) |
| BE-5.2 | Emergency type & suitable hospitals APIs | BE-5.1, BE-2.3 | TODO | | | | |
| BE-5.3 | SOS models | BE-5.1 | TODO | | | | |
| BE-5.4 | SOS orchestration service | BE-5.2, BE-5.3, BE-4.4, BE-6.5 | TODO | | | | |
| BE-5.5 | Hospital alert response APIs | BE-5.4 | TODO | | | | |
| BE-5.6 | App config & helplines API | BE-5.1 | TODO | | | | |
| BE-5.7 | Emergency module test pass (UJ-2) | BE-5.1 … BE-5.6 | TODO | | | | |
| BE-6.1 | Channels setup & WS auth | BE-1.3 | TODO | | | | |
| BE-6.2 | Trip tracking consumer | BE-6.1, BE-4.1 | TODO | | | | |
| BE-6.3 | Driver consumer | BE-6.1, BE-4.1 | TODO | | | | |
| BE-6.4 | Emergency, notifications, dashboard consumers | BE-6.1, BE-5.3 | TODO | | | | |
| BE-6.5 | Notifications model, FCM sender, APIs | BE-1.7 | TODO | | | | |
| BE-6.6 | Realtime & notification test pass | BE-6.1 … BE-6.5 | TODO | | | | |
| BE-7.1 | Throttling & abuse controls | P3, P4, P5 | TODO | | | | |
| BE-7.2 | Audit log | BE-0.5 | TODO | | | | |
| BE-7.3 | Django admin polish | P1 … P5 | TODO | | | | |
| BE-7.4 | Performance & indexes | P2 … P6 | TODO | | | | |
| BE-7.5 | Security review | BE-7.1 … BE-7.4 | TODO | | | | |
| BE-7.6 | API documentation finalisation | P1 … P6 | TODO | | | | |

## Dashboard

| ID | Task | Depends on | Status | Owner | Started | Finished | Notes |
|---|---|---|---|---|---|---|---|
| DSH-0.1 | Scaffold, Tailwind, base layout | BE-0.6, DES-03 | TODO | | | | |
| DSH-0.2 | Staff authentication & invites | DSH-0.1, BE-1.1 | TODO | | | | |
| DSH-0.3 | Shared components & mixins | DSH-0.1 | TODO | | | | |
| DSH-1.1 | Admin overview (D-03) | DSH-0.3, BE-3.6, BE-4.4, BE-5.4 | TODO | | | | |
| DSH-1.2 | Hospital management & CSV import (D-04–D-06) | DSH-0.3, BE-2.2, BE-2.5 | TODO | | | | |
| DSH-1.3 | Provider management (D-07) | DSH-0.3, BE-4.1 | TODO | | | | |
| DSH-1.4 | Users & donors (D-08) | DSH-0.3, BE-3.3 | TODO | | | | |
| DSH-1.5 | Master data (D-09) | DSH-0.3, BE-5.1 | TODO | | | | |
| DSH-1.6 | Live operations map (D-10) | DSH-0.3, BE-6.4 | TODO | | | | |
| DSH-1.7 | Emergencies & blood monitor (D-11) | DSH-0.3, BE-5.4, BE-3.6 | TODO | | | | |
| DSH-1.8 | Broadcasts (D-12) | DSH-0.3, BE-6.5 | TODO | | | | |
| DSH-1.9 | Reports, CSV, audit viewer (D-13) | DSH-1.1, BE-7.2 | TODO | | | | |
| DSH-2.1 | Hospital overview, profile, facilities (D-14, D-15) | DSH-0.3, BE-2.5 | TODO | | | | |
| DSH-2.2 | Bed board (D-16) | DSH-2.1 | TODO | | | | |
| DSH-2.3 | Blood stock (D-17) | DSH-2.1, BE-2.6 | TODO | | | | |
| DSH-2.4 | SOS alert inbox realtime (D-18) | DSH-0.3, BE-5.5, BE-6.4 | TODO | | | | |
| DSH-2.5 | Incoming ambulances (D-19) | DSH-2.4, BE-4.4 | TODO | | | | |
| DSH-2.6 | Hospital staff management (D-20) | DSH-0.2, DSH-2.1 | TODO | | | | |
| DSH-3.1 | Provider overview & fleet (D-21, D-22) | DSH-0.3, BE-4.1 | TODO | | | | |
| DSH-3.2 | Driver management (D-23) | DSH-3.1 | TODO | | | | |
| DSH-3.3 | Live fleet map (D-24) | DSH-3.1, BE-6.4 | TODO | | | | |
| DSH-3.4 | Trips (D-25) | DSH-3.1, BE-4.5 | TODO | | | | |
| DSH-3.5 | Provider reports (D-26) | DSH-3.4 | TODO | | | | |
| DSH-4.1 | Dashboard test suite | D1, D2, D3 | TODO | | | | |
| DSH-4.2 | Accessibility & responsive pass | DSH-4.1 | TODO | | | | |
