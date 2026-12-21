[CmdletBinding()]
param([switch]$Doctor)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..\..')).Path
$apps = 'mcp-host', 'mcp-gateway', 'mcp-server', 'mocks'

function Invoke-FraudUv {
    & uv --offline --no-python-downloads @args
    if ($LASTEXITCODE -ne 0) {
        throw "uv finalizó con código $LASTEXITCODE en $args"
    }
}

Push-Location -LiteralPath $root
try {
    foreach ($app in $apps) {
        Invoke-FraudUv lock --project $app --check --quiet
        if ($Doctor) {
            Invoke-FraudUv sync --project $app --locked --check --quiet
        }
        else {
            Invoke-FraudUv sync --project $app --locked --quiet
        }
        Write-Output "$app listo"
    }
    if ($Doctor) { return }

    foreach ($app in $apps) {
        if ($app -eq 'mocks') {
            Invoke-FraudUv run --project $app --frozen python -c 'import fastapi, uvicorn, jwt, cryptography'
        }
        else {
            Invoke-FraudUv run --project $app --frozen python -m pytest -q "$app/tests/config"
        }
    }
    Invoke-FraudUv run --project mcp-host --frozen python -m pytest -q -c mcp-host/pyproject.toml tests/contracts
    Invoke-FraudUv run --project mcp-host --frozen python tests/contracts/check_profiles.py
}
finally {
    Pop-Location
}
