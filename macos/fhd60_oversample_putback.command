#!/bin/bash
# FX30 (firmware 6.01): put back 6K-oversampled 1080p 59.94p/50p (fhd60_oversample_fx30_v1: O42 putback).
# WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply fhd60-oversample-putback "$@"
