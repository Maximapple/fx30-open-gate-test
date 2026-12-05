#!/bin/bash
# FX30 (firmware 6.01): put back tiered <= 400 Mbps card-speed cap (cardspeed400_fx30_v1: W38).
# OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply cardspeed400-putback "$@"
