[Setup]
AppId=Glidepad.Desktop
AppName=Glidepad
AppVersion={#AppVersion}
AppPublisher=Glidepad contributors
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
DefaultDirName={localappdata}\Programs\Glidepad
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\Glidepad.exe
SetupIconFile=..\build\native\glidepad.ico
OutputDir=..\dist
OutputBaseFilename=Glidepad-{#AppVersion}-windows-x64
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Files]
Source: "..\dist\Glidepad\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\Glidepad"; Filename: "{app}\Glidepad.exe"
Name: "{userdesktop}\Glidepad"; Filename: "{app}\Glidepad.exe"

[Run]
Filename: "{app}\Glidepad.exe"; Description: "Open Glidepad"; Flags: postinstall nowait skipifsilent
