#!/bin/bash
# FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE:
# Apply Clean 3:2 pillarboxed HDMI & uncropped anamorphic HDMI de-squeeze (hdmi32_fx30_v1: m43 read-only check, m44 apply).
# 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply hdmi32 "$@"
