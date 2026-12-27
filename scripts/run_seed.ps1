param(
    [ValidateSet("bootstrap", "dev")]
    [string]$Mode = "dev"
)

$ErrorActionPreference = "Stop"
$EnvFile = Join-Path $PSScriptRoot "..\.env"
if (-not (Test-Path $EnvFile)) {
    throw "Missing environment file: $EnvFile"
}

$EnvMap = @{}
Get-Content $EnvFile | ForEach-Object {
    $line = $_.Trim()
    if ($line -and -not $line.StartsWith("#") -and $line.Contains("=")) {
        $idx = $line.IndexOf("=")
        $key = $line.Substring(0, $idx).Trim()
        $val = $line.Substring($idx + 1).Trim()
        $EnvMap[$key] = $val
    }
}

$required = @("APP_ROUTER_DB_PASSWORD", "POSTGRES_DB", "SEED_SUPERADMIN_EMAIL", "SEED_SUPERADMIN_PASSWORD")
if ($Mode -eq "dev") {
    $required += @("APP_ENV", "ALLOW_DEV_SEED", "SEED_DEMO_PASSWORD", "DATA_ENCRYPTION_KEY_BASE64", "MINIO_ROOT_USER", "MINIO_ROOT_PASSWORD", "S3_PUBLIC_MEDIA_BUCKET", "S3_PRIVATE_BUCKET", "HOST_MINIO_API_PORT")
}
foreach ($k in $required) {
    if (-not $EnvMap.ContainsKey($k) -or [string]::IsNullOrWhiteSpace($EnvMap[$k])) {
        throw "Required variable missing in craftelist-environment/.env: $k"
    }
}

$dbUrl = "postgres://craftelist_app_router:$($EnvMap['APP_ROUTER_DB_PASSWORD'])@postgres:5432/$($EnvMap['POSTGRES_DB'])"
$cmdArgs = @(
    "exec",
    "-e", "DATABASE_URL=$dbUrl",
    "-e", "APP_ENV=$($EnvMap['APP_ENV'])",
    "-e", "ALLOW_DEV_SEED=$($EnvMap['ALLOW_DEV_SEED'])",
    "-e", "SEED_SUPERADMIN_EMAIL=$($EnvMap['SEED_SUPERADMIN_EMAIL'])",
    "-e", "SEED_SUPERADMIN_PASSWORD=$($EnvMap['SEED_SUPERADMIN_PASSWORD'])",
    "-e", "SEED_DEMO_PASSWORD=$($EnvMap['SEED_DEMO_PASSWORD'])",
    "-e", "DATA_ENCRYPTION_KEY_BASE64=$($EnvMap['DATA_ENCRYPTION_KEY_BASE64'])",
    "-e", "S3_ENDPOINT=$(if ($EnvMap.ContainsKey('S3_ENDPOINT')) { $EnvMap['S3_ENDPOINT'] } else { 'http://minio:9000' })",
    "-e", "S3_PUBLIC_ENDPOINT=$(if ($EnvMap.ContainsKey('S3_PUBLIC_ENDPOINT')) { $EnvMap['S3_PUBLIC_ENDPOINT'] } else { "http://localhost:$($EnvMap['HOST_MINIO_API_PORT'])" })",
    "-e", "S3_REGION=$(if ($EnvMap.ContainsKey('S3_REGION')) { $EnvMap['S3_REGION'] } else { 'us-east-1' })",
    "-e", "S3_ACCESS_KEY=$($EnvMap['MINIO_ROOT_USER'])",
    "-e", "S3_SECRET_KEY=$($EnvMap['MINIO_ROOT_PASSWORD'])",
    "-e", "S3_PUBLIC_MEDIA_BUCKET=$($EnvMap['S3_PUBLIC_MEDIA_BUCKET'])",
    "-e", "S3_PRIVATE_BUCKET=$($EnvMap['S3_PRIVATE_BUCKET'])"
)
if ($EnvMap.ContainsKey("SEED_HR_DEMO_PIN") -and -not [string]::IsNullOrWhiteSpace($EnvMap["SEED_HR_DEMO_PIN"])) {
    $cmdArgs += @("-e", "SEED_HR_DEMO_PIN=$($EnvMap['SEED_HR_DEMO_PIN'])")
}
$cmdArgs += @(
    "craftelist-rust-dev",
    "sh", "-c",
    "export PATH=/usr/local/cargo/bin:`$PATH && cd /workspace/craftelist-backend-api && cargo run --locked --bin craftelist-seed -- --mode $Mode"
)

& docker @cmdArgs
if ($LASTEXITCODE -ne 0) {
    throw "craftelist-seed exited with code $LASTEXITCODE"
}
