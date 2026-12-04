# Reproducible Windows build of AXIOM.
#   powershell -ExecutionPolicy Bypass -File scripts\build.ps1 [-Installer]
# Produces dist\AXIOM\AXIOM.exe, dist\AXIOM-portable-<ver>.zip and, with -Installer
# (Inno Setup 6 installed), installer\Output\AXIOM-Setup-<ver>.exe
param([switch]$Installer)
$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

$version = (python -c "import axiom; print(axiom.__version__)").Trim()
Write-Host "== AXIOM $version =="

python -m pip install -r requirements-dev.txt
python -m pytest -q
if ($LASTEXITCODE -ne 0) { throw "Tests en échec : build annulé." }

python scripts\generate_assets.py
python -m PyInstaller axiom.spec --noconfirm --clean
if (-not (Test-Path dist\AXIOM\AXIOM.exe)) { throw "AXIOM.exe absent." }

# Portable version: same folder + portable.txt (data kept next to the exe)
$portable = "dist\AXIOM-portable-$version"
if (Test-Path $portable) { Remove-Item $portable -Recurse -Force }
Copy-Item dist\AXIOM $portable -Recurse
Set-Content "$portable\portable.txt" "Mode portable : les données AXIOM sont stockées dans axiom_data\ à côté de AXIOM.exe."
Compress-Archive -Path "$portable\*" -DestinationPath "dist\AXIOM-portable-$version.zip" -Force

if ($Installer) {
    $iscc = "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe"
    if (-not (Test-Path $iscc)) { throw "Inno Setup 6 introuvable : $iscc" }
    & $iscc "/DAppVersion=$version" installer\axiom.iss
}
Write-Host "Build terminé."
