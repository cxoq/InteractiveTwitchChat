@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -3 -m venv .venv
  if errorlevel 1 goto :error
)

call ".venv\Scripts\activate.bat"
python -m pip install --upgrade pip
pip install -r requirements.txt pyinstaller pywebview
if errorlevel 1 goto :error

echo.
echo Building the application folder...
pyinstaller --noconfirm --clean InteractiveTwitchChat.spec
if errorlevel 1 goto :error

echo.
echo Creating the distributable zip...
if exist "dist\InteractiveTwitchChat.zip" del /q "dist\InteractiveTwitchChat.zip"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\InteractiveTwitchChat\*' -DestinationPath 'dist\InteractiveTwitchChat.zip' -Force"
if errorlevel 1 (
  echo Zip creation failed. The folder build is still ready.
)

echo.
echo Build complete:
echo   dist\InteractiveTwitchChat\InteractiveTwitchChat.exe
echo   dist\InteractiveTwitchChat.zip
echo.
echo Ship the whole folder (or the zip), not only the .exe.
exit /b 0

:error
echo.
echo Build failed.
exit /b 1
