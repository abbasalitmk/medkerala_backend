# Backend Implementation Plan – `medkerala-backend`

Django 5 + DRF + PostGIS + Channels + Celery + FCM. Status of every task below is tracked in [`../TASK_TRACKER.md`](../TASK_TRACKER.md).

Shared contracts (workspace): [`../../docs/03_DATABASE_SCHEMA.md`](../../docs/03_DATABASE_SCHEMA.md), [`../../docs/04_API_SPECIFICATION.md`](../../docs/04_API_SPECIFICATION.md), [`../../docs/02_SYSTEM_ARCHITECTURE.md`](../../docs/02_SYSTEM_ARCHITECTURE.md).

---

## 1. How to use this plan

Each task has:
- **Goal** – the outcome in one sentence.
- **Depends on** – tasks that must be `DONE` first (may be in another tracker).
- **Steps** – execute in order.
- **Files** – files created/changed (tests always allowed).
- **Acceptance criteria (AC)** – all must be true to close the task.

Phases: **P0 Setup → P1 Accounts → P2 Hospitals → P3 Blood → P4 Ambulance → P5 Emergency → P6 Realtime & Notifications → P7 Hardening**. P2–P5 depend on P1; P6.1 is needed by P4/P5 realtime parts. Dashboard tasks (`DSH-*`) are in [`DASHBOARD_IMPLEMENTATION_PLAN.md`](DASHBOARD_IMPLEMENTATION_PLAN.md).

## 2. Technical baseline

### 2.1 Dependencies (pin exact versions in `requirements/*.txt` at BE-0.1; use the latest stable patch of these lines)
| Package | Line | Purpose |
|---|---|---|
| Django | 5.2 LTS | framework (GeoDjango) |
| djangorestframework | 3.16 | REST |
| djangorestframework-simplejwt | 5.5 | JWT + blacklist |
| drf-spectacular | 0.28 | OpenAPI |
| django-filter | 25.x | filtering |
| django-cors-headers | 4.x | CORS |
| django-environ | 0.12 | env settings |
| psycopg[binary] | 3.2 | PostgreSQL driver |
| channels / channels-redis / daphne | 4.x / 4.x / 4.x | WebSocket |
| celery / django-celery-beat / redis | 5.5 / 2.x / 5.x | async jobs |
| firebase-admin | 6.x | ID token verify + FCM |
| httpx | 0.28 | Google APIs |
| Pillow | 11.x | images |
| django-htmx | 1.x | dashboard |
| sentry-sdk[django] | 2.x | monitoring |
| gunicorn / uvicorn[standard] | 23 / 0.3x | prod ASGI |
| **dev:** pytest, pytest-django, pytest-cov, pytest-asyncio, factory-boy, freezegun, ruff, pre-commit, ipython | | |

System libs: **GDAL, GEOS, PROJ** (required by GeoDjango). Recommended: run Django inside Docker (image already has them). On macOS without Docker: `brew install gdal geos proj`.

### 2.2 Coding rules (backend)
- Business logic in `services.py`; reads in `selectors.py`; views thin.
- Every endpoint: explicit `permission_classes`, `throttle_scope` where listed in API spec §11, `@extend_schema` with request/response serializers.
- Use `transaction.atomic()` for multi-row writes; `transaction.on_commit()` to enqueue Celery tasks.
- Raise `core.exceptions.DomainError(code, message, status)` from services; the global exception handler formats the error envelope.
- Time: `django.utils.timezone.now()`; `TIME_ZONE="Asia/Kolkata"`, `USE_TZ=True`.
- Tests: `pytest`, factories in `apps/<app>/tests/factories.py`, ≥ 80 % coverage for `services.py` and `selectors.py`.

---

## P0 – Project setup

### BE-0.1 Scaffold Django project
- **Goal:** Runnable Django project skeleton in this repo.
- **Depends on:** PM-01
- **Steps:**
  1. `git init` inside `backend/` (separate repo `medkerala-backend`); add `.gitignore` (already present), `README.md`.
  2. Create venv (Python 3.12); create `requirements/base.txt`, `dev.txt` (`-r base.txt` + dev tools), `prod.txt` (`-r base.txt` + gunicorn, uvicorn, sentry).
  3. `django-admin startproject config .` → move settings into `config/settings/base.py`, create `dev.py`, `test.py`, `prod.py`.
  4. Create apps under `apps/` (`core, accounts, locations, hospitals, donors, ambulances, emergencies, notifications, realtime, dashboard, audit`) with `apps.py` name `apps.<app>`; each app gets `tests/__init__.py`.
  5. Add `pyproject.toml` (ruff config: line-length 100, select `E,F,I,B,UP,DJ,S`; pytest `DJANGO_SETTINGS_MODULE=config.settings.test`).
  6. Add `Makefile` with targets in AGENTS.md §5.
- **Files:** `manage.py, config/**, apps/*/apps.py, apps/*/__init__.py, requirements/*.txt, pyproject.toml, Makefile, README.md`
- **AC:** `python manage.py check` passes; `make lint` passes; `pytest` runs (0 tests OK).

### BE-0.2 Settings & environment
- **Goal:** 12-factor settings for dev/test/prod.
- **Depends on:** BE-0.1
- **Steps:**
  1. `base.py` reads env via `django-environ`: `SECRET_KEY, DEBUG, ALLOWED_HOSTS, DATABASE_URL (postgis://), REDIS_URL, CORS_ALLOWED_ORIGINS, CSRF_TRUSTED_ORIGINS, FIREBASE_CREDENTIALS_PATH, GOOGLE_MAPS_SERVER_KEY, SENTRY_DSN, ENABLE_DEV_OTP, DEV_OTP_CODE, FEATURE_SMS, MEDIA/STATIC settings, AWS_* (prod)`.
  2. `INSTALLED_APPS` includes `django.contrib.gis`, `rest_framework`, `rest_framework_simplejwt.token_blacklist`, `drf_spectacular`, `django_filters`, `corsheaders`, `channels`, `django_celery_beat`, `django_htmx`, all local apps.
  3. `LANGUAGE_CODE="en"`, `LANGUAGES=[("en","English"),("ml","Malayalam")]`, `LocaleMiddleware`, `TIME_ZONE="Asia/Kolkata"`.
  4. `prod.py`: `SECURE_*` headers, HSTS, secure cookies, `SECURE_PROXY_SSL_HEADER`, S3 storage, JSON logging, Sentry init.
  5. `test.py`: fast password hasher, `CELERY_TASK_ALWAYS_EAGER=True`, in-memory channel layer, locmem cache.
  6. Write `.env.example` with every variable and a comment.
