#!/bin/bash
# FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE:
# Apply 1.7x (code 5) & 1.8x (code 6) anamorphic de-squeeze ratios on LCD & HDMI (anamorphic_17_18x_fx30_v1: d46 check, d47 apply).
# 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply anamorphic-17-18x "$@"
