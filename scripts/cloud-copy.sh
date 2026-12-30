#!/usr/bin/env bash
# Copy the local production database into a hosted Postgres such as Neon.
# Everything runs inside the database container, so nothing else is needed here.
set -euo pipefail
cd "$(dirname "$0")/.."

compose=(docker compose -p praxis-prod -f docker-compose.prod.yml --env-file .env.prod)

read -rsp "Paste the Neon connection string (it stays hidden), then press Enter: " pasted
echo
url=$(grep -oE "postgres(ql)?://[^'\" ]+" <<<"$pasted" | head -n1 || true)
if [[ -z "$url" ]]; then
  echo "That does not contain a postgresql:// address."
  exit 1
fi
# A dump changes session settings, which must not leak into Neon's shared connection pool.
export CLOUD_URL="${url/-pooler./.}"

# Pass the address by name, so it never shows in a process list on this computer.
in_db() { "${compose[@]}" exec -T -e CLOUD_URL db "$@"; }
cloud_sql() { in_db bash -c 'psql "$CLOUD_URL" -v ON_ERROR_STOP=1 -qAt'; }

found=$(cloud_sql <<'SQL'
SELECT CASE
  WHEN to_regclass('public.district_exposure') IS NOT NULL THEN 'praxis'
  WHEN EXISTS (
    SELECT 1 FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'spatial_ref_sys'
  ) THEN 'other'
  ELSE 'empty'
END
SQL
)
if [[ "$found" == "other" ]]; then
  echo "That database holds another app's tables, so nothing was copied. Use an empty one."
  exit 1
fi
if [[ "$found" == "praxis" ]]; then
  read -rp "That database already holds Praxis. Replace it, saved plans included? Type yes: " answer
  if [[ "$answer" != "yes" ]]; then
    echo "Nothing was changed."
    exit 1
  fi
fi

echo "Copying. This takes a few minutes on a slow connection."
# Only Praxis's own tables: the local PostGIS image also installs a US geocoder.
# One transaction, so a failure leaves the hosted database as it was.
in_db bash -c 'set -o pipefail
  {
    echo "SET client_min_messages = warning; CREATE EXTENSION IF NOT EXISTS postgis;"
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --table "public.*" \
      --exclude-table public.spatial_ref_sys --no-owner --no-privileges --clean --if-exists
  } | psql "$CLOUD_URL" -v ON_ERROR_STOP=1 --single-transaction --quiet --output /dev/null' </dev/null

cloud_sql <<'SQL'
ANALYZE;
SELECT format(
  'Done: %s events, %s shelters, %s plans, %s in total.',
  (SELECT count(*) FROM scenario),
  (SELECT count(*) FROM shelter),
  (SELECT count(*) FROM playbook),
  pg_size_pretty(pg_database_size(current_database()))
);
SQL