- **Files:** `config/settings/*.py, .env.example`
- **AC:** Missing required env var gives a clear error; `DJANGO_SETTINGS_MODULE=config.settings.prod python manage.py check --deploy` shows no warnings except those documented in README.

### BE-0.3 Docker Compose & dev services
- **Goal:** One command brings up PostGIS, Redis, web, worker, beat.
- **Depends on:** BE-0.2
- **Steps:**
  1. `Dockerfile` (python:3.12-slim, install `gdal-bin libgdal-dev libgeos-dev libproj-dev`, non-root user, `pip install -r requirements/prod.txt`).
  2. `docker-compose.yml`: `db` (`postgis/postgis:16-3.4`, volume, healthcheck), `redis` (`redis:7-alpine`), `web` (`daphne -b 0.0.0.0 -p 8000 config.asgi:application` in dev with autoreload via `runserver`), `worker` (`celery -A config worker -l info`), `beat` (`celery -A config beat -l info --scheduler django_celery_beat.schedulers:DatabaseScheduler`).
  3. `docker/entrypoint.sh` waits for DB, runs migrations in dev.
  4. Makefile targets `up`, `down`, `logs`, `shell`.
- **Files:** `Dockerfile, docker-compose.yml, docker/entrypoint.sh, Makefile`
- **AC:** `docker compose up` → `http://localhost:8000/api/v1/health/` returns 200 (after BE-0.6).

### BE-0.4 Tooling: lint, format, pre-commit, pytest
- **Goal:** Consistent quality gates.
- **Depends on:** BE-0.1
- **Steps:** add `.pre-commit-config.yaml` (ruff, ruff-format, trailing-whitespace, check-merge-conflict, detect-private-key); `conftest.py` with fixtures `api_client`, `user`, `auth_client(user)`, `point(lat,lng)`; coverage config (fail under 80 for `apps/*/services.py`, `selectors.py`).
- **Files:** `.pre-commit-config.yaml, conftest.py, pyproject.toml`
- **AC:** `pre-commit run --all-files` passes; `make test` reports coverage.

### BE-0.5 Core app
- **Goal:** Shared base classes and utilities.
- **Depends on:** BE-0.2
- **Steps:**
  1. `core/models.py`: abstract `BaseModel` (UUID pk, timestamps), `TimeStampedModel` (no updated_at variant for logs).
  2. First migration in `core` creates extensions `postgis`, `pg_trgm`, `btree_gist` (`CreateExtension`).
  3. `core/exceptions.py`: `DomainError`; `custom_exception_handler` producing the error envelope (API spec §1.1) – map DRF `ValidationError`, `NotAuthenticated`, `PermissionDenied`, `Throttled`, `NotFound`, `Http404`.
  4. `core/pagination.py`: `StandardPagination` (page_size 20, max 100).
  5. `core/geo.py`: `point_from_latlng(lat,lng)`, `latlng_dict(point)`, `parse_location_query(request)` (validates Kerala-ish bounds lat 8.0–13.0, lng 74.5–77.6 with a setting to disable), `haversine_km`, `distance_band(km)`.
  6. `core/serializers.py`: `LocationField` (dict ↔ Point), `BloodGroupField` (display ↔ DB value).
  7. `core/validators.py`: `validate_in_phone` (E.164 +91 10 digits starting 6–9).
  8. `core/permissions.py`: `IsCitizen, IsDriver, IsHospitalStaff, IsProviderStaff, IsPlatformAdmin, IsOwner` helpers.
  9. `core/throttles.py`: scoped throttle classes per API spec §11.
  10. Register in DRF settings: auth `JWTAuthentication`, default permission `IsAuthenticated`, pagination, exception handler, schema class, throttle rates, `DEFAULT_FILTER_BACKENDS`.
- **Files:** `apps/core/**`, `config/settings/base.py`
- **AC:** Unit tests for geo helpers, validators, fields, and exception handler output shape.

### BE-0.6 API routing, OpenAPI, health, CORS
- **Goal:** `/api/v1/` live with docs.
- **Depends on:** BE-0.5
- **Steps:** `config/api_urls.py` aggregating `apps.<app>.urls`; `/api/schema/`, `/api/docs/` (Swagger, admin-only in prod); `GET /api/v1/health/` checks DB + Redis; CORS for dashboard origin; `X-App-Version` middleware that returns `426 UPGRADE_REQUIRED` when below `min_supported_version` (value from settings/AppConfig – stub until BE-5.6).
- **Files:** `config/urls.py, config/api_urls.py, apps/core/views.py, apps/core/middleware.py`
- **AC:** `/api/docs/` renders; health returns `{"status":"ok",...}`; test for 426 middleware.

### BE-0.7 CI pipeline (GitHub Actions)
- **Goal:** Every push/PR is linted and tested.
- **Depends on:** BE-0.4
- **Steps:** `.github/workflows/ci.yml`: services `postgis/postgis:16-3.4`, `redis:7`; install GDAL; `pip install -r requirements/dev.txt`; `ruff check`, `ruff format --check`, `python manage.py makemigrations --check --dry-run`, `pytest --cov`; upload coverage artifact.
- **Files:** `.github/workflows/ci.yml`
- **AC:** CI green on main.

---

## P1 – Accounts, locations, auth

