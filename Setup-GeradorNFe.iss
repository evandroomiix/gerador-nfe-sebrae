; Instalador Gerador NF-e Sebrae - Inno Setup
; Compile com: iscc.exe Setup-GeradorNFe.iss
; Requer Inno Setup 6+ (gratuito: https://jrsoftware.org/isinfo.php)

#define MyAppName "Gerador NF-e Sebrae"
#define MyAppVersion "1.2.1"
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
procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if CurStep = ssPostInstall then begin
    if not DirExists(ExpandConstant('{commonappdata}\GeradorNFe_Sebrae\Saida')) then
      CreateDir(ExpandConstant('{commonappdata}\GeradorNFe_Sebrae\Saida'));
    // Da permissao de modificacao para BUILTIN\Users (*S-1-5-32-545, independe do idioma do Windows)
    // na pasta de saida e na pasta do app (para o auto-updater substituir o .exe sem pedir admin)
    Exec('icacls.exe', ExpandConstant('"{commonappdata}\GeradorNFe_Sebrae\Saida" /grant "*S-1-5-32-545:(OI)(CI)M" /T'), '', SW_HIDE, ewWaitUntilTerminated, ErrorCode);
    Exec('icacls.exe', ExpandConstant('"{app}" /grant "*S-1-5-32-545:(OI)(CI)M" /T'), '', SW_HIDE, ewWaitUntilTerminated, ErrorCode);
  end;
end;

