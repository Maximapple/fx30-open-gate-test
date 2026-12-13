# FX30 6.01 — 6K-Oversampled 1080p 59.94p / 50p (`fhd60_oversample_fx30_v1`, `O41` / `O42`)

**Status:** **OFFLINE-EMULATED ONLY — not yet tested on physical hardware** (these `O41`/`O42` binaries and kit wiring have been verified offline in Capstone + Unicorn ARM32/ARM64 emulation on FX30 6.01 `cpapp-b.bin`; see [`fx30#33`](https://github.com/ArcaneLantern/fx30-open-gate-test/issues/33) and [`contrib/fx30-6.01-1080p-oversample/`](../../fx30-6.01-1080p-oversample/README.md) for `@gudelgado1`'s Stage 1 hardware measurements on an ILME-FX30 6.01 NTSC body).

Integrated FX30 6.01 port with `a6700#21`-style code-anchor and stock sensor-window guards (`fhd60_oversample.c`, steps `O41`/`O42` = levels `3441`/`3442`, `libJit_fx30_fhd41.so` / `libJit_fx30_fhd42.so`).

## What It Changes (`cpapp-b.bin`, load base `0x108000`)

Four Thumb-2 `MOV.W` instructions in `LiveGetMode` and `RecGetMode` redirect 1080p 59.94p (NTSC) / 50p (PAL) from drive mode `0x0B20` (Col 4, `1984x1116` 3×3 line-skipping) to stock 4K60 drive mode `0x0820` (Col 1, `5952x3348` 6K 1:1 readout, `HMAX=340`, `VMAX=3528` NTSC / `4230` PAL, active readout `15.81 ms`). The camera continues to encode `1920x1080`. Volatile coprocessor RAM only; a cold boot (battery pull ~10 s) or `O42` restores stock.

| ID | Function | RAM Address | Page | Stock (`0x0B20`) | Target (`0x0820`) |
|---|---|---:|---:|---|---|
| A1 | `LiveGetMode` | `0x00a7c2b8` | `0x00a7c000` | `4ff43266` (`mov.w r6, #0xb20`) | `4ff40266` (`mov.w r6, #0x820`) |
| A2 | `LiveGetMode` | `0x00a7c2bc` | `0x00a7c000` | `4ff43261` (`mov.w r1, #0xb20`) | `4ff40261` (`mov.w r1, #0x820`) |
| A3 | `RecGetMode` | `0x0046bd9c` | `0x0046b000` | `4ff43266` (`mov.w r6, #0xb20`) | `4ff40266` (`mov.w r6, #0x820`) |
| A4 | `RecGetMode` | `0x0046bda0` | `0x0046b000` | `4ff43261` (`mov.w r1, #0xb20`) | `4ff40261` (`mov.w r1, #0x820`) |

## Safety Guards & Incompatibility with Open Gate `L5` / `B5` / `K5`

Open Gate `L5`/`B5`/`K5` widens `0x0820` from `3348` rows (`15.81 ms`) to `3968` rows (`~18.8 ms`), exceeding the `16.68 ms` 59.94p frame budget. Therefore:
- `fx30_apply.py --fhd60-oversample` refuses to combine with Open Gate `apply`/`putback`/`switch-to-a`/`switch-to-b`.
- `O41` verifies 3 Thumb-2 code anchors on both code pages and 4 read-only stock sensor-window guards (`0x00d10e12`, `0x00e027f0`, `0x00e030e2`, `0x01038d5d`) before any CP write, refusing with `NOT DONE` and zero writes if Open Gate sensor changes are active.

## Usage

- Launchers: `windows/fhd60_oversample_apply.cmd`, `windows/fhd60_oversample_putback.cmd`, `macos/fhd60_oversample_apply.command`, `macos/fhd60_oversample_putback.command`
- CLI: `python fx30_apply.py fhd60-oversample` / `fhd60-oversample-putback` (or `--fhd60-oversample` with compatible independent steps such as `screen` or `ibis-roll-lock`)

## Rebuild & Offline Verification

```sh
python -B windows/tools/modding/fx30/gen_fx30_fhd60_oversample.py
bash windows/tools/camera_tests/CT6_memory_read_check/helper_fx30/build_fx30_write.sh --only-fhd60
pytest tests/test_fhd60_oversample_fx30.py -v
```
