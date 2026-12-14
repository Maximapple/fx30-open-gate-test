#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# ARRI LogC4 + AWG4 (LC16 + AW16 apply).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply arri-curves "$@"
