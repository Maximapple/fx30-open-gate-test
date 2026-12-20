@echo off
rem FX30 (firmware 6.01): OFFLINE-EMULATED ONLY - not yet tested on physical hardware:
rem Volatile Movie-only HsTypeToIndex putback (VH42).
rem WRITES into camera RAM only (zero writes to 0x0155d630 / BKID 0x00030072). A cold boot returns it to stock.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Python environment missing: run setup.cmd first.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -I -B "tools\camera_tests\CT6_memory_read_check\fx30_apply.py" vol-hstype-putback %*
echo.
pause
