$ErrorActionPreference = 'Stop'
$repo = Split-Path $PSScriptRoot -Parent
$desktop = [Environment]::GetFolderPath('Desktop')
$path = Join-Path $desktop 'Tom Input Hub.lnk'
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($path)
$shortcut.TargetPath = Join-Path $repo '.venv/Scripts/pythonw.exe'
$shortcut.Arguments = '"' + (Join-Path $repo 'src/app.py') + '"'
$shortcut.WorkingDirectory = $repo
$shortcut.Description = 'Tom Input Hub'
$icon = Join-Path $repo 'assets/app.ico'
if (Test-Path -LiteralPath $icon) { $shortcut.IconLocation = $icon }
$shortcut.Save()
Write-Output $path
