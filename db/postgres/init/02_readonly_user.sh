#!/usr/bin/env bash
set -eu

: "${RIDE_DB_READER_USER:?RIDE_DB_READER_USER is required}"
: "${RIDE_DB_READER_PASSWORD:?RIDE_DB_READER_PASSWORD is required}"

psql --set=ON_ERROR_STOP=1 \
  --username "${POSTGRES_USER}" \
  --dbname "${POSTGRES_DB}" \
  --set=reader_user="${RIDE_DB_READER_USER}" \
  --set=reader_password="${RIDE_DB_READER_PASSWORD}" <<'EOSQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'reader_user', :'reader_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'reader_user')
\gexec

SELECT format('ALTER ROLE %I PASSWORD %L', :'reader_user', :'reader_password')
\gexec
SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'reader_user')
\gexec
SELECT format('GRANT USAGE ON SCHEMA public TO %I', :'reader_user')
\gexec
SELECT format('GRANT SELECT ON ALL TABLES IN SCHEMA public TO %I', :'reader_user')
\gexec
SELECT format('ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO %I', :'reader_user')
\gexec
EOSQL
