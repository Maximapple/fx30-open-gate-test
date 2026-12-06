#!/bin/bash
# FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE:
# Apply HDMI Cinema OSD / VDF & chunk 0x17 3:2 OSD rect preservation (hdmi32_pro_fx30_v1: m46 read-only check, m47 apply).
# 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply hdmi32-pro "$@"
