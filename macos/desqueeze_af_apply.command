#!/bin/bash
# FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE:
# Apply De-Squeeze AF & Tracking Box Fix + HDMI r0==2 rect gate (desqueeze_af_fx30_v1: d43 check, d44 apply).
# 100% volatile RAM-only (zero flash/NVRAM writes). A cold boot (battery out for 10 seconds) returns stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply desqueeze-af "$@"
