@echo off
rem FX30 (firmware 6.01): put back Focus Magnifier during Bright Monitoring (brightmag_fx30_v1: R38).
rem OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" brightmag-putback %*
echo.
pause
