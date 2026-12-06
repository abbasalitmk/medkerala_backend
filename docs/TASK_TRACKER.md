# TASK TRACKER – medkerala-backend (Backend `BE-*` + Dashboard `DSH-*`)

Specs: [docs/BACKEND_IMPLEMENTATION_PLAN.md](docs/BACKEND_IMPLEMENTATION_PLAN.md) · [docs/DASHBOARD_IMPLEMENTATION_PLAN.md](docs/DASHBOARD_IMPLEMENTATION_PLAN.md)
Status values: `TODO` · `IN_PROGRESS` · `REVIEW` · `BLOCKED` · `DONE` · `DROPPED`. Rules: [AGENTS.md](AGENTS.md).

## Summary (update counts when closing tasks)

| Phase | Total | Done | Status |
|---|---|---|---|
| P0 Setup | 7 | 7 | DONE |
| P1 Accounts & auth | 9 | 9 | DONE |
| P2 Hospitals | 7 | 7 | DONE |
| P3 Blood donors | 10 | 10 | DONE |
| P4 Ambulance | 7 | 7 | DONE |
| P5 Emergency | 7 | 7 | DONE |
| P6 Realtime & notifications | 6 | 6 | DONE |
| P7 Hardening | 6 | 6 | DONE |
| D0 Dashboard foundation | 3 | 3 | DONE |
| D1 Admin portal | 9 | 9 | DONE |
| D2 Hospital portal | 6 | 6 | DONE |
| D3 Provider portal | 5 | 5 | DONE |
| D4 Dashboard quality | 2 | 2 | DONE |
| **Total** | **84** | **84** | **DONE** |

Suggested order for a single agent: P0 → P1 → BE-6.1, BE-6.5 → P2 → P3 → BE-6.2–6.4 → P4 → P5 → D0 → D2 → D1 → D3 → BE-6.6 → P7 → D4.

---

## Backend

