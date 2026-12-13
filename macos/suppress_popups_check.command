#!/bin/bash
# Sony FX30 (firmware 6.01): Erlla Method 13 popup suppression read-only check (HS36 + NP36).
# OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# 100% volatile RAM-only appFw.so patches (zero flash, NAND, Backup.bin, or sdboot-loader writes).
# hs10bit takes effect immediately in RAM; ntsc-pal applies to warm standby/resume cycles only (not cold boot).
VERSION="2.0"
printf '\033]0;%s\007' "FX30 Suppress Popups Check (Read-Only) - kit $VERSION"
echo "==== FX30 Suppress Popups Check (Read-Only, HS36 + NP36), kit $VERSION ===="
echo "OFFLINE-EMULATED ONLY — not yet tested on physical hardware."
echo "hs10bit takes effect immediately in RAM; ntsc-pal applies to warm standby/resume cycles only (not cold boot)."
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply --suppress-popups-check "$@"