### BE-1.1 Custom User model
- **Goal:** `accounts.User` as per schema §2.
- **Depends on:** BE-0.5
- **Steps:**
  1. `User(AbstractBaseUser, PermissionsMixin, BaseModel)` with fields from schema; `USERNAME_FIELD="phone"`; `REQUIRED_FIELDS=[]`.
  2. `UserManager.create_user(phone, **extra)` (unusable password by default), `create_superuser(phone or email, password)`.
  3. `Role` TextChoices; helper properties `is_driver`, `is_hospital_staff`, `is_provider_staff`, `is_platform_admin`, `is_donor`.
  4. `AUTH_USER_MODEL="accounts.User"` **before the first migrate**.
  5. Django admin registration with search by phone/email/name, filters by role/district.
- **Files:** `apps/accounts/models.py, managers.py, admin.py, migrations/0001_initial.py`
- **AC:** `createsuperuser` works; model tests for manager and role helpers.

### BE-1.2 Locations: districts
- **Goal:** 14 Kerala districts seeded.
- **Depends on:** BE-0.5
- **Steps:** `District` model; `fixtures/districts.json` with code, names (en/ml), centroid; `GET /districts/` (public, cached 24 h); `make seed` runs `loaddata districts`.
- **Files:** `apps/locations/**, fixtures/districts.json, Makefile`
- **AC:** `GET /api/v1/districts/` returns 14 items in `sort_order`; Malayalam name returned when `Accept-Language: ml`.

### BE-1.3 Firebase auth → JWT
- **Goal:** `POST /auth/firebase/` per API spec §2.
- **Depends on:** BE-1.1
- **Steps:**
  1. `apps/accounts/firebase.py`: lazy singleton `firebase_admin.initialize_app(credentials.Certificate(FIREBASE_CREDENTIALS_PATH))`.
  2. `services.authenticate_firebase(id_token)`: `auth.verify_id_token(id_token, check_revoked=True)` → read `phone_number`, `uid` → `get_or_create` user by phone; set `firebase_uid`, `is_phone_verified=True`, `last_login`; reject `is_active=False` / `deleted_at` users with `ACCOUNT_DISABLED`.
  3. Issue tokens via SimpleJWT `RefreshToken.for_user(user)`; settings: access 15 min, refresh 30 days, `ROTATE_REFRESH_TOKENS=True`, `BLACKLIST_AFTER_ROTATION=True`, claim `role`.
  4. Views: `FirebaseLoginView`, `TokenRefreshView` (SimpleJWT), `LogoutView` (blacklist + deactivate device by token).
  5. Throttle scope `auth`.
- **Files:** `apps/accounts/firebase.py, services.py, serializers.py, views.py, urls.py`
- **AC:** Tests mock `verify_id_token`: new user → `is_new_user=true`; existing → false; invalid token → 401 `FIREBASE_TOKEN_INVALID`; disabled → 403; logout blacklists refresh.

### BE-1.4 Dev OTP login (non-production)
- **Goal:** Test login without Firebase in dev/staging.
- **Depends on:** BE-1.3
- **Steps:** endpoints `/auth/dev-otp/request/` & `/verify/` registered **only if** `ENABLE_DEV_OTP` (otherwise 404); OTP = `DEV_OTP_CODE` (default `123456`); same response as Firebase login; throttle 5/min. Startup check: raise `ImproperlyConfigured` if `ENABLE_DEV_OTP` is true in prod settings.
- **Files:** `apps/accounts/views.py, urls.py, config/settings/prod.py`
- **AC:** Works in dev; 404 when disabled; prod settings refuse to start with it enabled.

### BE-1.5 Me profile endpoints
- **Goal:** `GET/PATCH /me/`, avatar, location, notification preferences.
- **Depends on:** BE-1.2, BE-1.3
- **Steps:** `MeSerializer` (shape in API spec §3, `is_donor`, `driver` stub → filled in BE-4.1), profile-complete logic in `services.update_profile`; `PATCH /me/location/` updates user + donor location (rounded 3 decimals); avatar upload (≤ 3 MB, jpg/png, resized to 512 px); `NotificationPreference` auto-created (signal-free: get_or_create in service).
- **Files:** `apps/accounts/serializers.py, services.py, views.py, urls.py`, `apps/notifications/models.py` (NotificationPreference only)
- **AC:** API tests for each endpoint incl. validation (future DOB, invalid district).

### BE-1.6 Emergency contacts CRUD
- **Goal:** `/me/emergency-contacts/` per spec.
- **Depends on:** BE-1.5
- **Steps:** model + migration; ViewSet scoped to `request.user`; max 5; single primary (partial unique constraint + service unsets others); `is_app_user` computed by phone lookup.
- **Files:** `apps/accounts/models.py, serializers.py, views.py`
- **AC:** Tests: 6th contact rejected; other users' contacts → 404; primary uniqueness.

### BE-1.7 Device registration
- **Goal:** Store FCM tokens.
- **Depends on:** BE-1.3
- **Steps:** `Device` model; `POST /me/devices/` upsert by token (reassign to current user, `is_active=True`, update `last_seen_at`); `DELETE /me/devices/{token}/`.
- **Files:** `apps/accounts/models.py, views.py, serializers.py`
- **AC:** Same token posted by another user moves ownership; tests.

### BE-1.8 Account deletion & anonymisation (DPDP)
- **Goal:** FR-AUTH-06.
- **Depends on:** BE-1.5
- **Steps:** `DELETE /me/` → `deleted_at=now`, `is_active=False`, deactivate devices, blacklist tokens, donor `is_available=False`. Celery beat task `accounts.anonymise_deleted_users` (daily): replace name with "Deleted user", phone with `+000<id-hash>`, clear email/DOB/avatar/locations, delete emergency contacts.
- **Files:** `apps/accounts/services.py, tasks.py, views.py`, `config/celery.py` (beat schedule)
- **AC:** Deleted user cannot log in (403); anonymisation test with `freezegun`.

