@echo off
rem FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
rem Apply Clean 3:2 pillarboxed HDMI & uncropped anamorphic HDMI de-squeeze (hdmi32_fx30_v1: m43 check, m44 apply).
rem 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" hdmi32 %*
echo.
pause
