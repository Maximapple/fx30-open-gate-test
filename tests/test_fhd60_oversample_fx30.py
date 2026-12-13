"""Offline verification, AArch64 ELF emulation, and ARM32 Thumb-2 Unicorn tests for FX30 6.01 1080p 59.94p/50p 6K oversampling (fhd60_oversample_fx30_v1, O41/O42).

OFFLINE-EMULATED ONLY — not yet tested on physical hardware (Stage 1 proof in fx30#33).
"""
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from unicorn import UC_ARCH_ARM, UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, UC_MODE_THUMB, Uc
from unicorn import arm64_const as A64
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

BASE = 0x108000
DESIGN_PATH = ROOT / "windows/tools/modding/designs/fhd60_oversample_fx30_v1.json"
HEADER_PATH = CT6 / "helper/expected_sites_fhd60_oversample_fx30_v1.h"

REC_START, REC_END = 0x0046BC00, 0x0046BDD4
LIVE_START, LIVE_END = 0x00A7C1B8, 0x00A7C2F0
IMAGER_FN = 0x008E5838
MODE_CHECK_FN = 0x008E5978
FATAL_LOG_FN = 0x00A91E6C
IMAGER_OBJ = 0x013BD0D8

EXPECTED_HASHES = {
    "O41": ("libJit_fx30_fhd41.so", "8d9a76d709021311db017acd800f7959a4bdb089c0d70346a745058e907a0896"),
    "O42": ("libJit_fx30_fhd42.so", "01a7ae83e9ce0fb6c7a6097df2f53428564871d44a318c163ea3dafd8c4f1e18"),
}

LEAK_PATTERNS = [
    re.compile(p)
    for p in ("/U" + "sers/", r"\." + "para" + "dev", "camera" + "_private", "D08D60" + "1F53D9", "/t" + "mp/(?!jiritsu|jbusy)")
]


def _find_cpapp():
    candidates = []
    if os.environ.get("FX30_CPAPP_B"):
        candidates.append(Path(os.environ["FX30_CPAPP_B"]))
    for var in ("FX30_FW_DIR", "FX30_FW_ROOT"):
        fw = os.environ.get(var)
        if fw:
            candidates.extend([Path(fw) / "nflasha8_unpacked/cpapp-b.bin", Path(fw) / "nflasha8/cpapp-b.bin"])
    candidates.extend([
        ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8/cpapp-b.bin",
        ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin",
    ])
    for p in candidates:
        if p.is_file():
            return p
    return None


def _elf_meta(so_path):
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
    strtab = va2off(tags[5])
    return [cstr(strtab + n) for n in needed], (cstr(strtab + tags[14]) if 14 in tags else "")


def _load_elf_arm64(so_path):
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
    tags = {}
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", elf, o)
        if t == 0:
            break
        if t != 1:
            tags[t] = v
    cstr = lambda o: elf[o:elf.index(b"\0", o)].decode()
    stub_map = {"_Z9dmm_allocjPj": STUB + 0x10, "_Z8dmm_freej": STUB + 0x20, "sen_dma_transfer": STUB + 0x30}
    for base_addr in stub_map.values():
        mu.mem_write(base_addr, struct.pack("<I", 0xD65F03C0))
    for pt_key, sz_key in ((7, 8), (23, 2)):
        if pt_key not in tags:
            continue
        ro = va2off(tags[pt_key])
        for o in range(ro, ro + tags[sz_key], 24):
            r_off, r_info, r_add = struct.unpack_from("<QQq", elf, o)
            rt, sym = r_info & 0xFFFFFFFF, r_info >> 32
            if rt == 1027:
                mu.mem_write(SOB + r_off, struct.pack("<Q", SOB + r_add))
            elif rt in (1025, 1026):
                nm = cstr(va2off(tags[5]) + struct.unpack_from("<I", elf, va2off(tags[6]) + sym * 24)[0])
                mu.mem_write(SOB + r_off, struct.pack("<Q", stub_map[nm]))
    inits = [struct.unpack_from("<Q", mu.mem_read(SOB + tags[25] + i, 8))[0] for i in range(0, tags[27], 8)]
    return mu, inits, SOB, STUB, BUF, PHYS, STACK, STOP


