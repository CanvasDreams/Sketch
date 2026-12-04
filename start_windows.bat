@echo off
setlocal
cd /d "%~dp0"
where uv >nul 2>&1
if errorlevel 1 (
  echo uv is not installed or is not on PATH.
  echo Follow UV_Local_Setup_Guide.txt, then close and reopen this window.
  pause
  exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
  uv venv --python 3.13 .venv
  if errorlevel 1 goto :fail
)
call .venv\Scripts\activate.bat
uv pip install --python .venv\Scripts\python.exe -r requirements.txt --link-mode=copy
if errorlevel 1 goto :fail
if not exist .env copy /Y .env.example .env >nul
.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
if errorlevel 1 goto :fail
exit /b 0
:fail
echo Setup or launch failed. See the error above and UV_Local_Setup_Guide.txt.
pause
exit /b 1
