@echo off
rem FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY - not yet tested on physical hardware:
rem ARRI LogC4 + AWG4 (LC16 + AW16 apply).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" arri-curves %*
echo.
pause
