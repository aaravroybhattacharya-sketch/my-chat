@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PY=py -3.12"
set "APP_DIR=dist\MyChat"
set "INSTALLER=dist\MyChatSetup.exe"

echo =============================================
echo          MY CHAT - WINDOWS BUILD
echo =============================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python Launcher was not found.
  echo Install Python 3.12 64-bit and enable the Python Launcher.
  pause
  exit /b 1
)

%PY% --version >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python 3.12 was not found. Install Python 3.12 64-bit.
  pause
  exit /b 1
)

echo [1/4] Installing dependencies...
%PY% -m pip install --upgrade pip
if errorlevel 1 goto :failed
%PY% -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :failed

echo.
echo [2/4] Checking application source...
%PY% -m py_compile my_chat.py
if errorlevel 1 goto :failed

if exist "%APP_DIR%" rmdir /s /q "%APP_DIR%"
if exist "build\MyChat" rmdir /s /q "build\MyChat"

echo.
echo [3/4] Building My Chat desktop application...
%PY% -m PyInstaller --noconfirm --clean --windowed --onedir --name MyChat --icon "my_chat.ico" --add-data "my_chat.ico;." --collect-all numpy --collect-all sounddevice --collect-all paho.mqtt --exclude-module scipy --exclude-module matplotlib my_chat.py
if errorlevel 1 goto :failed

if not exist "%APP_DIR%\MyChat.exe" (
  echo ERROR: MyChat.exe was not created.
  goto :failed
)

set "ISCC="
where ISCC.exe >nul 2>nul
if not errorlevel 1 set "ISCC=ISCC.exe"
if not defined ISCC if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC=%ProgramFiles%\Inno Setup 6\ISCC.exe"

if not defined ISCC (
  echo ERROR: Inno Setup 6 was not found.
  echo Install it from https://jrsoftware.org/isinfo.php and run this script again.
  pause
  exit /b 2
)

echo.
echo [4/4] Creating MyChatSetup.exe...
"%ISCC%" MyChatInstaller.iss
if errorlevel 1 goto :failed

if not exist "%INSTALLER%" (
  echo ERROR: Installer output not found.
  goto :failed
)

echo.
echo SUCCESS: %INSTALLER%
echo The installer creates the My Chat desktop and Start Menu shortcuts.
echo User chat data is kept when the app is uninstalled.
echo.
pause
exit /b 0

:failed
echo.
echo BUILD FAILED. Review the error output above.
pause
exit /b 1
