@echo off
cd /d "%~dp0"
if not exist .venv (
  py -3 -m venv .venv
)
call .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -r requirements-windows.txt
if not exist .env (
  copy .env.example .env
  echo Edit .env and set SECRET_KEY and ADMIN_PASSWORD before first real use.
)
python app.py
pause
