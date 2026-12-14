#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# ARRI LogC4 in place of S-Log3 (logc4_fx30_v1: LC16 apply, 100% volatile RAM).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply logc4 "$@"
