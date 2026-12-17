; Everyome for Windows: Everyome-Setup.exe (Inno Setup 6, https://jrsoftware.org/isinfo.php). Built by
; installers/windows/build.py, which fetches the pinned uv and makes the icon first.
; Installs for this user only (no administrator) into %LOCALAPPDATA%\Programs\Everyome, then runs setup.cmd to put a
; private Python and Everyome there. The Start menu icon opens Everyome in its own window (everyome --window).
; Uninstalling removes that folder; projects (%USERPROFILE%\Everyome) and settings (%USERPROFILE%\.everyome) stay.
; Created by Helen R Horkan PhD. GPL-3.0-or-later.
#define Version GetEnv("EVERYOME_VERSION")
#define Build GetEnv("EVERYOME_BUILD")

[Setup]
; Intent: never change AppId; it is how Windows knows a newer Setup.exe is the same app.
AppId={{CDA5632A-64A7-4FB8-816F-A49415AE1671}
AppName=Everyome
AppVersion={#Version}
AppVerName=Everyome {#Version}
AppPublisher=Helen R Horkan PhD
AppPublisherURL=https://everyome.app
AppSupportURL=https://github.com/Everyome/everyome/issues
AppCopyright=Created by Helen R Horkan PhD. GPL-3.0-or-later.
DefaultDirName={localappdata}\Programs\Everyome
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile=..\..\LICENSE
SetupIconFile={#Build}\everyome.ico
UninstallDisplayIcon={app}\everyome.ico
UninstallDisplayName=Everyome
WizardStyle=modern
Compression=lzma2
SolidCompression=yes
OutputDir={#Build}
OutputBaseFilename=Everyome-Setup

[Tasks]
Name: desktopicon; Description: "Put an Everyome icon on the desktop"; Flags: unchecked

[Files]
Source: "{#Build}\uv.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Build}\everyome.ico"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Build}\version.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "setup.cmd"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE-uv"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{userprograms}\Everyome"; Filename: "{app}\env\Scripts\pythonw.exe"; Parameters: "-X utf8 -m everyome --window"; \
    WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\everyome.ico"; Comment: "Every -ome, for everyone"
Name: "{userprograms}\Update Everyome"; Filename: "{app}\setup.cmd"; Parameters: "--update"; \
    WorkingDir: "{app}"; IconFilename: "{app}\everyome.ico"; Comment: "Get the newest Everyome (also repairs it)"
Name: "{userdesktop}\Everyome"; Filename: "{app}\env\Scripts\pythonw.exe"; Parameters: "-X utf8 -m everyome --window"; \
    WorkingDir: "{%USERPROFILE}"; IconFilename: "{app}\everyome.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\env\Scripts\pythonw.exe"; Parameters: "-X utf8 -m everyome --window"; WorkingDir: "{%USERPROFILE}"; \
    Description: "Open Everyome"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; Intent: an open Everyome holds files in the folder; ask it to quit before they are removed.
Filename: "curl.exe"; Parameters: "-s -m 3 -X POST -H ""x-everyome: quit"" http://127.0.0.1:8777/api/quit"; \
    Flags: runhidden; RunOnceId: "QuitEveryome"

[UninstallDelete]
; Intent: Python, the environment and downloads that setup.cmd put here (not projects or settings).
Type: filesandordirs; Name: "{app}"

[Code]
var
  SetupFailed: Boolean;

// Intent: after the files are in place, set up Python and Everyome, showing a moving bar (it takes minutes).
procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if CurStep <> ssPostInstall then exit;
  WizardForm.StatusLabel.Caption := 'Downloading Python and Everyome''s analyses (about 1.5 GB; a few minutes)...';
  WizardForm.ProgressGauge.Style := npbstMarquee;
  try
    if not Exec(ExpandConstant('{cmd}'), '/C ""' + ExpandConstant('{app}\setup.cmd') + '""', ExpandConstant('{app}'),
                SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
    begin
      SetupFailed := True;
      SuppressibleMsgBox('Everyome was installed, but downloading Python and its analyses didn''t finish.' + #13#10#13#10 +
        'Check the internet connection, then choose "Update Everyome" in the Start menu to finish.' + #13#10 +
        'Details: ' + ExpandConstant('{%USERPROFILE}') + '\.everyome\logs\setup.log', mbError, MB_OK, IDOK);
    end;
  finally
    WizardForm.ProgressGauge.Style := npbstNormal;
  end;
end;

// Intent: don't offer "Open Everyome" when it can't open yet.
procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and SetupFailed then
    WizardForm.RunList.Visible := False;
end;
