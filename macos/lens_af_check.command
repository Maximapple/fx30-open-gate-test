#!/bin/bash
# FX30 (firmware 6.01): READ-ONLY check (T15) for lens_af_bypass_fx30_v1 (Erlla Method 05 lens AF bypass).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE. Zero writes.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply lens-af-check "$@"
