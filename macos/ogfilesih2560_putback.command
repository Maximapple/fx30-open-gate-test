#!/bin/bash
# FX30 (firmware 6.01): Put back ogfilesih2560_fx30_v1 (restore stock XAVC S-I 4K, X20).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply ogfilesih2560-putback "$@"
