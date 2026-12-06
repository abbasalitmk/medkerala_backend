# PROGRESS LOG – medkerala-backend

Append-only. Newest entry at the **top**. One entry per task status change to `DONE`, `REVIEW` or `BLOCKED`.

## Entry template
```
### YYYY-MM-DD – <BE-x.y | DSH-x.y> <title> – <DONE | REVIEW | BLOCKED>
- Owner: <agent/developer>
- Summary:
  - <what was built>
- Files: <key files>
- Verification: make lint ✅ · make test ✅ (<n> passed, coverage <x>%) · migrations check ✅
- Contract changes: none | <doc § + summary>
- Follow-ups / blockers: none | <…>
- Commit: <hash>
```

---

### 2026-12-04 – BE-0.1..BE-0.7 Backend P0 Setup – DONE
- Owner: Gemini
- Summary:
  - Initialized `medkerala-backend` git repo (`main`), Python 3.13 `.venv`, pinned `requirements/{base,dev,prod}.txt`, `pyproject.toml`, `Makefile`, `manage.py`, `config/`, and all 11 app skeletons (`BE-0.1`).
  - Configured 12-factor `config/settings/{base,dev,test,prod}.py` with GeoDjango, DRF, SimpleJWT, Spectacular, Channels, Celery, and `.env.example` (`BE-0.2`).
  - Added `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`, `.pre-commit-config.yaml`, `conftest.py`, and `.github/workflows/ci.yml` (`BE-0.3`, `BE-0.4`, `BE-0.7`).
  - Implemented `apps/core/` (`BaseModel`, `TimeStampedModel`, PostGIS/pg_trgm/btree_gist migration `0001_initial.py`, `DomainError` + `custom_exception_handler`, `StandardPagination`, `geo.py`, `LocationField`, `BloodGroupField`, `validate_in_phone`, role/owner permissions, scoped throttles) (`BE-0.5`).
  - Wired `/api/v1/health/` (DB + Redis check), `/api/schema/`, `/api/docs/`, and `AppVersionMiddleware` (`426 UPGRADE_REQUIRED`) (`BE-0.6`).
- Files: `manage.py`, `Makefile`, `pyproject.toml`, `.env.example`, `Dockerfile`, `docker-compose.yml`, `docker/entrypoint.sh`, `.pre-commit-config.yaml`, `.github/workflows/ci.yml`, `conftest.py`, `requirements/*.txt`, `config/**`, `apps/*/apps.py`, `apps/core/**`
- Verification: `ruff check .` ✅ · `ruff format --check .` ✅ · `python manage.py check --deploy` ✅ · `makemigrations --check --dry-run` ✅ · `pytest --cov` ✅ (22 passed, 93.10% coverage)
- Contract changes: none
- Follow-ups / blockers: Start Phase P1 (`BE-1.1` Custom User model, `BE-1.2` Districts); link GitHub remote for `PM-01`.
- Commit: pending
