#!/bin/bash
# FX30 (firmware 6.01): Put back awb_fx2_fx30_v1 (restore stock +13 AWB White/Ambience bias, A17).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply awb-putback "$@"
