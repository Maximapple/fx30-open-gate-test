@echo off
set "VERSION=2.0"
title FX30 Suppress Popups Apply - kit %VERSION%
rem Sony FX30 (firmware 6.01): Erlla Method 13 popup suppression (hs10bit_fx30_v1 HS37 + ntscpal_fx30_v1 NP37).
rem OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
rem 100%% volatile RAM-only appFw.so patches. hs10bit takes effect immediately in RAM; ntsc-pal applies to warm standby/resume cycles only (not cold boot).
cd /d "%~dp0"
echo ==== FX30 Suppress Popups Apply, kit %VERSION% ====
echo OFFLINE-EMULATED ONLY - not yet tested on physical hardware.
echo hs10bit takes effect immediately in RAM; ntsc-pal applies to warm standby/resume cycles only (not cold boot).
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" --suppress-popups-only %*
echo.
pause
