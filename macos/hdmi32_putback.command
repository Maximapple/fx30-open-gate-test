#!/bin/bash
# FX30 (firmware 6.01): Put back hdmi32_fx30_v1 (m45) in volatile coprocessor RAM.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply hdmi32-putback "$@"
