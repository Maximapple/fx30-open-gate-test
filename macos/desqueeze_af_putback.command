#!/bin/bash
# FX30 (firmware 6.01): Put back desqueeze_af_fx30_v1 (d45) in volatile coprocessor RAM.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply desqueeze-af-putback "$@"
