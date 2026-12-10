"""Offline AArch64 + Thumb-2 Unicorn emulation and consistency tests for lens_af_bypass_fx30_v1 (T15/T16/T17).

OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
"""
from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
HELPER_FX30 = CT6 / "helper_fx30"
DESIGN = ROOT / "windows/tools/modding/designs/lens_af_bypass_fx30_v1.json"
WORDS_H = CT6 / "helper/expected_words_lens_af_bypass_fx30_v1.h"
CHECK_H = CT6 / "helper/expected_lens_af_check_fx30_v1.h"

sys.path.insert(0, str(CT6))
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, UC_MODE_THUMB
from unicorn import arm64_const as A64
from unicorn import arm_const as A32

CP_BASE = 0x108000
MAX_LIB_BYTES = 65520


def _find_cpapp() -> Path | None:
    cands = []
    if os.environ.get("FX30_CPAPP_B"):
        cands.append(Path(os.environ["FX30_CPAPP_B"]))
    if os.environ.get("FX30_FW"):
        fw = Path(os.environ["FX30_FW"])
        cands.append(fw / "nflasha8_unpacked/cpapp-b.bin")
        cands.append(fw / "nflasha8/cpapp-b.bin")
    cands.append(ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin")
    cands.append(ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8/cpapp-b.bin")
    for p in cands:
        if p.is_file():
            return p
    return None


def _elf_needed(so_path: Path) -> list[str]:
    elf = so_path.read_bytes()
    off, es, num = struct.unpack_from("<Q", elf, 0x20)[0], *struct.unpack_from("<HH", elf, 0x36)
    ph = [struct.unpack_from("<IIQQQQQQ", elf, off + k * es) for k in range(num)]
    va2off = lambda va: next(p[2] + va - p[3] for p in ph if p[0] == 1 and p[3] <= va < p[3] + p[5])
    dyn = next(p for p in ph if p[0] == 2)
    tags, needed = {}, []
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", elf, o)
        if t == 0:
            break
        needed.append(v) if t == 1 else tags.__setitem__(t, v)
    cstr = lambda o: elf[o:elf.index(b"\0", o)].decode()
    return [cstr(va2off(tags[5]) + n) for n in needed]


def _run_cp_elf(so_path: Path, ram: bytearray, fail_write_nth: int | None = None) -> tuple[str, list[tuple[int, int, int, int]]]:
    elf = so_path.read_bytes()
    off, es, num = struct.unpack_from("<Q", elf, 0x20)[0], *struct.unpack_from("<HH", elf, 0x36)
    ph = [struct.unpack_from("<IIQQQQQQ", elf, off + k * es) for k in range(num)]
    SOB, STUB, BUF, PHYS, STACK, STOP = 0x10000000, 0x20000000, 0x30000000, 0x410000000, 0x40000000, 0x50000000
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A64.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A64.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, size in ((SOB, 0x100000), (STUB, 0x1000), (BUF, 0x2000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(base, size)
    for p in ph:
        if p[0] == 1:
            mu.mem_write(SOB + p[3], elf[p[2]:p[2] + p[5]])
    va2off = lambda va: next(p[2] + va - p[3] for p in ph if p[0] == 1 and p[3] <= va < p[3] + p[5])
    dyn = next(p for p in ph if p[0] == 2)
    tags, needed = {}, []
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", elf, o)
        if t == 0:
            break
        needed.append(v) if t == 1 else tags.__setitem__(t, v)
    cstr = lambda o: elf[o:elf.index(b"\0", o)].decode()
    assert [cstr(va2off(tags[5]) + n) for n in needed] == ["libsencore.so"]
    name = lambda i: cstr(va2off(tags[5]) + struct.unpack_from("<I", elf, va2off(tags[6]) + 24 * i)[0])
    stubs = {"_Z9dmm_allocjPj": STUB, "_Z8dmm_freej": STUB + 16, "sen_dma_transfer": STUB + 32}
    for a in stubs.values():
        mu.mem_write(a, struct.pack("<I", 0xD65F03C0))
    for t, s in ((7, 8), (23, 2)):
        for o in range(va2off(tags[t]), va2off(tags[t]) + tags[s], 24) if t in tags else ():
            where, info, add = struct.unpack_from("<QQq", elf, o)
            val = SOB + add if info & 0xFFFFFFFF == 1027 else stubs[name(info >> 32)]
            mu.mem_write(SOB + where, struct.pack("<Q", val))
    init = [struct.unpack("<Q", mu.mem_read(SOB + tags[25] + o, 8))[0] for o in range(0, tags[27], 8)]

    st = {"out": bytearray(), "dma": [], "writes": 0, "alloc": 0}
    X = lambda n: getattr(A64, f"UC_ARM64_REG_X{n}")

    def hook_code(uc, addr, _sz, _):
        if addr == STUB:
            uc.mem_write(uc.reg_read(X(1)), struct.pack("<I", 0x42))
            uc.reg_write(X(0), PHYS)
            st["alloc"] += 1
        elif addr == STUB + 16:
            assert uc.reg_read(X(0)) == 0x42
            uc.reg_write(X(0), 0)
            st["alloc"] -= 1
        elif addr == STUB + 32:
            d, src, dst, n = (uc.reg_read(X(i)) for i in range(4))
            st["dma"].append((d, src, dst, n))
            if d == 0:
                assert dst == PHYS and n in (64, 4096) and src % 64 == 0
                lo = max(src, CP_BASE)
                hi = min(src + n, CP_BASE + len(ram))
                chunk = bytearray(n)
                if hi > lo:
                    chunk[lo - src:hi - src] = ram[lo - CP_BASE:hi - CP_BASE]
                uc.mem_write(BUF, bytes(chunk))
                uc.reg_write(X(0), 0)
            elif d == 1:
                assert src == PHYS and n == 64 and dst % 64 == 0
                st["writes"] += 1
                if fail_write_nth is not None and st["writes"] == fail_write_nth:
                    uc.reg_write(X(0), 1)
                else:
                    ram[dst - CP_BASE:dst - CP_BASE + n] = bytes(mu.mem_read(BUF, n))
                    uc.reg_write(X(0), 0)
            else:
                raise AssertionError(f"bad dma dir {d}")

    def hook_svc(uc, _i, _):
        nr, a0, a1, a2, a3, a4, a5 = (uc.reg_read(X(i)) for i in (8, 0, 1, 2, 3, 4, 5))
        if nr == 56:
            raw = uc.mem_read(a1, 128)
            path = raw[:raw.index(0)].decode()
            r = 4 if path == "/dev/mem" else 3 if path.endswith("readcheck_result.txt") else -2
        elif nr == 64:
            if a0 == 3:
                st["out"].extend(uc.mem_read(a1, a2))
            r = a2
        elif nr in (57, 61, 63, 175, 215):
            r = 0
        elif nr in (48, 83):
            r = -2
        elif nr == 222:
            assert a0 == 0 and a1 <= 0x2000 and a4 == 4 and a5 == PHYS
            r = BUF
        else:
            raise AssertionError(f"unexpected syscall {nr}")
        uc.reg_write(X(0), r & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_CODE, hook_code, STUB, STUB + 48)
    mu.hook_add(UC_HOOK_INTR, hook_svc)
    for fn in init:
        mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0x80000)
        mu.reg_write(A64.UC_ARM64_REG_LR, STOP)
        mu.emu_start(fn, STOP, count=20_000_000)
    assert st["alloc"] == 0, "DMM buffer leak"
    return st["out"].decode("utf8", "replace"), st["dma"]


def _thumb_run_erlla_info3d(ram: bytearray, lens_id: int) -> tuple[int, int, bytes]:
    """Run FX30 Erlla Method 05 setter 0x9f1416, getter 0x9f1458, and info3D caller 0x3bfade..0x3bfaec."""
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    img_base, img_size = 0x100000, 0x1800000
    obj_base, stack_base, stop = 0x2000000, 0x3000000, 0x4000000
    mu.mem_map(img_base, img_size)
    mu.mem_write(CP_BASE, bytes(ram))
    mu.mem_map(obj_base, 0x1000)
    mu.mem_map(stack_base, 0x4000)

    # Known sentinel bytes in info3D payload (+0x21..+0x3f)
    sentinel = bytes(range(1, 0x41))
    mu.mem_write(obj_base, sentinel)
    mu.mem_write(0x0113C9D7, b"\x00")
    mu.mem_write(0x0161201F, b"\x00")

    def hook_bzero(uc, addr, _sz, _):
        if addr == 0x5C1178:
            dst = uc.reg_read(A32.UC_ARM_REG_R0)
            cnt = uc.reg_read(A32.UC_ARM_REG_R1)
            uc.mem_write(dst, b"\x00" * cnt)
            uc.reg_write(A32.UC_ARM_REG_PC, uc.reg_read(A32.UC_ARM_REG_LR))

    mu.hook_add(UC_HOOK_CODE, hook_bzero, 0x5C1178, 0x5C117C)

    # 1. Run setter 0x9f1416(lens_id)
    mu.reg_write(A32.UC_ARM_REG_SP, stack_base + 0x1000)
    mu.reg_write(A32.UC_ARM_REG_LR, stop | 1)
    mu.reg_write(A32.UC_ARM_REG_R0, lens_id)
    mu.emu_start(0x9F1416 | 1, stop, count=500)
    flag_val = mu.mem_read(0x0161201F, 1)[0]

    # 2. Run getter 0x9f1458()
    mu.reg_write(A32.UC_ARM_REG_SP, stack_base + 0x1000)
    mu.reg_write(A32.UC_ARM_REG_LR, stop | 1)
    mu.reg_write(A32.UC_ARM_REG_R0, 99)
    mu.emu_start(0x9F1458 | 1, stop, count=50)
    getter_val = mu.reg_read(A32.UC_ARM_REG_R0)

    # 3. Run info3D caller 0x3bfade..0x3bfaec with r4=obj_base
    mu.reg_write(A32.UC_ARM_REG_SP, stack_base + 0x1000)
    mu.reg_write(A32.UC_ARM_REG_R4, obj_base)
    mu.emu_start(0x3BFADE | 1, 0x3BFAEC, count=500)
    after_obj = bytes(mu.mem_read(obj_base, 0x40))
    return flag_val, getter_val, after_obj


class LensAfBypassFx30Tests(unittest.TestCase):
    def test_pins_levels_and_design_consistency(self):
        design = json.loads(DESIGN.read_text(encoding="utf8"))
        words_text = WORDS_H.read_text(encoding="utf8")
        check_text = CHECK_H.read_text(encoding="utf8")
        self.assertEqual(design["design"], "lens_af_bypass_fx30_v1")
        self.assertFalse(design["persistent_writes"])
        self.assertIn('#define WORDS_DESIGN "lens_af_bypass_fx30_v1"', words_text)
        for s in design["sites"]:
            self.assertIn(s["ram_address"], words_text)
            self.assertIn(s["ram_address"], check_text)
        for step in ("T15", "T16", "T17"):
            name, sha, _ = fx30_run.WRITE_STEPS[step]
            p = HELPER_FX30 / name
            blob = p.read_bytes()
            self.assertLessEqual(len(blob), MAX_LIB_BYTES)
            self.assertEqual(hashlib.sha256(blob).hexdigest(), sha, step)
            self.assertEqual(_elf_needed(p), ["libsencore.so"])
            for marker in (b"/Users/", b"paradev", b"camera_private", b"D08D601F53D9", b"/tmp/"):
                self.assertNotIn(marker, blob)
        self.assertEqual(len(set(fx30_run.LEVELS.values())), len(fx30_run.LEVELS))
        self.assertEqual(fx30_run.LEVELS["T15"], 2415)
        self.assertEqual(fx30_run.LEVELS["T16"], 2416)
        self.assertEqual(fx30_run.LEVELS["T17"], 2417)

    def test_cli_wiring_launchers_and_kit_options(self):
        self.assertEqual(fx30_apply.STEPS["lens-af-check"], ("T15",))
        self.assertEqual(fx30_apply.STEPS["lens-af-bypass"], ("T15", "T16"))
        self.assertEqual(fx30_apply.STEPS["lens-af-putback"], ("T17",))
        self.assertEqual(fx30_apply.one_session_plan(fx30_apply.STEPS["lens-af-bypass"], True), ("check", "T15", "T16"))

        ui = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        self.assertIn("--lens-af-bypass", ui["extra"])
        for act in (("lens-af-check",), ("lens-af-bypass",), ("lens-af-putback",)):
            self.assertIn(act, [tuple(a["args"]) for a in ui["actions"]])
        for rel in ("macos/lens_af_check.command", "macos/lens_af_apply.command", "macos/lens_af_putback.command",
                    "windows/lens_af_check.cmd", "windows/lens_af_apply.cmd", "windows/lens_af_putback.cmd"):
            self.assertTrue((ROOT / rel).is_file(), rel)

        for cmd in (["lens-af-bypass", "--selftest"], ["lens-af-putback", "--selftest"], ["lens-af-check", "--selftest"],
                    ["lens-af-check", "--dry-run"], ["apply", "--lens-af-bypass", "--dry-run"]):
            r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), *cmd],
                               capture_output=True, text=True, check=True)
            self.assertEqual(r.returncode, 0, cmd)

    def test_elf_lifecycle_refusals_and_rollback(self):
        design = json.loads(DESIGN.read_text(encoding="utf8"))
        cpapp = _find_cpapp()
        self.assertIsNotNone(cpapp, "Set FX30_CPAPP_B or FX30_FW to FX30 6.01 firmware")
        ram0 = bytearray(cpapp.read_bytes())

        t15, t16, t17 = (HELPER_FX30 / fx30_run.PINS[k][0] for k in ("T15", "T16", "T17"))
        ram = bytearray(ram0)

        out, dma = _run_cp_elf(t15, ram)
        self.assertIn("== level 15 verdict: READY:", out)
        self.assertTrue(all(d == 0 for d, _, _, _ in dma))

        out, _ = _run_cp_elf(t16, ram)
        self.assertIn("DONE: every site holds the target bytes (apply)", out)
        for s in design["sites"]:
            fo = int(s["file_off"], 16)
            self.assertEqual(ram[fo:fo + 4], bytes.fromhex(s["new"]))

        out, dma = _run_cp_elf(t16, ram)
        self.assertIn("NOTHING TO DO:", out)
        self.assertTrue(all(d == 0 for d, _, _, _ in dma))

        out, dma = _run_cp_elf(t15, ram)
        self.assertIn("== level 15 verdict: APPLIED:", out)
        self.assertTrue(all(d == 0 for d, _, _, _ in dma))

        ram_pb = bytearray(ram)
        out, _ = _run_cp_elf(t17, ram_pb)
        self.assertIn("DONE: every site holds the target bytes (put back)", out)
        self.assertEqual(ram_pb, ram0)

        # Guard mismatch refuses with 0 writes
        bad_guard = bytearray(ram0)
        g0 = int(design["guards"][0]["file_off"], 16)
        bad_guard[g0] ^= 0xFF
        out, dma = _run_cp_elf(t16, bad_guard)
        self.assertIn("nothing is written", out)
        self.assertTrue(all(d == 0 for d, _, _, _ in dma))

        # Foreign word refuses with 0 writes
        bad_site = bytearray(ram0)
        s0 = int(design["sites"][0]["file_off"], 16)
        bad_site[s0] ^= 0xFF
        out, dma = _run_cp_elf(t16, bad_site)
        self.assertIn("nothing is written", out)
        self.assertTrue(all(d == 0 for d, _, _, _ in dma))

        # Write failure restores exact stock RAM
        rb = bytearray(ram0)
        out, _ = _run_cp_elf(t16, rb, fail_write_nth=1)
        self.assertIn("NOT DONE:", out)
        self.assertEqual(rb, ram0)

    def test_thumb2_erlla_method05_bypass(self):
        cpapp = _find_cpapp()
        self.assertIsNotNone(cpapp, "Set FX30_CPAPP_B or FX30_FW to FX30 6.01 firmware")
        ram0 = bytearray(cpapp.read_bytes())

        # Stock Sony lens (lens_id >> 14 == 2): filter flag stays 0, getter returns 0, info3D preserved
        flag, g, obj = _thumb_run_erlla_info3d(ram0, 0x8001)
        self.assertEqual((flag, g), (0, 0))
        self.assertEqual(obj[0x2A:0x40], bytes(range(0x2B, 0x41)))

        # Stock third-party lens (lens_id >> 14 == 3): setter sets flag=1, getter returns 1, info3D zeroed (+0x2a..+0x3f)
        flag, g, obj = _thumb_run_erlla_info3d(ram0, 0xC001)
        self.assertEqual((flag, g), (1, 1))
        self.assertEqual(obj[0x25:0x40], b"\x00" * 0x1B)

        # Patched via T16 ELF: setter still sets flag=1, getter returns 0, info3D payload preserved!
        ram = bytearray(ram0)
        _run_cp_elf(HELPER_FX30 / fx30_run.PINS["T16"][0], ram)
        flag, g, obj = _thumb_run_erlla_info3d(ram, 0xC001)
        self.assertEqual((flag, g), (1, 0))
        self.assertEqual(obj[0x2A:0x40], bytes(range(0x2B, 0x41)))

        # Putback via T17 ELF restores stock filtering
        _run_cp_elf(HELPER_FX30 / fx30_run.PINS["T17"][0], ram)
        flag, g, obj = _thumb_run_erlla_info3d(ram, 0xC001)
        self.assertEqual((flag, g), (1, 1))
        self.assertEqual(obj[0x25:0x40], b"\x00" * 0x1B)


if __name__ == "__main__":
    unittest.main()
