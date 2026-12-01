<#
.SYNOPSIS
    Create and populate the backend virtual environment for Crypto Intelligence HQ.

.DESCRIPTION
    Reproducible backend setup on Windows. This script is the supported way to
    install backend dependencies -- a bare `pip install -r requirements.txt` is
    NOT sufficient, because SQLAlchemy must be installed without its Cython
    extensions on this machine (see docs/DECISIONS.md ADR-005).

    The script is idempotent and safe to re-run. It never prints secrets and
    never reads .env.

.PARAMETER Dev
    Also install development and test dependencies (pytest, ruff, mypy, ...).
    Default: on. Use -Dev:$false for a runtime-only install.

.PARAMETER Recreate
    Delete and rebuild the virtual environment from scratch.

.EXAMPLE
    .\scripts\setup_backend.ps1
    .\scripts\setup_backend.ps1 -Recreate
#>
[CmdletBinding()]
param(
    [switch]$Dev = $true,
    [switch]$Recreate
)

$ErrorActionPreference = 'Stop'

# Resolve the repository root from this script's location.
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$VenvPath = Join-Path $RepoRoot '.venv'
$VenvPython = Join-Path $VenvPath 'Scripts\python.exe'

# Pinned interpreter -- see docs/DECISIONS.md ADR-001.
$RequiredPython = '3.12'

# SQLAlchemy must be built without Cython extensions -- see ADR-005.
$SqlAlchemyVersion = '2.1.9'

function Write-Step { param([string]$Message) Write-Host "`n==> $Message" -ForegroundColor Cyan }
function Write-Ok   { param([string]$Message) Write-Host "    [ok] $Message" -ForegroundColor Green }
function Write-Warn { param([string]$Message) Write-Host "    [!!] $Message" -ForegroundColor Yellow }

Write-Step "Crypto Intelligence HQ -- backend setup"
Write-Host "    repository: $RepoRoot"

# --- 1. Locate the pinned interpreter --------------------------------------
Write-Step "Locating Python $RequiredPython"
$launcher = Get-Command 'py' -ErrorAction SilentlyContinue
if (-not $launcher) {
    throw "The Python launcher 'py' was not found. Install Python $RequiredPython from python.org."
}
# NOTE: `py -0p` returns an ARRAY of lines. Applied to an array, PowerShell's
# -match/-notmatch operators FILTER (returning matching/non-matching elements)
# instead of returning a boolean, and a non-empty array is truthy. Collapsing
# to a single string first is what makes this a real boolean test.
$available = (& py -0p 2>&1 | Out-String)
if ($available -notmatch [regex]::Escape("-V:$RequiredPython")) {
    throw "Python $RequiredPython is required (ADR-001) but was not found. Installed:`n$available"
}
Write-Ok "Python $RequiredPython is available"

# --- 2. Create the virtual environment -------------------------------------
if ($Recreate -and (Test-Path $VenvPath)) {
    Write-Step "Removing existing virtual environment (-Recreate)"
    Remove-Item -LiteralPath $VenvPath -Recurse -Force
    Write-Ok "removed"
}

if (-not (Test-Path $VenvPython)) {
    Write-Step "Creating virtual environment at .venv"
    & py "-$RequiredPython" -m venv $VenvPath
    if ($LASTEXITCODE -ne 0) { throw "venv creation failed with exit code $LASTEXITCODE" }
    Write-Ok "created"
} else {
    Write-Step "Reusing existing virtual environment at .venv"
    Write-Ok (& $VenvPython --version)
}

# --- 3. Upgrade pip ---------------------------------------------------------
Write-Step "Upgrading pip"
& $VenvPython -m pip install --upgrade pip --quiet
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed with exit code $LASTEXITCODE" }
Write-Ok (& $VenvPython -m pip --version)

# --- 4. Install dependencies -----------------------------------------------
$requirements = if ($Dev) { 'backend\requirements-dev.txt' } else { 'backend\requirements.txt' }
Write-Step "Installing $requirements"
& $VenvPython -m pip install -r (Join-Path $RepoRoot $requirements)
if ($LASTEXITCODE -ne 0) { throw "dependency install failed with exit code $LASTEXITCODE" }
Write-Ok "dependencies installed"

# --- 5. Rebuild SQLAlchemy without Cython extensions (ADR-005) -------------
# Windows Smart App Control blocks SQLAlchemy's unsigned compiled .pyd files
# on this machine, which makes `import sqlalchemy` fail unpredictably. The
# pure-Python build is functionally identical and fully supported upstream.
Write-Step "Rebuilding SQLAlchemy without Cython extensions (ADR-005)"
$env:DISABLE_SQLALCHEMY_CEXT = '1'
try {
    & $VenvPython -m pip install --force-reinstall --no-deps --no-binary SQLAlchemy `
        "SQLAlchemy==$SqlAlchemyVersion"
    if ($LASTEXITCODE -ne 0) { throw "SQLAlchemy pure-Python install failed with exit code $LASTEXITCODE" }
} finally {
    Remove-Item Env:\DISABLE_SQLALCHEMY_CEXT -ErrorAction SilentlyContinue
}

$remaining = Get-ChildItem -LiteralPath (Join-Path $VenvPath 'Lib\site-packages\sqlalchemy') `
    -Recurse -Filter *.pyd -ErrorAction SilentlyContinue
if ($remaining) {
    Write-Warn "compiled SQLAlchemy modules are still present; imports may be blocked:"
    $remaining | ForEach-Object { Write-Warn "  $($_.Name)" }
} else {
    Write-Ok "SQLAlchemy is pure-Python (no .pyd files)"
}

# --- 6. Verify --------------------------------------------------------------
Write-Step "Verifying the environment"
& $VenvPython (Join-Path $RepoRoot 'scripts\verify_env.py')
$verifyExit = $LASTEXITCODE

Write-Host ""
if ($verifyExit -eq 0) {
    Write-Host "Backend setup complete." -ForegroundColor Green
    Write-Host "Next: copy .env.example to .env and fill in local values (see README.md)."
} else {
    Write-Host "Backend setup finished, but verification reported failures (exit $verifyExit)." -ForegroundColor Red
    Write-Host "If a failure mentions 'Application Control policy', re-run this script once (ADR-005)."
}

exit $verifyExit
