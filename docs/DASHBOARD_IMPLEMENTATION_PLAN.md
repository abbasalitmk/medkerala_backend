# Web Dashboard Implementation Plan – `medkerala-backend/apps/dashboard`

Server-rendered web portals inside the backend repo for **Platform Admins**, **Hospitals** and **Ambulance Providers** (the "customer dashboard"). Status is tracked in [`../TASK_TRACKER.md`](../TASK_TRACKER.md) under `DSH-*`.

References: screens D-01 – D-26 in [`../../docs/05_UI_UX_DESIGN_SYSTEM.md`](../../docs/05_UI_UX_DESIGN_SYSTEM.md) §5, requirements `FR-DSH-*` in [`../../docs/01_PRODUCT_REQUIREMENTS.md`](../../docs/01_PRODUCT_REQUIREMENTS.md).

---

## 1. Technical approach

| Concern | Choice | Why |
|---|---|---|
| Rendering | Django templates + class-based views | Same repo, same models/services, no separate SPA to deploy |
| Interactivity | **HTMX 2** (partial updates, forms, polling fallback) + **Alpine.js 3** (small UI state: modals, dropdowns, toggles) | Minimal JS, fast to build |
| Styling | **Tailwind CSS 3** built with the standalone CLI (no Node runtime in prod); tokens from `05_UI_UX` §2 in `tailwind.config.js` | Consistent design tokens with mobile |
| Charts | Chart.js 4 | Simple KPI charts |
| Maps | Google Maps JavaScript API (Advanced Markers) | Live map, location picker |
| Realtime | Channels WebSocket (`/ws/v1/dashboard/<portal>/`, session auth) + small `static/src/js/realtime.js` client | Live SOS alerts, fleet map |
| Tables | Server-side pagination/filter/sort via querystring + HTMX swap | Works on large datasets |
| Auth | Django session auth, email **or** phone + password, `LoginRequiredMixin` + role mixins | Separate from mobile JWT |
| i18n | `{% translate %}`, en + ml | Hospital staff may prefer Malayalam |

**Rule:** dashboard views call the **same services** as the API (`apps/<app>/services.py`). No business logic in views/templates.

### 1.1 Folder layout
```
apps/dashboard/
├── urls.py                    # /dashboard/ → include admin/, hospital/, provider/
├── mixins.py                  # RoleRequiredMixin, HospitalStaffMixin (sets self.hospital), ProviderStaffMixin, HtmxTemplateMixin
├── forms/                     # admin.py, hospital.py, provider.py, auth.py
├── views/                     # auth.py, admin/*.py, hospital/*.py, provider/*.py
├── tables.py                  # simple table/filter helpers
├── context_processors.py      # sidebar items per role, unread alert count
└── tests/
templates/dashboard/
├── layouts/base.html          # html shell, css/js, toasts, htmx config, csrf header
├── layouts/app.html           # sidebar + topbar
├── components/                # _table.html, _pagination.html, _filters.html, _modal.html, _stat_card.html, _map.html, _empty.html, _badge.html, _toast.html, _form_field.html
├── auth/                      # login.html, password_reset*.html
├── admin/ hospital/ provider/ # page templates + _partials
static/
├── src/input.css              # @tailwind directives + component classes
├── src/js/{realtime.js, maps.js, charts.js, alerts.js}
├── vendor/{htmx.min.js, alpine.min.js, chart.umd.min.js}   # vendored, pinned versions
└── dist/app.css               # built (git-ignored)
```

### 1.2 Role routing
After login: `admin` → `/dashboard/admin/`; `hospital_staff` → `/dashboard/hospital/`; `provider_staff` → `/dashboard/provider/`; others → logout with message "No dashboard access". Every view enforces role + object ownership (hospital/provider from membership, never from URL).

---

## D0 – Foundation

### DSH-0.1 Dashboard scaffold, Tailwind, base layout
- **Goal:** Styled empty shell with sidebar/topbar.
- **Depends on:** BE-0.6, DES-03
- **Steps:**
  1. `apps/dashboard/urls.py` mounted at `/dashboard/`.
  2. Tailwind standalone CLI: `make css` (`tailwindcss -i static/src/input.css -o static/dist/app.css --minify`), `make css-watch`; `tailwind.config.js` with colours/typography/radius tokens from `05_UI_UX` §2 (pull values with Figma MCP `get_variable_defs`).
  3. Vendor htmx, Alpine, Chart.js into `static/vendor/` (exact versions noted in README).
  4. `layouts/base.html` + `layouts/app.html` (responsive sidebar collapsible < 1280 px), toasts via `HX-Trigger` headers, global CSRF header for htmx (`hx-headers`).
  5. Fonts: Inter + Noto Sans Malayalam (Google Fonts link or self-hosted).
  6. Dockerfile build step runs `make css`.
