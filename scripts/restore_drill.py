#!/usr/bin/env python3
"""
Craftelist Task 5h (INFRA-W1): 1x Staging Restore Drill (pg_dump + SHA-256 + pg_restore).

Executes a live backup-and-restore verification against the running PostgreSQL 16
container (`craftelist-postgres-dev`):
  1. Dumps the active database with `pg_dump --format=custom`.
  2. Computes and verifies the SHA-256 digest and `PGDMP` magic header.
  3. Restores into an isolated temporary database (`craftelist_restore_drill`).
  4. Verifies all 60 public base tables and exact row-count parity on key tables.
  5. Drops the temporary database and removes temporary artifacts cleanly.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ENV_ROOT = Path(__file__).resolve().parent.parent
CONTAINER = os.getenv("POSTGRES_CONTAINER", "craftelist-postgres-dev")
DRILL_DB = "craftelist_restore_drill"
DUMP_IN_CONTAINER = "/tmp/craftelist_w1_restore_drill.dump"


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


def docker_exec(args: list[str], check: bool = True) -> subprocess.CompletedProcess[bytes]:
    cmd = ["docker", "exec", CONTAINER, *args]
    proc = subprocess.run(cmd, capture_output=True, check=False)
    if check and proc.returncode != 0:
        err = proc.stderr.decode("utf-8", errors="replace").strip()
        raise RuntimeError(f"Command failed ({' '.join(args)}): {err}")
    return proc


def psql_scalar(pg_user: str, db_name: str, sql: str) -> str:
    proc = docker_exec(
        ["psql", "-q", "-At", "-v", "ON_ERROR_STOP=1", "-U", pg_user, "-d", db_name, "-c", sql]
    )
    return proc.stdout.decode("utf-8").strip()


def run_drill() -> int:
    env_map = read_env_map(ENV_ROOT / ".env")
    pg_user = os.getenv("POSTGRES_USER") or env_map.get("POSTGRES_USER", "craftelist_migrator")
    pg_db = os.getenv("POSTGRES_DB") or env_map.get("POSTGRES_DB", "craftelist_dev")

    try:
        docker_exec(
            [
                "pg_dump",
                "--format=custom",
                "--no-owner",
                "--no-privileges",
                "-U",
                pg_user,
                "-f",
                DUMP_IN_CONTAINER,
                pg_db,
            ]
        )

        cat_proc = docker_exec(["cat", DUMP_IN_CONTAINER])
        dump_bytes = cat_proc.stdout
        if len(dump_bytes) < 32 or not dump_bytes.startswith(b"PGDMP"):
            raise RuntimeError("Invalid pg_dump custom archive header (expected PGDMP)")
        sha256_before = hashlib.sha256(dump_bytes).hexdigest()

        in_container_sha = (
            docker_exec(["sha256sum", DUMP_IN_CONTAINER])
            .stdout.decode("utf-8")
            .split()[0]
            .strip()
        )
        if sha256_before != in_container_sha:
            raise RuntimeError(
                f"SHA-256 mismatch: host={sha256_before} container={in_container_sha}"
            )

        psql_scalar(pg_user, "postgres", f"DROP DATABASE IF EXISTS {DRILL_DB};")
        psql_scalar(pg_user, "postgres", f"CREATE DATABASE {DRILL_DB};")

        docker_exec(
            [
                "pg_restore",
                "--no-owner",
                "--no-privileges",
                "--exit-on-error",
                "-U",
                pg_user,
                "-d",
                DRILL_DB,
                DUMP_IN_CONTAINER,
            ]
        )

        table_count = int(
            psql_scalar(
                pg_user,
                DRILL_DB,
                "SELECT COUNT(*) FROM information_schema.tables "
                "WHERE table_schema = 'public' AND table_type = 'BASE TABLE';",
            )
        )
        if table_count != 60:
            raise RuntimeError(f"Expected 60 restored tables, got {table_count}")

        parity_tables = ["tenants", "users", "products", "orders", "cash_ledger_entries"]
        parity_report: list[str] = []
        for tbl in parity_tables:
            src_cnt = int(psql_scalar(pg_user, pg_db, f"SELECT COUNT(*) FROM {tbl};"))
            dst_cnt = int(psql_scalar(pg_user, DRILL_DB, f"SELECT COUNT(*) FROM {tbl};"))
            if src_cnt != dst_cnt:
                raise RuntimeError(f"Row count mismatch on {tbl}: src={src_cnt} restored={dst_cnt}")
            parity_report.append(f"{tbl}={dst_cnt}")

        print(
            f"[PASS] RESTORE DRILL OK — size={len(dump_bytes)}B sha256={sha256_before[:16]}... "
            f"tables={table_count}/60 parity=({', '.join(parity_report)})"
        )
        return 0
    finally:
        docker_exec(
            ["psql", "-q", "-U", pg_user, "-d", "postgres", "-c", f"DROP DATABASE IF EXISTS {DRILL_DB};"],
            check=False,
        )
        docker_exec(["rm", "-f", DUMP_IN_CONTAINER], check=False)


if __name__ == "__main__":
    sys.exit(run_drill())
