#!/bin/bash
# FX30 (firmware 6.01): put temporal 3DNR and spatial NR back to stock (U17, Y17).
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply nr-putback "$@"
