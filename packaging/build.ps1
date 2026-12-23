# Builds dist\Retlik-Setup-<version>.exe. Run it on 64-bit Windows, with Inno Setup 6 installed:
#   pwsh packaging/build.ps1
# The app gets a whole Python of its own instead of being frozen into one file, because plugins
# are .py files that people add, may need packages from pip, and can run in a second process.
param([string]$PythonVersion = "3.13.9")
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true

$root = Split-Path $PSScriptRoot
$build = Join-Path $root "build"
$stage = Join-Path $build "Retlik"
$python = Join-Path $stage "python"
if (Test-Path $build) { Remove-Item $build -Recurse -Force }
New-Item $stage -ItemType Directory | Out-Null

$brand = Get-Content (Join-Path $root "models/brand.py") -Raw
if ($brand -notmatch 'APP_VERSION = "(\d+\.\d+\.\d+)"') { throw "No APP_VERSION in models/brand.py" }
$version = $Matches[1]

# The full Python from python.org's NuGet package. It runs from any folder.
$zip = Join-Path $build "python.zip"
Invoke-WebRequest "https://www.nuget.org/api/v2/package/python/$PythonVersion" -OutFile $zip
Expand-Archive $zip (Join-Path $build "nuget")
Move-Item (Join-Path $build "nuget/tools") $python
$exe = Join-Path $python "python.exe"
& $exe -m pip --version
& $exe -m pip install --no-warn-script-location --disable-pip-version-check -r (Join-Path $root "requirements.txt")

# Windows doesn't always have the C++ runtime that some packages need
foreach ($dll in "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll", "vcruntime140.dll", "vcruntime140_1.dll") {
    Copy-Item (Join-Path $env:SystemRoot "System32/$dll") $python -Force
}

foreach ($item in "apps", "assets", "controllers", "models", "services", "views", "app.py", "main.py", "LICENSE", "requirements-drivers.txt") {
    Copy-Item (Join-Path $root $item) $stage -Recurse
}
Copy-Item (Join-Path $PSScriptRoot "THIRD_PARTY.md") $stage
Get-ChildItem $stage -Recurse -Directory -Filter "__pycache__" | Remove-Item -Recurse -Force

# Compiled ahead for a quick first start. Not apps/, where files are added and changed.
$env:QT_QPA_PLATFORM = "offscreen"
& $exe -m compileall -q --invalidation-mode unchecked-hash (Join-Path $python "Lib") -x "test|lib2to3"
foreach ($folder in "controllers", "models", "services", "views") {
    & $exe -m compileall -q --invalidation-mode unchecked-hash (Join-Path $stage $folder)
}
& $exe -c "from PyQt6.QtGui import QImage; import sys; sys.exit(not QImage(sys.argv[1]).scaled(256, 256, transformMode=__import__('PyQt6.QtCore', fromlist=['Qt']).Qt.TransformationMode.SmoothTransformation).save(sys.argv[2], 'ICO'))" (Join-Path $root "assets/app-icon.png") (Join-Path $stage "retlik.ico")

$iscc = (Get-Command iscc -ErrorAction SilentlyContinue).Source
if (-not $iscc) { $iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6/ISCC.exe" }
& $iscc /Q "/DAppVersion=$version" (Join-Path $PSScriptRoot "retlik.iss")

$setup = Join-Path $root "dist/Retlik-Setup-$version.exe"
$hash = (Get-FileHash $setup -Algorithm SHA256).Hash.ToLower()
Set-Content "$setup.sha256" "$hash  Retlik-Setup-$version.exe"
Write-Host "$setup ($([math]::Round((Get-Item $setup).Length / 1MB)) MB) $hash"
