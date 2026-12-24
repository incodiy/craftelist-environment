#!/usr/bin/env bash
# Craftelist Nightly PostgreSQL 16 Backup + SHA-256 Verification (INFRA.md §2)
set -euo pipefail

: "${PGHOST:?PGHOST is required}"
: "${PGUSER:?PGUSER is required}"
: "${PGDATABASE:?PGDATABASE is required}"

BACKUP_DIR="${BACKUP_DIR:-/backups}"
RETENTION_DAYS="${BACKUP_RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP_FILE="${BACKUP_DIR}/craftelist_${PGDATABASE}_${STAMP}.dump"
SHA_FILE="${DUMP_FILE}.sha256"

mkdir -p "${BACKUP_DIR}"

echo "[backup] Starting pg_dump --format=custom for database=${PGDATABASE} at ${STAMP}"
pg_dump --format=custom --no-owner --no-privileges --file="${DUMP_FILE}" "${PGDATABASE}"

if [ ! -s "${DUMP_FILE}" ]; then
  echo "[backup] ERROR: dump file is empty: ${DUMP_FILE}" >&2
  exit 1
fi

sha256sum "${DUMP_FILE}" > "${SHA_FILE}"
sha256sum --check --status "${SHA_FILE}"
echo "[backup] SHA-256 verified: $(cat "${SHA_FILE}")"

find "${BACKUP_DIR}" -maxdepth 1 -type f -name "craftelist_*.dump*" -mtime +"${RETENTION_DAYS}" -delete

echo "[backup] Completed successfully"
