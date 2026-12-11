@echo off
rem MonitorOSD'yi Windows'a kurar: gerekli Python paketleri (pystray, Pillow) + Başlat menüsü kısayolu.
rem   windows\kur.bat              kur
rem   windows\kur.bat --autostart  ayrıca oturum açılınca arka planda başlat
rem   windows\kur.bat --uninstall  kısayolları kaldır (ayarlar ve dosyalar yerinde kalır)
chcp 65001 >nul
setlocal
for %%I in ("%~dp0..") do set "APP=%%~fI"
set "MENU=%APPDATA%\Microsoft\Windows\Start Menu\Programs\MonitorOSD.lnk"
set "STARTUP=%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\MonitorOSD.lnk"

if /i "%~1"=="--uninstall" (
    del "%MENU%" "%STARTUP%" >nul 2>&1
    echo Kısayollar kaldırıldı. Ayarlar: %APP%\config.json
    exit /b 0
)

set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY where python >nul 2>&1 && set "PY=python"
if not defined PY (
    echo Python 3 bulunamadı. https://www.python.org/downloads/ adresinden kur
    echo ^(kurulumda "Add python.exe to PATH" ve "tcl/tk" seçili olsun^), sonra bu betiği yeniden çalıştır.
    exit /b 1
)

echo == Python paketleri
%PY% -m pip install --quiet --disable-pip-version-check --upgrade -r "%APP%\requirements.txt" || (
    echo pip ile paket kurulamadı.
    exit /b 1
)

for /f "delims=" %%P in ('%PY% -c "import os, sys; print(os.path.join(os.path.dirname(sys.executable), 'pythonw.exe'))"') do set "PYW=%%P"
if not exist "%PYW%" (
    echo pythonw.exe bulunamadı: %PYW%
    exit /b 1
)

echo == Başlat menüsü kısayolu
call :shortcut "%MENU%" ""
if /i "%~1"=="--autostart" (
    call :shortcut "%STARTUP%" "--hidden"
    echo Oturum açılınca arka planda başlayacak.
)

echo.
echo Kuruldu. Başlat menüsünden MonitorOSD'yi aç.
echo Ayarlar ve günlük: %APP%
exit /b 0

:shortcut
powershell -NoProfile -Command "$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%~1'); $s.TargetPath = '%PYW%'; $s.Arguments = '\"%APP%\monitorosd.pyw\" %~2'; $s.WorkingDirectory = '%APP%'; $s.IconLocation = '%APP%\monitor.ico'; $s.Save()"
exit /b 0