### BE-1.9 Role & object permissions
- **Goal:** Reusable permission checks for all later tasks.
- **Depends on:** BE-1.1
- **Steps:** finalise `core/permissions.py` classes; `HospitalStaffObjectPermission` (user's `hospital_membership.hospital_id == obj.id`), `ProviderStaffObjectPermission`, `IsTripParticipant`; document usage in module docstring.
- **Files:** `apps/core/permissions.py`
- **AC:** Unit tests with each role.

---

## P2 – Hospitals

### BE-2.1 Hospital models
- **Goal:** `Specialty, Facility, Hospital, HospitalFacility, BedAvailability, BloodStock, HospitalStaff` per schema §3.
- **Depends on:** BE-1.2
- **Steps:** models with constraints (unique pairs, `available <= total` CheckConstraint), GiST and trigram indexes (`GinIndex(OpClass(Upper("name_en"), name="gin_trgm_ops"))`), `slug` auto from name + district; `has_emergency_dept` kept in sync in `services.set_facilities`; admin registrations with inlines.
- **Files:** `apps/hospitals/models.py, admin.py, migrations/`
- **AC:** Migrations apply on PostGIS; model tests for constraints.

### BE-2.2 Master data seed & CSV import
- **Goal:** Facilities/specialties fixtures + hospital CSV importer.
- **Depends on:** BE-2.1
- **Steps:**
  1. `fixtures/facilities.json` (codes in schema §3), `fixtures/specialties.json`.
  2. Management command `import_hospitals <csv> [--verify] [--dry-run]`. CSV columns: `name_en,name_ml,hospital_type,ownership,address_line,locality,district_code,pincode,lat,lng,phone,emergency_phone,email,website,is_24x7,facilities(;-separated codes),specialties(;-separated slugs)`. Upsert by (`name_en`, `district`); report created/updated/errors with row numbers.
  3. `fixtures/sample_hospitals.csv` with ~30 real public hospitals across districts (Medical Colleges, General/District hospitals) for dev/demo. Mark as **demo data** in README.
  4. `make seed` loads all fixtures + sample hospitals (`--verify`).
  5. Expose `services.import_hospitals_from_csv(file, actor)` (reused by dashboard DSH-1.2).
- **Files:** `fixtures/*.json, fixtures/sample_hospitals.csv, apps/hospitals/management/commands/import_hospitals.py, services.py`
- **AC:** Import idempotent (running twice → 0 created); invalid rows reported, not crashing; tests with a small CSV.

### BE-2.3 Hospital geo search selector
- **Goal:** `selectors.search_hospitals(params)` implementing API spec §5 filters.
- **Depends on:** BE-2.1
- **Steps:** base qs verified+active; `dwithin` + `Distance` annotate when point given; filters: type (csv), ownership, specialty (all-of via repeated filter / `annotate(Count)`), facility (all-of, `is_available=True`), `is_24x7`, `has_emergency_dept`, `icu_available` (`Exists` subquery on beds), district, `search` (trigram similarity ≥ 0.2 on `name_en` OR `name_ml icontains`); ordering; `prefetch_related` facilities/specialties, annotate `icu_beds_available`; return queryset.
- **Files:** `apps/hospitals/selectors.py, filters.py`
- **AC:** Tests with fixtures at known coordinates (distance ordering, each filter, radius boundary); query count ≤ 5 for a page (assert with `django_assert_max_num_queries`).

### BE-2.4 Public hospital APIs
- **Goal:** `GET /hospitals/`, `GET /hospitals/{id}/`, `/specialties/`, `/facilities/`.
- **Depends on:** BE-2.3
- **Steps:** serializers `HospitalListSerializer` (with `key_facilities` = available facilities in categories emergency/antidote/critical_care, max 6), `HospitalDetailSerializer` (beds, facilities, blood stock if blood bank); localisation via `Accept-Language`; public permission; throttle anon.
- **Files:** `apps/hospitals/serializers.py, views.py, urls.py`
- **AC:** Response shapes exactly match API spec §5 (snapshot test of keys); p95 < 300 ms with 2 000 hospitals locally (simple benchmark script in `scripts/bench_hospitals.py`).

### BE-2.5 Hospital staff update APIs
- **Goal:** Staff edit profile, beds, facilities.
- **Depends on:** BE-2.4, BE-1.9
- **Steps:** `PATCH /hospitals/{id}/` (hospital_admin only), `PUT /beds/`, `PUT /facilities/` via services that validate codes, upsert rows, set `updated_by`, bump `data_updated_at`, write `AuditLog` (needs BE-7.2 helper – create minimal `audit.services.log()` here if not yet present).
- **Files:** `apps/hospitals/services.py, views.py, serializers.py`, `apps/audit/models.py, services.py`
- **AC:** Staff of hospital A → 403 on hospital B; citizen → 403; audit entries created; tests.

### BE-2.6 Blood stock & blood banks
- **Goal:** `PUT /hospitals/{id}/blood-stock/`, `GET /blood-banks/`.
- **Depends on:** BE-2.5
- **Steps:** service validates hospital has `BLOOD_BANK`; blood-banks selector (facility BLOOD_BANK, radius, optional group/component filter with `units > 0`); serializer groups stock.
- **Files:** `apps/hospitals/services.py, selectors.py, views.py`
- **AC:** Tests for filtering and permission.

### BE-2.7 Hospitals module test pass
- **Goal:** Coverage and edge cases for P2.
- **Depends on:** BE-2.2 – BE-2.6
- **Steps:** factories (`HospitalFactory` with random point near Kochi), edge cases (radius 100 km cap, missing lat/lng without district → 400, unverified hidden).
- **AC:** P2 services/selectors coverage ≥ 85 %.

---

## P3 – Blood donors

### BE-3.1 Donor models
- **Goal:** `DonorProfile, Donation` per schema §4.
- **Depends on:** BE-1.5
- **Files:** `apps/donors/models.py, admin.py, migrations/`
- **AC:** Migrations apply; admin lists donors by group/district.

### BE-3.2 Eligibility service
- **Goal:** FR-BLD-02 as pure functions.
- **Depends on:** BE-3.1
- **Steps:** `eligibility.py`: `check_eligibility(user, donor) -> EligibilityResult(is_eligible, next_eligible_date, reasons[])`; rules: age 18–65 (from DOB; missing DOB → `missing_dob`), weight ≥ 45, interval 90 days (male) / 120 days (female/other/prefer_not); `compute_next_eligible_date()`; constants in `settings.DONOR_RULES` for easy change.
- **Files:** `apps/donors/eligibility.py`
- **AC:** Table-driven unit tests for each rule incl. leap years and boundary days.

### BE-3.3 Donor registration & availability APIs
- **Goal:** `/donors/me/`, `/donors/me/eligibility/`, `/donors/me/donations/`.
- **Depends on:** BE-3.2
- **Steps:** register requires `consent=true` (store `consent_given_at`), DOB present on user, age/weight rules; PATCH availability; DELETE withdraws consent (set `is_available=False`, keep history); donations log updates profile counters in one transaction.
- **Files:** `apps/donors/serializers.py, services.py, views.py, urls.py`
- **AC:** API tests per spec §6 incl. `NOT_ELIGIBLE` reasons.

### BE-3.4 Blood request & response models
- **Goal:** `BloodRequest, DonorResponse` per schema §4.
- **Depends on:** BE-3.1, BE-2.1
- **Steps:** models, indexes, `expires_at` computed in service (needed_by + 6 h, else created + 72 h); status TextChoices with allowed transitions map.
- **Files:** `apps/donors/models.py, migrations/`
- **AC:** Migrations; transition map unit tests.

### BE-3.5 Compatibility & matching service
- **Goal:** Architecture §5.2–5.3 implemented.
- **Depends on:** BE-3.2, BE-3.4
- **Steps:**
  1. `compatibility.py`: `RED_CELL_COMPAT`, `PLASMA_COMPAT`, `compatible_donor_groups(recipient, component) -> list[str]` (priority order).
  2. `selectors.find_matching_donors(request, radius_km, limit)`: filters from architecture §5.3; order by `Case` (exact group first) then distance.
  3. `services.match_donors(request)`: radius ladder 10/25/50, create `DonorResponse(notified)` rows with `bulk_create(ignore_conflicts=True)`, Redis daily cap (`donor:notif:{id}:{yyyymmdd}` INCR + EXPIRE 48h), update `notified_count`, `search_radius_km`; return donor user ids.
- **Files:** `apps/donors/compatibility.py, selectors.py, services.py`
- **AC:** Tests: O− recipient only O− donors; AB+ gets all; plasma table; ineligible/unavailable/consentless excluded; cap of 3/day respected; radius expansion when < 10.

### BE-3.6 Blood request APIs
- **Goal:** Create/list/detail/cancel/fulfil per spec §6.
- **Depends on:** BE-3.5
- **Steps:** create (max 3 open per user → `409 DUPLICATE`, throttle `blood_request_create`, location from hospital if `hospital_id`), `on_commit` enqueue `donors.tasks.match_and_notify(request_id)`; list mine; detail with visibility rules (requester, notified donors; contact visible only to requester and accepted donors); cancel; fulfil (units, mark responses donated, create `Donation` rows for those donors, update donor counters) – all state changes validated against transition map.
- **Files:** `apps/donors/serializers.py, services.py, views.py, urls.py, tasks.py`
- **AC:** API tests for each endpoint and each forbidden transition; contact hidden for non-accepted donor.

### BE-3.7 Donor respond, nearby feed, responses list
- **Goal:** `/respond/`, `/nearby/`, `/responses/`.
- **Depends on:** BE-3.6
- **Steps:** respond (`select_for_update` on response; accept requires eligibility; if not notified before but compatible and in feed → create response); on accept notify requester (`blood_request_response`); nearby feed: open requests, compatible with donor group, within 50 km of donor location, excludes own, annotate `my_response`; responses list (requester only) reveals phone for accepted/donated.
- **Files:** `apps/donors/services.py, selectors.py, views.py`
- **AC:** Double accept → `409 ALREADY_RESPONDED`; closed request → 400; privacy test ensures no phone leaks in `/nearby/` or `/donors/search/`.

### BE-3.8 Donor search endpoint
- **Goal:** `GET /donors/search/` privacy-safe (FR-BLD-12).
- **Depends on:** BE-3.5
- **Steps:** use selector with compatible = exact group only; return `first_name` (first token of full_name), `distance_band`, `last_active` bucket (`today`, `this_week`, `earlier`); throttle `donor_search`.
- **Files:** `apps/donors/views.py, serializers.py`
- **AC:** Serializer test asserts no phone/last name/exact distance keys.

### BE-3.9 Blood notifications & expiry jobs
- **Goal:** Push fan-out and auto-expiry.
- **Depends on:** BE-3.6, BE-6.5
- **Steps:** `tasks.match_and_notify` → `notifications.services.notify(..., type="blood_request_match", priority=critical if urgency==critical)`; respects `NotificationPreference.blood_requests` (critical still sent? → **No**: preference off means no blood pushes at all); beat task `expire_blood_requests` every 15 min → status `expired` + notify requester (`blood_request_closed`) + mark pending responses `cancelled`.
- **Files:** `apps/donors/tasks.py, config/celery.py`
- **AC:** Eager-mode tests verify Notification rows and FCM sender called with correct data payload (spec §9.1).

### BE-3.10 Blood module test pass
- **Goal:** End-to-end API scenario UJ-3 automated.
- **Depends on:** BE-3.1 – BE-3.9
- **Steps:** `tests/test_blood_flow.py`: requester creates request → donors matched → donor accepts → requester sees phone → fulfil → donor counters updated.
- **AC:** Scenario passes; P3 coverage ≥ 85 %.

---

## P4 – Ambulance

### BE-4.1 Ambulance models
- **Goal:** `AmbulanceProvider, ProviderStaff, Ambulance, AmbulanceTrip, TripOffer, TripLocationLog` per schema §5.
- **Depends on:** BE-2.1
- **Steps:** models + indexes; `registration_number` normaliser (`KL-07-AB-1234` uppercase); trip status TextChoices + `ALLOWED_TRANSITIONS` dict; fill `MeSerializer.driver`; admin with inlines; demo fixtures: 3 providers, 10 ambulances, 10 driver users (dev only command `seed_demo_ambulances`).
- **Files:** `apps/ambulances/models.py, admin.py, management/commands/seed_demo_ambulances.py, migrations/`
- **AC:** Migrations; transition map tests.

### BE-4.2 Nearby ambulances API
- **Goal:** `GET /ambulances/nearby/`.
- **Depends on:** BE-4.1
- **Steps:** selector: `status=available`, `is_active`, `is_verified`, fresh `last_location_at` (≤ 2 min), `dwithin`, optional `vehicle_type`; `eta_minutes` via haversine estimate (cheap; no Google call for lists).
- **Files:** `apps/ambulances/selectors.py, serializers.py, views.py, urls.py`
- **AC:** Stale/offline excluded; no driver phone in payload.

### BE-4.3 ETA service
- **Goal:** Architecture §5.6.
- **Depends on:** BE-0.5
- **Steps:** `core/maps.py`: `compute_route(origin, dest) -> RouteResult(distance_km, duration_s, polyline)` using Google Routes API `computeRoutes` (httpx, timeout 3 s, field mask), Redis cache 60 s keyed by origin/dest rounded to 3 decimals; fallback `haversine * 1.4 / 35 km/h`; `reverse_geocode(lat,lng)` (cached 24 h) for `/geocode/reverse/`.
- **Files:** `apps/core/maps.py, apps/locations/views.py (reverse geocode endpoint)`
- **AC:** Tests with mocked httpx; fallback on timeout/quota errors.

### BE-4.4 Trip booking & dispatch
- **Goal:** FR-AMB-02/03 with architecture §5.4.
- **Depends on:** BE-4.2, BE-4.3, BE-6.1
- **Steps:**
  1. `services.create_trip(user, data, emergency=None)`: reject if active trip (`409 ACTIVE_TRIP_EXISTS`); create trip `searching`; compute fare estimate if destination; `on_commit(lambda: tasks.dispatch_round.delay(trip.id, 1))`.
  2. `tasks.dispatch_round(trip_id, round_no)`: radius 10 km (round 1) / 25 km (round 2); select ≤ 5 candidates (exclude ambulances with pending offers); create `TripOffer`s; publish `trip.offer` to `driver_<user_id>` group + FCM `trip_offer` (critical); schedule `expire_round.apply_async(countdown=45)`. If no candidates → go straight to next round / `no_ambulance_found`.
  3. `tasks.expire_round(trip_id, round_no)`: if trip still `searching` and round matches → mark pending offers `expired`, then next round or `no_ambulance_found` (+ notify user with 108 message, publish `trip.status`).
  4. `services.accept_offer(driver, offer_id)`: `transaction.atomic` + `select_for_update` on trip and offer; validate offer `pending` and not expired, trip `searching` → set trip `accepted`, ambulance, driver, `accepted_at`, ETA; ambulance `on_trip`; other offers `superseded` + `trip.offer_closed`; notify user (`trip_status`) + publish `trip.status`; if trip has destination hospital → publish `ambulance.incoming` to hospital dashboard.
  5. `services.reject_offer`.
  6. Views: `POST /ambulance-trips/`, `GET list/active/detail` with `timeline` built from timestamps.
- **Files:** `apps/ambulances/services.py, tasks.py, selectors.py, serializers.py, views.py, urls.py`
- **AC:** Tests: two drivers accept concurrently → exactly one wins (other `409 OFFER_CLOSED`); expiry escalates to round 2 then `no_ambulance_found`; active trip conflict; notifications/events emitted (mock publisher).

### BE-4.5 Driver APIs & trip state machine
- **Goal:** Driver endpoints in API spec §7.
- **Depends on:** BE-4.4
- **Steps:** `GET /driver/me/`; `POST /driver/status/` (available/offline; cannot go offline on trip); `POST /driver/location/` (HTTP fallback → same service as WS: `services.update_ambulance_location`); offer accept/reject; `POST /driver/trips/{id}/status/` with `ALLOWED_TRANSITIONS`, timestamps, ETA recompute on `en_route_pickup`, `completed` → ambulance back to `available`; driver cancel before pickup → trip back to `searching` and re-dispatch round 1 excluding that ambulance.
- **Files:** `apps/ambulances/services.py, views.py, serializers.py, permissions.py`
- **AC:** Every invalid transition → `400 INVALID_STATE_TRANSITION`; non-assigned driver → 403; tests per transition.

### BE-4.6 Cancel, rating, cleanup jobs
- **Goal:** FR-AMB-07/09 + retention.
- **Depends on:** BE-4.5
- **Steps:** requester cancel (allowed states), notify driver (`trip.cancelled` WS + push), free ambulance; rating once when completed; beat tasks `purge_location_logs` (daily), `mark_stale_offline` (5 min).
- **Files:** `apps/ambulances/services.py, tasks.py, views.py, config/celery.py`
- **AC:** Tests incl. cancel after `en_route_destination` → 400.

### BE-4.7 Ambulance module test pass
- **Goal:** UJ-4 scenario automated.
- **Depends on:** BE-4.1 – BE-4.6, BE-6.3
- **Steps:** `tests/test_ambulance_flow.py` – book → offer → accept → transitions → complete → rate; WebSocket events asserted with `WebsocketCommunicator`.
- **AC:** Scenario passes; P4 coverage ≥ 85 %.

---

## P5 – Emergency services

### BE-5.1 Emergency types & first-aid content
- **Goal:** `EmergencyType` + `Helpline` models and seed.
- **Depends on:** BE-2.2
- **Steps:** models per schema §6; `fixtures/emergency_types.json` with all 11 types, required facilities table, bilingual Do/Don't lists (initial content below must be **reviewed by the client's medical advisor** – record reviewer + date in PROGRESS_LOG); `fixtures/helplines.json`.
  - Snake bite – Do: keep calm and still; remove rings/tight items; immobilise limb at heart level; note time of bite; reach hospital with ASV fast. Don't: cut/suck wound; tight tourniquet; ice/herbal remedies; alcohol/caffeine; try to catch/kill snake.
  - Dog/animal bite – Do: wash wound with soap and running water 15 minutes; apply antiseptic (povidone-iodine); go for ARV/RIG same day; note animal details. Don't: cover with tight bandage; apply chilli/turmeric/oil; delay vaccination; stitch wound at home.
  - Road accident – Do: ensure scene safety; call 108; stop bleeding with firm pressure; keep neck still if spinal injury suspected; check breathing. Don't: move victim unnecessarily; give food/water; remove helmet roughly; crowd the victim.
  - (Burns, Cardiac, Stroke, Poisoning, Drowning, Pregnancy, Other – write equivalent concise lists, 4–6 items each.)
