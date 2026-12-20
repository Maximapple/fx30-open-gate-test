#!/bin/bash
# FX30 (firmware 6.01): OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# 5.7K volatile open gate putback (KV44).
# WRITES into camera RAM only (zero writes to 0x0155d630 / BKID 0x00030072). A cold boot returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply putback57-vol "$@"
