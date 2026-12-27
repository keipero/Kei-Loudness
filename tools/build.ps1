# Builds dist\Kei-Loudness-<version>-windows-x64.zip
param([string]$Version = "0.1.1")
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$py = "$root\.venv\Scripts\python.exe"
$app = "$root\dist\Kei-Loudness"

& $py -m PyInstaller --noconfirm --log-level WARN --windowed --name Kei-Loudness `
    --distpath "$root\dist" --workpath "$root\build" --specpath "$root\build" --paths $root `
    --exclude-module tkinter --exclude-module pytest --exclude-module PySide6.QtNetwork `
    "$root\tools\launch.py"
if ($LASTEXITCODE) { throw "PyInstaller failed" }

& $py "$root\tools\collect_licenses.py" "$app\licenses"
if ($LASTEXITCODE) { throw "Collecting licenses failed" }
Copy-Item "$root\README.md", "$root\LICENSE" $app
Compress-Archive -Path $app -DestinationPath "$root\dist\Kei-Loudness-$Version-windows-x64.zip" -Force
