#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# FX2-style AWB Priority tuning (awb_fx2_fx30_v1: White +97, Ambience -1, 3 words in cpapp-b.bin RAM).
# WRITES into the camera's RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply awb "$@"
