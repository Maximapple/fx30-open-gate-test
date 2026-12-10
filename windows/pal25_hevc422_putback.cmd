@echo off
rem FX30 (firmware 6.01): Put back pal25_hevc_422_fx30_v1 (restore stock AVC High 4:2:2 10-bit VPC, H38).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" pal25-hevc422-putback %*
echo.
pause
