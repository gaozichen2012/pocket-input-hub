$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
Push-Location $repo
try {
    if (-not (Test-Path .venv/Scripts/python.exe)) {
        python -m venv .venv
        if ($LASTEXITCODE -ne 0) { throw 'Failed to create Python environment.' }
    }
    & .venv/Scripts/python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Failed to install desktop dependencies.' }
} finally { Pop-Location }
Write-Host 'Desktop dependencies ready. Start scripts/desktop.ps1; configure-startup.ps1 enables logon startup.'
