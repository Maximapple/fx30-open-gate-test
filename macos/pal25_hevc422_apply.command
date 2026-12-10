#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# PAL 25p HEVC 4:2:2 10-bit via XAVC S 4K 140M (pal25_hevc_422_fx30_v1: 2 sites in appFw.so PT_LOAD[0] RAM, H37).
# WRITES into the camera's RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply pal25-hevc422 "$@"
