; ClutterAI Inno Setup 6 Installer Script (per-user, no admin required)
; Version is supplied from app/__init__.py via /DAppVersion=... by tools/build_windows.ps1

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

#define AppName "ClutterAI"
#define AppPublisher "ClutterAI"
#define AppExeName "ClutterAI.exe"
#define SourceDistDir "..\dist\ClutterAI"

[Setup]
AppId={{8C9E5A1B-6D2E-4C7A-9F3B-1A4E8D7C2B10}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=Output
OutputBaseFilename=ClutterAI-Setup-{#AppVersion}
SetupIconFile=..\resources\icons\ClutterAI.ico
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
InfoAfterFile=..\docs\InstallerPrivacyNote.txt
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(AppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
  Answer: Integer;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{localappdata}\ClutterAI');
    if DirExists(DataDir) then
    begin
      Answer := MsgBox(
        'Also remove history and settings?' + #13#10 + #13#10 +
        'Folder: ' + DataDir + #13#10 +
        'Choosing No keeps your database, operation history, and settings intact.',
        mbConfirmation,
        MB_YESNO or MB_DEFBUTTON2
      );
      if Answer = IDYES then
      begin
        DelTree(DataDir, True, True, True);
      end;
    end;
  end;
end;