- **Files:** `apps/emergencies/models.py, admin.py, fixtures/emergency_types.json, fixtures/helplines.json`
- **AC:** `make seed` loads; every type has en + ml Do/Don't lists ≥ 3 items; admin editable; `content_version` increments on save in admin.

### BE-5.2 Emergency type & suitable hospitals APIs
- **Goal:** `GET /emergency-types/`, `GET /emergency-types/{code}/hospitals/`, `GET /helplines/`.
- **Depends on:** BE-5.1, BE-2.3
- **Steps:** selector `suitable_hospitals(type, point, radius)` = `has_emergency_dept` + all required facilities available (annotate count of matched == required count); rank by distance with bonus for preferred specialties (tie-break); partial fallback with `missing_facilities` + `X-Partial-Match` header; `?lang=all` support for offline bundle.
- **Files:** `apps/emergencies/selectors.py, serializers.py, views.py, urls.py`
- **AC:** Tests: hospital without ASV excluded for SNAKE_BITE; partial fallback works.

### BE-5.3 SOS models
- **Goal:** `EmergencyRequest, EmergencyHospitalAlert` per schema §6.
- **Depends on:** BE-5.1
- **Files:** `apps/emergencies/models.py, migrations/`
- **AC:** Migrations; status transition map tests.

### BE-5.4 SOS orchestration service
- **Goal:** Architecture §5.5 – `POST /emergencies/` and owner actions.
- **Depends on:** BE-5.2, BE-5.3, BE-4.4, BE-6.5
- **Steps:**
  1. `services.create_sos(user, data)`: checks `is_sos_blocked` (403), active SOS exists (409 with id), throttle `sos`; reverse-geocode address if empty (best-effort, ≤ 1 s, else blank); create SOS; alerts for top 5 suitable hospitals within 25 km (fallback nearest emergency depts); if `request_ambulance` → `ambulances.services.create_trip(..., vehicle_type=type.recommended_vehicle_type, destination=nearest suitable hospital, emergency=sos)`.
  2. `on_commit` tasks: `notify_hospitals(sos_id)` (push to `HospitalStaff.receives_sos_alerts` users + publish `emergency.alert.new` to dashboard groups), `notify_contacts(sos_id)` (push `emergency_contact_alert` to contacts who are app users; SMS stub behind `FEATURE_SMS`).
  3. Owner endpoints: list, active, detail, cancel (also cancels `searching` trip), resolve, photo (feature flag).
  4. Beat `auto_close_sos` every 15 min.
