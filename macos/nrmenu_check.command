#!/bin/bash
# FX30 (firmware 6.01): READ-ONLY check (C36) for nrmenu_fx30_v1 (RAM-only Video NR menu + Custom Key + 2560p playback classifier).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE. Zero writes.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply nrmenu-check "$@"
