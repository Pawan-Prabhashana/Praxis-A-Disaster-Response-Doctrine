#!/usr/bin/env bash
# Apply database migrations, then exec the given command (the API server).
# Idempotent: `alembic upgrade head` is a no-op when already current.
set -euo pipefail

# On Vercel an instance starts whenever traffic arrives, so it must start fast and
# must not race others to migrate. `just cloud-copy` brings the schema instead.
# Detected from the environment, because Vercel ignores a service's `command`.
if [[ -n "${VERCEL:-}" || ( -z "${PRAXIS_DATABASE_URL:-}" && -n "${DATABASE_URL_UNPOOLED:-}${DATABASE_URL:-}" ) ]]; then
  echo "[entrypoint] hosted mode"
  export PRAXIS_SERVERLESS=true PRAXIS_ENVIRONMENT=production
  exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-80}" \
    --proxy-headers --forwarded-allow-ips "*"
fi

echo "[entrypoint] applying migrations"
alembic upgrade head

echo "[entrypoint] starting: $*"
exec "$@"