def _run_write_elf(so_path, cp_ram, fail_write_once=False, fail_readback_after=None, fail_readback_once=False, pre_existing_result=False):
    mu, inits, _SOB, STUB, BUF, PHYS, STACK, STOP = _load_elf_arm64(so_path)
    state = {"reads": [], "writes": [], "readback_writes": 0, "failed_once": False, "failed_write_once": False, "files": {}, "next_fd": 10}
    if pre_existing_result:
        state["files"]["/tmp_wbshd/readcheck_result.txt"] = b"already"

    def rstr(va):
        out = bytearray()
        while len(out) < 256:
            b = mu.mem_read(va + len(out), 1)
            if b == b"\0":
                break
            out += b
        return out.decode()

    def on_code(_uc, addr, _sz, _ud):
        if addr == STUB + 0x10:
            hp = mu.reg_read(A64.UC_ARM64_REG_X1)
            mu.mem_write(hp, struct.pack("<I", 1))
            mu.reg_write(A64.UC_ARM64_REG_X0, PHYS)
        elif addr == STUB + 0x20:
            mu.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif addr == STUB + 0x30:
            d = mu.reg_read(A64.UC_ARM64_REG_X0)
            s = mu.reg_read(A64.UC_ARM64_REG_X1)
            dst = mu.reg_read(A64.UC_ARM64_REG_X2)
            sz = mu.reg_read(A64.UC_ARM64_REG_X3)
            if d == 0:
                off = s - BASE
                assert s >= BASE and off + sz <= len(cp_ram), f"oob read 0x{s:08x}"
                mu.mem_write(BUF + (dst - PHYS), bytes(cp_ram[off:off + sz]))
                state["reads"].append(s)
                if fail_readback_once and state["readback_writes"] >= 1 and not state["failed_once"]:
                    state["failed_once"] = True
                    mu.mem_write(BUF + (dst - PHYS), bytes([cp_ram[off] ^ 0xFF]) + bytes(cp_ram[off + 1:off + sz]))
                elif fail_readback_after is not None and state["readback_writes"] >= fail_readback_after:
                    mu.mem_write(BUF + (dst - PHYS), bytes([cp_ram[off] ^ 0xFF]) + bytes(cp_ram[off + 1:off + sz]))
                rc = 0
            else:
                off = dst - BASE
                assert dst >= BASE and off + sz <= len(cp_ram), f"oob write 0x{dst:08x}"
                if fail_write_once and len(state["writes"]) >= 1 and not state["failed_write_once"]:
                    state["failed_write_once"] = True
                    rc = 1
                else:
                    cp_ram[off:off + sz] = bytes(mu.mem_read(BUF + (s - PHYS), sz))
                    state["writes"].append(dst)
                    state["readback_writes"] += 1
                    rc = 0
            mu.reg_write(A64.UC_ARM64_REG_X0, rc)

    def on_intr(_uc, intno, _ud):
        assert intno == 2
        nr = mu.reg_read(A64.UC_ARM64_REG_X8)
        x0 = mu.reg_read(A64.UC_ARM64_REG_X0)
        x1 = mu.reg_read(A64.UC_ARM64_REG_X1)
        x2 = mu.reg_read(A64.UC_ARM64_REG_X2)
        if nr == 56:
            path = rstr(x1)
            if path == "/dev/mem":
                mu.reg_write(A64.UC_ARM64_REG_X0, 5)
            elif (x2 & 0xC0) == 0xC0 and path in state["files"]:
                mu.reg_write(A64.UC_ARM64_REG_X0, (-17) & 0xFFFFFFFFFFFFFFFF)
            else:
                fd = state["next_fd"]
                state["next_fd"] += 1
                state["files"][path] = bytearray()
                state[fd] = path
                mu.reg_write(A64.UC_ARM64_REG_X0, fd)
        elif nr == 64:
            if x0 in state:
                state["files"][state[x0]] += bytes(mu.mem_read(x1, x2))
            mu.reg_write(A64.UC_ARM64_REG_X0, x2)
        elif nr == 222:
            mu.reg_write(A64.UC_ARM64_REG_X0, BUF)
        elif nr in (57, 175, 215):
            mu.reg_write(A64.UC_ARM64_REG_X0, 0)
        else:
            raise AssertionError(f"unexpected syscall {nr}")

    mu.hook_add(UC_HOOK_CODE, on_code)
    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0x80000)
    for fn in inits:
        mu.reg_write(A64.UC_ARM64_REG_X30, STOP)
        mu.emu_start(fn, STOP, count=2_000_000)
    return state["files"].get("/tmp_wbshd/readcheck_result.txt", b"").decode(), state


