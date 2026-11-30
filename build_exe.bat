@echo off
setlocal
cd /d "%~dp0"

echo ============================================================
echo  InteractiveTwitchChat - Windows build
echo ============================================================
echo.

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)

call ".venv\Scripts\activate.bat"
if errorlevel 1 goto :error

rem Optional upgrade; a blocked network must not kill the build.
python -m pip install --upgrade pip >nul 2>&1

echo Installing dependencies...
rem Use "python -m pip": the pip.exe shim can report a non-zero exit code
rem for the vendored pywebview wheel even when every dependency is installed.
python -m pip install -r requirements.txt pyinstaller
if errorlevel 1 goto :error

rem Remove the previous build first, so an old .exe can never be shipped by
rem accident.  If the app is still running, Windows locks the files and the
rem removal fails - in that case the user must close the app and retry.
echo.
echo Removing the previous dist folder...
if exist "dist\InteractiveTwitchChat" (
  rmdir /s /q "dist\InteractiveTwitchChat"
  if exist "dist\InteractiveTwitchChat" (
    echo.
    echo ERROR: The old build could not be deleted.
    echo Close InteractiveTwitchChat.exe (check the task bar / Task Manager)
    echo and run this script again.
    goto :error
  )
)
if exist "dist\InteractiveTwitchChat.zip" del /q "dist\InteractiveTwitchChat.zip"

echo.
echo Building the application folder...
pyinstaller --noconfirm --clean InteractiveTwitchChat.spec
if errorlevel 1 goto :error
if not exist "dist\InteractiveTwitchChat\InteractiveTwitchChat.exe" (
  echo ERROR: PyInstaller finished but the .exe is missing.
  goto :error
)

echo.
echo Creating the distributable zip...
if exist "dist\InteractiveTwitchChat.zip" del /q "dist\InteractiveTwitchChat.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\InteractiveTwitchChat\*' -DestinationPath 'dist\InteractiveTwitchChat.zip' -Force"
if errorlevel 1 (
  echo WARNING: Zip creation failed. The folder build is still ready.
)

echo.
echo Build complete:
for %%F in ("dist\InteractiveTwitchChat\InteractiveTwitchChat.exe") do echo   %%~fF  [%%~tF]
for %%F in ("dist\InteractiveTwitchChat.zip") do echo   %%~fF  [%%~tF]
echo.
echo Ship the whole folder (or the zip), not only the .exe.
if defined ITC_NO_PAUSE exit /b 0
echo.
echo Press any key to close this window...
pause >nul
exit /b 0

:error
echo.
echo BUILD FAILED - the old dist folder was removed, so nothing stale can
echo be shipped. Fix the error above and run the script again.
if defined ITC_NO_PAUSE exit /b 1
echo.
echo Press any key to close this window...
pause >nul
exit /b 1
