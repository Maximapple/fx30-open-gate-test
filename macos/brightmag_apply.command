#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# Unlock Focus Magnifier and MF Assist during Bright Monitoring (brightmag_fx30_v1: R36 check, R37 apply).
# WRITES into the camera's RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply brightmag "$@"
