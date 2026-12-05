#!/bin/bash
# FX30 (firmware 6.01): put back Focus Magnifier during Bright Monitoring (brightmag_fx30_v1: R38).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply brightmag-putback "$@"