- **Files:** `apps/dashboard/urls.py, templates/dashboard/layouts/*, static/src/*, tailwind.config.js, Makefile, Dockerfile`
- **AC:** `/dashboard/login/` renders styled; Lighthouse accessibility ≥ 90 on login page.

### DSH-0.2 Staff authentication
- **Goal:** Login/logout/password reset with role routing (D-01, D-02).
- **Depends on:** DSH-0.1, BE-1.1
- **Steps:** `EmailOrPhoneBackend` (authenticate by email or phone + password, only roles admin/hospital_staff/provider_staff, `is_active`); login view with rate limit (5 attempts / 15 min per IP+username, cached); password reset via email (console backend in dev); session expiry 12 h, `SESSION_COOKIE_SECURE` in prod; "Set password" invite link flow for new staff (token-based, 72 h validity) – used by DSH-2.6/3.2.
- **Files:** `apps/accounts/backends.py, apps/dashboard/views/auth.py, forms/auth.py, templates/dashboard/auth/*`
- **AC:** Tests: each role lands on its portal; citizen blocked; lockout after 5 failures; invite link sets password once.

### DSH-0.3 Shared UI components & mixins
- **Goal:** Reusable building blocks.
- **Depends on:** DSH-0.1
- **Steps:** components listed in §1.1; `HtmxTemplateMixin` (returns partial template when `request.htmx`); `RoleRequiredMixin(roles=[...])`; `HospitalStaffMixin` / `ProviderStaffMixin`; generic list view helper with search/filter/sort/paginate; `_map.html` Google Maps loader with `maps.js` (markers, location picker returning lat/lng to hidden inputs); `realtime.js` (WebSocket connect/reconnect/backoff, dispatch DOM CustomEvents per event type, fallback HTMX polling every 15 s if WS fails).
- **Files:** `apps/dashboard/mixins.py, tables.py, templates/dashboard/components/*, static/src/js/*`
- **AC:** A demo list page using the helpers passes view tests; JS has no console errors (Playwright smoke in DSH-4.1).

---

## D1 – Admin portal (`/dashboard/admin/`)

### DSH-1.1 Overview (D-03)
- **Goal:** KPIs + charts (FR-DSH-01).
- **Depends on:** DSH-0.3, BE-3.6, BE-4.4, BE-5.4
- **Steps:** `selectors.admin_kpis()` (cached 60 s): active SOS, ambulances online, trips today, open blood requests, donors total + by group, hospitals verified/pending; charts: SOS per day (30 d), trips per day, donors by blood group, requests by district; recent activity feed (latest 20 audit/SOS/trip events); live counters refresh via `dashboard/admin/` WS events.
- **AC:** Numbers match DB in tests; page loads < 1 s with synthetic data.

### DSH-1.2 Hospital management, verification, CSV import (D-04, D-05, D-06)
- **Goal:** FR-DSH-02 for hospitals.
- **Depends on:** DSH-0.3, BE-2.2, BE-2.5
- **Steps:** list with filters (district, type, verified, active, search); create/edit form with map location picker, facilities & specialties multi-select; verify/unverify/suspend actions (audit logged); CSV import page: upload → dry-run preview table (created/updated/errors) → confirm (calls `services.import_hospitals_from_csv`); downloadable CSV template; create hospital staff (hospital_admin) invite.
- **AC:** Tests for each action + import preview/confirm; non-admin 403.

### DSH-1.3 Ambulance provider management (D-07)
- **Goal:** FR-DSH-02 for providers.
- **Depends on:** DSH-0.3, BE-4.1
- **Steps:** providers list/detail/create/edit/verify/suspend; view fleet & drivers of a provider; invite provider admin.
- **AC:** Tests; audit entries.

### DSH-1.4 Users & donors (D-08)
- **Goal:** FR-DSH-05.
- **Depends on:** DSH-0.3, BE-3.3
- **Steps:** users list (role, district, search by phone/name, blocked); user detail (profile, SOS history, blood requests, trips); actions: block/unblock, SOS block/unblock, change role (admin only, audit), verify donor; donors tab with group/district/availability filters. Phone numbers masked (`+91 98•••••345`) unless "Reveal" clicked (audit logged).
- **AC:** Tests incl. masked phone rendering and reveal audit.

