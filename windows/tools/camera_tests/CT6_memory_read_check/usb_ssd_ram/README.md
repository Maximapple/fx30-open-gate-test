# RAM-Only USB-C 3.0 SSD Slot-2 Redirection (`FX30 6.01`)

> **Status: OFFLINE-EMULATED ONLY — not yet tested on physical hardware.**

Clean, hardened, **100% RAM-only** port of USB-C 3.0 SuperSpeed Host + Slot-2 (`0x1010`) redirection to `/dev/sda` for Sony **ILME-FX30 (Ver. 6.01)**, audited from `SonyHax/fx3-open-gate-research/usb-ssd-standalone/`.

This is an ordinary USB RAM-only kit tool (not a start-up loader installed on flash). Pulling the battery reverts everything to factory stock.

## Dual-Slot Safety & Hardening vs Upstream
- **Slot policy:** Dual-slot body. `libInfraMediaCommon.so` and `libInfraMediaConfig.so` are byte-identical to ILME-FX3 7.02 / ILME-FX3A 2.02. Redirects Slot 2 (`0x1010 -> /nondev/rm2`); Slot 1 (`0x1000`) untouched.
- **Zero `/dev/mem` RW mapping** and **zero `/proc/udm/*` writes**. Logs go to `/tmp_wbshd/usb_ssd_ram.log` (re-run over USB to fetch and clear).
- **Stock-only `ensure_stock_usb_kmods()`**: loads only the 7 allowlisted Sony `/usr/kmod/*.ko` modules if absent from `/proc/modules` (`lstat` regular-file + `<= 4 MB` check). All 7 `.ko` files verified present with zero `nflash`/`/setting`/`Backup.bin`/`dmode`/`mmcb` references.
- **Strict old-value guards & ordering:** validates unique `devinfo` match, verifies `old_fn == mcmn_drv_rm_open` (`0x3ba2c`) (or already `mcmn_drv_scsi_open` `0x3e4f8`), preflights all 5 `mcmn_drv_scsi_open` words before any write, and reads back all 5 before flipping `devinfo[i].open`.
- **Exclusive `flock()` lockfile** in RAM (no substring `SIGKILL`).
- **Tally IPC disabled** on FX30 6.01 (queue ID not independently verified on `6.01`).
- **`O_RDONLY` `/dev/sda` detection** (daemon performs zero writes to `/dev/sda`).
- **Hardened `ptrace` remote `ioctl` cleanup** (aligned `svc #0`, bounds-checked stack scratch, unconditional restore & detach).
- **Verified FW hashes:** `libInfraMediaCommon.so` `1ddec7e4d903eaca...`, `libInfraMediaConfig.so` `483548d53dfbe941...` (`mp_infraIns` @ `0x1c478`).

## Limitations & Recovery
- **100% RAM-only:** zero flash writes (`/usr`, `/etc`, `/var`, `/setting`, `Backup.bin` untouched). Pulling the battery reverts everything to factory stock.
- **No suspend/hibernation re-arm:** power-switch suspend/resume may drop USB host mode.
- **Open hardware validation item:** live FX30 6.01 USB-C PD VBUS source current and `MCFG` slot ID `0x1010` path have not yet been observed on physical hardware.

## Build & Offline Verification
```bash
python build_usb_ssd_ram.py
python run_usb_ssd_ram.py --selftest
python -m pytest test_usb_ssd_ram.py -v
```
