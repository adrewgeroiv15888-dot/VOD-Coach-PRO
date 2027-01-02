#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
[Setup]
AppId={{B1F6A5C2-6D0E-4F57-9C57-5A1E7D0C4A11}
AppName=zequant
AppVersion={#AppVersion}
AppPublisher=zequant
DefaultDirName={autopf}\zequant
DefaultGroupName=zequant
UsePreviousGroup=no
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=..\dist
OutputBaseFilename=zequant_Setup
Compression=lzma2
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\zequant.exe
WizardStyle=modern

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\zequant.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\Aqviro - Offline Replay"; Filename: "{app}\zequant.exe"; Parameters: "replay"
Name: "{group}\Aqviro - Export ZQA"; Filename: "{app}\zequant.exe"; Parameters: "export-zqa --quick"
Name: "{group}\Aqviro - Browser"; Filename: "{app}\zequant.exe"; Parameters: "browser"
Name: "{group}\zequant"; Filename: "{app}\zequant.exe"
Name: "{autodesktop}\zequant"; Filename: "{app}\zequant.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\zequant.exe"; Description: "{cm:LaunchProgram,zequant}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and FileExists(ExpandConstant('{app}\zequant.exe'))
    and FileExists(ExpandConstant('{app}\VODCoachPRO.exe')) then
  begin
    DeleteFile(ExpandConstant('{app}\VODCoachPRO.exe'));
    DeleteFile(ExpandConstant('{autoprograms}\VOD Coach PRO\VOD Coach PRO.lnk'));
    DeleteFile(ExpandConstant('{autodesktop}\VOD Coach PRO.lnk'));
  end;
end;
