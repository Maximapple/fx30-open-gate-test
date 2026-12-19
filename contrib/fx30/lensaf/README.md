# lensaf_fx30_v1 — Third-Party E-Mount Lens Filter Bypass (ILME-FX30 6.01)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

Optional, strictly RAM-only coprocessor patch (`readcheck.c` LEVEL 16 apply / LEVEL 17 put back) that makes `cp_Mount_IsModelIdFiltered` always return `0` in volatile DMA RAM. Zero flash writes; cleared on battery pull / cold boot.

Reference: `xcsilent/a7iv-video-extensions` commit `ad4f4d63` (`feature=lens-af`).
Background: `Erlla/sony-a7m4-custom-firmware` (`methods/05-third-party-lens-af/`).

## Verified site (`cpapp-b.bin`, load base `0x108000`)

| Field | Value |
|---|---|
| Firmware | `ILME-FX30` `6.01` |
| `cpapp-b.bin` SHA-256 | `2877ba56332e9157bfea7610b2ac8561e6edfbea9c26ff8bafa0531f8fe3a247` |
| Classifier VA (`UpdateModelIdFilter`) | `0x9f1416` (2 callers) |
| Getter VA (`IsModelIdFiltered`) | `0x9f1458` (12 callers) |
| Filter flag VA | `0x161201f` |
| Config byte VA | `0x113c9d7` |
| Aligned 4-byte DMA site | `0x9f1458` (file offset `0x8e9458`, mode `entry`) |
| Stock / Patched hex | `42f21f00` -> `00207047` |

## Built helpers

| Level | File | Size | SHA-256 |
|---|---|---:|---|
| 16 (apply) | `windows/tools/camera_tests/CT6_memory_read_check/helper_fx30/libJit_fx30_level16_lensaf_fx30_v1.so` | 16304 | `2dc13ec16fe329af1f830cb0f03829ffaad76038aa8698744453891705503cc4` |
| 17 (put back) | `windows/tools/camera_tests/CT6_memory_read_check/helper_fx30/libJit_fx30_level17_lensaf_fx30_v1.so` | 16320 | `8cf0214fa19cad683d14fc8da5edc2c0a59f8ba6ee9ea095a28de25c1f7533f9` |

## Scope and safety

- Single atomic 4-byte aligned DMA write, strictly within one 64-byte cache line.
- Non-overlapping bracketing guards verify exact firmware bytes before any write.
- Classifier (`UpdateModelIdFilter`) is untouched and continues recording the raw `model_id >= 0xC000 && (model_id & 0xFFF) != 0xFFF` classification in RAM.
- This bypasses Mechanism 1 (the numeric lens-ID compatibility filter) only. It does not remove separate category/capability/profile-based AF range gates.
- No physical AF speed, tracking, or burst claims are made until tested on real hardware.
