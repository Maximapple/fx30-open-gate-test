#!/bin/bash
# FX30 (firmware 6.01): Put back nrmenu_fx30_v1 (restore stock leaf 806, Custom Key, playback classifiers, C38).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply nrmenu-putback "$@"
