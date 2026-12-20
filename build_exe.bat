@echo off
rem Builds dist\TurboRGB.exe (single file, no console window)
setlocal
cd /d "%~dp0"
py -3 -m pip install --quiet --disable-pip-version-check pyinstaller -r requirements.txt || python -m pip install --quiet pyinstaller -r requirements.txt
py -3 -m PyInstaller --noconfirm --clean --noconsole --onefile --name TurboRGB ^
  --icon turborgb\assets\icon.ico ^
  --add-data "turborgb\assets;turborgb\assets" ^
  --collect-submodules turborgb ^
  launcher.py
echo.
echo Done: dist\TurboRGB.exe
pause
