; Inno Setup Script fuer TwinTag
; Kompilieren:
;   ISCC.exe packaging\windows\twintag.iss /DMyAppVersion=0.1.0 /DSourceDir=..\..\dist\TwinTag
;
; Erwartet ein von PyInstaller erzeugtes onedir-Bundle (dist\TwinTag\) mit
; TwinTag.exe im Wurzelverzeichnis. Optional darf dort auch exiftool.exe
; liegen - dann wird das Installationsverzeichnis (auf Wunsch) in den
; Benutzer-PATH aufgenommen, damit TwinTag exiftool findet.

#ifndef MyAppVersion
  #define MyAppVersion "0.0.0"
#endif

#ifndef SourceDir
  #define SourceDir "..\..\dist\TwinTag"
#endif

#define MyAppName "TwinTag"
#define MyAppPublisher "TwinTag"
#define MyAppURL "https://github.com/jonas-luetolf/TwinTag"
#define MyAppExeName "TwinTag.exe"

[Setup]
AppId={{8F3C1B9E-6A4D-4E2B-9C7A-2D5E1F0A3B4C}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=..\..\LICENSE
OutputDir=..\..\dist
OutputBaseFilename=TwinTag-{#MyAppVersion}-Setup
SetupIconFile=..\icons\twintag.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
; Standardmaessig pro Benutzer (kein Admin noetig); mit /ALLUSERS auch systemweit.
PrivilegesRequiredOverridesAllowed=dialog commandline

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "addtopath"; Description: "Installationsordner zum PATH hinzufuegen (damit das mitgelieferte exiftool gefunden wird)"; GroupDescription: "Integration:"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[Registry]
; Fuegt {app} an den Benutzer-PATH an (nur wenn Task gewaehlt und noch nicht enthalten).
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; \
    ValueData: "{olddata};{app}"; Tasks: addtopath; Check: NeedsAddPath('{app}')

[Code]
function NeedsAddPath(Param: string): Boolean;
var
  OrigPath: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Uppercase(ExpandConstant(Param)) + ';',
                ';' + Uppercase(OrigPath) + ';') = 0;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  OrigPath: string;
  AppPath: string;
  P: Integer;
begin
  if CurUninstallStep <> usUninstall then
    exit;
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', OrigPath) then
    exit;
  AppPath := ExpandConstant('{app}');
  P := Pos(';' + Uppercase(AppPath), ';' + Uppercase(OrigPath));
  if P > 0 then
  begin
    Delete(OrigPath, P - 1, Length(AppPath) + 1);
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', OrigPath);
  end;
end;