def _run_thumb_branch(cp_bytes, fn_addr, r0, r1, r2, r3, allowed_modes):
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(0x100000, 0x1200000)
    uc.mem_write(BASE, cp_bytes)
    uc.mem_map(0x20000000, 0x10000)
    sp = 0x20008000
    uc.mem_write(sp, struct.pack("<I", 0))
    ret_addr = 0x2000FF00

    uc.reg_write(UC_ARM_REG_SP, sp)
    uc.reg_write(UC_ARM_REG_LR, ret_addr | 1)
    uc.reg_write(UC_ARM_REG_R0, r0)
    uc.reg_write(UC_ARM_REG_R1, r1)
    uc.reg_write(UC_ARM_REG_R2, r2)
    uc.reg_write(UC_ARM_REG_R3, r3)

    checked, fatals = [], []

    def hook(emu, addr, _size, _ud):
        if addr == IMAGER_FN:
            emu.reg_write(UC_ARM_REG_R0, IMAGER_OBJ)
            emu.reg_write(UC_ARM_REG_PC, emu.reg_read(UC_ARM_REG_LR))
        elif addr == MODE_CHECK_FN:
            mode = emu.reg_read(UC_ARM_REG_R1)
            checked.append(mode)
            emu.reg_write(UC_ARM_REG_R0, 1 if mode in allowed_modes else 0)
            emu.reg_write(UC_ARM_REG_PC, emu.reg_read(UC_ARM_REG_LR))
        elif addr == FATAL_LOG_FN:
            fatals.append((emu.reg_read(UC_ARM_REG_R2), emu.reg_read(UC_ARM_REG_R3)))
            emu.reg_write(UC_ARM_REG_R0, 0)
            emu.reg_write(UC_ARM_REG_PC, emu.reg_read(UC_ARM_REG_LR))

    uc.hook_add(UC_HOOK_CODE, hook)
    uc.emu_start(fn_addr | 1, ret_addr, count=2000)
    return uc.reg_read(UC_ARM_REG_R0), checked, fatals


