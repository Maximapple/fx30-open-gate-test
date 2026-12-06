@echo off
rem FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
rem Apply HDMI Cinema OSD / VDF & chunk 0x17 3:2 OSD rect preservation (hdmi32_pro_fx30_v1: m46 check, m47 apply).
rem 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" hdmi32-pro %*
echo.
pause
