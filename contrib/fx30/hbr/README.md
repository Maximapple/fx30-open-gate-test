# Higher Bitrates (`hbr_fx30_v1` / `og_highbitrate_fx30_v1`, steps `G19` / `G20`)

Status: **Offline-emulated only in Unicorn ARM64 (ALL PASS); NOT YET RUN ON PHYSICAL FX30 HARDWARE.**
Ported from the hardware-proven ZV-E1 `og_highbitrate_zv_v1` design (ZV-E1 PR `#38`: `140M -> 299.5 Mbps` actual video bitrate, 0 decode errors).

## What It Does
RAM-only, data-only step (**160 `av-cam.bin` data sites, 0 code sites**, 43 `av-cam.bin` guards + 1 `libmpr.so` ELF guard) that raises the bitrate and codec level of all **40 4K Long-GOP movie profiles** (XAVC HS 4K and XAVC S 4K at **23.98p**, **25p**, and **29.97p**) on the Sony FX30 (ILME-FX30, firmware 6.01):
- **16 high-tier profiles** (`qc` 21, 24, 26 — stock 97M / 140M / 200M): raised to **300.0 Mbps** (`339.97M max`, `340.0M buf`), Level 6.1 (AVC `0x3d`, HEVC `0xb7`) — byte-identical to `K19` (`ogfile57r300m1_fx30_v4`) on all 60 overlapping sites (`60/60 identical, 0 different`).
- **24 mid/low-tier profiles** (`qc` 32, 33, 34, 36, 39, 41 — stock 33M–70M): raised to **200.0 Mbps** (AVC `200M max / 200M buf` Level 6.0 `0x3c`; HEVC `204M max / 204M buf` Level 6.0 `0xb4`).

## Compatibility & Stacking
- Works standalone on stock firmware **or** stacked on top of `3840x2560` open gate (`L19`/`N19`), `avdec8k` (`P29`), `flash` (`F19`), and `cardspeed` (`V19`) — **0 overlapping sites** with any of them.
- **Refuses cleanly (0 writes)** if `5.7K` (`K19` / `M19`, `5760x3840`) is already applied (`width == 3840` guard on profile key 3 at `0x3aaeec`, plus 5.7K already raises 100M settings to 300 Mbps).
- Use a fast SD card (V60 / V90) or CFexpress Type A card for sustained ~300 Mbps writes.

## Usage
```bash
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py hbr
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py hbr-putback
# Or combined with 3840x2560 open gate:
python windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py apply --hbr
```
Or use `macos/hbr_{apply,putback}.command` or `windows/hbr_{apply,putback}.cmd`. A cold boot (10-second battery pull) also returns all sites to stock.

## Verification
- **Offline Unicorn ARM64 emulation (ALL PASS)** in `emulation_result_hbr.txt` (reproducible with `FX30_FW_DIR=/path/to/0700_part_image/dev python -I -B contrib/fx30/hbr/build_hbr.py --verify-only`):
  - **A1:** All 40 4K Long-GOP profiles verified against FX30 6.01 `av-cam.bin`, `60/60` byte-identical to `K19`.
  - **B1–B3:** Compiled `libJit_fx30_G19.so` / `libJit_fx30_G20.so` apply (160 sites, 0 `libmpr.so` writes), re-apply no-op, bit-exact putback on both stock and `L19`-applied memory, `K19` & `M19` conflict refusals + all 204/204 1-bit guard/site refusals (0 writes), and `pread64` pass-1 refusal + post-write readback mismatch rollback (apply & putback).
- **Not yet run on physical FX30 hardware.** Hardware proof exists on ZV-E1 2.02 (PR `#38`: `299.5 Mbps` actual video bitrate, 0 decode errors).
