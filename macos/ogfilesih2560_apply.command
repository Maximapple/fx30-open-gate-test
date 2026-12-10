#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (NOT YET RUN ON PHYSICAL HARDWARE):
# XAVC S-I 4K 3840x2560 HEVC All-I (ogfilesih2560_fx30_v1, layered on top of L19 ogfile2560_hs_s_fx30_v2, X19).
# WRITES into the camera's RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply ogfilesih2560 "$@"
