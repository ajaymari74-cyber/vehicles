# Starts local Django Daphne ASGI backend (connected to MySQL via backend/.env)
# and launches Flutter against mobile/.env.local.json
param(
    [switch]$BuildApk
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path

Write-Host "1. Checking local MySQL + Django backend on port 8000..." -ForegroundColor Cyan
$portOpen = Get-NetTCPConnection -LocalPort 8000 -ErrorAction SilentlyContinue
if (-not $portOpen) {
    Write-Host "Starting Daphne ASGI server..." -ForegroundColor Yellow
    Start-Process -FilePath "$root\backend\.venv\Scripts\python.exe" `
        -ArgumentList "-u", "-m", "daphne", "-b", "0.0.0.0", "-p", "8000", "config.asgi:application" `
        -WorkingDirectory "$root\backend" `
        -Environment @{ DJANGO_SETTINGS_MODULE = "config.settings.local" }
    Start-Sleep -Seconds 4
}

Set-Location "$root\mobile"
if ($BuildApk) {
    Write-Host "2. Building local test APK using mobile\.env.local.json..." -ForegroundColor Cyan
    flutter build apk --release --dart-define-from-file=.env.local.json
} else {
    Write-Host "2. Launching Flutter app using mobile\.env.local.json..." -ForegroundColor Cyan
    flutter run --dart-define-from-file=.env.local.json
}
