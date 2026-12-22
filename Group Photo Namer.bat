@echo off
setlocal
title Group Photo Namer
if exist "%~dp0app files\App\app.py" goto look
echo.
echo   Group Photo Namer needs to be unzipped before it can open.
echo.
echo   1. Close this window.
echo   2. Right-click the zip file and choose "Extract All".
echo   3. Open the new folder and double-click Group Photo Namer.
echo.
pause
exit /b 1
:look
set "PYDIR=%LOCALAPPDATA%\Programs\Python\Python313"
if exist "%PYDIR%\pythonw.exe" goto found
set "PYDIR=%ProgramFiles%\Python313"
if exist "%PYDIR%\pythonw.exe" goto found
set "PYDIR="
for /f "tokens=2,*" %%a in ('reg query "HKCU\Software\Python\PythonCore\3.13\InstallPath" /ve 2^>nul ^| find "REG_SZ"') do set "PYDIR=%%b"
if not defined PYDIR for /f "tokens=2,*" %%a in ('reg query "HKLM\Software\Python\PythonCore\3.13\InstallPath" /ve 2^>nul ^| find "REG_SZ"') do set "PYDIR=%%b"
if not defined PYDIR goto missing
if exist "%PYDIR%\pythonw.exe" goto found
goto missing
:missing
echo.
echo   Group Photo Namer needs Python 3.13 (64-bit), which is free.
echo.
echo   1. Go to  https://www.python.org/downloads/release/python-31317/
echo   2. Download and run "Windows installer (64-bit)".
echo   3. Then double-click Group Photo Namer again.
echo.
pause
exit /b 1
:found
set "NEEDS=%~dp0app files\requirements.txt"
if not exist "%NEEDS%" set "NEEDS=%~dp0requirements.txt"
if exist "%~dp0app files\Packages\cv2\__init__.py" goto open
echo.
echo   First time setup: getting the add-ons the app needs.
echo   This takes a few minutes and only happens once.
echo.
if exist "%~dp0app files\Packages.new" rmdir /s /q "%~dp0app files\Packages.new"
"%PYDIR%\python.exe" -s -m pip install --disable-pip-version-check --only-binary=:all: --target "%~dp0app files\Packages.new" -r "%NEEDS%"
if errorlevel 1 goto noaddons
if exist "%~dp0app files\Packages" rmdir /s /q "%~dp0app files\Packages"
move "%~dp0app files\Packages.new" "%~dp0app files\Packages" >nul
if not exist "%~dp0app files\Packages\cv2\__init__.py" goto noaddons
:open
start "" "%PYDIR%\pythonw.exe" -E -s "%~dp0app files\App\app.py"
exit /b 0
:noaddons
echo.
echo   The add-ons could not be installed. Check the internet and try again.
echo.
pause
exit /b 1
