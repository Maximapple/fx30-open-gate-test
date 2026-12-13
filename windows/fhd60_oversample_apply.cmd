@echo off
rem FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (not yet tested on physical hardware; Stage 1 in fx30#33):
rem 6K-oversampled 1080p 59.94p/50p (fhd60_oversample_fx30_v1: O41 apply; incompatible with Open Gate L5/B5/K5).
rem WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" fhd60-oversample %*
echo.
pause
