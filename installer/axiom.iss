; Inno Setup script for AXIOM (https://jrsoftware.org/isinfo.php)
; Build the PyInstaller folder first (dist\AXIOM), then: iscc installer\axiom.iss
; User data (%APPDATA%\AXIOM, %LOCALAPPDATA%\AXIOM) is never removed by the uninstaller.

#define AppName "AXIOM"
#ifndef AppVersion
  #define AppVersion "0.10.0"
#endif

[Setup]
AppId={{6E0C2B7A-5D1F-4C7B-9A3E-0A1B2C3D4E5F}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=AXIOM
AppPublisherURL=https://github.com/awmouhammad-cell/BOT-CR
DefaultDirName={autopf}\AXIOM
DefaultGroupName=AXIOM
DisableProgramGroupPage=yes
OutputDir=Output
OutputBaseFilename=AXIOM-Setup
SetupIconFile=..\assets\logos\axiom.ico
UninstallDisplayIcon={app}\AXIOM.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequiredOverridesAllowed=dialog
; Updating from inside AXIOM: close the running AXIOM instead of failing on files in use.
CloseApplications=force
CloseApplicationsFilter=*.exe,*.dll,*.pyd
RestartApplications=yes
UsePreviousAppDir=yes
UsePreviousPrivileges=yes

[Languages]
Name: "french"; MessagesFile: "compiler:Languages\French.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\AXIOM\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AXIOM"; Filename: "{app}\AXIOM.exe"
Name: "{group}\Désinstaller AXIOM"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AXIOM"; Filename: "{app}\AXIOM.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\AXIOM.exe"; Description: "{cm:LaunchProgram,AXIOM}"; Flags: nowait postinstall skipifsilent
