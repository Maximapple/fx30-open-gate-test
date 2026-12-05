# Tiered V30/V60 Safe Card-Speed Cap `<= 400 Mbps` (FX30, firmware 6.01)

**Status:** `OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE`

An optional, volatile RAM-only step (`cardspeed400_fx30_v1`, steps `W36` check, `W37` apply, `W38` put back) complementing full bypass (`cardspeed`, `V18`/`V19`/`V20`).

## What It Changes (Volatile RAM Only)

In `libmpr.so` (`SHA-256 2ba4e927c2f9eef19802c46adbce8de3902536af300a9827b22356658924e9ce`):
1. **`RateCheck::GetMediaTransferRateInh` (`0x103c88`, `PT_LOAD[0]` code, 2 sites):**
   - `0x103e48`: `mov w0, #0x190` (`00328052`, 400 Mbps) -> `mov w0, #0x78` (`000f8052`, 120 Mbps V30 threshold)
   - `0x103e58`: `cset w1, eq` (`e1179f1a`, require `[x29+0x280] == 4`) -> `mov w1, #1` (`21008052`, accept V30 UHS-I as well as UHS-II V60/V90)
   - Class 10 cards (`<= 120 Mbps`) still fail `rateClass >= 2`.
   - `rateClass 4` (`0x103e74`, `> 600 Mbps && type == 4`), `rateClass 5` (`0x103ea0`, `> 1350 Mbps`), `rateClass 6` (`0x103ec0`, `> 2700 Mbps`), and missing-setting `0x400` are untouched and guarded.
2. **`RateCheck` All-Intra tables (`PT_LOAD[1]` `.data`, `VA - file_off = 0x10000`, 8 1-byte `rateClass` sites):**
   - `Normal_AVC_Intra_4K` (`0x307858..0x3078d0`, `dual=0`, `<= 300 Mbps`):
     - `0x307891` (24p 240M): `4 -> 3`
     - `0x3078a9` (30p 300M): `4 -> 3`
     - `0x3078c1` (25p 250M): `4 -> 3`
     - Leaves `0x307861` (60p 600M), `0x307879` (50p 500M), and all `dual=1` rows untouched at `4` / `5`.
   - `Normal_AVC_Intra_FHD` (`0x307ae0..0x307b58`, `dual=0`, `<= 222 Mbps`):
     - `0x307ae9` (60p 222M): `4 -> 3`
     - `0x307b01` (50p 185M): `4 -> 3`
     - `0x307b19` (24p 89M): `4 -> 3`
     - `0x307b31` (30p 111M): `4 -> 3`
     - `0x307b49` (25p 93M): `4 -> 3`

## Behaviour While Applied

- **Allowed on V30 & V60 (`<= 400 Mbps`):** XAVC HS/S 4K up to 280M/300M (including 4K 120p 280M Long-GOP), XAVC S-I HD (89M–222M), and XAVC S-I 4K 24p/25p/30p (240M–300M).
- **Still blocked on V30 & V60 (`>= 500 Mbps`):** XAVC S-I 4K 50p (500M) and 60p (600M) (`0x4000`), S&Q 4K 120p All-Intra (1000M–1200M, `0x8000`), dual-slot S-I (`0x8000`), and settings missing from Sony's tables (`0x400`).
- **Non-overlapping & mutually exclusive with `cardspeed` (`V18`/`V19`/`V20`):** `V19` sites (`0x103dc8`, `0x103e68`) are untouched and included inside the 636-byte code guard, so `W36`/`W37` refuse with 0 writes if `cardspeed` is already applied.

## Offline Verification

- `build_cardspeed400_fx30.py`: verified 71 end-to-end `RateCheck::GetMediaTransferRateInh` matrix cases on FX30 6.01 `libmpr.so` in Unicorn ARM64.
- `emu_cs400_fx30.py` (`emulation_run.txt`): verified compiled `libJit_fx30_W36.so`, `libJit_fx30_W37.so`, `libJit_fx30_W38.so` across 32 ELF checks (1,848 single-byte guard refusals, `V19` site conflict refusals, 60 write-failure/short/unseen rollback cases, 10 partial states, environment refusals) plus 13 functional `RateCheck::GetMediaTransferRateInh` checks directly on the `W37`-applied and `W38`-restored memory pages.
