#!/usr/bin/env python3
"""
Craftelist M2 Integration Test Harness: Migrations #0001..#0003 & Multi-Role RLS (T01-T12).

Executes SQL checks via `docker exec <container> psql` against a running PostgreSQL 16
dev container provisioned with `infra/docker-compose.dev.yml`.

Usage:
    python scripts/test_migrations_rls.py
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ENV_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = ENV_ROOT.parent
MIGRATIONS_DIR = Path(
    os.getenv("MIGRATIONS_DIR", str(WORKSPACE_ROOT / "craftelist-backend-api" / "migrations"))
)
CONTAINER = os.getenv("POSTGRES_CONTAINER", "craftelist-postgres-dev")
PG_USER = os.getenv("POSTGRES_USER", "craftelist_migrator")
PG_DB = os.getenv("POSTGRES_DB", "craftelist_dev")
APP_ROUTER = os.getenv("APP_ROUTER_DB_USER", "craftelist_app_router")

UP_FILES = sorted(MIGRATIONS_DIR.glob("*.up.sql"))
DOWN_FILES = sorted(MIGRATIONS_DIR.glob("*.down.sql"), reverse=True)

TENANT_A = "01940000-0000-7000-8000-0000000000a1"
TENANT_B = "01940000-0000-7000-8000-0000000000b1"
USER_OWNER_A = "01940000-0000-7000-8000-0000000001a1"
USER_OWNER_B = "01940000-0000-7000-8000-0000000001b1"
USER_CUST = "01940000-0000-7000-8000-0000000002c1"
PLAN_ID = "01940000-0000-7000-8000-000000000301"
OUTLET_A = "01940000-0000-7000-8000-0000000004a1"
OUTLET_B = "01940000-0000-7000-8000-0000000004b1"
CUST_A = "01940000-0000-7000-8000-0000000005a1"
ORDER_A = "01940000-0000-7000-8000-0000000006a1"
ORDER_B = "01940000-0000-7000-8000-0000000006b1"
GATEWAY_A = "01940000-0000-7000-8000-0000000007a1"
TOKEN_HASH_A = "a" * 64
TOKEN_HASH_B = "b" * 64


def psql(sql: str, user: str = PG_USER, expect_ok: bool = True) -> subprocess.CompletedProcess[str]:
    cmd = [
        "docker",
        "exec",
        "-i",
        CONTAINER,
        "psql",
        "-q",
        "-v",
        "ON_ERROR_STOP=1",
        "-At",
        "-U",
        user,
        "-d",
        PG_DB,
    ]
    proc = subprocess.run(cmd, input=sql, text=True, capture_output=True, check=False)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"SQL failed (user={user}):\n{proc.stderr.strip()}\n---\n{sql[:400]}")
    if not expect_ok and proc.returncode == 0:
        raise AssertionError(f"Expected SQL failure (user={user}), but succeeded:\n{sql[:400]}")
    return proc


def run_file(path: Path) -> None:
    psql(path.read_text(encoding="utf-8"))


def t01_up_down_up() -> None:
    for f in UP_FILES:
        run_file(f)
    for f in DOWN_FILES:
        run_file(f)
    for f in UP_FILES:
        run_file(f)


def t02_schema_hygiene() -> None:
    count = int(
        psql(
            "SELECT count(*) FROM information_schema.tables "
            "WHERE table_schema = 'public' AND table_type = 'BASE TABLE';"
        ).stdout.strip()
    )
    assert count == 60, f"Expected 60 base tables, got {count}"

    bad_float = psql(
        "SELECT table_name || '.' || column_name FROM information_schema.columns "
        "WHERE table_schema = 'public' AND data_type IN ('real', 'double precision');"
    ).stdout.strip()
    assert bad_float == "", f"Forbidden float columns found: {bad_float}"

    bad_pk = psql(
        "SELECT tc.table_name FROM information_schema.table_constraints tc "
        "JOIN information_schema.key_column_usage kcu USING (constraint_name, table_schema) "
        "JOIN information_schema.columns c ON c.table_schema = kcu.table_schema "
        "  AND c.table_name = kcu.table_name AND c.column_name = kcu.column_name "
        "WHERE tc.table_schema = 'public' AND tc.constraint_type = 'PRIMARY KEY' "
        "  AND c.data_type <> 'uuid';"
    ).stdout.strip()
    assert bad_pk == "", f"Non-UUID primary keys found: {bad_pk}"


def seed_fixtures() -> None:
    psql(
        f"""
        INSERT INTO subscription_plans (id, code, name, max_outlets, max_users, max_monthly_transactions)
        VALUES ('{PLAN_ID}', 'TRIAL', 'Trial Plan', 2, 5, 1000) ON CONFLICT DO NOTHING;

        INSERT INTO users (id, email, password_hash, full_name) VALUES
            ('{USER_OWNER_A}', 'owner-a@test.local', 'argon2id$placeholder', 'Owner A'),
            ('{USER_OWNER_B}', 'owner-b@test.local', 'argon2id$placeholder', 'Owner B'),
            ('{USER_CUST}', 'cust@test.local', 'argon2id$placeholder', 'Customer One')
        ON CONFLICT DO NOTHING;

        INSERT INTO tenants (id, slug, business_name, owner_user_id) VALUES
            ('{TENANT_A}', 'bakery-a', 'Bakery A', '{USER_OWNER_A}'),
            ('{TENANT_B}', 'bakery-b', 'Bakery B', '{USER_OWNER_B}')
        ON CONFLICT DO NOTHING;

        INSERT INTO outlets (id, tenant_id, code, name, city, directory_opt_in, qr_token) VALUES
            ('{OUTLET_A}', '{TENANT_A}', 'OUT-A', 'Outlet A', 'Jakarta', true, 'qr-a-001'),
            ('{OUTLET_B}', '{TENANT_B}', 'OUT-B', 'Outlet B', 'Bandung', false, 'qr-b-001')
        ON CONFLICT DO NOTHING;

        INSERT INTO tenant_customers (id, tenant_id, global_user_id, display_name)
        VALUES ('{CUST_A}', '{TENANT_A}', '{USER_CUST}', 'Customer One')
        ON CONFLICT DO NOTHING;

        INSERT INTO orders (
            id, tenant_id, outlet_id, customer_id, order_no, channel, order_type,
            fulfillment_type, status, idempotency_key
        ) VALUES
            ('{ORDER_A}', '{TENANT_A}', '{OUTLET_A}', '{CUST_A}', 'ORD-A-1', 'STOREFRONT_WEB', 'PRE_ORDER', 'PICKUP', 'PENDING_PAYMENT', 'idem-a-1'),
            ('{ORDER_B}', '{TENANT_B}', '{OUTLET_B}', NULL, 'ORD-B-1', 'WEB_POS', 'WALK_IN', 'PICKUP', 'COMPLETED', 'idem-b-1')
        ON CONFLICT DO NOTHING;

        INSERT INTO tenant_payment_gateway_configs (id, tenant_id, provider, is_enabled, webhook_token_hash)
        VALUES ('{GATEWAY_A}', '{TENANT_A}', 'XENDIT', true, '{TOKEN_HASH_A}')
        ON CONFLICT DO NOTHING;
        """
    )


def t03_noinherit_fail_closed() -> None:
    psql("SELECT count(*) FROM orders;", user=APP_ROUTER, expect_ok=False)


def t04_cross_tenant_isolation() -> None:
    out = psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_tenant;
        SET LOCAL app.current_tenant_id = '{TENANT_A}';
        SELECT count(*) FROM orders WHERE tenant_id = '{TENANT_B}';
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert out[-1] == "0", f"Tenant A leaked Tenant B orders: {out}"


def t05_pool_reuse_leak() -> None:
    out = psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_tenant;
        SET LOCAL app.current_tenant_id = '{TENANT_A}';
        SELECT count(*) FROM orders;
        COMMIT;
        BEGIN;
        SET LOCAL ROLE craftelist_role_tenant;
        SELECT count(*) FROM orders;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert out[-1] == "0", f"Tenant context leaked across transactions: {out}"


def t06_public_sterility() -> None:
    rows = psql(
        """
        BEGIN;
        SET LOCAL ROLE craftelist_role_public;
        SELECT count(*) FROM public_directory_outlets_view;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert rows[-1] == "1", f"Expected only opt-in outlet in directory view, got {rows}"

    psql(
        """
        BEGIN;
        SET LOCAL ROLE craftelist_role_public;
        SELECT * FROM orders;
        COMMIT;
        """,
        user=APP_ROUTER,
        expect_ok=False,
    )


