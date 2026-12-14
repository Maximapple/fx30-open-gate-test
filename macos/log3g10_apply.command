#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# RED Log3G10 (v3) in place of S-Log3 (log3g10_fx30_v1: LG16 apply, 100% volatile RAM).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply log3g10 "$@"
