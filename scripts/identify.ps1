param([int]$Seconds = 60)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$python = Join-Path $repo '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/setup-desktop.ps1 first.' }
& $python (Join-Path $repo 'src/identify.py') --seconds $Seconds
exit $LASTEXITCODE
