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

exec "$@"
