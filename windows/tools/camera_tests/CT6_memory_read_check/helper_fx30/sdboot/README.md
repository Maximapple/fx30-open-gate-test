# helper_fx30/sdboot: ILME-FX30 (firmware 6.01) start-up loader, build `fx30boot_v1`

> **STATUS: OFFLINE-EMULATED ONLY — NOT YET RUN ON RAM-ONLY OR PHYSICAL HARDWARE (REQUIRES §5.6 RAM-ONLY RUN + §5.7 EXPLICIT OWNER GO-AHEAD).**
>
> Do **not** install onto any camera's flash (`/etc/fx30boot`, `/etc/ld.so.preload`) until §5.6 (RAM-only run from `/tmp_wbshd/fx30boot` via `W1..W18`, plan `W50..W57`, `W30`) has run on a real FX30 6.01 and the owner gives explicit approval (§5.7) for that install.

## What is in this directory

| File | Role |
|---|---|
| `fx30boot_hook.c` / `fx30boot_hook.so` | Preload hook named in `/etc/ld.so.preload`. Freestanding AArch64 shared object (zero `DT_NEEDED`, zero imports). Reads `/sys/kernel/debug/suspend_stats`, atomically claims `/tmp_wbshd/fx30boot.g<n>` via `O_CREAT \| O_EXCL`, double-forks, closes inherited fds, verifies every payload file in `/etc/fx30boot` against its compiled-in SHA-256 manifest, and execs `fx30boot_helper`. |
| `fx30boot_helper.c` / `fx30boot_helper` | Freestanding static AArch64 ELF (no `PT_INTERP`, no `PT_DYNAMIC`, so `/etc/ld.so.preload` is never loaded into it). Enforces `AGENTS.md` Rules A, B, C, D, and E before any step runs; reads `FX30BOOT/SETTINGS.TXT` or `FX30BOOT.TXT` directly from `/dev/mmcb1` or `/dev/mmcb` (`O_RDONLY`, no `mount`); runs pinned step libraries; monitors `im.elf` for 60 s after the last step before clearing Rule B's attempt counter. |
| `fx30boot_cp.c` / `fx30boot_cp.so` | Coprocessor IPC shim (`soname libsencore.so`) providing `_Z9dmm_allocjPj`, `_Z8dmm_freej`, and `sen_dma_transfer` via FX30 6.01 `libosal_uipc.so` queues (`0x0061003c`, `0x928a0770`) and `/dev/pcidma` ioctl `0x40185001`. |
| `fx30boot_mp_gen.c` | Generated from `helper/readcheck.c` with `MP_EDITS`: levels 18–20 (`X60`, `X62`–`X67`) operating on `im.elf` via `/proc/<pid>/maps` and `/proc/<pid>/mem`, using `O_RDWR` without `O_SYNC` plus `pread64` kernel-view verification for `av-cam.bin`. |
| `fx30boot_read_out_gen.c` | Generated from `helper_fx30/fx30read.c` with `OUT_EDITS`: `X61` read-only check reading `im.elf` maps and memory. |
| `fx30boot_put.c` | Kit staging step (`W1`–`W18`): writes payload chunks to `/tmp_wbshd/fx30boot/<name>.part`, reads back, compares, and renames atomically. RAM only. |
| `fx30boot_ctl.c` | Kit control steps: `W30` (RAM-only run now), `W40` (flash install), `W41` (flash uninstall, unlinks `/etc/ld.so.preload` first), `W42` (read-only status), `W50`–`W57` (RAM plan selection), `W58` / `W59` (create/remove `/etc/fx30boot/off`). |
| `fx30boot_sys.h`, `fx30boot_out.h` | Freestanding AArch64 Linux syscall wrappers, SHA-256 implementation, and kit result framing. |
| `fx30boot_manifest.h`, `fx30boot_hookfile.h`, `fx30boot_plans.h`, `fx30boot_pins.json` | Build-generated manifest, hook record, compiled-in plan allowlist, and SHA-256 pins. |
| `libJit_fx30_{L5,L16,S16,B5,K5,K16}.so` | Copied byte-for-byte from `helper_fx30/` and verified against `fx30_run.py` pinned SHA-256s. |
| `libJit_fx30_X60..X67.so`, `libJit_fx30_W1..W59.so` | Built outside-`im.elf` step libraries and loader management steps. |
| `build_fx30boot.py`, `update_runner.py`, `pins_for_runner.py` | Build script, `fx30_run.py` pin updater, and pin/manifest verifier. |
| `emu/prepare_emu.py`, `emu/emu_fx30boot.py`, `emu/emu_fx30cp_diff.py`, `emu/emu_fx30read_out.py` | Offline Unicorn AArch64 full-stack emulation harness covering `AGENTS.md` §5.1–§5.5. |
| `emu/RESULT_emu_fx30boot.txt` | Recorded output of `emu_fx30boot.py --save-result` (`OFFLINE-EMULATED ONLY`). |

## Plans

All boot-time plans come strictly from `FX30BOOT/SETTINGS.TXT` or `FX30BOOT.TXT` (max 256 bytes, matched against the compiled-in allowlist in `fx30boot_plans.h`; unrecognized or oversized files behave as absent):

- `check`: `X61` (read-only)
- `og2560`: `L5 L16 X62 S16` (put-back: `X63`)
- `og2560nometa`: `L5 L16 X66 S16` (put-back: `X63`)
- `og2560noscreen`: `L5 L16 X62` (put-back: `X63`)
- `og2560b`: `B5 L16 X62 S16` (put-back: `X63`)
- `og2560bnometa`: `B5 L16 X66 S16` (put-back: `X63`)
- `og57`: `K5 K16 X64 S16` (put-back: `X65`)
- `og57nometa`: `K5 K16 X67 S16` (put-back: `X65`)

## Offline Build and Verification

Point `FX30_FW_DEV` at the unpacked FX30 6.01 firmware `0700_part_image/dev` tree:

```sh
FX30_FW_DEV=/path/to/0700_part_image/dev python3 -B build_fx30boot.py
python3 -B pins_for_runner.py --check
FX30_FW_DEV=/path/to/0700_part_image/dev python3 -B emu/prepare_emu.py
FX30_FW_DEV=/path/to/0700_part_image/dev python3 -B emu/emu_fx30boot.py --save-result
FX30_FW_DEV=/path/to/0700_part_image/dev python3 -B emu/emu_fx30cp_diff.py
FX30_FW_DEV=/path/to/0700_part_image/dev python3 -B emu/emu_fx30read_out.py
```

Again: **OFFLINE-EMULATED ONLY — NOT YET RUN ON RAM-ONLY OR PHYSICAL HARDWARE (REQUIRES §5.6 RAM-ONLY RUN + §5.7 EXPLICIT OWNER GO-AHEAD).**
