#!/bin/bash
# FX30 (firmware 6.01): Put back hdmi32_pro_fx30_v1 (m48) in volatile coprocessor RAM.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply hdmi32-pro-putback "$@"
