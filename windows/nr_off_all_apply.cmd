@echo off
rem FX30 (firmware 6.01): OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
rem Disable temporal 3DNR (Y16), spatial NR (Q16) and high-ISO LIM28 limiter in video.
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" nr-off --nr-off --lim28-off %*
echo.
pause
