# Final publish hygiene scan (Windows PowerShell).
# Exit 1 if high-confidence secret patterns appear outside allowlisted dry-run placeholders.
$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$fail = $false
$patterns = @(
  @{ Name = "OpenAI-like sk- key"; Regex = 'sk-[A-Za-z0-9]{20,}' },
  @{ Name = "AWS access key id"; Regex = 'AKIA[0-9A-Z]{16}' },
  @{ Name = "Private key block"; Regex = '-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----' }
)

$paths = @(
  "src", "gui-maya/src", "tests", "mcp-servers", "docs", "scripts", ".github",
  ".env.example", "mcp-servers/maya-papers/.env.example", "README.md", "CHANGELOG.md",
  "LICENSE", "render.yaml", "Dockerfile", "requirements.txt", "pyproject.toml"
)

if (-not (Get-Command rg -ErrorAction SilentlyContinue)) {
  Write-Host "FAIL: ripgrep (rg) is required for this scan and was not found"
  exit 1
}

Write-Host "==> Scanning for committed secrets"
foreach ($p in $patterns) {
  $args = @(
    "-n", "--hidden",
    "-g", "!.git",
    "-g", "!.venv",
    "-g", "!gui-maya/node_modules",
    "-g", "!gui-maya/dist",
    "-g", "!**/package-lock.json",
    "-g", "!**/*.png",
    "-g", "!**/*.jpg",
    "-e", $p.Regex
  ) + $paths
  $hits = & rg @args 2>$null
  if ($LASTEXITCODE -eq 0 -and $hits) {
    Write-Host "FAIL: $($p.Name)"
    $hits | Select-Object -First 20 | ForEach-Object { Write-Host $_ }
    $fail = $true
  } else {
    Write-Host "OK: $($p.Name)"
  }
}

Write-Host "==> Checking for local .env / settings files that must not be committed"
$forbidden = @()
$forbidden += @(Get-ChildItem -Recurse -Force -Filter ".env" -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notmatch '\\.venv\\|node_modules' })
if (Test-Path "data") {
  $forbidden += @(Get-ChildItem -Path "data" -Filter "*_settings.json" -ErrorAction SilentlyContinue)
}
if ($forbidden.Count -gt 0) {
  Write-Host "FAIL: found local secret/runtime files:"
  $forbidden | ForEach-Object { Write-Host $_.FullName }
  $fail = $true
} else {
  Write-Host "OK: no local .env or data/*_settings.json"
}

if ($fail) { exit 1 }
Write-Host "==> Secret scan OK"
