; Inno Setup script: wraps the PyInstaller folder into PriceChangeExplainer-Setup-<version>.exe
; Build: "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" /DAppVersion=1.0.0 installer\setup.iss
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{AB82DB4C-96C7-4A8B-826F-A7D92356F7CC}
AppName=Price Change Explainer
AppVersion={#AppVersion}
AppPublisher=EEP Gen AI Capstone
DefaultDirName={localappdata}\Programs\Price Change Explainer
DefaultGroupName=Price Change Explainer
; per-user install: no admin rights needed
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=PriceChangeExplainer-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=Price Change Explainer

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[Files]
Source: "..\dist\PriceChangeExplainer\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"
Name: "{group}\Uninstall Price Change Explainer"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Price Change Explainer"; Filename: "{app}\PriceChangeExplainer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PriceChangeExplainer.exe"; Description: "Start Price Change Explainer now"; Flags: nowait postinstall skipifsilent

; Settings (key, folders) and the AI run log live in %APPDATA%\PriceChangeExplainer, outside the install
; folder, so an update keeps them. The uninstaller asks whether to remove them too (default: No).
[Code]
procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    DataDir := ExpandConstant('{userappdata}\PriceChangeExplainer');
    if DirExists(DataDir) then
      if MsgBox('Also remove my data?' + #13#10 + #13#10 +
                'This deletes your saved AI key, folder choices and AI run log in' + #13#10 + DataDir,
                mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
        DelTree(DataDir, True, True, True);
  end;
end;
