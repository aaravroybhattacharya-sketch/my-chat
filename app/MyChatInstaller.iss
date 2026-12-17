#define MyAppName "My Chat"
#define MyAppVersion "1.1.0"
#define MyAppExeName "MyChat.exe"

[Setup]
AppId={{D34B77F2-2A14-4E84-9E58-8E172A7A7C31}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=My Chat
UninstallDisplayName={#MyAppName}
UninstallDisplayIcon={app}\{#MyAppExeName}
SetupIconFile=my_chat.ico
DefaultDirName={localappdata}\Programs\My Chat
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64
ArchitecturesInstallIn64BitMode=x64
OutputDir=dist
OutputBaseFilename=MyChatSetup
SetupLogging=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no

[Files]
Source: "dist\MyChat\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; WorkingDir: "{app}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Launch {#MyAppName}"; Flags: nowait postinstall skipifsilent

; Intentionally do not remove %APPDATA%\MyChat when uninstalling.
; This keeps the user's contacts, messages, and attachments for a future reinstall.
