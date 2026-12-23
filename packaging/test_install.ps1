# Installs the setup in dist\ silently, tries the installed app, and removes it again
$ErrorActionPreference = "Stop"
$root = Split-Path $PSScriptRoot
$setup = Get-Item (Join-Path $root "dist/Retlik-Setup-*.exe")
$app = Join-Path $env:LOCALAPPDATA "Programs\Retlik"

Start-Process $setup -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait
$link = Join-Path ([Environment]::GetFolderPath("Programs")) "Retlik.lnk"
if (-not (Test-Path $link)) { throw "No Start menu entry" }

# The way a user starts it, on a real window. It must open and stay open.
Start-Process $link
$window = $null
foreach ($i in 1..60) {
    Start-Sleep 1
    $window = Get-Process pythonw -ErrorAction SilentlyContinue | Where-Object MainWindowTitle -like "*Retlik*"
    if ($window) { break }
}
if (-not $window) { throw "The window did not open" }
Start-Sleep 5
$window.Refresh()
if ($window.HasExited) { throw "The app closed by itself" }
Write-Host "Opened: $($window.MainWindowTitle)"
$window | Stop-Process -Force

# The app's own tests, with the installed Python and the installed code
Copy-Item (Join-Path $root "tests") $app -Recurse
Copy-Item (Join-Path $root "README.md") $app
Push-Location $app
$env:QT_QPA_PLATFORM = "offscreen"
& "$app\python\python.exe" -m unittest tests.test_startup tests.test_tools tests.test_isolated_tools tests.test_add_plugins tests.test_export tests.test_originals
$code = $LASTEXITCODE
Pop-Location
Remove-Item "$app\tests" -Recurse -Force
Remove-Item "$app\README.md"
if ($code) { throw "Tests failed on the installed app" }

# Uninstalling must keep plugins that the user added
Set-Content "$app\apps\my_plugin.py" "# mine"
Start-Process "$app\unins000.exe" -ArgumentList "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART" -Wait
foreach ($i in 1..30) { if (-not (Test-Path "$app\main.py")) { break }; Start-Sleep 1 }
if (Test-Path "$app\main.py") { throw "The app is still there" }
if (Test-Path $link) { throw "The Start menu entry is still there" }
if (-not (Test-Path "$app\apps\my_plugin.py")) { throw "Uninstalling deleted a plugin of the user" }
Remove-Item $app -Recurse -Force
Write-Host "Install, start, tests and uninstall: OK"