class Fhd60OversampleFx30Test(unittest.TestCase):
    def test_pins_levels_sizes_and_no_leaks(self):
        for step, (name, sha) in EXPECTED_HASHES.items():
            self.assertIn(step, fx30_run.WRITE_STEPS)
            self.assertEqual(fx30_run.WRITE_STEPS[step][:2], (name, sha))
            self.assertEqual(fx30_run.PINS[step], (name, sha))
            so_path = fx30_run.S3 / name
            self.assertTrue(so_path.is_file(), so_path)
            self.assertLessEqual(so_path.stat().st_size, 65520)
            self.assertEqual(hashlib.sha256(so_path.read_bytes()).hexdigest(), sha)
            needed, soname = _elf_meta(so_path)
            self.assertEqual(needed, ["libsencore.so"])
            self.assertEqual(soname, "libJit.so")

        vals = [fx30_run.LEVELS[k] for k in fx30_run.WRITE_STEPS]
        self.assertEqual(len(vals), len(set(vals)))
        lower_keys = [k.lower() for k in fx30_run.WRITE_STEPS]
        self.assertEqual(len(lower_keys), len(set(lower_keys)))

        so_lower = [p.name.lower() for p in fx30_run.S3.glob("*.so")]
        self.assertEqual(len(so_lower), len(set(so_lower)))
        contrib_so = [p.name.lower() for p in (ROOT / "contrib").rglob("*.so")]
        self.assertTrue(set(so_lower).isdisjoint(set(contrib_so)))

        for p in (
            DESIGN_PATH,
            HEADER_PATH,
            CT6 / "helper/fhd60_oversample.c",
            ROOT / "windows/tools/modding/fx30/gen_fx30_fhd60_oversample.py",
            ROOT / "contrib/fx30/fhd60_oversample/README.md",
            Path(__file__),
        ):
            txt = p.read_text(encoding="utf8")
            for pat in LEAK_PATTERNS:
                self.assertIsNone(pat.search(txt), f"leak match {pat.pattern!r} in {p}")

    def test_design_header_and_disjointness(self):
        design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
        self.assertEqual(design["design"], "fhd60_oversample_fx30_v1")
        self.assertEqual(len(design["patches"]), 4)
        self.assertEqual(len(design["guards"]), 7)
        hdr = HEADER_PATH.read_text(encoding="utf8")
        for p in design["patches"]:
            self.assertIn(p["ram_address"], hdr)
        for g in design["guards"]:
            self.assertIn(g["ram_address"], hdr)

        patch_addrs = {int(p["ram_address"], 16) for p in design["patches"]}
        for p in patch_addrs:
            for g in design["guards"]:
                ga = int(g["ram_address"], 16)
                self.assertFalse(ga < p + 4 and p < ga + g["length"])

        for other_json in ("ibisroll_fx30_v1.json", "ddxbase_fx30_v1.json", "ogsq_fx30_v2.json", "outsz2560_fx30_v1.json", "lcd32dsq_fx30_v1.json"):
            od = json.loads((ROOT / "windows/tools/modding/designs" / other_json).read_text(encoding="utf8"))
            for op in od.get("patches", od.get("sites", [])):
                addr_s = op.get("ram_address") or op.get("address") or op.get("addr")
                if not addr_s:
                    continue
                oa = int(addr_s, 16)
                ol = op.get("length") or (len(op["old"]) // 2 if "old" in op else 4)
                for pa in patch_addrs:
                    self.assertFalse(oa < pa + 4 and pa < oa + ol, f"overlap with {other_json} at 0x{pa:x}")

    def test_launchers_kit_options_and_apply_plans(self):
        for rel in (
            "macos/fhd60_oversample_apply.command",
            "macos/fhd60_oversample_putback.command",
            "windows/fhd60_oversample_apply.cmd",
            "windows/fhd60_oversample_putback.cmd",
        ):
            p = ROOT / rel
            self.assertTrue(p.is_file(), rel)
            if rel.endswith(".command"):
                self.assertTrue(os.access(p, os.X_OK), f"Not executable: {rel}")

        ko = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        action_args = [a["args"] for a in ko["actions"]]
        self.assertIn(["fhd60-oversample"], action_args)
        self.assertIn(["fhd60-oversample-putback"], action_args)
        self.assertIn("--fhd60-oversample", ko["extra"])

        self.assertEqual(fx30_apply.STEPS["fhd60-oversample"], ("O41",))
        self.assertEqual(fx30_apply.STEPS["fhd60-oversample-putback"], ("O42",))

        def run(*args):
            return subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), *args],
                capture_output=True, text=True, encoding="utf8", errors="replace",
            )

        for args, needle in (
            (("fhd60-oversample", "--selftest"), "Self-test only"),
            (("fhd60-oversample-putback", "--selftest"), "Self-test only"),
            (("fhd60-oversample", "--dry-run"), "Dry run only"),
            (("screen", "--fhd60-oversample", "--selftest"), "O41"),
            (("screen-putback", "--fhd60-oversample", "--selftest"), "O42"),
        ):
            r = run(*args)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn(needle, r.stdout)

        bad = run("apply", "--fhd60-oversample", "--dry-run")
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("incompatible", bad.stderr + bad.stdout)

        for step in ("O41", "O42"):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "fx30_run.py"), step, "--selftest"],
                capture_output=True, text=True, encoding="utf8", errors="replace",
            )
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("all checks passed", r.stdout)

        saved = fx30_run.WHICH
        try:
            fx30_run.WHICH = "O41"
            res = fx30_run.check_result(b"readcheck 1 level 41\neuid 0\n== level 41\nDONE: ok\n== done, bytes written before this line: 0\n")
            self.assertTrue(res["header_ok"] and res["s3"]["ok"])
        finally:
            fx30_run.WHICH = saved

    def test_aarch64_elf_emulation_full_lifecycle(self):
        design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
        cpapp = _find_cpapp()
        if cpapp is not None:
            stock = cpapp.read_bytes()
        else:
            buf = bytearray(0x1040000 - BASE)
            for p in design["patches"]:
                off = int(p["file_off"], 16)
                buf[off:off + 4] = bytes.fromhex(p["old"])
            for g in design["guards"]:
                off = int(g["file_off"], 16)
                buf[off:off + g["length"]] = bytes.fromhex(g["bytes"])
            stock = bytes(buf)

        o41 = fx30_run.S3 / fx30_run.WRITE_STEPS["O41"][0]
        o42 = fx30_run.S3 / fx30_run.WRITE_STEPS["O42"][0]

        ram = bytearray(stock)
        # 1. Apply O41 -> DONE
        out1, st1 = _run_write_elf(o41, ram)
        self.assertTrue(out1.startswith("readcheck 1 level 41\n"), out1)
        self.assertIn("DONE: every site holds the target bytes; 2 full pages verified", out1)
        self.assertEqual(len(st1["writes"]), 2)
        for p in design["patches"]:
            off = int(p["file_off"], 16)
            self.assertEqual(ram[off:off + 4], bytes.fromhex(p["new"]))
        applied = bytes(ram)

        # 2. Idempotent re-apply -> NOTHING TO DO
        out2, st2 = _run_write_elf(o41, ram)
        self.assertIn("NOTHING TO DO:", out2)
        self.assertEqual(st2["writes"], [])

        # 3. Putback O42 -> DONE, bit-exact stock
        out3, st3 = _run_write_elf(o42, ram)
        self.assertTrue(out3.startswith("readcheck 1 level 42\n"), out3)
        self.assertIn("DONE: every site holds the stock bytes; 2 full pages verified", out3)
        self.assertEqual(len(st3["writes"]), 2)
        self.assertEqual(bytes(ram), stock)

        # 4. Idempotent putback -> NOTHING TO DO
        out4, st4 = _run_write_elf(o42, ram)
        self.assertIn("NOTHING TO DO:", out4)
        self.assertEqual(st4["writes"], [])

        # 5. Sensor-window guard refusal (L5 active) -> zero writes
        for g in [x for x in design["guards"] if x["kind"] == "sensor_window"]:
            dirty = bytearray(stock)
            dirty[int(g["file_off"], 16)] ^= 0x11
            snap = bytes(dirty)
            out_sg, st_sg = _run_write_elf(o41, dirty)
            self.assertIn("NOT DONE: stock sensor-window guard refused", out_sg)
            self.assertEqual(st_sg["writes"], [])
            self.assertEqual(bytes(dirty), snap)

        # 6. Code-anchor guard refusal on apply and putback -> zero writes
        for g in [x for x in design["guards"] if x["kind"] == "code_anchor"]:
            dirty = bytearray(stock)
            dirty[int(g["file_off"], 16)] ^= 0xFF
            out_ca, st_ca = _run_write_elf(o41, dirty)
            self.assertIn("NOT DONE: code anchor guard refused", out_ca)
            self.assertEqual(st_ca["writes"], [])

            dirty_p = bytearray(applied)
            dirty_p[int(g["file_off"], 16)] ^= 0xFF
            out_cp, st_cp = _run_write_elf(o42, dirty_p)
            self.assertIn("NOT DONE: code anchor guard refused", out_cp)
            self.assertEqual(st_cp["writes"], [])

        # 7. Mixed / foreign site bytes refusal -> zero writes
        mixed = bytearray(stock)
        off0 = int(design["patches"][0]["file_off"], 16)
        mixed[off0:off0 + 4] = bytes.fromhex(design["patches"][0]["new"])
        out_mx, st_mx = _run_write_elf(o41, mixed)
        self.assertIn("NOT DONE: global precheck refused", out_mx)
        self.assertEqual(st_mx["writes"], [])

        # 8. DMA write / readback failure rollback -> original pages restored; persistent failure -> battery pull required
        rb = bytearray(stock)
        out_rb, _ = _run_write_elf(o41, rb, fail_readback_once=True)
        self.assertIn("NOT DONE: original pages restored and verified", out_rb)
        self.assertEqual(bytes(rb), stock)

        rb_inc = bytearray(stock)
        out_inc, _ = _run_write_elf(o41, rb_inc, fail_readback_after=1)
        self.assertIn("NOT DONE: battery pull required", out_inc)

        rb_p = bytearray(applied)
        out_rbp, _ = _run_write_elf(o42, rb_p, fail_write_once=True)
        self.assertIn("NOT DONE: original pages restored and verified", out_rbp)
        self.assertEqual(bytes(rb_p), applied)

        # 9. O_EXCL refuses when readcheck_result.txt already exists
        noop = bytearray(stock)
        out_ex, st_ex = _run_write_elf(o41, noop, pre_existing_result=True)
        self.assertEqual(out_ex, "already")
        self.assertEqual(st_ex["writes"], [])
        self.assertEqual(st_ex["reads"], [])

    def test_arm32_thumb2_cpapp_end_to_end(self):
        cpapp = _find_cpapp()
        if cpapp is None:
            self.skipTest("FX30 6.01 cpapp-b.bin not present (set FX30_CPAPP_B or FX30_FW_DIR)")
        stock = cpapp.read_bytes()
        design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
        self.assertEqual(hashlib.sha256(stock).hexdigest(), design["artifact_sha256"]["cpapp-b.bin"])

        # DriveModeArr + stream0 verification
        mode_ids = struct.unpack_from("<31I", stock, 0x00D10D68 - BASE)
        s0_0b20 = struct.unpack_from("<19H", stock, 0x00E0278A - BASE + mode_ids.index(0x0B20) * 38)
        s0_0820 = struct.unpack_from("<19H", stock, 0x00E0278A - BASE + mode_ids.index(0x0820) * 38)
        self.assertEqual((s0_0b20[4], s0_0b20[13]), (1984, 1116))
        self.assertEqual((s0_0820[4], s0_0820[13]), (5952, 3348))

        # Patch RAM via compiled O41 ELF, then verify Capstone Thumb-2 round-trip
        ram = bytearray(stock)
        _run_write_elf(fx30_run.S3 / fx30_run.WRITE_STEPS["O41"][0], ram)
        patched = bytes(ram)

        md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        patch_addrs = {int(p["ram_address"], 16) for p in design["patches"]}
        for name, start, end in (("RecGetMode", REC_START, REC_END), ("LiveGetMode", LIVE_START, LIVE_END)):
            si = list(md.disasm(stock[start - BASE:end - BASE], start))
            pi = list(md.disasm(patched[start - BASE:end - BASE], start))
            self.assertEqual(len(si), len(pi), name)
            diffs = [s.address for s, p in zip(si, pi) if s.bytes != p.bytes]
            self.assertEqual(len(diffs), 2, name)
            self.assertTrue(set(diffs).issubset(patch_addrs))

        high_fps = {0x0520, 0x0820, 0x0B20, 0x2820, 0x0521, 0x0821, 0x0B21}
        low_fps = high_fps | {0x0580, 0x0880, 0x0B80, 0x2880}
        cases = [
            (LIVE_START, (0, 4, 0, 0), high_fps, 0x0B20, 0x0820),
            (LIVE_START, (0, 4, 0, 2), high_fps, 0x0B20, 0x0820),
            (LIVE_START, (0, 3, 0, 0), high_fps, 0x0820, 0x0820),
            (LIVE_START, (0, 3, 0, 2), high_fps, 0x2820, 0x2820),
            (LIVE_START, (0, 2, 0, 0), high_fps, 0x0820, 0x0820),
            (REC_START,  (0, 4, 0, 0), high_fps, 0x0B20, 0x0820),
            (REC_START,  (0, 4, 0, 0), low_fps,  0x0B80, 0x0B80),
            (REC_START,  (0, 3, 0, 0), high_fps, 0x0820, 0x0820),
            (REC_START,  (0, 3, 0, 0), low_fps,  0x0880, 0x0880),
            (REC_START,  (0, 3, 0, 2), high_fps, 0x2820, 0x2820),
        ]
        for fn, args, allowed, exp_s, exp_p in cases:
            s_ret, _, s_fat = _run_thumb_branch(stock, fn, *args, allowed)
            p_ret, _, p_fat = _run_thumb_branch(patched, fn, *args, allowed)
            self.assertEqual((s_fat, p_fat), ([], []))
            self.assertEqual(s_ret, exp_s)
            self.assertEqual(p_ret, exp_p)

        # Putback via compiled O42 ELF restores exact stock cpapp-b.bin
        _run_write_elf(fx30_run.S3 / fx30_run.WRITE_STEPS["O42"][0], ram)
        self.assertEqual(bytes(ram), stock)


if __name__ == "__main__":
    unittest.main()
