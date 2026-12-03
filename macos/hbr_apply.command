#!/bin/bash
# FX30 (firmware 6.01): apply higher bitrates (200/300 Mbps for 40 4K Long-GOP profiles, G19; offline-emulated only, NOT yet run on physical FX30 hardware).
# Works standalone or with 3840x2560 open gate (L19/N19); refuses cleanly if 5.7K (K19/M19) is applied. Use a fast card (V60/V90 or CFexpress Type A).
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply hbr "$@"
