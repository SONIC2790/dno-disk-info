param([string]$Python="python")
$ErrorActionPreference="Stop"
Set-Location "$PSScriptRoot\.."
& $Python -m PyInstaller --noconfirm --clean --windowed --onedir --name DNO.Disk.Info --icon packaging/driveinfo.ico --version-file packaging/version.txt --specpath . --workpath build/pyi-2.1.5 --distpath build/dist-2.1.5 --add-data "packaging/dno-driveinfo.svg;packaging" --add-data "packaging/dno_logo.png;packaging" --add-binary "build/smart/bin/smartctl.exe;." --add-data "build/smart/bin/drivedb.h;." --add-data "build/smart/doc/COPYING.txt;smartmontools" --add-data "build/smart/doc/AUTHORS.txt;smartmontools" --exclude-module PyQt5 --exclude-module PyQt6 --exclude-module tkinter app.py
if ($LASTEXITCODE) {throw "PyInstaller failed"}
$folder = "build/dist-2.1.5/DNO.Disk.Info"
Copy-Item README.md,LICENSE.txt $folder
Copy-Item licenses/2.1.5 (Join-Path $folder licenses) -Recurse -Force
$exe=Join-Path $folder DNO.Disk.Info.exe
$process=Start-Process $exe -ArgumentList "--check" -WindowStyle Hidden -PassThru -Wait
if ($process.ExitCode) {throw "Smoke check failed $($process.ExitCode)"}
New-Item -ItemType Directory -Force releases/2.1.5/windows | Out-Null
& build/nsis/Bin/makensis.exe /V2 packaging/setup.nsi
if ($LASTEXITCODE) {throw "NSIS failed"}
Compress-Archive -Path $folder -DestinationPath releases/2.1.5/windows/DNO.Disk.Info-2.1.5-Windows-x64-Portable.zip -Force
