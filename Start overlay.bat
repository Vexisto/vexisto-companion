@echo off
cd /d "%~dp0"
rem The card image library is not ready for Python 3.15 yet: prefer a version that has it
set "V="
for %%v in (3.12 3.13 3.14) do (
  py -%%v -c "import tkinter" >nul 2>nul
  if not errorlevel 1 set "V=%%v"
)
if not defined V goto other
py -%V% -c "import PIL, UnityPy" >nul 2>nul
if not errorlevel 1 goto start
echo First start: installing the picture libraries, please wait...
py -%V% -m pip install --only-binary :all: pillow UnityPy
if errorlevel 1 echo The picture libraries could not be installed: the overlay starts without them.
:start
start "" pyw -%V% overlay.pyw
exit /b 0
:other
py -3 -c "import tkinter" >nul 2>nul
if errorlevel 1 goto nopython
echo Tip: use Python 3.14, the card image library is not ready for newer versions.
py -3 -c "import PIL" >nul 2>nul
if errorlevel 1 py -3 -m pip install --only-binary :all: pillow
start "" pyw -3 overlay.pyw
exit /b 0
:nopython
echo Python was not found. Install Python 3.14 (link in "Guida - Guide.html" or on python.org) and run this file again.
pause