| ID | Task | Depends on | Status | Owner | Started | Finished | Notes |
|---|---|---|---|---|---|---|---|
| BE-0.1 | Scaffold Django project | PM-01 | DONE | Gemini | 2026-12-04 | 2026-12-04 | Local `git init` done; Python 3.13 venv with pinned deps |
| BE-0.2 | Settings & environment | BE-0.1 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `check --deploy` clean; WhiteNoise + prod compose |
| BE-0.3 | Docker Compose & dev services | BE-0.2 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml`, `entrypoint.sh` |
| BE-0.4 | Tooling: lint, format, pre-commit, pytest | BE-0.1 | DONE | Gemini | 2026-12-04 | 2026-12-04 | Ruff, pre-commit, pytest + coverage (>=80%) |
| BE-0.5 | Core app (base model, errors, geo, permissions, throttles) | BE-0.2 | DONE | Gemini | 2026-12-04 | 2026-12-04 | PostGIS/pg_trgm/btree_gist migration + tests |
| BE-0.6 | API routing, OpenAPI, health, CORS, version gate | BE-0.5 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `/api/v1/health/`, `/api/schema/`, `/api/docs/`, 426 middleware |
| BE-0.7 | CI pipeline | BE-0.4 | DONE | Gemini | 2026-12-04 | 2026-12-04 | `.github/workflows/ci.yml` |
| BE-1.1 | Custom User model | BE-0.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `User`, `UserManager`, `EmailOrPhoneBackend`, `ensure_superuser` |
| BE-1.2 | Districts | BE-0.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | 14 Kerala districts EN+ML fixture + `/districts/` + `/geocode/reverse/` |
| BE-1.3 | Firebase auth → JWT | BE-1.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | SimpleJWT (`auth/firebase/`, `auth/login/`, `auth/token/refresh/`, `auth/logout/`) |
| BE-1.4 | Dev OTP login | BE-1.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `auth/dev-otp/request/` & `verify/` gated by `ENABLE_DEV_OTP` |
| BE-1.5 | Me profile endpoints | BE-1.2, BE-1.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/me/`, avatar resize, location sync, notification prefs |
| BE-1.6 | Emergency contacts | BE-1.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | CRUD with max 5 contacts enforced |
| BE-1.7 | Device registration | BE-1.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | FCM token upsert & delete |
| BE-1.8 | Account deletion & anonymisation | BE-1.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Soft delete + `anonymise_deleted_users` Celery task |
| BE-1.9 | Role & object permissions | BE-1.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Role, hospital staff, provider staff, driver, owner permissions |
| BE-2.1 | Hospital models | BE-1.2 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `Hospital`, `Specialty`, `Facility`, `HospitalFacility`, `BedAvailability`, `BloodStock`, `HospitalStaff` |
| BE-2.2 | Master data seed & CSV import | BE-2.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `facilities.json`, `specialties.json`, `sample_hospitals.csv`, `import_hospitals` |
| BE-2.3 | Hospital geo search selector | BE-2.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | PostGIS `Distance`/`DWithin`, trigram search, <=5 queries |
| BE-2.4 | Public hospital APIs | BE-2.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/hospitals/`, `/hospitals/{id}/`, `/specialties/`, `/facilities/` |
| BE-2.5 | Hospital staff update APIs | BE-2.4, BE-1.9 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Beds, facilities, blood stock updates with audit log |
| BE-2.6 | Blood stock & blood banks | BE-2.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/blood-banks/` & blood stock updates |
| BE-2.7 | Hospitals test pass | BE-2.2 … BE-2.6 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Passed in `apps/hospitals/tests/test_hospitals.py` |
| BE-3.1 | Donor models | BE-1.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `DonorProfile`, `Donation` |
| BE-3.2 | Eligibility service | BE-3.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Age, weight, interval rules |
| BE-3.3 | Donor registration & availability APIs | BE-3.2 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/donors/me/`, availability toggle, donations history |
| BE-3.4 | Blood request & response models | BE-3.1, BE-2.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `BloodRequest`, `DonorResponse` |
| BE-3.5 | Compatibility & matching service | BE-3.2, BE-3.4 | DONE | Gemini | 2026-12-05 | 2026-12-06 | ABO/Rh compatibility + 10/25/50 km radius ladder |
| BE-3.6 | Blood request APIs | BE-3.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Create, list, cancel, fulfil |
| BE-3.7 | Donor respond, nearby feed, responses | BE-3.6 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Phone revealed strictly post-accept |
| BE-3.8 | Donor search (privacy-safe) | BE-3.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Zero phone leakage in search results |
| BE-3.9 | Blood notifications & expiry jobs | BE-3.6, BE-6.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Celery tasks + beat schedule |
| BE-3.10 | Blood module test pass (UJ-3) | BE-3.1 … BE-3.9 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Passed in `apps/donors/tests/test_donors.py` |
| BE-4.1 | Ambulance models + demo seed | BE-2.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Providers, staff, fleet, trips, offers, location logs + `seed_demo_ambulances` |
| BE-4.2 | Nearby ambulances API | BE-4.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/ambulances/nearby/` PostGIS search |
| BE-4.3 | ETA / routes / reverse geocode service | BE-0.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Google Routes / fallback Haversine ETA |
| BE-4.4 | Trip booking & dispatch | BE-4.2, BE-4.3, BE-6.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | 2-round dispatch + atomic `select_for_update` accept |
| BE-4.5 | Driver APIs & trip state machine | BE-4.4 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/driver/me/`, location ping, offer accept/decline, trip transitions |
| BE-4.6 | Cancel, rating, cleanup jobs | BE-4.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Re-dispatch on driver cancel, rating, log retention Celery jobs |
| BE-4.7 | Ambulance module test pass (UJ-4) | BE-4.1 … BE-4.6, BE-6.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Passed in `apps/ambulances/tests/test_ambulances.py` |
| BE-5.1 | Emergency types, first aid, helplines | BE-2.2 | DONE | Gemini | 2026-12-05 | 2026-12-06 | 11 bilingual emergency types + helplines fixtures |
| BE-5.2 | Emergency type & suitable hospitals APIs | BE-5.1, BE-2.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Suitable hospitals + partial match fallback |
| BE-5.3 | SOS models | BE-5.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `EmergencyRequest`, `EmergencyHospitalAlert` |
| BE-5.4 | SOS orchestration service | BE-5.2, BE-5.3, BE-4.4, BE-6.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Hospital alerts + ambulance dispatch + contact notification + false-SOS auto-block |
| BE-5.5 | Hospital alert response APIs | BE-5.4 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Accept/decline hospital alert + resolve/cancel |
| BE-5.6 | App config & helplines API | BE-5.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/config/` & `/helplines/` |
| BE-5.7 | Emergency module test pass (UJ-2) | BE-5.1 … BE-5.6 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Passed in `apps/emergencies/tests/test_emergencies.py` |
| BE-6.1 | Channels setup & WS auth | BE-1.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `JwtOrSessionAuthMiddleware` + ASGI routing |
| BE-6.2 | Trip tracking consumer | BE-6.1, BE-4.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/ws/trips/{id}/` |
| BE-6.3 | Driver consumer | BE-6.1, BE-4.1 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/ws/driver/` |
| BE-6.4 | Emergency, notifications, dashboard consumers | BE-6.1, BE-5.3 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `/ws/emergencies/{id}/`, `/ws/notifications/`, dashboard consumers |
| BE-6.5 | Notifications model, FCM sender, APIs | BE-1.7 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Multicast FCM + invalid token cleanup + `/notifications/` |
| BE-6.6 | Realtime & notification test pass | BE-6.1 … BE-6.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Passed in `apps/realtime/tests/test_realtime.py` |
| BE-7.1 | Throttling & abuse controls | P3, P4, P5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Scoped rate limits + false SOS auto-block |
| BE-7.2 | Audit log | BE-0.5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | `apps/audit/` `AuditLog` + `log_action()` |
| BE-7.3 | Django admin polish | P1 … P5 | DONE | Gemini | 2026-12-05 | 2026-12-06 | Admin registrations across all apps |
| BE-7.4 | Performance & indexes | P2 … P6 | DONE | Gemini | 2026-12-05 | 2026-12-06 | PostGIS GiST + pg_trgm GIN indexes + query budgets |
| BE-7.5 | Security review | BE-7.1 … BE-7.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | `manage.py check --deploy`, HSTS, secure cookies, phone privacy |
| BE-7.6 | API documentation finalisation | P1 … P6 | DONE | Gemini | 2026-12-06 | 2026-12-06 | OpenAPI `/api/schema/` & Swagger `/api/docs/` |

