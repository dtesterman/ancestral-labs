# .agent/init.ps1
# CCAF Baseline Verification Script (Python)
# Version: 1.1.0
#
# PURPOSE
#   Verify that the project is in a healthy, testable state
#   before any feature work begins. Run at the start of every Coding Agent session.
#
# EXIT CODES
#   0  = Baseline healthy. Safe to select and implement features.
#   1  = Baseline broken. Fix the break and re-run before starting feature work.

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$scriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDir

Push-Location $projectRoot

try {

    # -------------------------------------------------------------------------
    # STEP 1: VERIFY VENV
    # -------------------------------------------------------------------------
    Write-Host ""
    Write-Host "=== CCAF [1/5]: Verifying virtual environment ===" -ForegroundColor Cyan

    $venvPython = Join-Path $projectRoot ".venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        Write-Host "FAILED: Virtual environment not found at .venv/" -ForegroundColor Red
        Write-Host "Run: python -m venv .venv"
        exit 1
    }

    $venvPip = Join-Path $projectRoot ".venv\Scripts\pip.exe"
    if (-not (Test-Path $venvPip)) {
        Write-Host "FAILED: pip not found in .venv/" -ForegroundColor Red
        exit 1
    }

    Write-Host "Virtual environment found." -ForegroundColor Green

    # -------------------------------------------------------------------------
    # STEP 2: INSTALL/VERIFY DEPENDENCIES
    # -------------------------------------------------------------------------
    Write-Host ""
    Write-Host "=== CCAF [2/5]: Installing/verifying dependencies ===" -ForegroundColor Cyan

    $ErrorActionPreference = "Continue"
    $pipOutput = & $venvPip install -e ".[dev]" --quiet 2>&1
    $pipExit = $LASTEXITCODE
    $ErrorActionPreference = "Stop"
    if ($pipExit -ne 0) {
        Write-Host "FAILED: Dependency installation failed." -ForegroundColor Red
        Write-Host $pipOutput
        exit 1
    }

    Write-Host "Dependencies verified." -ForegroundColor Green

    # -------------------------------------------------------------------------
    # STEP 3: LINT AND FORMAT CHECK
    # Verify code style is clean before running tests.
    # Requires ruff in [project.optional-dependencies] dev.
    # -------------------------------------------------------------------------
    Write-Host ""
    Write-Host "=== CCAF [3/5]: Checking lint and format ===" -ForegroundColor Cyan

    & $venvPython -m ruff check . 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: Lint violations found. Run 'ruff check --fix .' to auto-fix." -ForegroundColor Red
        exit 1
    }

    & $venvPython -m ruff format . --check 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: Format violations found. Run 'ruff format .' to fix." -ForegroundColor Red
        exit 1
    }

    Write-Host "Lint and format clean." -ForegroundColor Green

    # -------------------------------------------------------------------------
    # STEP 4: UNIT TESTS
    # -------------------------------------------------------------------------
    Write-Host ""
    Write-Host "=== CCAF [4/5]: Running pytest ===" -ForegroundColor Cyan

    & $venvPython -m pytest tests/ -v --tb=short 2>&1
    # Exit code 0 = all passed, 5 = no tests collected (acceptable during scaffold)
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne 5) {
        Write-Host "FAILED: Tests failed. Fix failing tests before feature work." -ForegroundColor Red
        exit 1
    }
    if ($LASTEXITCODE -eq 5) {
        Write-Host "No tests collected yet - acceptable during scaffold phase." -ForegroundColor Yellow
    }

    # -------------------------------------------------------------------------
    # STEP 5: SMOKE TEST
    # -------------------------------------------------------------------------
    Write-Host ""
    Write-Host "=== CCAF [5/5]: Running smoke test ===" -ForegroundColor Cyan

    $smokeOutput = & $venvPython -m ancestral_graph --help 2>&1

    if ($LASTEXITCODE -ne 0) {
        Write-Host "FAILED: Application exited non-zero during smoke test." -ForegroundColor Red
        Write-Host $smokeOutput
        exit 1
    }

    $expectedString = "genealogy"
    if (-not ($smokeOutput -match [regex]::Escape($expectedString))) {
        Write-Host "FAILED: Expected output not found in smoke test result." -ForegroundColor Red
        Write-Host "Expected to find: $expectedString"
        Write-Host "Actual output:"
        Write-Host $smokeOutput
        exit 1
    }

    # -------------------------------------------------------------------------
    # BASELINE HEALTHY
    # -------------------------------------------------------------------------
    Write-Host ""
    Write-Host "=== CCAF: Baseline healthy. Safe to start feature work. ===" -ForegroundColor Green
    Write-Host ""
    exit 0

} finally {
    Pop-Location
}
