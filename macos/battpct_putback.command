#!/bin/bash
# FX30 (firmware 6.01): put back third-party battery % and caution skip (battpct_fx30_v1: J38).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply battpct-putback "$@"
