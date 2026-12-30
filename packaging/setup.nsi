Unicode true
!include "MUI2.nsh"
!include "x64.nsh"
Name "DNO.Disk Info 2.1.5"
OutFile "..\releases\2.1.5\windows\DNO.Disk.Info-2.1.5-Windows-x64-Setup.exe"
InstallDir "$LOCALAPPDATA\Programs\DNO.Disk.Info"
RequestExecutionLevel user
Icon "driveinfo.ico"
UninstallIcon "driveinfo.ico"
VIProductVersion "2.1.5.0"
VIAddVersionKey "ProductName" "DNO.Disk Info"
VIAddVersionKey "FileDescription" "DNO.Disk Info Setup"
VIAddVersionKey "LegalCopyright" "DNO-iT"
VIAddVersionKey "FileVersion" "2.1.5"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\DNO.Disk.Info"
!define MUI_ICON "driveinfo.ico"
!define MUI_UNICON "driveinfo.ico"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Russian"
!insertmacro MUI_LANGUAGE "English"

Section
  SetOutPath "$INSTDIR"
  File /r "..\build\dist-2.1.5\DNO.Disk.Info\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  CreateShortCut "$SMPROGRAMS\DNO.Disk Info.lnk" "$INSTDIR\DNO.Disk.Info.exe"
  CreateShortCut "$DESKTOP\DNO.Disk Info.lnk" "$INSTDIR\DNO.Disk.Info.exe"
  WriteRegStr HKCU "${KEY}" "DisplayName" "DNO.Disk Info"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "2.1.5"
  WriteRegStr HKCU "${KEY}" "Publisher" "DNO-iT"
  WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\DNO.Disk.Info.exe"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
SectionEnd
Section "Uninstall"
  Delete "$SMPROGRAMS\DNO.Disk Info.lnk"
  Delete "$DESKTOP\DNO.Disk Info.lnk"
  Delete "$SMSTARTUP\DNO.Disk Info.lnk"
  Delete "$INSTDIR\DNO.Disk.Info.exe"
  Delete "$INSTDIR\README.md"
  Delete "$INSTDIR\LICENSE.txt"
  RMDir /r "$INSTDIR\licenses"
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
