$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$deps = Join-Path $repo 'deps'
New-Item -ItemType Directory -Force $deps | Out-Null
$archive = Join-Path $deps 'Interception-v1.0.1.zip'
Invoke-WebRequest 'https://github.com/oblitum/Interception/releases/download/v1.0.1/Interception.zip' -OutFile $archive
$expected = 'AD038963D6413055765128B0B931F6E765147C9916DBA79E65D872B261F9AF10'
if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $expected) {
    throw 'Interception archive hash mismatch; extraction cancelled.'
}
Expand-Archive -LiteralPath $archive -DestinationPath $deps -Force
Write-Host 'Downloaded and verified. No driver was installed. See docs/setup.md.'