- **Files:** `apps/emergencies/services.py, tasks.py, serializers.py, views.py, urls.py`
- **AC:** Create returns within 1 s with mocked externals; response shape per spec §8; tests for blocked user, duplicate active SOS, throttle, ambulance created with emergency link.

### BE-5.5 Hospital alert response APIs
- **Goal:** FR-EMG-07.
- **Depends on:** BE-5.4
- **Steps:** `GET /hospital/alerts/`, `POST seen`, `POST respond` (accept/decline + note); first accept → SOS `acknowledged`, `acknowledged_by_hospital`; if linked trip has no destination → set destination to this hospital and notify driver; publish `emergency.hospital_response` to `emergency_<id>` + push to SOS owner; publish `emergency.alert.updated` to all alerted hospitals' dashboards.
- **Files:** `apps/emergencies/services.py, views.py`
- **AC:** Staff of non-alerted hospital → 404; second accept by another hospital allowed (status accepted) but `acknowledged_by_hospital` unchanged; tests.

### BE-5.6 App config & helplines
- **Goal:** `GET /app-config/` and version gate.
- **Depends on:** BE-5.1
- **Steps:** `AppSetting` singleton model (or `django-constance`-style simple model) with min/latest versions, feature flags, support phone, URLs, `first_aid_content_version` (= max of types); cache 5 min; hook into BE-0.6 middleware.
- **Files:** `apps/core/models.py (AppSetting), views.py, middleware.py`
- **AC:** Changing min version in admin causes 426 for older `X-App-Version`.

