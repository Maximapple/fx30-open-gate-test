#!/bin/bash
# FX30 (firmware 6.01): Put back pal25_hevc_422_fx30_v1 (restore stock AVC High 4:2:2 10-bit VPC, H38).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply pal25-hevc422-putback "$@"
