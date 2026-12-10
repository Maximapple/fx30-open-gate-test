#!/bin/bash
# FX30 (firmware 6.01): READ-ONLY check (A15) for awb_fx2_fx30_v1 (FX2-style AWB Priority tuning).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE. Zero writes.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply awb-check "$@"