### BE-5.7 Emergency module test pass
- **Goal:** UJ-2 scenario automated.
- **Depends on:** BE-5.1 – BE-5.6
- **Steps:** `tests/test_sos_flow.py`: SOS snake bite → alerts to ASV hospitals → trip searching → hospital accepts → driver accepts → events/pushes asserted → resolve.
- **AC:** Scenario passes; P5 coverage ≥ 85 %.

---

## P6 – Realtime & notifications

### BE-6.1 Channels setup & JWT WebSocket auth
- **Goal:** ASGI app with WebSocket routing.
- **Depends on:** BE-1.3
- **Steps:** `config/asgi.py` → `ProtocolTypeRouter({"http": django_asgi_app, "websocket": AllowedHostsOriginValidator(JwtOrSessionAuthMiddleware(URLRouter(ws_urlpatterns)))})`; `realtime/middleware.py` reads `?token=` (JWT) else session cookie; `realtime/consumers/base.py` `BaseConsumer(AsyncJsonWebsocketConsumer)` with auth check (close 4401), envelope helpers, ping/pong; `realtime/events.py` `publish(group, type, data)` (sync wrapper using `async_to_sync(channel_layer.group_send)`), group name helpers; `CHANNEL_LAYERS` Redis.
- **Files:** `config/asgi.py, apps/realtime/{middleware,events,routing}.py, consumers/base.py`
- **AC:** Test: connect without token → close 4401; with token → accepted; ping → pong.

### BE-6.2 Trip tracking consumer
- **Goal:** `ws/v1/trips/{id}/`.
- **Depends on:** BE-6.1, BE-4.1
- **Steps:** authorise requester or assigned driver (4403 otherwise; 4404 not found); join `trip_<id>`; on connect send current `trip.status` snapshot; relay group events.
- **Files:** `apps/realtime/consumers/trips.py, routing.py`
- **AC:** `WebsocketCommunicator` tests for authorisation and event relay.

