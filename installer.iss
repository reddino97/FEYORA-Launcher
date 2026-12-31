; FEYORA Launcher - script Inno Setup 6 (scarica l'ultima versione da jrsoftware.org)
; Prima di compilare serve la cartella dist\FEYORA creata da build.bat.
; Facoltativo: metti MicrosoftEdgeWebview2Setup.exe in redist\ per installare WebView2 se manca.

#define AppName "FEYORA Launcher"
#define AppVersion "3.0.49"
#define AppBuildDate "15122026"
#define AppExe "FEYORA.exe"

[Setup]
AppId={{A2FB2340-6390-4F84-8AD3-81E3594ECBA4}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=FEYORA
DefaultDirName={autopf}\FEYORA
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=installer_output
OutputBaseFilename=FEYORA.Launcher.v{#AppBuildDate}.-ALPHA
SetupIconFile=static\icon.ico
UninstallDisplayIcon={app}\{#AppExe}
Compression=lzma2
SolidCompression=yes
; Native styling preserves keyboard navigation, DPI scaling and high contrast.
#if Ver < EncodeVer(6, 6, 0)
  #error Il tema FEYORA richiede Inno Setup 6.6 o successivo.
#endif
WizardStyle=modern dark polar
WizardSizePercent=110
WizardSmallImageFile=static\icon.png
DisableWelcomePage=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; installa per l'utente corrente senza chiedere admin (si puo' scegliere "per tutti" dal dialogo)
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog

[Languages]
Name: "italian"; MessagesFile: "compiler:Languages\Italian.isl"

[Messages]
WelcomeLabel1=Benvenuto in FEYORA
WelcomeLabel2=La tua libreria. Il tuo spazio di gioco.%n%nQuesta procedura installa FEYORA Launcher sul PC e ti permette di scegliere i collegamenti e l'avvio con Windows.%n%nPremi Avanti per iniziare.
WizardSelectDir=Scegli dove installare FEYORA
SelectDirDesc=Puoi mantenere la cartella proposta oppure sceglierne un'altra.
WizardSelectTasks=Personalizza l'avvio
SelectTasksDesc=Scegli come accedere a FEYORA.
SelectTasksLabel2=Imposta i collegamenti e decidi se avviare FEYORA quando accedi a Windows.
WizardReady=Pronto per installare
ReadyLabel1=Controlla le tue scelte, poi premi Installa per continuare.
WizardInstalling=Prepariamo il tuo spazio di gioco
InstallingLabel=Installazione di FEYORA in corso. Attendi il completamento.
FinishedHeadingLabel=FEYORA è pronto
FinishedLabelNoIcons=Installazione completata.%n%nPuoi avviare FEYORA e iniziare a organizzare la tua libreria.
FinishedLabel=Installazione completata.%n%nTrovi FEYORA nel menu Start e nei collegamenti che hai scelto.

[Tasks]
Name: "desktopicon"; Description: "Crea un collegamento sul Desktop"; GroupDescription: "Collegamenti:"
Name: "autostart"; Description: "Avvia FEYORA all'accesso a Windows"; GroupDescription: "Avvio:"; Flags: unchecked

[Files]
Source: "dist\FEYORA\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "redist\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall skipifsourcedoesntexist; Check: NeedsWebView2

; Elimina i moduli/runtime obsoleti rimasti da versioni precedenti
; prima di copiare il nuovo contenuto PyInstaller.
[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"
; Versioned MSIX files must not accumulate: the widget setup expects one package.
Type: filesandordirs; Name: "{app}\components\GameBarWidget"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "FEYORA"; ValueData: """{app}\{#AppExe}"""; Flags: uninsdeletevalue; Tasks: autostart
Root: HKCU; Subkey: "Software\Classes\feyora-hud"; ValueType: string; ValueName: ""; ValueData: "URL:FEYORA HUD Protocol"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\feyora-hud"; ValueType: string; ValueName: "URL Protocol"; ValueData: ""
Root: HKCU; Subkey: "Software\Classes\feyora-hud\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#AppExe}"" ""%1"""

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installazione di Microsoft WebView2..."; Flags: waituntilterminated skipifdoesntexist; Check: NeedsWebView2
Filename: "{app}\{#AppExe}"; Description: "Avvia {#AppName}"; Flags: nowait postinstall skipifsilent

; I dati dell'utente (%APPDATA%\FEYORA) NON vengono cancellati alla disinstallazione.

[Code]
const
  WebView2Key = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function WebView2Installed: Boolean;
var
  v: String;
begin
  Result := False;
  if RegQueryStringValue(HKLM32, WebView2Key, 'pv', v) then
    Result := (v <> '') and (v <> '0.0.0.0');
  if (not Result) and RegQueryStringValue(HKCU, WebView2Key, 'pv', v) then
    Result := (v <> '') and (v <> '0.0.0.0');
end;

function NeedsWebView2: Boolean;
begin
  Result := not WebView2Installed;
end;
