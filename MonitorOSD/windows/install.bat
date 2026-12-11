@echo off
rem Installs MonitorOSD on Windows: the Python packages it needs (pystray, Pillow) + a Start menu shortcut.
rem   windows\install.bat              install
rem   windows\install.bat --autostart  also start in the background at login
rem   windows\install.bat --uninstall  remove the shortcuts (settings and files stay)
chcp 65001 >nul
setlocal
for %%I in ("%~dp0..") do set "APP=%%~fI"
set "MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MonitorOSD.lnk"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\MonitorOSD.lnk"

if /i "%~1"=="--uninstall" (
    del "%MENU%" "%STARTUP%" >nul 2>&1
    echo Removed the shortcuts. Settings: %APP%\config.json
    exit /b 0
)

set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
    echo Python 3 not found. Install it from https://www.python.org/downloads/
    echo ^(tick "Add python.exe to PATH" and "tcl/tk" in its installer^), then run this script again.
    exit /b 1
)

echo == Python packages
%PY% -m pip install --quiet --disable-pip-version-check --upgrade -r "%APP%\requirements.txt" || (
    echo pip could not install the packages.
    exit /b 1
)

for /f "delims=" %%P in ('%PY% -c "import os, sys; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"') do set "PYW=%%P"
if not exist "%PYW%" (
    echo pythonw.exe not found: %PYW%
    exit /b 1
)

echo == Start menu shortcut
call :shortcut "%MENU%" ""
if /i "%~1"=="--autostart" (
    call :shortcut "%STARTUP%" "--hidden"
    echo Starts in the background at login.
)

echo.
echo Installed. Open MonitorOSD from the Start menu.
echo Settings and log: %APP%
exit /b 0

:shortcut
powershell -NoProfile -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%~1'); $s.TargetPath = '%PYW%'; $s.Arguments = '\"%APP%\monitorosd.pyw\" %~2'; $s.WorkingDirectory = '%APP%'; $s.IconLocation = '%APP%\monitor.ico'; $s.Save()"
exit /b 0