### BE-6.3 Driver consumer (location stream & offers)
- **Goal:** `ws/v1/driver/`.
- **Depends on:** BE-6.1, BE-4.1
- **Steps:** only `ambulance_driver` with assigned ambulance; join `driver_<user_id>`; handle `location.update` (validate, rate-limit 1/2 s, drop accuracy > 100 m) → `database_sync_to_async(services.update_ambulance_location)` which: stores latest in Redis immediately, writes DB `current_location` at most every 15 s, writes `TripLocationLog` every 15 s when on trip, recomputes ETA every 60 s (Routes API) else haversine, publishes `ambulance.location` to `trip_<id>`, throttled `ops.ambulance.location` to admin/provider dashboards.
- **Files:** `apps/realtime/consumers/driver.py, apps/ambulances/services.py`
- **AC:** Tests: location updates reach trip group; rate-limit enforced; non-driver rejected.

### BE-6.4 Emergency, notifications & dashboard consumers
- **Goal:** Remaining WS endpoints in API spec §10.
- **Depends on:** BE-6.1, BE-5.3
- **Steps:** `emergencies/{id}/` (owner only), `notifications/` (`user_<id>` group, send `unread.count` on connect), `dashboard/hospital/` (session user with hospital membership → `dashboard_hospital_<hospital_id>`), `dashboard/provider/`, `dashboard/admin/`.
- **Files:** `apps/realtime/consumers/{emergencies,notifications,dashboard}.py, routing.py`
- **AC:** Authorisation tests for each.

### BE-6.5 Notification model, FCM sender, APIs
- **Goal:** Architecture §7 + API spec §9.
- **Depends on:** BE-1.7
- **Steps:**
  1. Models `Notification, NotificationPreference (exists), Broadcast` per schema §7.
  2. `services.notify(user_ids, type, title, body, data, priority)` → bulk create notifications (localised title/body using each user's `preferred_language` via `gettext` with `translation.override`) → `on_commit` → `tasks.send_push.delay(notification_ids)`; also publish `notification.new` to `user_<id>`.
  3. `fcm.py`: `send_multicast(tokens, title, body, data, android_channel, priority)` with `messaging.send_each_for_multicast` in batches of 500; handle `UNREGISTERED`/`INVALID_ARGUMENT` → deactivate device; APNs `sound`/`interruption-level: time-sensitive` for critical.
  4. Task retries (3, exponential backoff) on transient errors; `push_status` updated.
  5. APIs: list, unread count, read, read-all.
  6. Locale files `locale/ml/LC_MESSAGES/django.po` for notification texts.
- **Files:** `apps/notifications/**`, `locale/**`
- **AC:** Tests with mocked `firebase_admin.messaging`: invalid tokens deactivated, data payload keys per spec §9.1, Malayalam text for `ml` users.

### BE-6.6 Realtime & notification test pass
- **Goal:** Confidence in async paths.
- **Depends on:** BE-6.1 – BE-6.5
- **Steps:** test reconnect-safe snapshots; load script `scripts/ws_load.py` (100 fake drivers sending locations) documented for QA-4.
- **AC:** All realtime tests green; script runs against local stack.

---

## P7 – Hardening

### BE-7.1 Throttling & abuse controls
- **Goal:** API spec §11 + FR-EMG-09.
- **Depends on:** P3–P5 done
- **Steps:** apply scopes everywhere; admin action "flag SOS as false" increments counter; 3 flags in 30 days → `is_sos_blocked=True` + push notice; IP-based throttle on public endpoints.
- **AC:** Tests for each throttle scope (`429` + `Retry-After`).

### BE-7.2 Audit log
- **Goal:** `audit.AuditLog` + helper used by services and dashboard.
- **Depends on:** BE-0.5
- **Steps:** model per schema §8; `audit.services.log(actor, action, target, changes, request=None)`; add calls to all staff/admin write services (hospital updates, verification, blocking, broadcasts, master data).
- **AC:** Each listed write creates an entry (tests).

### BE-7.3 Django admin polish
- **Goal:** Usable back-office for super admins.
- **Depends on:** P1–P5
- **Steps:** list displays, filters, search, map widgets (`GISModelAdmin`) for points, read-only audit fields, admin actions (verify hospital/provider, block user, flag SOS).
- **AC:** Admin smoke test (all changelists return 200).

### BE-7.4 Performance & indexes
- **Goal:** NFR-01.
- **Depends on:** P2–P6
- **Steps:** `EXPLAIN ANALYZE` key queries with 10k hospitals/100k donors synthetic data (`scripts/generate_synthetic.py`); add missing indexes; cache `/districts/`, `/specialties/`, `/facilities/`, `/emergency-types/`, `/helplines/` (Redis, invalidated on admin save); `select_related/prefetch_related` audit with `nplusone` or query-count tests.
- **AC:** Hospital search p95 < 300 ms, donor match task < 2 s on synthetic data; results recorded in PROGRESS_LOG.

### BE-7.5 Security review
- **Goal:** OWASP API Top-10 checklist.
- **Depends on:** BE-7.1 – BE-7.4
- **Steps:** BOLA tests (every detail endpoint with another user's id), mass-assignment (read-only fields), rate limits, JWT settings, CORS/CSRF, file upload validation, PII in logs (mask phone), dependency audit (`pip-audit`), `check --deploy`.
- **Files:** `docs/SECURITY_CHECKLIST.md` (in this repo) with results.
- **AC:** Checklist complete; no high findings open.

### BE-7.6 API documentation finalisation
- **Goal:** OpenAPI & Postman/Bruno collection for QA and mobile.
- **Depends on:** P1–P6
- **Steps:** every view has `@extend_schema` with examples; export `openapi.yaml` to `docs/openapi.yaml` in CI artifact; Bruno/Postman collection under `docs/api-collection/` with env files (dev/staging) and the main flows.
- **AC:** Schema validates (`spectacular --validate --fail-on-warn`); collection runs green on staging.

---

## 3. Backend definition of ready for mobile integration
The mobile team can integrate a module when its backend phase tasks are `DONE` **and** staging has seed data. Track in root `TASK_TRACKER.md` milestone table.
