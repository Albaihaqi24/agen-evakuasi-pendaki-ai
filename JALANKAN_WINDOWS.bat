@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" main.py
  goto selesai
)
where py >nul 2>nul
if %errorlevel% equ 0 (
  py -3 main.py
) else (
  python main.py
)
:selesai
pause
