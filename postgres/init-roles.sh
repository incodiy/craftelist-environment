#!/bin/sh
set -eu

if [ -z "${APP_ROUTER_DB_PASSWORD:-}" ]; then
  echo "ERROR: APP_ROUTER_DB_PASSWORD must be set and non-empty." >&2
  exit 1
fi

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v app_router_password="$APP_ROUTER_DB_PASSWORD" <<'EOSQL'
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'craftelist_app_router') THEN
    CREATE ROLE craftelist_app_router LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS;
  ELSE
    ALTER ROLE craftelist_app_router LOGIN NOINHERIT NOSUPERUSER NOBYPASSRLS;
  END IF;
END
$$;

ALTER ROLE craftelist_app_router WITH PASSWORD :'app_router_password';

DO $$
DECLARE
  r TEXT;
  sub_roles TEXT[] := ARRAY[
    'craftelist_role_tenant',
    'craftelist_role_customer',
    'craftelist_role_public',
    'craftelist_role_webhook',
    'craftelist_role_worker',
    'craftelist_role_auth',
    'craftelist_role_superadmin'
  ];
BEGIN
  FOREACH r IN ARRAY sub_roles LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOBYPASSRLS', r);
    ELSE
      EXECUTE format('ALTER ROLE %I NOLOGIN NOSUPERUSER NOBYPASSRLS', r);
    END IF;
  END LOOP;
END
$$;

GRANT craftelist_role_tenant,
      craftelist_role_customer,
      craftelist_role_public,
      craftelist_role_webhook,
      craftelist_role_worker,
      craftelist_role_auth,
      craftelist_role_superadmin
  TO craftelist_app_router;

-- Ensure craftelist_app_router has ZERO direct table privileges (fail-closed NOINHERIT).
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
REVOKE ALL PRIVILEGES ON ALL TABLES IN SCHEMA public FROM craftelist_app_router;
REVOKE ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public FROM craftelist_app_router;
REVOKE ALL PRIVILEGES ON ALL FUNCTIONS IN SCHEMA public FROM craftelist_app_router;
EOSQL
