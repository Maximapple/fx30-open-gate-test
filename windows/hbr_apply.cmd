@echo off
rem FX30 (firmware 6.01): apply higher bitrates (200/300 Mbps for 40 4K Long-GOP profiles, G19; offline-emulated only, NOT yet run on physical FX30 hardware).
rem Works standalone or with 3840x2560 open gate (L19/N19); refuses cleanly if 5.7K (K19/M19) is applied. Use a fast card (V60/V90 or CFexpress Type A).
rem WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" hbr %*
echo.
pause
