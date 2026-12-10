@echo off
rem FX30 (firmware 6.01): Put back awb_fx2_fx30_v1 (restore stock +13 AWB White/Ambience bias, A17).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" awb-putback %*
echo.
pause
