param([switch]$Background)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$python = Join-Path $repo '.venv/Scripts/pythonw.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Run scripts/setup-desktop.ps1 first.' }
$appPath = Join-Path $repo 'src/app.py'
$launchArgs = @('"' + $appPath + '"')
if ($Background) { $launchArgs += '--background' }
Start-Process -FilePath $python -ArgumentList $launchArgs -WorkingDirectory $repo -WindowStyle Hidden
