@echo off
rem FX30 (firmware 6.01): Put back hdmi32_pro_fx30_v1 (m48) in volatile coprocessor RAM.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" hdmi32-pro-putback %*
echo.
pause
