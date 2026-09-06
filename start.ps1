# MAYA launcher (Windows PowerShell)
# Usage:  .\start.ps1
$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot

$envFile = Join-Path $PSScriptRoot ".env"
if (-not (Test-Path $envFile)) {
    $example = Join-Path $PSScriptRoot ".env.example"
    if (Test-Path $example) {
        Copy-Item $example $envFile
        Write-Host "Created .env from .env.example — add your LLM and Unpaywall email, then run start.ps1 again."
        exit 1
    }
    Write-Host "Missing .env — copy .env.example to .env and configure it first."
    exit 1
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
Write-Host "Starting MAYA on http://0.0.0.0:$port ..."
& $py -m uvicorn maya.conductor.api.server:app --host 0.0.0.0 --port $port
