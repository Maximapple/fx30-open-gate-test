#!/bin/bash
# FX30 (firmware 6.01): put higher bitrates (G20) back to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply hbr-putback "$@"
