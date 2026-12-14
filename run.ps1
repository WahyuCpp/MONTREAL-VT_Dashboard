# ============================================================
# MONTREAL-VT  —  Run Script
# Automatically creates the environment and installs pyproject.toml dependencies.
# Usage: .\run.ps1
# ============================================================

$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$venvPython = Join-Path $projectDir ".venv\Scripts\python.exe"
$venvCommand = Join-Path $projectDir ".venv\Scripts\montreal-vt.exe"

if (-not (Test-Path $venvPython)) {
    Write-Host "Creating Python 3.12 virtual environment (.venv)..." -ForegroundColor Cyan
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3.12 -m venv (Join-Path $projectDir ".venv")
    } else {
        & python -m venv (Join-Path $projectDir ".venv")
    }

    if (-not (Test-Path $venvPython)) {
        Write-Error "Could not create the virtual environment. Install Python 3.12 and try again."
        Exit 1
    }
}

Write-Host "Ensuring dependencies are installed..." -ForegroundColor Cyan
& $venvPython -m pip install --upgrade pip
& $venvPython -m pip install --editable $projectDir

if (-not (Test-Path (Join-Path $projectDir ".env"))) {
    Copy-Item (Join-Path $projectDir ".env.example") (Join-Path $projectDir ".env")
    Write-Host ".env created from .env.example." -ForegroundColor Yellow
}

Write-Host "Initialising database..." -ForegroundColor Cyan
& $venvPython -m src.database.init_database

Write-Host ""
Write-Host "  MONTREAL-VT Motor Condition Monitoring" -ForegroundColor Cyan
Write-Host "  =======================================" -ForegroundColor Cyan
Write-Host "  URL : http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "  Stop: Ctrl+C" -ForegroundColor Yellow
Write-Host ""

Push-Location $projectDir
try {
    & $venvCommand
} finally {
    Pop-Location
}

