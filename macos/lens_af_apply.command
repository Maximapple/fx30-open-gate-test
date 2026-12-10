#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# Erlla Method 05 lens AF bypass (lens_af_bypass_fx30_v1: 1 word at 0x9f1458 in cpapp-b.bin RAM).
# WRITES into the camera's RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply lens-af-bypass "$@"
