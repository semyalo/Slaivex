@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements-windows.txt
pyinstaller --noconfirm --clean --windowed --onedir --name SLAIVX_HUB --add-data "templates;templates" --add-data "static;static" --collect-all webview --collect-all pythonnet --collect-all clr_loader desktop_launcher.py
echo.
echo Build finished. Check dist\SLAIVX_HUB\
pause
