#!/usr/bin/env python3
"""
Craftelist Task 5h (INFRA-W1): Wave 1 RLS, Security & Seeder Prod-Guard Smoke Check.

Verifies:
  1. Runtime `craftelist_app_router` (`NOINHERIT`) fails closed without `SET LOCAL ROLE`.
  2. Cross-tenant RLS isolation on `orders` and `cash_ledger_entries` (`oven-ibu` vs `roti-nusantara` == 0 leak).
  3. `craftelist-seed --mode dev` is strictly rejected when `APP_ENV=production` or `ALLOW_DEV_SEED=false`.
  4. `craftelist-seed --mode bootstrap` succeeds safely when `APP_ENV=production`.
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path

ENV_ROOT = Path(__file__).resolve().parent.parent
PG_CONTAINER = os.getenv("POSTGRES_CONTAINER", "craftelist-postgres-dev")
RUST_CONTAINER = os.getenv("RUST_CONTAINER", "craftelist-rust-dev")


def read_env_map(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip()
    return out


def psql_exec(pg_user: str, pg_db: str, sql: str, expect_ok: bool = True) -> str:
    proc = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            PG_CONTAINER,
            "psql",
            "-q",
            "-At",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            pg_user,
            "-d",
            pg_db,
        ],
        input=sql,
        text=True,
        capture_output=True,
        check=False,
    )
    if expect_ok and proc.returncode != 0:
        raise RuntimeError(f"SQL failed (user={pg_user}): {proc.stderr.strip()}")
    if not expect_ok and proc.returncode == 0:
        raise RuntimeError(f"Expected SQL denial for user={pg_user}, but query succeeded!")
    return proc.stdout.strip()


def run_in_rust(env_map: dict[str, str], overrides: dict[str, str], args: str) -> int:
    merged = dict(env_map)
    merged.update(overrides)
    export_lines = ['export PATH="/usr/local/cargo/bin:$HOME/.cargo/bin:$PATH"']
    for k, v in merged.items():
        val = v
        if k in ("DATABASE_URL", "MIGRATION_DATABASE_URL"):
            val = val.replace("@localhost:", "@postgres:").replace("@127.0.0.1:", "@postgres:")
        if k == "REDIS_URL":
            val = val.replace("//localhost:", "//redis:").replace("//127.0.0.1:", "//redis:")
        safe_v = val.replace("'", "'\\''")
        export_lines.append(f"export {k}='{safe_v}'")
    script = (
        "set -euo pipefail\n"
        + "\n".join(export_lines)
        + "\ncd /workspace/craftelist-backend-api\n"
        + f"./target/debug/craftelist-seed {args}\n"
    )
    b64 = base64.b64encode(script.encode("utf-8")).decode("ascii")
    proc = subprocess.run(
        ["docker", "exec", RUST_CONTAINER, "bash", "-lc", f"echo {b64} | base64 -d | bash"],
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode


def main() -> int:
    env_map = read_env_map(ENV_ROOT / ".env")
    pg_user = env_map.get("POSTGRES_USER", "craftelist_migrator")
    pg_db = env_map.get("POSTGRES_DB", "craftelist_dev")

    # 1. Fail-closed NOINHERIT check on craftelist_app_router
    psql_exec("craftelist_app_router", pg_db, "SELECT COUNT(*) FROM orders;", expect_ok=False)

    # 2. Cross-tenant RLS isolation check between oven-ibu & roti-nusantara
    oven_id = psql_exec(pg_user, pg_db, "SELECT id FROM tenants WHERE slug='oven-ibu' LIMIT 1;")
    roti_id = psql_exec(pg_user, pg_db, "SELECT id FROM tenants WHERE slug='roti-nusantara' LIMIT 1;")
    if not oven_id or not roti_id:
        raise RuntimeError("Seeded tenants oven-ibu / roti-nusantara not found")

    oven_orders = int(
        psql_exec(
            "craftelist_app_router",
            pg_db,
            f"BEGIN; SET LOCAL ROLE craftelist_role_tenant; "
            f"SELECT set_config('app.current_tenant_id', '{oven_id}', true); "
            f"SELECT COUNT(*) FROM orders; COMMIT;",
        ).splitlines()[1]
    )
    roti_seeing_oven = int(
        psql_exec(
            "craftelist_app_router",
            pg_db,
            f"BEGIN; SET LOCAL ROLE craftelist_role_tenant; "
            f"SELECT set_config('app.current_tenant_id', '{roti_id}', true); "
            f"SELECT COUNT(*) FROM orders WHERE tenant_id = '{oven_id}'; COMMIT;",
        ).splitlines()[1]
    )
    roti_seeing_oven_cash = int(
        psql_exec(
            "craftelist_app_router",
            pg_db,
            f"BEGIN; SET LOCAL ROLE craftelist_role_tenant; "
            f"SELECT set_config('app.current_tenant_id', '{roti_id}', true); "
            f"SELECT COUNT(*) FROM cash_ledger_entries WHERE tenant_id = '{oven_id}'; COMMIT;",
        ).splitlines()[1]
    )
    if oven_orders < 1 or roti_seeing_oven != 0 or roti_seeing_oven_cash != 0:
        raise RuntimeError(
            f"RLS isolation violation: oven_orders={oven_orders}, "
            f"roti_seeing_oven={roti_seeing_oven}, roti_seeing_oven_cash={roti_seeing_oven_cash}"
        )

    # 3. Seeder production guard checks
    subprocess.run(["docker", "start", RUST_CONTAINER], capture_output=True, check=False)
    rc_prod_dev = run_in_rust(
        env_map, {"APP_ENV": "production", "ALLOW_DEV_SEED": "true"}, "--mode dev"
    )
    if rc_prod_dev == 0:
        raise RuntimeError("SECURITY FAIL: craftelist-seed --mode dev succeeded in APP_ENV=production!")

    rc_disallow_dev = run_in_rust(
        env_map, {"APP_ENV": "development", "ALLOW_DEV_SEED": "false"}, "--mode dev"
    )
    if rc_disallow_dev == 0:
        raise RuntimeError("SECURITY FAIL: craftelist-seed --mode dev succeeded with ALLOW_DEV_SEED=false!")

    rc_prod_bootstrap = run_in_rust(
        env_map, {"APP_ENV": "production", "ALLOW_DEV_SEED": "false"}, "--mode bootstrap"
    )
    if rc_prod_bootstrap != 0:
        raise RuntimeError("craftelist-seed --mode bootstrap failed under APP_ENV=production")

    print(
        f"[PASS] WAVE 1 SMOKE CHECK OK — NOINHERIT=fail-closed, "
        f"RLS=(oven_orders={oven_orders}, cross_tenant_leak=0), "
        f"SEED_GUARD=(prod_dev_rc={rc_prod_dev}, disallow_dev_rc={rc_disallow_dev}, prod_bootstrap_rc={rc_prod_bootstrap})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
