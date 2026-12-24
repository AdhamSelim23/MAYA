# MAYA launcher (Windows PowerShell)
# Usage:  .\start.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
    $example = Join-Path $PSScriptRoot ".env.example"
    if (-not (Test-Path $example)) {
        Write-Host "Missing .env and .env.example - download MAYA again, or create .env yourself."
        exit 1
    }
    Copy-Item $example $envFile
    Write-Host "Created .env with the default settings. Add your keys in the app."
}

$venv = Join-Path $PSScriptRoot ".venv"
$py = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path $py)) {
    Write-Host "Creating virtual environment (.venv)..."
    python -m venv $venv
    & $py -m pip install --upgrade pip
    & $py -m pip install -r requirements.txt
    & $py -m pip install -e . --no-deps
    & $py -m pip install -e ./mcp-servers/maya-papers --no-deps
}

$port = if ($env:PORT) { $env:PORT } else { "8002" }
# This computer only. To share on your network, set HOST=0.0.0.0 and an access code
# (MAYA_SITE_ACCESS_CODE in .env); MAYA refuses to start without one.
$bindHost = if ($env:HOST) { $env:HOST } else { "127.0.0.1" }
Write-Host "Starting MAYA on http://${bindHost}:$port ..."
& $py -m uvicorn maya.conductor.api.server:app --host $bindHost --port $port
