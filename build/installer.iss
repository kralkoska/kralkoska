#define BundleDir GetEnv("ZEGAN_BUNDLE")
#define OutputDir GetEnv("ZEGAN_OUTPUT")
#define AppName "Zegan Vision"
#define AppVersion "3.0.0"

[Setup]
AppId={{4788B2C8-6BCE-4E67-A1C4-424193E300DC}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=Zegan Bilisim
DefaultDirName={localappdata}\Programs\Zegan Vision
DefaultGroupName=Zegan Vision
OutputDir={#OutputDir}
OutputBaseFilename=ZeganVision_3.0.0_Windows_x64_Kurulum
SetupIconFile=..\app\assets\zegan.ico
UninstallDisplayIcon={app}\Zegan Vision.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
DisableProgramGroupPage=yes

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Masaüstü kısayolu oluştur"; Flags: checkedonce

[Files]
Source: "{#BundleDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Zegan Vision"; Filename: "{app}\Zegan Vision.exe"
Name: "{group}\Zegan Vision Kaldır"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Zegan Vision"; Filename: "{app}\Zegan Vision.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Zegan Vision.exe"; Description: "Zegan Vision'ı aç"; Flags: nowait postinstall skipifsilent

; No UninstallDelete section. %LOCALAPPDATA%\Zegan Bilisim\Zegan Vision
; contains the vault and recordings and must NOT be removed.
