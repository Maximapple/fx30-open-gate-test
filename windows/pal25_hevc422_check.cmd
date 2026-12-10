@echo off
rem FX30 (firmware 6.01): READ-ONLY check (H36) for pal25_hevc_422_fx30_v1 (PAL 25p HEVC 4:2:2 10-bit).
rem OFFLINE-EMULATED ONLY - NOT YET RUN ON PHYSICAL HARDWARE. Zero writes.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" pal25-hevc422-check %*
echo.
pause
