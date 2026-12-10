#!/bin/bash
# FX30 (firmware 6.01): READ-ONLY check (H36) for pal25_hevc_422_fx30_v1 (PAL 25p HEVC 4:2:2 10-bit).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE. Zero writes.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply pal25-hevc422-check "$@"
