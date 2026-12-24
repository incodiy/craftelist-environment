#!/usr/bin/env bash
# Craftelist Wave 1 Zero-Downtime Rolling Restart Runbook (INFRA.md §2)
set -euo pipefail

COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.prod.yml}"
ENV_FILE="${ENV_FILE:-.env.prod}"

if [ ! -f "${ENV_FILE}" ]; then
  echo "[rolling-restart] ERROR: env file not found: ${ENV_FILE}" >&2
  exit 1
fi

wait_healthy() {
  local container="$1"
  local attempts=30
  for ((i = 1; i <= attempts; i++)); do
    local status
    status="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' "${container}" 2>/dev/null || true)"
    if [ "${status}" = "healthy" ] || [ "${status}" = "running" ]; then
      echo "[rolling-restart] ${container} is ${status}"
      return 0
    fi
    sleep 2
  done
  echo "[rolling-restart] ERROR: ${container} failed healthcheck within timeout" >&2
  return 1
}

echo "[rolling-restart] Step 1/4: Triggering pre-deploy pg_dump + SHA-256 verification"
docker exec craftelist-backup-sidecar /scripts/backup_pg_dump.sh

echo "[rolling-restart] Step 2/4: Restarting craftelist-api-a and waiting for readiness"
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" up -d --no-deps --build craftelist-api-a
wait_healthy "craftelist-api-a"

echo "[rolling-restart] Step 3/4: Restarting craftelist-api-b and waiting for readiness"
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" up -d --no-deps --build craftelist-api-b
wait_healthy "craftelist-api-b"

echo "[rolling-restart] Step 4/4: Restarting craftelist-worker and web frontends"
docker compose -f "${COMPOSE_FILE}" --env-file "${ENV_FILE}" up -d --no-deps --build \
  craftelist-worker platform-admin tenant-admin frontpage

echo "[rolling-restart] Wave 1 rolling restart completed cleanly"
