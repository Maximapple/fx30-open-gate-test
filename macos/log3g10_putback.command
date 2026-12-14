#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# Restore stock S-Log3 gamma LUTs (log3g10_fx30_v1: LG17 putback).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply log3g10-putback "$@"