def t07_customer_own_orders() -> None:
    out = psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_customer;
        SET LOCAL app.current_user_id = '{USER_CUST}';
        SELECT id FROM orders;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert ORDER_A in out and ORDER_B not in out, f"Unexpected customer orders: {out}"


def t08_webhook_token_hash() -> None:
    out = psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_webhook;
        SET LOCAL app.webhook_token_hash = '{TOKEN_HASH_A}';
        SELECT tenant_id FROM tenant_payment_gateway_configs;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert TENANT_A in out, f"Webhook lookup failed for valid token hash: {out}"

    out_miss = psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_webhook;
        SET LOCAL app.webhook_token_hash = '{TOKEN_HASH_B}';
        SELECT count(*) FROM tenant_payment_gateway_configs;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert out_miss[-1] == "0", f"Webhook lookup leaked for wrong token hash: {out_miss}"

    # Verify encrypted_api_key remains strictly denied to craftelist_role_webhook
    psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_webhook;
        SET LOCAL app.webhook_token_hash = '{TOKEN_HASH_A}';
        SELECT encrypted_api_key FROM tenant_payment_gateway_configs;
        COMMIT;
        """,
        user=APP_ROUTER,
        expect_ok=False,
    )


def t09_auth_onboarding_returning() -> None:
    new_tenant = "01940000-0000-7000-8000-0000000009a1"
    new_sub = "01940000-0000-7000-8000-0000000009b1"
    out = psql(
        f"""
        BEGIN;
        SET LOCAL ROLE craftelist_role_auth;
        INSERT INTO tenants (id, slug, business_name, owner_user_id)
        VALUES ('{new_tenant}', 'onboard-test', 'Onboard Bakery', '{USER_OWNER_A}')
        RETURNING id;
        INSERT INTO tenant_subscriptions (id, tenant_id, plan_id, billing_mode, status, current_period_start)
        VALUES ('{new_sub}', '{new_tenant}', '{PLAN_ID}', 'TRIAL', 'TRIAL', NOW())
        RETURNING id;
        ROLLBACK;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert new_tenant in out and new_sub in out, f"Auth onboarding RETURNING failed: {out}"


