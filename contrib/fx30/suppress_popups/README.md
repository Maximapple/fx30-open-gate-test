# ILME-FX30 (6.01) Suppress Popups (`hs10bit_fx30_v1` + `ntscpal_fx30_v1`)

**OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

100% volatile RAM-only `appFw.so` patches implementing Erlla Method 13 (`suppress_popups`).
Zero flash, NAND, `Backup.bin`, or `sdboot-loader` writes; a cold boot (battery out for 10 seconds) returns the camera to stock.

## Step Sets

| Step Set | Levels / Steps | Sites | Behavior & Timing |
|---|---|---|---|
| `hs10bit_fx30_v1` | `HS36` (check), `HS37` (apply), `HS38` (putback) | 55 (`seg0`, 220 B) | Suppresses XAVC HS 4:2:2 10bit caution (`0x3bd -> 0x407` `NO_CAUTION_DISPLAY`) across Rec Setting, File Format, 8 caution getters, and 45 option-row builders. **`hs10bit` takes effect immediately in RAM.** |
| `ntscpal_fx30_v1` | `NP36` (check), `NP37` (apply), `NP38` (putback) | 2 (`seg0`, 8 B) | Skips `"Running on NTSC."` (`0x300`) and `"Running on PAL."` (`0x308`) modal checks in `rep_boot_controller::init`. **`ntsc-pal` applies to warm standby/resume cycles only (not cold boot).** |

## Regenerating Libraries

```bash
python contrib/fx30/suppress_popups/build_suppress_popups_fx30.py --appfw /path/to/appFw.so --compile
```
