# FX30 6.01 Clean 3:2 HDMI & Cinema OSD (`hdmi32_fx30_v1` + `hdmi32_pro_fx30_v1`)

> **Status: OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE** (for `hdmi32_fx30_v1` `m43..m45` and `hdmi32_pro_fx30_v1` `m46..m48`).
>
> **Related hardware confirmation (`fx30#49`):** The sibling 6-site `hdmi32_fx30_601` design in [`contrib/fx30_hdmi_3x2/`](../../fx30_hdmi_3x2/README.md) (PR #38) was verified on a physical NTSC ILME-FX30 `6.01` stacked on `5.7K` (`K5`, `K16`, `K19`, `S16`) + `ddxbase_fx30_v1` (`E15`, `D16`, `E16`): clean 3:2 HDMI output and **57m 42s continuous XAVC HS 4K 23.98p HEVC, 125.06 GiB (83,004 frames), 0 drops, 0 dead/hot pixels** ([`ArcaneLantern/fx30-open-gate-test#49`](https://github.com/ArcaneLantern/fx30-open-gate-test/issues/49)). `hdmi32_fx30_v1` + `hdmi32_pro_fx30_v1` below extends that clean 3:2 HDMI approach with kit-integrated CLI flags (`--hdmi32` / `--hdmi32-pro`), 4-ratio HDMI anamorphic de-squeeze, and drive-mode-gated Cinema OSD (`panel_aspect == 2`) without touching `S16`'s `0x1e2ce8` guard.

100% volatile coprocessor RAM patches (`cpapp-b.bin` RAM only; zero flash/NVRAM/Backup writes, zero overlap with `lcd32dsq_fx30_v1` `S16`/`S17` or `ddxbase_fx30_v1`). A 10-second battery pull returns the camera to stock.

## Stock vs. Ported on ILME-FX30 6.01

- **Already stock / handled by `S16`**: FX30 6.01 includes 4 De-Squeeze Display menu ratios (`1=1.3x, 2=1.5x, 3=1.65x, 4=2.0x`), and `lcd32dsq_fx30_v1` (`S16`) sets LCD 3:2 `picture_ratio`, LCD `desqueeze_ratio`, and disables `2.0x` 4:3 centre crop at `0x663b0c` / `0x663b3c`.
- **Added by `hdmi32_fx30_v1` (`m43..m45`, `libJit_fx30_hdmi43.so..hdmi45.so`, 15 unique sites / 17 ordered writes, 9 guards)**:
  - `picture_ratio` (`0x1e3024`) HDMI pillarbox path (`fit == 2`, `0x1e3088..0x1e309c`, two-phase chained write at `0x1e3090` so intermediate states never execute torn `strh.w` halfwords, zero overlap with `S16`'s `0x1e3048..0x1e304c`): scales 16:9 HDMI to 3:2 (`1620x1080` in `1920x1080`, `3240x2160` in `3840x2160`).
  - `hdmi_desqueeze_ratio` (`0x1e33a8`): updates all four stock ratios for 3:2 HDMI active area (`1.3x = 20/39`, `1.5x = 4/9` via two-phase chained `0x1e33fc` keeping `tbb [pc, r0]` guarded and `r5` initialized, `1.65x = 40/99` with denominator `0x1e34f8` written before numerator `0x1e34f4` to prevent overshoot, `2.0x = 1/3`) at `0x1e33f8..0x1e3400`, `0x1e345c`, `0x1e3468`, `0x1e34f0..0x1e34f8`.
  - `2.0x` 4:3 centre crop disable at 4-byte aligned `0x663af0` (`69d116f0 -> 69e016f0`, `bne #0x663bc6 -> b #0x663bc6`), keeping standalone `hdmi32` uncropped without colliding with `S16` sites (`0x663b0c`, `0x663b3c`) or `S16` guards (`0x663adc..0x663aec`, `0x663afc..0x663b0c`).
- **Added by `hdmi32_pro_fx30_v1` (`m46..m48`, `libJit_fx30_hdmi46.so..hdmi48.so`, 70 sites, 9 guards)**:
  - Dead-zero executable `.text` tail cave at `0xb797d0..0xb798dc` (strictly `< 0xb7a000` `.rodata`, pre-guard `0xb797c0`, disjoint from `ddxbase` `0xb79dc0..`): `pillarbox_rect_3x2`, `should_apply_3x2`, `is_open_gate_drive_mode` via `DRV_GLOBAL 0x013bd898` (`0x13bd364 + 0x534`) for FX30 open-gate drive modes `0x820`, `0x880`, `0x890`, `0x8c0`, `0x8d0` (including `0x28xx`).
  - Hook 1 (`0x1e3224`, 4-byte aligned `cmp.w sl, #4` -> `b.w h1_vdf_osd`): preserves 3:2 HDMI OSD rect when `sl == 4`, `[sp+0x30] == 0`, and `is_desqueeze_enabled(sb) != 1` (routing de-squeezed output to stock `0x1e323a`).
  - Hook 2a (`0x661f3c`, 4-byte aligned `blx r1; mov r6, r0` -> `bl h2_save_aspect`): saves `panel_aspect` (`r8`) into unused stack slot `[sp+0x38]`.
  - Hook 2b (`0x662074`, 4-byte aligned `add r1, sp, #0x30; mov r0, r4` -> `bl h2_chunk17_osd`): preserves 3:2 chunk `0x17` OSD rect only on HDMI (`panel_aspect == 2`) when de-squeeze is off.
- **Ordering**: `WORDS_ORDERED 1` writes cave & literals first and hooks last on apply, and unhooks strictly before zeroing the cave on putback.

## Usage

```bash
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py hdmi32 --dry-run
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py hdmi32-pro --selftest
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py apply --hdmi32 --hdmi32-pro --selftest
```
