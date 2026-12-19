# FX30 6.01 One-Button Dual Base ISO Toggle (`dualbaseiso_fx30_v1`)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware. FX30 `6.01` only.**

Volatile RAM-only patch for Sony ILME-FX30 firmware `6.01` (`appFw.so`, SHA-256 `72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883`). No flash, NAND, `Backup.bin`, or bootloader files are modified; a 10-second battery pull (cold boot) or `q38` putback restores stock behavior.

## Behavior

- **Active mode**: Movie mode (`*appfw_system_mode() == 3`) when Cine EI is **not** active (`!(*log_on == 1 && *log_mv_on == 1 && *log_mode in (2, 3))`). Log Shooting OFF with stale Cine EI mode still allows toggling.
- **Triggers**:
  - Physical **Trash / Delete (C4)** button (`0x00090000` ON / `0x00090001` OFF / `0x00090002` REPEAT), or
  - Any Custom Key remapped to **Switch Base ISO** (`EVENT_FUNC_CUSTOM_BASE_ISO_SELECT_ON` `0x00200052` / `_OFF` `0x00200053`).
- **Toggle rule**: Reads current Movie/shared ISO property (`get_is_separate_movie_iso() ? *get_movie_iso_prop() : *get_iso_prop()`). If at Low Base ISO (`800`, enum `0x0E`), switches to High Base ISO (`2500`, enum `0x13`); otherwise switches to `800` (`0x0E`). Swallows the trigger event (`KEY_NONE = 0x00000005`).
- **Pass-through**: Stills (`mode == 2`), Playback (`mode == 4`), and active Cine EI (`log_on == 1 && log_mv_on == 1 && log_mode in (2, 3)`) pass straight through to stock handlers untouched.
- **Zero-NVRAM guarantee**:
  - Skips `write_backup_shadow` (`0x027ACC9C` at `0x027E1E3C` and `0x027E1E7C`) while inside toggle (`state.in_toggle == 1`).
  - Hooks `Backup_write` thread & wrapper sites (`0x02EC2588` / `0x02EC25D4`, disjoint from `Backup_write@PLT` at `0x015933A0`) to return `0` without calling `Backup_write` for `BKID_ISO` (`0x02CF032D`) and `BKID_MOVIE_ISO` (`0x02CF138C`) once toggled (`state.active == 1`).
- **RX cave / RW state**:
  - RX cave `0x01588000..0x01588800` (86 dead `.rela.dyn` `R_AARCH64_ABS64` 0-addend records).
  - RW state `0x09DC95C0..0x09DC9600` (inside `PT_LOAD[1]` zero-BSS page `0x09DC9000..0x09DC99F8`).
  - Pinned steps `q36` (check), `q37` (apply), `q38` (putback).

## Pinned Helper Libraries

| Step | File | Size | SHA-256 |
|---|---|---:|---|
| `q36` | `libJit_fx30_q36.so` | 17272 B | `e1ce0f70a37292ccc0cce1c8df454196adfcbe8217f769292329c89931dcfb0a` |
| `q37` | `libJit_fx30_q37.so` | 18824 B | `f8fb7c7c0d6a790f44c8bfabdd7bba90c7924f47a252236a5dc1e16bdf41a782` |
| `q38` | `libJit_fx30_q38.so` | 18856 B | `9ec3d0def02d304a76ac93ac2203cda8590af69e49e6335fd36e1227173092eb` |