def t10_superadmin_zero_business_pii() -> None:
    out = psql(
        """
        BEGIN;
        SET LOCAL ROLE craftelist_role_superadmin;
        SELECT count(*) FROM outlets;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert out[-1] == "2", f"Superadmin should count outlets: {out}"

    psql(
        "BEGIN; SET LOCAL ROLE craftelist_role_superadmin; SELECT * FROM orders; COMMIT;",
        user=APP_ROUTER,
        expect_ok=False,
    )
    psql(
        "BEGIN; SET LOCAL ROLE craftelist_role_superadmin; SELECT * FROM recipes; COMMIT;",
        user=APP_ROUTER,
        expect_ok=False,
    )


def t11_worker_job_scope() -> None:
    out = psql(
        """
        BEGIN;
        SET LOCAL ROLE craftelist_role_worker;
        SELECT count(*) FROM orders;
        COMMIT;
        """,
        user=APP_ROUTER,
    ).stdout.strip().splitlines()
    assert int(out[-1]) >= 2, f"Worker should see job orders across tenants: {out}"


def t12_relational_financial_constraints() -> None:
    psql(
        f"""
        INSERT INTO inventory_lots (
            id, tenant_id, outlet_id, storage_location_id, inventory_item_id, lot_code,
            source_type, qty_initial, qty_remaining, initial_total_value, remaining_value, actual_unit_cost
        ) VALUES (
            '01940000-0000-7000-8000-000000009999', '{TENANT_A}', '{OUTLET_A}',
            '01940000-0000-7000-8000-000000008888', '01940000-0000-7000-8000-000000007777',
            'LOT-BAD', 'PURCHASE', 10, 0, 100, 50, 10
        );
        """,
        expect_ok=False,
    )


TESTS = [
    ("T01", "UP -> DOWN -> UP", t01_up_down_up),
    ("T02", "Schema hygiene (60 tables, UUID PK, exact NUMERIC)", t02_schema_hygiene),
    ("SEED", "Seed isolated RLS fixtures", seed_fixtures),
    ("T03", "NOINHERIT fail-closed", t03_noinherit_fail_closed),
    ("T04", "Cross-tenant isolation", t04_cross_tenant_isolation),
    ("T05", "Connection-pool reuse leak test", t05_pool_reuse_leak),
    ("T06", "Public role sterility & directory view", t06_public_sterility),
    ("T07", "Customer own-orders cross-tenant read", t07_customer_own_orders),
    ("T08", "Webhook token hash lookup", t08_webhook_token_hash),
    ("T09", "Auth onboarding RETURNING + trial subscription", t09_auth_onboarding_returning),
    ("T10", "Superadmin zero business PII", t10_superadmin_zero_business_pii),
    ("T11", "Worker job scope", t11_worker_job_scope),
    ("T12", "Relational & financial constraints", t12_relational_financial_constraints),
]


def main() -> int:
    for code, desc, fn in TESTS:
        fn()
        print(f"[PASS] {code}: {desc}")
    print("\nAll M2 migration & RLS integration tests PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
