#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppId={{B1F6A5C2-6D0E-4F57-9C57-5A1E7D0C4A11}
AppName=VOD Coach PRO
AppVersion={#AppVersion}
AppPublisher=VOD Coach PRO
DefaultDirName={autopf}\VOD Coach PRO
DefaultGroupName=VOD Coach PRO
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=VODCoachPRO_Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\VODCoachPRO.exe
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\VODCoachPRO.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\VOD Coach PRO"; Filename: "{app}\VODCoachPRO.exe"
Name: "{autodesktop}\VOD Coach PRO"; Filename: "{app}\VODCoachPRO.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\VODCoachPRO.exe"; Description: "{cm:LaunchProgram,VOD Coach PRO}"; Flags: nowait postinstall skipifsilent
