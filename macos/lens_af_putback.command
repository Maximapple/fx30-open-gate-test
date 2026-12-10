#!/bin/bash
# FX30 (firmware 6.01): Put back lens_af_bypass_fx30_v1 (restore stock Erlla Method 05 lens AF filter, T17).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply lens-af-putback "$@"
