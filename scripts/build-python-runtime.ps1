# Windows x64 PyInstaller runtime builder. Run only on a Windows build machine.
$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $PSScriptRoot
Set-Location $ProjectRoot

if ($env:OS -ne 'Windows_NT') { throw 'build-python-runtime.ps1 must run on Windows.' }

$BuildDir = Join-Path $ProjectRoot '.build'
$Venv = Join-Path $BuildDir 'python-runtime-venv-win'
$Runtime = Join-Path $BuildDir 'python-runtime\qingyu-python-service'
$Python = Join-Path $Venv 'Scripts\python.exe'
$PyInstaller = Join-Path $Venv 'Scripts\pyinstaller.exe'

if (-not (Test-Path $Python)) {
  py -3.11 -m venv $Venv
}
& $Python -m pip install --upgrade pip
& $Python -m pip install -r (Join-Path $ProjectRoot 'python-service\requirements-runtime.txt') 'pyinstaller>=6.0'

Remove-Item $Runtime -Recurse -Force -ErrorAction SilentlyContinue
$env:PROJECT_ROOT = $ProjectRoot
& $PyInstaller --noconfirm --clean --workpath (Join-Path $BuildDir 'pyi-work-win') --distpath (Join-Path $BuildDir 'python-runtime') (Join-Path $ProjectRoot 'python-service\qingyu_server.spec')

$RuntimeExe = Join-Path $Runtime 'qingyu-python-service.exe'
if (-not (Test-Path $RuntimeExe)) { throw "Python runtime was not generated: $RuntimeExe" }
Write-Host "Windows Python runtime ready: $RuntimeExe"
