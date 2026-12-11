@echo off
rem FX30 (firmware 6.01): READ-ONLY check (C36) for nrmenu_fx30_v1 (RAM-only Video NR menu + Custom Key + 2560p playback classifier).
rem OFFLINE-EMULATED ONLY - NOT YET RUN ON PHYSICAL HARDWARE. Zero writes.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" nrmenu-check %*
echo.
pause
