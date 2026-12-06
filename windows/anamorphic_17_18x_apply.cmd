@echo off
rem FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
rem Apply 1.7x (code 5) & 1.8x (code 6) anamorphic de-squeeze ratios on LCD & HDMI (anamorphic_17_18x_fx30_v1: d46 check, d47 apply).
rem 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" anamorphic-17-18x %*
echo.
pause
