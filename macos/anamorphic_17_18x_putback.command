#!/bin/bash
# FX30 (firmware 6.01): Put back anamorphic_17_18x_fx30_v1 (d48) in volatile coprocessor RAM.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply anamorphic-17-18x-putback "$@"
