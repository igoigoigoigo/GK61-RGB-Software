@echo off
setlocal
cd /d "%~dp0"
set "PY="

rem 1) Python launcher (installed by python.org by default, even without "Add to PATH")
py -3 -c "import sys" >nul 2>nul && for /f "delims=" %%i in ('py -3 -c "import sys;print(sys.executable)"') do set "PY=%%i"

rem 2) python on PATH (ignores the Microsoft Store shortcut, which prints nothing)
if not defined PY for /f "delims=" %%i in ('python -c "import sys;print(sys.executable)" 2^>nul') do set "PY=%%i"

rem 3) usual install folders
if not defined PY for /d %%d in ("%LOCALAPPDATA%\Programs\Python\Python3*") do if exist "%%d\python.exe" set "PY=%%d\python.exe"
if not defined PY for /d %%d in ("%ProgramFiles%\Python3*") do if exist "%%d\python.exe" set "PY=%%d\python.exe"

if not defined PY (
  echo.
  echo  Python is not installed.
  echo  1. Download it from https://www.python.org/downloads/
  echo  2. In the installer, tick "Add python.exe to PATH", then click Install Now.
  echo  3. Run this file again.
  echo.
  pause
  exit /b 1
)

echo Using %PY%
"%PY%" -m pip install --quiet --disable-pip-version-check -r requirements.txt
if errorlevel 1 (
  echo Could not install the hidapi package. Check your internet connection.
  pause
  exit /b 1
)

for %%X in ("%PY%") do set "PYW=%%~dpXpythonw.exe"
if exist "%PYW%" (
  start "" "%PYW%" -m turborgb
) else (
  start "TurboRGB" /min "%PY%" -m turborgb
)
