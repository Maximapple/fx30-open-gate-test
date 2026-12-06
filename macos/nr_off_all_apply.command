#!/bin/bash
# FX30 (firmware 6.01): OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# Disable temporal 3DNR (Y16), spatial NR (Q16) and high-ISO LIM28 limiter in video.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply nr-off --nr-off --lim28-off "$@"
