#!/usr/bin/env bash
set -euo pipefail

# Idempotent MinIO bucket initializer for Craftelist local dev.
# Creates 2 buckets:
#   - craftelist-public-media  (public-read + CORS PUT/GET)
#   - craftelist-private-assets (private + CORS PUT/GET)

MINIO_ENDPOINT="${MINIO_ENDPOINT:-http://minio:9000}"
MINIO_ROOT_USER="${MINIO_ROOT_USER:?MINIO_ROOT_USER is required}"
MINIO_ROOT_PASSWORD="${MINIO_ROOT_PASSWORD:?MINIO_ROOT_PASSWORD is required}"
S3_PUBLIC_MEDIA_BUCKET="${S3_PUBLIC_MEDIA_BUCKET:-craftelist-public-media}"
S3_PRIVATE_BUCKET="${S3_PRIVATE_BUCKET:-craftelist-private-assets}"
CORS_ALLOW_ORIGINS="${CORS_ALLOW_ORIGINS:-${CORS_ALLOW_ORIGIN:-http://localhost:3000}}"

echo "Waiting for MinIO at ${MINIO_ENDPOINT}..."
mc alias set local "${MINIO_ENDPOINT}" "${MINIO_ROOT_USER}" "${MINIO_ROOT_PASSWORD}"

mc mb --ignore-existing "local/${S3_PUBLIC_MEDIA_BUCKET}"
mc mb --ignore-existing "local/${S3_PRIVATE_BUCKET}"

# Public media bucket allows anonymous GET only (immutable UUID object keys).
mc anonymous set download "local/${S3_PUBLIC_MEDIA_BUCKET}"

# Private assets bucket denies all anonymous access (served strictly via signed URLs).
mc anonymous set none "local/${S3_PRIVATE_BUCKET}"

ORIGINS_JSON="$(printf '%s' "${CORS_ALLOW_ORIGINS}" | awk -F',' '{for(i=1;i<=NF;i++){gsub(/^[ \t]+|[ \t]+$/,"",$i); if($i!="") printf "%s\"%s\"", (c++?",":""), $i}}')"

CORS_FILE="$(mktemp)"
trap 'rm -f "${CORS_FILE}"' EXIT
cat > "${CORS_FILE}" <<EOF
{
  "CORSRules": [
    {
      "AllowedOrigins": [${ORIGINS_JSON}],
      "AllowedMethods": ["PUT", "GET", "HEAD"],
      "AllowedHeaders": ["*"],
      "MaxAgeSeconds": 300
    }
  ]
}
EOF

mc cors set "local/${S3_PUBLIC_MEDIA_BUCKET}" "${CORS_FILE}" || true
mc cors set "local/${S3_PRIVATE_BUCKET}" "${CORS_FILE}" || true

echo "MinIO buckets initialized: ${S3_PUBLIC_MEDIA_BUCKET} (public-read), ${S3_PRIVATE_BUCKET} (private)."
