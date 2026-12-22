; Instalador Gerador NF-e Sebrae - Inno Setup
; Compile com: iscc.exe Setup-GeradorNFe.iss
; Requer Inno Setup 6+ (gratuito: https://jrsoftware.org/isinfo.php)

#define MyAppName "Gerador NF-e Sebrae"
#define MyAppVersion "1.2.0"
#define MyAppPublisher "Sebrae / iCompany"
#define MyAppURL "https://sebrae.com.br"
#define MyAppExeName "GeradorNFe_Sebrae.exe"
#define SourceDir "dist"

[Setup]
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
DefaultDirName={pf}\GeradorNFe_Sebrae
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
LicenseFile=
OutputDir=.
OutputBaseFilename=Setup-GeradorNFe_Sebrae
SetupIconFile=assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
Compression=lzma
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=admin
ArchitecturesInstallIn64BitMode=x64

[Languages]
Name: "portuguese"; MessagesFile: "compiler:Languages\Portuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "quicklaunchicon"; Description: "{cm:CreateQuickLaunchIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked; OnlyBelowVersion: 0,6.1

[Files]
Source: "{#SourceDir}\GeradorNFe_Sebrae.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#SourceDir}\config.ini"; DestDir: "{app}"; Flags: ignoreversion onlyifdoesntexist
Source: "{#SourceDir}\LEIA-ME.txt"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{commondesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Dirs]
Name: "{app}\certificados"
Name: "{commonappdata}\GeradorNFe_Sebrae\Saida"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#MyAppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
Type: filesandordirs; Name: "{commonappdata}\GeradorNFe_Sebrae"

[Code]
function NextButtonClick(CurPageID: Integer): Boolean;
var
  ErrorCode: Integer;
begin
  if CurPageID = wpReady then begin
    // Cria pasta de saida com permissao para Users
    if not DirExists(ExpandConstant('{commonappdata}\GeradorNFe_Sebrae\Saida')) then
      CreateDir(ExpandConstant('{commonappdata}\GeradorNFe_Sebrae\Saida'));
    // Tenta dar permissao (pode falhar silenciosamente se nao for admin, mas setup roda como admin)
    Exec('icacls.exe', ExpandConstant('"{commonappdata}\GeradorNFe_Sebrae\Saida" /grant "Users:(OI)(CI)M" /T'), '', SW_HIDE, ewNoWait, ErrorCode);
  end;
  Result := True;
end;

