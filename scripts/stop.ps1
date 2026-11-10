$repo = Split-Path $PSScriptRoot -Parent
New-Item -ItemType Directory -Force (Join-Path $repo 'runtime') | Out-Null
Set-Content -LiteralPath (Join-Path $repo 'runtime/STOP') -Value 'stop'
