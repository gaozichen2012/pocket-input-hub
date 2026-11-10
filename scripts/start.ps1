param([switch]$DryRun, [int]$Seconds = 28800)
$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$stopFile = Join-Path $repo 'runtime/STOP'
if (Test-Path -LiteralPath $stopFile) { Remove-Item -LiteralPath $stopFile }
$mapperArgs = @((Join-Path $repo 'src/lp878_mapper.py'), '--seconds', $Seconds)
if (-not $DryRun) { $mapperArgs += '--live' }
& python @mapperArgs
exit $LASTEXITCODE
