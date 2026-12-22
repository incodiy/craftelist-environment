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
    $required += @("APP_ENV", "ALLOW_DEV_SEED", "SEED_DEMO_PASSWORD")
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
    "craftelist-rust-dev",
    "sh", "-c",
    "export PATH=/usr/local/cargo/bin:`$PATH && cd /workspace/craftelist-backend-api && cargo run --locked --bin craftelist-seed -- --mode $Mode"
)

& docker @cmdArgs
if ($LASTEXITCODE -ne 0) {
    throw "craftelist-seed exited with code $LASTEXITCODE"
}
