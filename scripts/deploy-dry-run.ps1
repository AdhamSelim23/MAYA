# Deploy dry-run: public-mode smoke test against a local uvicorn process.
# Does not require Docker. Exit non-zero on failure.
$ErrorActionPreference = "Stop"

$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$Port = if ($env:PORT) { $env:PORT } else { "18002" }
$Base = "http://127.0.0.1:$Port"
$Code = "dry-run-access-code"
$Secret = "dry-run-auth-secret-not-for-production-use"

$Python = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $Python)) {
  $Python = "py"
  $PythonArgs = @("-3.11")
} else {
  $PythonArgs = @()
}

Write-Host "==> Checking publish bundle layout"
@(
  "Dockerfile",
  "render.yaml",
  "gui-maya\dist\index.html"
) | ForEach-Object {
  if (-not (Test-Path $_)) { throw "Missing required path: $_" }
}

Write-Host "==> Starting API on port $Port"
$env:MAYA_MEMORY_ENABLED = "0"
$env:MAYA_TEAM2_ENABLED = "1"
$env:MAYA_RATE_LIMIT_ENABLED = "0"
$env:MAYA_SITE_ACCESS_CODE = $Code
$env:MAYA_SITE_AUTH_SECRET = $Secret
$env:MAYA_MCP_COMMAND = "python -m maya_papers_mcp"
$env:PYTHONUNBUFFERED = "1"

$proc = Start-Process -FilePath $Python -ArgumentList ($PythonArgs + @(
  "-m", "uvicorn", "maya.conductor.api.server:app",
  "--host", "127.0.0.1", "--port", $Port
)) -PassThru -WindowStyle Hidden -RedirectStandardOutput "$env:TEMP\maya-dry-run-out.log" -RedirectStandardError "$env:TEMP\maya-dry-run-err.log"

function Stop-DryRun {
  if ($proc -and -not $proc.HasExited) {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
  }
}
Register-EngineEvent PowerShell.Exiting -Action { Stop-DryRun } | Out-Null

try {
  $ready = $false
  for ($i = 0; $i -lt 40; $i++) {
    try {
      $h = Invoke-RestMethod -Uri "$Base/api/health" -TimeoutSec 2
      if ($h.status -eq "ok") { $ready = $true; break }
    } catch {
      Start-Sleep -Milliseconds 250
    }
  }
  if (-not $ready) {
    Get-Content "$env:TEMP\maya-dry-run-err.log" -ErrorAction SilentlyContinue | Select-Object -Last 40
    throw "API did not become healthy on $Base"
  }

  Write-Host "==> Health (public)"
  $health = Invoke-RestMethod -Uri "$Base/api/health"
  if ($health.status -ne "ok") { throw "Unexpected health payload" }

  Write-Host "==> Auth required on readiness"
  try {
    Invoke-WebRequest -Uri "$Base/api/conductor/readiness" -UseBasicParsing | Out-Null
    throw "Expected 401 without cookie"
  } catch {
    $resp = $_.Exception.Response
    if (-not $resp -or [int]$resp.StatusCode -ne 401) {
      throw "Expected HTTP 401 for readiness without auth, got: $_"
    }
  }

  Write-Host "==> Login + cookie unlock"
  $login = Invoke-WebRequest -Uri "$Base/api/auth/login" -Method POST -ContentType "application/json" `
    -Body (@{ access_code = $Code } | ConvertTo-Json) -SessionVariable session -UseBasicParsing
  $loginBody = $login.Content | ConvertFrom-Json
  if (-not $loginBody.authenticated) { throw "Login did not authenticate" }

  $readyBody = Invoke-RestMethod -Uri "$Base/api/conductor/readiness" -WebSession $session
  if (-not $readyBody.client_credentials_only) {
    throw "Expected client_credentials_only in public mode"
  }

  Write-Host "==> Dry-run OK"
}
finally {
  Stop-DryRun
}
