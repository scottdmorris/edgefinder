# Starts Ball Knowledge so a phone can open it: over Tailscale (from anywhere) or the same Wi-Fi.
# Same as start_app.ps1, but listens on every network interface instead of localhost only.
# The app has no login, so only use this on a private network (Tailscale or home Wi-Fi).
param([int]$Port = 8000, [switch]$SkipBuild)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$pythonPath = Join-Path $projectRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonPath)) {
    throw 'Create .venv and install requirements.txt first; see README.md.'
}

if (-not $SkipBuild) {
    Push-Location (Join-Path $projectRoot 'web')
    try {
        if (-not (Test-Path -LiteralPath 'node_modules')) {
            & npm.cmd ci
            if ($LASTEXITCODE -ne 0) { throw 'Front-end dependency installation failed.' }
        }
        & npm.cmd run build
        if ($LASTEXITCODE -ne 0) { throw 'Front-end build failed.' }
    } finally {
        Pop-Location
    }
}

# Keep the PC awake while plugged in, so the app and the snapshot jobs keep running.
powercfg /change standby-timeout-ac 0 | Out-Null

$tsIp = $null
$tailscale = Get-Command tailscale -ErrorAction SilentlyContinue
if ($tailscale) { $tsIp = (& tailscale ip -4 2>$null | Select-Object -First 1) }
if ($tsIp) { Write-Host "On your phone (Tailscale on):  http://${tsIp}:$Port" }
else { Write-Host 'Tailscale not found: install it for access away from home (see README).' }
$lan = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -like '192.168.*' -or $_.IPAddress -like '10.*' } |
    Select-Object -First 1
if ($lan) { Write-Host "On your phone (same Wi-Fi):    http://$($lan.IPAddress):$Port" }

& $pythonPath -m uvicorn edgefinder.api.app:app --app-dir (Join-Path $projectRoot 'src') --host 0.0.0.0 --port $Port
