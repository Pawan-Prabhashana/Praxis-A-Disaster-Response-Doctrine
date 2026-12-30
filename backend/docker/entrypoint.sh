#!/usr/bin/env bash
# Apply database migrations, then exec the given command (the API server).
# Idempotent: `alembic upgrade head` is a no-op when already current.
set -euo pipefail

# On Vercel an instance starts whenever traffic arrives, so it must start fast and
# must not race others to migrate. `just cloud-copy` brings the schema instead.
if [[ "${1:-}" == "vercel" ]]; then
  export PRAXIS_SERVERLESS=true PRAXIS_ENVIRONMENT=production
  exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-80}" \
    --proxy-headers --forwarded-allow-ips "*"
fi

echo "[entrypoint] applying migrations"
alembic upgrade head

echo "[entrypoint] starting: $*"
exec "$@"
