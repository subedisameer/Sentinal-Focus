; Inno Setup script. Built by the release workflow, e.g.:
;   set SENTINEL_VERSION=1.0.0 & iscc installer\sentinel.iss
; Per-user install: no administrator rights needed.

#define AppName "Sentinel Focus"
#define ExeBase "SentinelFocus"
#define AppGuid "{{10CF1E6F-FDD5-4D91-87DB-4AE8DF7F1B19}"
#define Ver GetEnv("SENTINEL_VERSION")
#if Ver == ""
  #define Ver "1.0.0"
#endif
#define Pub GetEnv("SENTINEL_PUBLISHER")
#if Pub == ""
  #define Pub "Sentinel Project"
#endif
#define Url GetEnv("SENTINEL_URL")
#if Url == ""
  #define Url "https://github.com/"
#endif

[Setup]
AppId={#AppGuid}
AppName={#AppName}
AppVersion={#Ver}
AppPublisher={#Pub}
AppPublisherURL={#Url}
AppSupportURL={#Url}
AppUpdatesURL={#Url}
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
AppMutex=SentinelSingleInstance
OutputDir=..\release
OutputBaseFilename={#ExeBase}-Setup-{#Ver}
SetupIconFile=..\assets\focus.ico
UninstallDisplayIcon={app}\{#ExeBase}.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked

[Files]
Source: "..\dist\{#ExeBase}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeBase}.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeBase}.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeBase}.exe"; Description: "Start {#AppName} now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM {#ExeBase}.exe"; Flags: runhidden; RunOnceId: "StopApp"
Filename: "{app}\{#ExeBase}.exe"; Parameters: "--uninstall"; Flags: runhidden waituntilterminated; RunOnceId: "CleanUp"