### DSH-1.5 Master data (D-09)
- **Goal:** FR-DSH-03.
- **Depends on:** DSH-0.3, BE-5.1
- **Steps:** CRUD for specialties, facilities, helplines; emergency types editor (names en/ml, description, colour, icon, required facilities, recommended vehicle, Do/Don't lists as sortable repeatable inputs per language) – saving bumps `content_version` and invalidates caches; app settings page (min versions, feature flags) for `AppSetting`.
- **AC:** Editing a first-aid step reflects in `GET /emergency-types/` (cache invalidated) – test.

### DSH-1.6 Live operations map (D-10)
- **Goal:** FR-DSH-04.
- **Depends on:** DSH-0.3, BE-6.4
- **Steps:** full-width Google map: active SOS markers (colour by type), online ambulances (by status), hospital layer toggle; side panel list; click marker → detail drawer (SOS alerts status, trip status); updates from `ops.*` WS events; district filter.
- **AC:** Manual QA script: create SOS on staging → marker appears < 5 s.

### DSH-1.7 Emergencies & blood requests monitor (D-11)
- **Goal:** Oversight & intervention.
- **Depends on:** DSH-0.3, BE-5.4, BE-3.6
- **Steps:** tabbed tables: SOS (status, type, district, age, hospital responses), trips (status, round, ambulance), blood requests (group, urgency, notified/accepted counts); actions: flag SOS false (BE-7.1), close SOS, cancel trip, close blood request – all through services with audit.
- **AC:** Tests for actions & permissions.

### DSH-1.8 Broadcast notifications (D-12)
- **Goal:** FR-DSH-06.
- **Depends on:** DSH-0.3, BE-6.5
- **Steps:** compose form (title/body en+ml, audience: all/district/donors of group/drivers/hospital staff), preview recipient count, confirm → `Broadcast` + Celery fan-out in batches; history list with sent counts.
- **AC:** Test: audience filters produce correct recipient set; confirm step required.

### DSH-1.9 Reports, CSV export, audit log (D-13)
- **Goal:** FR-DSH-07.
- **Depends on:** DSH-1.1, BE-7.2
- **Steps:** reports with date range + district: SOS by type/outcome/response time (time to first hospital accept), trips (time to accept, completion rate), blood requests (fulfilment rate, time to first accept); CSV export streamed (`StreamingHttpResponse`); audit log viewer with filters (actor, action, target, date).
- **AC:** CSV export of 50k rows streams without timeout; tests for calculations.

---

## D2 – Hospital portal (`/dashboard/hospital/`)

### DSH-2.1 Overview, profile & facilities (D-14, D-15)
- **Goal:** FR-DSH-08 (profile/facilities).
- **Depends on:** DSH-0.3, BE-2.5
- **Steps:** overview cards (open alerts, ICU free, ASV/ARV status, data freshness warning if > 12 h); profile form (contacts, 24×7, specialties – hospital_admin only); facilities editor: toggle grid grouped by category with quantity input for stock-tracked (ASV, ARV, RIG) and notes; "Mark all as verified now" button bumps freshness. Uses `hospitals.services.set_facilities`.
- **AC:** er_staff cannot edit profile (403) but can edit facilities; audit entries.

### DSH-2.2 Bed availability board (D-16)
- **Goal:** Quick bed updates.
- **Depends on:** DSH-2.1
- **Steps:** card per bed type with total/available and +/− steppers (HTMX inline save, optimistic UI, debounce 500 ms); validation `available <= total`; last updated by/at.
- **AC:** Inline update round-trip < 300 ms locally; tests.

### DSH-2.3 Blood stock management (D-17)
- **Goal:** Stock grid for blood-bank hospitals.
- **Depends on:** DSH-2.1, BE-2.6
- **Steps:** grid groups × components with editable units; hidden for hospitals without `BLOOD_BANK` (show info); low-stock highlight (< 2 units).
- **AC:** Tests; non-blood-bank hospital sees info state.

### DSH-2.4 SOS alert inbox – realtime (D-18)
- **Goal:** FR-DSH-09 core – staff see and respond to SOS within seconds.
- **Depends on:** DSH-0.3, BE-5.5, BE-6.4
- **Steps:**
  1. Inbox list (sent/seen first, newest on top) + detail panel with map (SOS location, distance), emergency type with first-aid summary, patient info, requester phone (revealed to alerted hospital), linked ambulance status/ETA.
  2. `realtime.js` handles `emergency.alert.new` → prepend row via HTMX fetch of row partial, **play alert sound** (looping until acknowledged; browser autoplay unlocked by a one-time "Enable sound alerts" button stored in localStorage), browser Notification API (permission prompt), tab title badge.
  3. Opening an alert calls `seen`; Accept/Decline with note modal → `emergencies.services.respond_alert`.
  4. `emergency.alert.updated` updates row status (e.g. another hospital accepted).
  5. Fallback polling every 15 s if WS disconnected (banner "Live updates paused").
- **AC:** Manual QA: SOS from app appears with sound < 5 s; tests for respond views; Playwright test for row insertion via mocked WS event.

### DSH-2.5 Incoming ambulances (D-19)
- **Goal:** FR-AMB-08.
- **Depends on:** DSH-2.4, BE-4.4
- **Steps:** list of trips with `destination_hospital = my hospital` and non-terminal status: ambulance reg no., type, ETA (live from `ambulance.incoming`/`trip.status` events), patient condition, linked SOS type; small live map.
- **AC:** Test list selector; ETA updates on event.

### DSH-2.6 Hospital staff management (D-20)
- **Goal:** hospital_admin manages staff.
- **Depends on:** DSH-0.2, DSH-2.1
- **Steps:** list staff; invite by phone + email + role (`hospital_admin`/`er_staff`) → creates user role `hospital_staff` + `HospitalStaff` + invite link; toggle `receives_sos_alerts`; deactivate.
- **AC:** er_staff cannot access; cannot remove the last hospital_admin; tests.

---

## D3 – Provider portal (`/dashboard/provider/`)

### DSH-3.1 Overview & fleet management (D-21, D-22)
- **Goal:** FR-DSH-10 fleet.
- **Depends on:** DSH-0.3, BE-4.1
- **Steps:** overview (online/available/on trip counts, trips today, avg acceptance time); fleet CRUD (registration number, type, equipment, fares, active), assign driver (select from provider drivers), set maintenance status.
- **AC:** Registration number uniqueness/normalisation; provider A cannot see provider B (tests).

### DSH-3.2 Driver management (D-23)
- **Goal:** Onboard drivers.
- **Depends on:** DSH-3.1
- **Steps:** add driver by phone + name → creates/links user with role `ambulance_driver` + `ProviderStaff(driver)`; driver logs in on the mobile app via OTP with that phone; list with status, current ambulance, last seen; deactivate (unassign ambulance, force offline).
- **AC:** Tests; deactivated driver gets 403 on driver APIs.

### DSH-3.3 Live fleet map (D-24)
- **Goal:** Realtime fleet view.
- **Depends on:** DSH-3.1, BE-6.4
- **Steps:** map with provider's ambulances (status colours, heading rotation), updates via `fleet.location`, side list, click → current trip.
- **AC:** Manual QA with demo driver script (`scripts/ws_load.py`).

### DSH-3.4 Trips (D-25)
- **Goal:** Trip monitoring and history.
- **Depends on:** DSH-3.1, BE-4.5
- **Steps:** table with filters (status, date, ambulance, driver), detail with timeline, route replay from `TripLocationLog` (polyline), rating.
- **AC:** Tests for scoping and filters.

### DSH-3.5 Provider reports (D-26)
- **Goal:** Basic performance stats.
- **Depends on:** DSH-3.4
- **Steps:** per ambulance/driver: trips, completion rate, avg time to accept/arrive, ratings; CSV export.
- **AC:** Calculation tests.

---

## D4 – Quality

### DSH-4.1 Dashboard test suite
- **Goal:** Permission and smoke coverage.
- **Depends on:** D1–D3
- **Steps:** pytest view tests (each URL × each role → expected status); Playwright (Python) smoke: login per role, open each sidebar page, no console errors, alert inbox receives mocked event; run in CI job `dashboard-e2e` (optional on PR, required on main).
- **AC:** Permission matrix test covers 100 % of dashboard URLs; smoke green.

### DSH-4.2 Accessibility & responsive pass
- **Goal:** NFR-08 for web.
- **Depends on:** DSH-4.1
- **Steps:** axe-core scan via Playwright on key pages; keyboard navigation for alert inbox (accept with keyboard); 1024 px and 768 px checks for D-18.
- **AC:** No critical axe violations.
