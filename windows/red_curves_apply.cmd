@echo off
rem FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY - not yet tested on physical hardware:
rem RED Log3G10 + RWG (LG16 + RW16 apply).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" red-curves %*
echo.
pause
