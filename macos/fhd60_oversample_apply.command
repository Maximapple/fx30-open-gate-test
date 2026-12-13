#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY (not yet tested on physical hardware; Stage 1 in fx30#33):
# 6K-oversampled 1080p 59.94p/50p (fhd60_oversample_fx30_v1: O41 apply; incompatible with Open Gate L5/B5/K5).
# WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply fhd60-oversample "$@"