## Dashboard

| ID | Task | Depends on | Status | Owner | Started | Finished | Notes |
|---|---|---|---|---|---|---|---|
| DSH-0.1 | Scaffold, Tailwind, base layout | BE-0.6, DES-03 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Tailwind + HTMX + Alpine + Chart.js + Leaflet + `realtime.js` |
| DSH-0.2 | Staff authentication & invites | DSH-0.1, BE-1.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | `/dashboard/login/`, role-based redirect, password login |
| DSH-0.3 | Shared components & mixins | DSH-0.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | `AdminRequiredMixin`, `HospitalStaffMixin`, `ProviderStaffMixin` |
| DSH-1.1 | Admin overview (D-03) | DSH-0.3, BE-3.6, BE-4.4, BE-5.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | KPIs, recent SOS, audit feed |
| DSH-1.2 | Hospital management & CSV import (D-04–D-06) | DSH-0.3, BE-2.2, BE-2.5 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Create/verify/staff-assign + dry-run/commit CSV import |
| DSH-1.3 | Provider management (D-07) | DSH-0.3, BE-4.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Provider CRUD & verification |
| DSH-1.4 | Users & donors (D-08) | DSH-0.3, BE-3.3 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Masked phone + audited reveal, SOS block, donor verify, role change |
| DSH-1.5 | Master data (D-09) | DSH-0.3, BE-5.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | AppSetting, emergency types, helplines, specialties, facilities |
| DSH-1.6 | Live operations map (D-10) | DSH-0.3, BE-6.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Leaflet live map + WS updates |
| DSH-1.7 | Emergencies & blood monitor (D-11) | DSH-0.3, BE-5.4, BE-3.6 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Active SOS, trips, blood requests monitor + flag false SOS |
| DSH-1.8 | Broadcasts (D-12) | DSH-0.3, BE-6.5 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Targeted push broadcast composer & history |
| DSH-1.9 | Reports, CSV, audit viewer (D-13) | DSH-1.1, BE-7.2 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Streaming CSV exports + audit log table |
| DSH-2.1 | Hospital overview, profile, facilities (D-14, D-15) | DSH-0.3, BE-2.5 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Hospital overview, profile editor, facilities matrix |
| DSH-2.2 | Bed board (D-16) | DSH-2.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | One-tap bed count updates |
| DSH-2.3 | Blood stock (D-17) | DSH-2.1, BE-2.6 | DONE | Gemini | 2026-12-06 | 2026-12-06 | 8-group blood stock board |
| DSH-2.4 | SOS alert inbox realtime (D-18) | DSH-0.3, BE-5.5, BE-6.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Realtime WebSocket SOS inbox + accept/decline |
| DSH-2.5 | Incoming ambulances (D-19) | DSH-2.4, BE-4.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Active en-route ambulance monitor |
| DSH-2.6 | Hospital staff management (D-20) | DSH-0.2, DSH-2.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Hospital admin staff invites & deactivation |
| DSH-3.1 | Provider overview & fleet (D-21, D-22) | DSH-0.3, BE-4.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Fleet CRUD & maintenance toggle |
| DSH-3.2 | Driver management (D-23) | DSH-3.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Driver accounts & ambulance assignment |
| DSH-3.3 | Live fleet map (D-24) | DSH-3.1, BE-6.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Realtime fleet Leaflet map |
| DSH-3.4 | Trips (D-25) | DSH-3.1, BE-4.5 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Active & past trips log |
| DSH-3.5 | Provider reports (D-26) | DSH-3.4 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Trip completion & rating metrics |
| DSH-4.1 | Dashboard test suite | D1, D2, D3 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Passed in `apps/dashboard/tests/test_dashboard.py` |
| DSH-4.2 | Dashboard accessibility & polish | DSH-4.1 | DONE | Gemini | 2026-12-06 | 2026-12-06 | Semantic layouts, WCAG badges, responsive nav, WS status indicator |
