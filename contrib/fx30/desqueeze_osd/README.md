# FX30 6.01 De-Squeeze AF/Tracking Fix & 1.7x / 1.8x Ratios (`desqueeze_af_fx30_v1` + `anamorphic_17_18x_fx30_v1`)

> **Status: OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.**

100% volatile coprocessor RAM patches (`cpapp-b.bin` RAM only; zero flash/NVRAM/Backup writes, zero overlap with `lcd32dsq_fx30_v1` `S16`, `hdmi32_fx30_v1` `m44`, `hdmi32_pro_fx30_v1` `m47`, or `ddxbase_fx30_v1`). A 10-second battery pull returns the camera to stock.

## Stock vs. Ported on ILME-FX30 6.01

- **Already stock**: FX30 6.01 includes codes `1..4` (`1.3x, 1.5x, 1.6x/1.65, 2.0x`) in `SetDeSqueeze` (`0x65e028: cmp r1, #5`), `desqueeze_ratio` (`0x1e2f10`), and `hdmi_desqueeze_ratio` (`0x1e33a8`). Neither `1.7x` nor `1.8x` is stock.
- **Added by `desqueeze_af_fx30_v1` (`d43..d45`, `libJit_fx30_dsq43.so..dsq45.so`, 96 sites, 6 guards)**:
  - Executable `.text` tail cave at `0xb79960..0xb79ad8` (`< 0xb7a000` `.rodata`, pre-guard `0xb79950`).
  - Hooks `cpActAfWindow` at 4-byte aligned `0x128510` and `cpActTrackingFrame` at 4-byte aligned `0x129490` (using `ret_idx_tbl 0xbfa950` and frame tables `0xde78dc` / `0xde79cc`), relaxing LCD vertical Y/H bounds under stretched De-Squeeze Display and adding a clean HDMI (`panel_idx == 2`) rect gate (`0 <= x, y`, `w >= 160`, `h >= 160`, `x + w <= 645`, `y + h <= 485`).
- **Added by `anamorphic_17_18x_fx30_v1` (`d46..d48`, `libJit_fx30_dsq46.so..dsq48.so`, 90 sites, 8 guards)**:
  - Executable `.text` tail cave at `0xb79b80..0xb79cdc` (`< 0xb7a000` `.rodata`, pre-guard `0xb79b70`).
  - Expands `SetDeSqueeze` at 4-byte aligned `0x65e028` (`01780529 -> 01780729`: `cmp r1, #5 -> #7`) to accept codes `5` (`1.7x`) & `6` (`1.8x`) alongside stock `1..4`.
  - Hooks `desqueeze_ratio` at 4-byte aligned `0x1e2f34` and `hdmi_desqueeze_ratio` at 4-byte aligned `0x1e33bc` (checking `S16` byte `0x1e304a == 2` for LCD, `hdmi32` byte `0x1e3090 == 2` for HDMI, else FX30 open-gate drive modes `0x820/0x880/0x890/0x8c0/0x8d0` via `DRV_GLOBAL 0x013bd898`).
- **Ordering**: `WORDS_ORDERED 1` writes caves first and hooks last on apply, and unhooks strictly before zeroing caves on putback.

## Usage

```bash
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py desqueeze-af --dry-run
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py anamorphic-17-18x --selftest
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py apply --desqueeze-af --anamorphic-17-18x --selftest
```
