; Made into an installer by build.ps1, which passes AppVersion
#ifndef AppVersion
  #error Run packaging/build.ps1 instead
#endif

[Setup]
; Never change AppId: it is how a new version finds the old one
AppId={{6E1B7C5E-3B0B-4C57-9C39-5F2C1E0B7A41}
AppName=Retlik
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}
AppPublisher=Luke Shawket
AppPublisherURL=https://github.com/LukeShawket/retlik
AppSupportURL=https://github.com/LukeShawket/retlik/issues
AppUpdatesURL=https://github.com/LukeShawket/retlik/releases
; For this Windows account only: the app adds plugins to its own folder, so it must be writable
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\Retlik
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
SetupIconFile=..\build\Retlik\retlik.ico
UninstallDisplayIcon={app}\retlik.ico
OutputDir=..\dist
OutputBaseFilename=Retlik-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: desktopicon; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; What an older version left. Not apps\ and python\, which can hold the user's plugins and packages
Type: filesandordirs; Name: "{app}\controllers"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\services"
Type: filesandordirs; Name: "{app}\views"

[Files]
Source: "..\build\Retlik\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Retlik"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\retlik.ico"; AppUserModelID: "LukeShawket.Retlik"
Name: "{autodesktop}\Retlik"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\retlik.ico"; AppUserModelID: "LukeShawket.Retlik"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\main.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,Retlik}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; Files that Python made, and packages added with pip. Plugins that the user added stay in apps\
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\controllers"
Type: filesandordirs; Name: "{app}\models"
Type: filesandordirs; Name: "{app}\services"
Type: filesandordirs; Name: "{app}\views"
Type: filesandordirs; Name: "{app}\apps\__pycache__"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: dirifempty; Name: "{app}\apps"
Type: dirifempty; Name: "{app}"
