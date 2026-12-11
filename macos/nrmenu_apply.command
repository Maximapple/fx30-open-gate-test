#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# RAM-only Video NR menu + Custom Key + 2560p playback classifier (nrmenu_fx30_v1, v2 async, C37).
# WRITES into the camera's RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply nrmenu "$@"
