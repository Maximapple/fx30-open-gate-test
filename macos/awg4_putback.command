#!/bin/bash
# FX30 (firmware 6.01): OPTIONAL, OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# Restore stock S-Gamut3.Cine Table A matrices (awg4_fx30_v1: AW17 putback).
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply awg4-putback "$@"
