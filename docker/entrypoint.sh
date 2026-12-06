#!/bin/sh
set -e

if [ -n "${DATABASE_URL:-}" ]; then
  DB_HOST=$(python -c "from urllib.parse import urlparse; print(urlparse('${DATABASE_URL}').hostname or 'db')")
  DB_PORT=$(python -c "from urllib.parse import urlparse; print(urlparse('${DATABASE_URL}').port or 5432)")
  echo "Waiting for PostgreSQL at ${DB_HOST}:${DB_PORT}..."
  while ! nc -z "$DB_HOST" "$DB_PORT"; do
    sleep 0.5
  done
  echo "PostgreSQL is ready."
fi

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
  python manage.py migrate --noinput
fi

if [ "${RUN_COLLECTSTATIC:-0}" = "1" ]; then
  python manage.py collectstatic --noinput
fi

if [ "${RUN_SEED:-0}" = "1" ]; then
  python manage.py loaddata districts facilities specialties emergency_types helplines
  if [ -f "fixtures/sample_hospitals.csv" ]; then
    python manage.py import_hospitals fixtures/sample_hospitals.csv --verify
  fi
  python manage.py seed_demo_ambulances
fi

if [ -n "${SUPERUSER_PASSWORD:-}" ]; then
  python manage.py ensure_superuser
fi

exec "$@"
