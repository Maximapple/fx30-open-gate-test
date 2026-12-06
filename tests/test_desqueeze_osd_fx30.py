"""Offline Unicorn ARM32 Thumb-2, AArch64 ELF, and lifecycle tests for FX30 6.01 De-Squeeze AF/Tracking Fix & 1.7x/1.8x Ratios (d43..d48).

Status: OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
100% volatile RAM-only (zero flash/NVRAM writes).
"""
import json
import os
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from unicorn import (
    UC_ARCH_ARM,
    UC_ARCH_ARM64,
    UC_ERR_WRITE_PROT,
    UC_HOOK_CODE,
    UC_HOOK_INTR,
    UC_MODE_ARM,
    UC_MODE_THUMB,
    UC_PROT_ALL,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
    UcError,
)
from unicorn.arm64_const import (
    UC_ARM64_REG_CPACR_EL1,
    UC_ARM64_REG_LR,
    UC_ARM64_REG_PC,
    UC_ARM64_REG_SP,
    UC_ARM64_REG_X0,
    UC_ARM64_REG_X1,
    UC_ARM64_REG_X2,
    UC_ARM64_REG_X3,
    UC_ARM64_REG_X4,
    UC_ARM64_REG_X5,
    UC_ARM64_REG_X8,
)
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2,
    UC_ARM_REG_FPEXC,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_SP,
)

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
sys.path.insert(0, str(CT6))
import ct1_common as c  # noqa: E402
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

DESIGNS = ROOT / "windows/tools/modding/designs"
HELPER = CT6 / "helper"
CP_BASE = 0x108000
CP_RAM_BASE = 0x00100000
CP_RAM_SIZE = 0x01800000
DRIVE_MODE_ADDR = 0x013BD898


def find_cpapp():
    for var in ("FX30_CPAPP_B", "FX30_CPAPP"):
        env = os.environ.get(var)
        if env and Path(env).is_file():
            return Path(env)
    for rel in (
        "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8/cpapp-b.bin",
        "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin",
    ):
        cand = ROOT / rel
        if cand.is_file():
            return cand
    return None


def parse_elf64(path: Path) -> dict:
    elf = path.read_bytes()
    assert len(elf) <= 65520, f"{path.name}: {len(elf)} > 65520"
    assert elf[:4] == b"\x7fELF" and elf[4] == 2 and elf[5] == 1
    e_type, e_machine = struct.unpack_from("<HH", elf, 0x10)
    assert e_type == 3 and e_machine == 183
    e_phoff = struct.unpack_from("<Q", elf, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", elf, 0x36)
    loads, dyn_ph = [], None
    for k in range(e_phnum):
        pt, pf, poff, pva, _, pfsz, pmsz, _ = struct.unpack_from("<IIQQQQQQ", elf, e_phoff + k * e_phentsize)
        if pt == 1:
            loads.append((pva, pfsz, pmsz, poff, pf))
        elif pt == 2:
            dyn_ph = (pva, pfsz, poff)
    assert dyn_ph is not None
    va2off = lambda va: next(poff + va - pva for pva, pfsz, _, poff, _ in loads if pva <= va < pva + pfsz)
    cstr = lambda off: elf[off : elf.index(b"\0", off)].decode("ascii")
    dyns = []
    off = dyn_ph[2]
    while off < dyn_ph[2] + dyn_ph[1]:
        t, v = struct.unpack_from("<qQ", elf, off)
        off += 16
        if t == 0:
            break
        dyns.append((t, v))
    dmap = {t: v for t, v in dyns}
    strtab = va2off(dmap[5])
    symtab = va2off(dmap[6])
    assert [cstr(strtab + v) for t, v in dyns if t == 1] == ["libsencore.so"]
    assert cstr(strtab + dmap[14]) == "libJit.so"
    assert dmap.get(27, 0) == 8
    _, nchain = struct.unpack_from("<II", elf, va2off(dmap[4]))
    syms, undef = {}, set()
    for si in range(nchain):
        st_name, _, _, st_shndx, _, _ = struct.unpack_from("<IBBHQQ", elf, symtab + si * 24)
        nm = cstr(strtab + st_name) if st_name else ""
        syms[si] = nm
        if si > 0 and st_shndx == 0:
            undef.add(nm)
    assert undef == {"_Z9dmm_allocjPj", "_Z8dmm_freej", "sen_dma_transfer"}, undef
    relas = []
    for bt, st in ((7, 8), (23, 2)):
        if bt in dmap:
            ro = va2off(dmap[bt])
            for j in range(0, dmap[st], 24):
                r_off, r_info, r_add = struct.unpack_from("<QQq", elf, ro + j)
                relas.append((r_off, r_info & 0xFFFFFFFF, r_info >> 32, r_add))
    return {"bytes": elf, "loads": loads, "init_array_va": dmap[25], "syms": syms, "relas": relas}


def run_elf_on_ram(elf_info: dict, ram: bytearray, fail_on_write_num=None, corrupt_readback_after=None):
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(UC_ARM64_REG_CPACR_EL1, mu.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    SO_BASE, STUB_BASE, DMA_BUF, DMA_PHYS = 0x10000000, 0x20000000, 0x30000000, 0x410000000
    STACK, STOP = 0x40000000, 0x50000000
    for b, sz in ((SO_BASE, 0x100000), (STUB_BASE, 0x1000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(b, sz)
    mu.mem_map(DMA_BUF, 0x2000, UC_PROT_READ)
    elf = elf_info["bytes"]
    for pva, pfsz, _, poff, _ in elf_info["loads"]:
        mu.mem_write(SO_BASE + pva, elf[poff : poff + pfsz])
    stubs = {"_Z9dmm_allocjPj": STUB_BASE, "_Z8dmm_freej": STUB_BASE + 16, "sen_dma_transfer": STUB_BASE + 32}
    for a in stubs.values():
        mu.mem_write(a, struct.pack("<I", 0xD65F03C0))
    for r_off, r_type, r_sym, r_add in elf_info["relas"]:
        if r_type == 1027:
            val = SO_BASE + r_add
        elif r_type in (1025, 1026):
            val = stubs[elf_info["syms"][r_sym]] + r_add
        else:
            raise AssertionError(f"unsupported reloc {r_type}")
        mu.mem_write(SO_BASE + r_off, struct.pack("<Q", val))

    st = {"dma_reads": [], "dma_writes": [], "alloc": 0, "files": {}, "mmap_rw": 0, "mmap_ro": 0, "dma_prot": UC_PROT_READ, "corrupt_next": False}
    xs = [UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X4, UC_ARM64_REG_X5]

    def ret(v):
        mu.reg_write(UC_ARM64_REG_X0, v & 0xFFFFFFFFFFFFFFFF)
        mu.reg_write(UC_ARM64_REG_PC, mu.reg_read(UC_ARM64_REG_LR))

    def on_alloc(*_):
        mu.mem_write(mu.reg_read(UC_ARM64_REG_X1), struct.pack("<I", 1))
        st["alloc"] += 1
        ret(DMA_PHYS)

    def on_free(*_):
        st["alloc"] -= 1
        ret(0)

    def on_dma(*_):
        d, src, dst, n = (mu.reg_read(r) for r in xs[:4])
        if d == 0:
            assert dst == DMA_PHYS and src % 64 == 0 and n % 64 == 0 and n <= 4096
            st["dma_reads"].append((src, n))
            chunk = bytearray(ram[src - CP_RAM_BASE : src - CP_RAM_BASE + n])
            if st["corrupt_next"]:
                for idx in range(len(chunk)):
                    chunk[idx] ^= 0x55
                st["corrupt_next"] = False
            mu.mem_protect(DMA_BUF, 0x2000, UC_PROT_READ | UC_PROT_WRITE)
            mu.mem_write(DMA_BUF, bytes(chunk))
            mu.mem_protect(DMA_BUF, 0x2000, st["dma_prot"])
            ret(0)
        elif d == 1:
            assert src == DMA_PHYS and dst % 64 == 0 and n == 64
            st["dma_writes"].append(dst)
            if fail_on_write_num and len(st["dma_writes"]) == fail_on_write_num:
                ret(1)
                return
            ram[dst - CP_RAM_BASE : dst - CP_RAM_BASE + n] = mu.mem_read(DMA_BUF, n)
            if corrupt_readback_after and len(st["dma_writes"]) == corrupt_readback_after:
                st["corrupt_next"] = True
            ret(0)
        else:
            raise AssertionError(f"invalid dma dir {d}")

    mu.hook_add(UC_HOOK_CODE, on_alloc, begin=stubs["_Z9dmm_allocjPj"], end=stubs["_Z9dmm_allocjPj"] + 3)
    mu.hook_add(UC_HOOK_CODE, on_free, begin=stubs["_Z8dmm_freej"], end=stubs["_Z8dmm_freej"] + 3)
    mu.hook_add(UC_HOOK_CODE, on_dma, begin=stubs["sen_dma_transfer"], end=stubs["sen_dma_transfer"] + 3)

    def on_svc(*_):
        nr = mu.reg_read(UC_ARM64_REG_X8)
        a = [mu.reg_read(r) for r in xs]
        r = 0
        if nr == 56:  # openat
            p = bytearray()
            while len(p) < 256:
                b = mu.mem_read(a[1] + len(p), 1)[0]
                if b == 0:
                    break
                p.append(b)
            path = p.decode("utf8", "replace")
            if path == "/tmp_wbshd/readcheck_result.txt":
                st["files"][10] = bytearray()
                r = 10
            elif path == "/dev/mem":
                r = 11
            else:
                r = -2
        elif nr == 64:  # write
            if a[0] == 10:
                st["files"][10] += mu.mem_read(a[1], a[2])
                r = a[2]
            else:
                r = -9
        elif nr == 63:
            r = 0
        elif nr == 222:  # mmap
            assert a[4] == 11 and a[5] == (DMA_PHYS & ~0xFFF)
            if a[2] & 2:
                st["mmap_rw"] += 1
                st["dma_prot"] = UC_PROT_READ | UC_PROT_WRITE
            else:
                st["mmap_ro"] += 1
                st["dma_prot"] = UC_PROT_READ
            mu.mem_protect(DMA_BUF, 0x2000, st["dma_prot"])
            r = DMA_BUF
        elif nr not in (57, 61, 175, 215):
            raise AssertionError(f"unexpected syscall {nr}")
        mu.reg_write(UC_ARM64_REG_X0, r)

    mu.hook_add(UC_HOOK_INTR, on_svc)
    mu.reg_write(UC_ARM64_REG_SP, STACK + 0xF0000)
    mu.reg_write(UC_ARM64_REG_LR, STOP)
    ctor = struct.unpack("<Q", mu.mem_read(SO_BASE + elf_info["init_array_va"], 8))[0]
    mu.emu_start(ctor, STOP, count=50_000_000)
    assert st["alloc"] == 0, "DMA buffer leaked"
    return st["files"][10].decode("utf8"), st


def make_ram_from_designs(cpapp=None) -> bytearray:
    ram = bytearray(CP_RAM_SIZE)
    if cpapp is not None:
        img = cpapp.read_bytes()
        ram[CP_BASE - CP_RAM_BASE : CP_BASE - CP_RAM_BASE + len(img)] = img
    else:
        for fname in ("desqueeze_af_fx30_v1.json", "anamorphic_17_18x_fx30_v1.json"):
            d = json.loads((DESIGNS / fname).read_text(encoding="utf8"))
            for s in d["sites"]:
                a = int(s["ram_address"], 16)
                ram[a - CP_RAM_BASE : a - CP_RAM_BASE + 4] = bytes.fromhex(s["old"])
            for g in d["guards"]:
                a = int(g["ram_address"], 16)
                b = bytes.fromhex(g["bytes"])
                ram[a - CP_RAM_BASE : a - CP_RAM_BASE + len(b)] = b
    return ram


def apply_design_to_ram(ram: bytearray, design_name: str):
    d = json.loads((DESIGNS / f"{design_name}.json").read_text(encoding="utf8"))
    for s in d["sites"]:
        a = int(s["ram_address"], 16)
        ram[a - CP_RAM_BASE : a - CP_RAM_BASE + 4] = bytes.fromhex(s["new"])


def make_thumb_uc(ram: bytearray):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.reg_write(UC_ARM_REG_C1_C0_2, mu.reg_read(UC_ARM_REG_C1_C0_2) | (0xF << 20))
    mu.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    # Enforce XN on .rodata (0xb7a000..0xfc0000) so any code placement outside .text faults.
    mu.mem_map(0x100000, 0xB7A000 - 0x100000, UC_PROT_ALL)
    mu.mem_map(0xB7A000, 0xFC0000 - 0xB7A000, UC_PROT_READ)
    mu.mem_map(0xFC0000, 0x1800000 - 0xFC0000, UC_PROT_ALL)
    mu.mem_write(0x100000, bytes(ram[:0x1700000]))
    STACK, STUB, STOP = 0x20000000, 0x21000000, 0x22000000
    mu.mem_map(STACK, 0x20000)
    mu.mem_map(STUB, 0x1000)
    mu.mem_map(STOP, 0x1000)
    mu.reg_write(UC_ARM_REG_SP, STACK + 0x10000)
    mu.reg_write(UC_ARM_REG_LR, STOP | 1)
    return mu, STACK, STUB, STOP


def setup_fake_obj(mu, stub_base: int, dsq_code=0, dsq_active=0, aspect=8, aspect_alt=2, interlace=0):
    vtable = stub_base + 0x200
    obj = stub_base + 0xA00
    dsq_buf = stub_base + 0xA40
    mu.mem_write(obj, struct.pack("<I", vtable))
    mu.mem_write(dsq_buf, bytes([dsq_code, dsq_active, 0, 0]))
    handlers = {}
    for idx, (off, val) in enumerate((
        (0x758, dsq_buf),
        (0x468, aspect),
        (0x428, aspect_alt),
        (0x698, interlace),
    )):
        fn_addr = stub_base + 0x80 + idx * 8
        mu.mem_write(fn_addr, bytes.fromhex("704700bf"))
        mu.mem_write(vtable + off, struct.pack("<I", fn_addr | 1))
        handlers[fn_addr] = val

    def on_stub(uc, addr, size, _):
        if addr in handlers:
            uc.reg_write(UC_ARM_REG_R0, handlers[addr])

    mu.hook_add(UC_HOOK_CODE, on_stub, begin=stub_base + 0x80, end=stub_base + 0x100)
    return obj


class DesqueezeOsdFx30Tests(unittest.TestCase):
    def test_libraries_present_pinned_case_safe_and_audited(self):
        for step in ("d43", "d44", "d45", "d46", "d47", "d48"):
            name, sha, _ = fx30_run.WRITE_STEPS[step]
            self.assertEqual(name, f"libJit_fx30_dsq{step[1:]}.so")
            p = fx30_run.S3 / name
            self.assertTrue(p.is_file(), name)
            self.assertEqual(c.sha256(p.read_bytes()), sha, step)
            parse_elf64(p)
        names_ci = [nm.lower() for nm, _ in fx30_run.PINS.values()]
        self.assertEqual(len(names_ci), len(set(names_ci)))

    def test_levels_unique_and_zero_design_overlap(self):
        lvls = [fx30_run.LEVELS[k] for k in fx30_run.WRITE_STEPS]
        self.assertEqual(len(lvls), len(set(lvls)))
        for k in ("d43", "d44", "d45", "d46", "d47", "d48"):
            self.assertEqual(fx30_run.LEVELS[k], 3300 + int(k[1:]))

        ours = []
        for fname in ("desqueeze_af_fx30_v1.json", "anamorphic_17_18x_fx30_v1.json"):
            d = json.loads((DESIGNS / fname).read_text(encoding="utf8"))
            self.assertIn("OFFLINE-EMULATED ONLY", d["status"])
            self.assertFalse(d["persistent_writes"])
            hdr = (HELPER / f"expected_words_{d['design']}.h").read_text(encoding="utf8")
            self.assertIn(f'#define WORDS_DESIGN "{d["design"]}"', hdr)
            self.assertIn("#define WORDS_ORDERED 1", hdr)
            seen = set()
            for s in d["sites"]:
                a = int(s["ram_address"], 16)
                self.assertEqual(a % 4, 0, s)
                seen.add(a)
                ours.append((d["design"], a, a + 4))
            for g in d["guards"]:
                a = int(g["ram_address"], 16)
                n = len(bytes.fromhex(g["bytes"]))
                for sa in seen:
                    self.assertFalse(a < sa + 4 and sa < a + n, f"{fname} guard {a:#x} overlaps site {sa:#x}")
                ours.append((d["design"] + "_guard", a, a + n))

        for my_idx, (da, ma, mb) in enumerate(ours):
            for db, oa, ob in ours[my_idx + 1 :]:
                if da.endswith("_guard") and db.endswith("_guard"):
                    continue
                if da.endswith("_guard") != db.endswith("_guard") and da.split("_guard")[0] == db.split("_guard")[0]:
                    continue
                self.assertFalse(ma < ob and oa < mb, f"{da} [{ma:#x},{mb:#x}) overlaps {db} [{oa:#x},{ob:#x})")

        for path in sorted(DESIGNS.glob("*.json")):
            if path.name in ("desqueeze_af_fx30_v1.json", "anamorphic_17_18x_fx30_v1.json"):
                continue
            other = json.loads(path.read_text(encoding="utf8"))
            other_ranges = []
            for p in other.get("patches", []) + other.get("sites", []):
                if p.get("binary") not in (None, "cp_image", "cpapp-b.bin"):
                    continue
                addr_s = p.get("ram_address") or p.get("address")
                if not addr_s or not str(addr_s).startswith("0x"):
                    continue
                a = int(addr_s, 16)
                l = p.get("length", len(bytes.fromhex(p["old"])) if "old" in p else 4)
                other_ranges.append((a, a + l))
            for g in other.get("guards", []):
                if g.get("binary") not in (None, "cp_image", "cpapp-b.bin"):
                    continue
                addr_s = g.get("ram_address") or g.get("address")
                if not addr_s or not str(addr_s).startswith("0x"):
                    continue
                a = int(addr_s, 16)
                l = g.get("length", len(bytes.fromhex(g["bytes"])) if "bytes" in g else 16)
                other_ranges.append((a, a + l))
            for my_name, ma, mb in ours:
                if my_name.endswith("_guard"):
                    continue
                for oa, ob in other_ranges:
                    self.assertFalse(ma < ob and oa < mb, f"{my_name} [{ma:#x},{mb:#x}) overlaps {path.name} [{oa:#x},{ob:#x})")

    def test_aarch64_elf_emulation_roundtrip_and_refusals(self):
        cpapp = find_cpapp()
        ram0 = make_ram_from_designs(cpapp)
        elves = {k: parse_elf64(fx30_run.S3 / fx30_run.WRITE_STEPS[k][0]) for k in ("d43", "d44", "d45", "d46", "d47", "d48")}

        for check_k, apply_k, put_k, design_file in (
            ("d43", "d44", "d45", "desqueeze_af_fx30_v1.json"),
            ("d46", "d47", "d48", "anamorphic_17_18x_fx30_v1.json"),
        ):
            d = json.loads((DESIGNS / design_file).read_text(encoding="utf8"))
            ram = bytearray(ram0)
            txt, st = run_elf_on_ram(elves[check_k], ram)
            self.assertEqual(st["mmap_rw"], 0)
            self.assertGreaterEqual(st["mmap_ro"], 1)
            self.assertEqual(len(st["dma_writes"]), 0)
            self.assertIn("verdict: READY:", txt)

            txt, st = run_elf_on_ram(elves[apply_k], ram)
            self.assertIn("DONE:", txt)
            self.assertEqual(st["dma_writes"][-1], int(d["sites"][-1]["ram_address"], 16) & ~63)

            txt, st = run_elf_on_ram(elves[check_k], ram)
            self.assertEqual(len(st["dma_writes"]), 0)
            self.assertIn("verdict: APPLIED:", txt)

            txt, _ = run_elf_on_ram(elves[apply_k], ram)
            self.assertIn("NOTHING TO DO", txt)

            txt, st = run_elf_on_ram(elves[put_k], ram)
            self.assertIn("DONE:", txt)
            self.assertEqual(st["dma_writes"][0], int(d["sites"][-1]["ram_address"], 16) & ~63)
            self.assertEqual(ram, ram0)

            txt, _ = run_elf_on_ram(elves[check_k], ram)
            self.assertIn("verdict: READY:", txt)

            ga = int(d["guards"][0]["ram_address"], 16)
            bad = bytearray(ram0)
            bad[ga - CP_RAM_BASE] ^= 0xFF
            txt, _ = run_elf_on_ram(elves[check_k], bad)
            self.assertIn("verdict: NOT READY:", txt)
            txt, st = run_elf_on_ram(elves[apply_k], bad)
            self.assertIn("nothing is written", txt)
            self.assertEqual(len(st["dma_writes"]), 0)

            fail_ram = bytearray(ram0)
            txt, _ = run_elf_on_ram(elves[apply_k], fail_ram, fail_on_write_num=3)
            self.assertIn("NOT DONE:", txt)
            self.assertEqual(fail_ram, ram0)

            rb_ram = bytearray(ram0)
            txt, _ = run_elf_on_ram(elves[apply_k], rb_ram, corrupt_readback_after=2)
            self.assertIn("NOT DONE:", txt)
            self.assertEqual(rb_ram, ram0)

        probe = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        probe.mem_map(0x10000000, 0x1000)
        probe.mem_map(0x30000000, 0x1000, UC_PROT_READ)
        probe.mem_write(0x10000000, struct.pack("<II", 0x39000020, 0xD65F03C0))  # strb w0, [x1]; ret
        probe.reg_write(UC_ARM64_REG_X0, 0xEE)
        probe.reg_write(UC_ARM64_REG_X1, 0x30000000)
        with self.assertRaises(UcError) as ctx:
            probe.emu_start(0x10000000, 0x10000008)
        self.assertEqual(ctx.exception.errno, UC_ERR_WRITE_PROT)

    def test_arm32_desqueeze_af_and_tracking_hooks_via_elf_ram(self):
        cpapp = find_cpapp()
        if cpapp is None:
            self.skipTest("FX30 6.01 cpapp-b.bin not present on machine")
        ram0 = make_ram_from_designs(cpapp)
        ram = bytearray(ram0)
        elves = {k: parse_elf64(fx30_run.S3 / fx30_run.WRITE_STEPS[k][0]) for k in ("d44", "d45")}
        txt, _ = run_elf_on_ram(elves["d44"], ram)
        self.assertIn("DONE:", txt)

        # Run cpActAfWindow (from 0x12848a..0x1285e8) directly in ARM32 + VFP
        for panel_out_idx, stub_pan, aspect_enum, src_w, src_h, y1, y2, x1, x2, want in (
            (2, 0, 3, 1920, 1080, 58, 1022, 0, 1920, 1),     # 1920x1080 -> 0, 26, 640, 428 -> OK (row 0)
            (2, 0, 4, 1920, 1080, 124, 956, 0, 1920, 1),    # Y=55, H=370 vs row 3 (16:9): PASS with relaxed Y/H!
            (2, 0, 3, 1920, 1080, 0, 1080, 0, 1920, 1),      # full frame Y=0, H=480 -> PASS!
            (2, 0, 3, 1920, 1080, 135, 945, 240, 1680, 0),   # wrong width 480 & X=80 -> FAIL
            (2, 0, 3, 1920, 1080, 304, 776, 270, 1650, 1),   # Cinema OSD 2b (x=90, w=460, y=135, h=210) -> PASS!
            (1, 0, 3, 1920, 1080, 0, 1080, 150, 1770, 1),    # HDMI 1620x1080 centered (x=50, w=540, y=0, h=480) -> PASS
            (1, 0, 4, 1920, 1080, 270, 810, 150, 1770, 1),   # HDMI 2.0x desq on 3:2 (x=50, w=540, y=120, h=240) -> PASS
            (1, 0, 3, 1920, 1080, 0, 1080, 0, 300, 0),       # HDMI width 100 < 160 -> FAIL
        ):
            mu, STACK, STUB, STOP = make_thumb_uc(ram)
            mu.mem_write(0x5DD6BA, bytes.fromhex("704700bf"))
            mu.hook_add(UC_HOOK_CODE, lambda u, *_, v=stub_pan: u.reg_write(UC_ARM_REG_R0, v), begin=0x5DD6BA, end=0x5DD6BC)
            obj = STACK + 0x2000
            mu.mem_write(obj + 0x1C90, struct.pack("<I", aspect_enum))
            sp = STACK + 0x10000
            r7 = sp + 0x80
            mu.mem_write(sp + 4, struct.pack("<4I", y1, y2, x1, x2))
            mu.mem_write(sp + 0x14, struct.pack("<H", src_w))
            mu.mem_write(r7 - 0x4A, struct.pack("<H", src_h))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R4, obj)
            mu.reg_write(UC_ARM_REG_R5, obj + 0x400)
            mu.reg_write(UC_ARM_REG_R6, panel_out_idx)
            mu.reg_write(UC_ARM_REG_R7, r7)
            mu.emu_start(0x12848A | 1, 0x1285E8, count=5000)
            self.assertEqual(mu.reg_read(UC_ARM_REG_R0), want, f"AF case {(panel_out_idx, aspect_enum, y1, y2, x1, x2)}")

        # Run cpActTrackingFrame from 0x1293b8..0x129564 (input coords [sp+4..0x10] are fixed-point 640x480)
        for panel_out_idx, stub_pan, aspect_enum, y1, y2, x1, x2, want in (
            (2, 0, 3, 26, 454, 0, 640, 1),    # standard 3:2 rear -> PASS
            (2, 0, 3, 0, 480, 0, 640, 1),     # full uncropped 1.3x -> PASS
            (2, 0, 3, 135, 345, 90, 550, 1),  # Cinema OSD 2b -> PASS
            (1, 0, 3, 0, 480, 50, 590, 1),    # HDMI 3:2 pillarboxed -> PASS
            (1, 0, 4, 120, 360, 50, 590, 1),  # HDMI 2.0x 3:2 -> PASS
            (1, 0, 3, 0, 480, 0, 100, 0),     # HDMI too narrow -> FAIL
        ):
            mu, STACK, STUB, STOP = make_thumb_uc(ram)
            mu.mem_write(0x5E8A24, bytes.fromhex("704700bf"))
            mu.mem_write(0x5E8A32, bytes.fromhex("704700bf"))
            mu.hook_add(UC_HOOK_CODE, lambda u, *_, v=stub_pan: u.reg_write(UC_ARM_REG_R0, v), begin=0x5E8A24, end=0x5E8A26)
            mu.hook_add(UC_HOOK_CODE, lambda u, *_, a=aspect_enum: u.reg_write(UC_ARM_REG_R0, a), begin=0x5E8A32, end=0x5E8A34)
            sp = STACK + 0x10000
            r7 = sp + 0x80
            mu.mem_write(sp + 4, struct.pack("<4I", y1, y2, x1, x2))
            mu.mem_write(sp + 0x14, struct.pack("<H", 640))
            mu.mem_write(r7 - 0x52, struct.pack("<H", 480))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R5, panel_out_idx)
            mu.reg_write(UC_ARM_REG_R7, r7)
            mu.reg_write(UC_ARM_REG_R8, STUB + 0x900)
            mu.emu_start(0x1293B8 | 1, 0x129564, count=5000)
            self.assertEqual(mu.reg_read(UC_ARM_REG_R0), want, f"TRK case {(panel_out_idx, aspect_enum, y1, y2, x1, x2)}")

        txt, _ = run_elf_on_ram(elves["d45"], ram)
        self.assertIn("DONE:", txt)
        self.assertEqual(ram, ram0)

    def test_arm32_anamorphic_17_18x_setdsq_lcd_and_hdmi_via_elf_ram(self):
        cpapp = find_cpapp()
        if cpapp is None:
            self.skipTest("FX30 6.01 cpapp-b.bin not present on machine")
        ram0 = make_ram_from_designs(cpapp)
        ram = bytearray(ram0)
        elves = {k: parse_elf64(fx30_run.S3 / fx30_run.WRITE_STEPS[k][0]) for k in ("d47", "d48")}
        txt, _ = run_elf_on_ram(elves["d47"], ram)
        self.assertIn("DONE:", txt)

        # 1. SetDeSqueeze (0x65e028) accepts 0..6, rejects >=7
        for code, accepted in ((0, True), (1, True), (4, True), (5, True), (6, True), (7, False)):
            mu, STACK, STUB, STOP = make_thumb_uc(ram)
            info = STUB + 0x900
            mu.mem_write(info, bytes([code, 1, 0, 0]))
            mu.reg_write(UC_ARM_REG_R0, info)
            mu.emu_start(0x65E028 | 1, 0x65E052 if accepted else 0x65E036, count=500)
            self.assertEqual(mu.reg_read(UC_ARM_REG_PC), 0x65E052 if accepted else 0x65E036)

        # 2. LCD desqueeze_ratio (0x1e2f10): codes 5 (1.7x) & 6 (1.8x) on 16:9 (stock vs 3:2 active across FX30 modes) & 17:9
        for code, aspect, drv, s16_on, out_w, out_h, exp_h in (
            (5, 2, 0x0810, False, 720, 480, 240),   # 1.7x 16:9 stock: (720*45+272)//136 & ~3 = 240
            (5, 2, 0x08C0, False, 720, 480, 284),   # 1.7x 3:2 open gate 0x8c0: (720*20+102)//51 & ~3 = 284
            (5, 2, 0x0820, False, 720, 480, 284),   # 1.7x 3:2 open gate 0x820
            (5, 2, 0x0880, False, 720, 480, 284),   # 1.7x 3:2 open gate 0x880
            (5, 2, 0x0890, False, 720, 480, 284),   # 1.7x 3:2 open gate 0x890
            (5, 2, 0x08D0, False, 720, 480, 284),   # 1.7x 3:2 open gate 0x8d0
            (5, 2, 0x0810, True,  720, 480, 284),   # 1.7x 3:2 via S16 byte 0x1e304a==2
            (6, 2, 0x0810, False, 720, 480, 224),   # 1.8x 16:9 stock: (720*5+32)//16 & ~3 = 224
            (6, 2, 0x08C0, False, 720, 480, 268),   # 1.8x 3:2 active: (720*10+54)//27 & ~3 = 268
            (5, 5, 0x08C0, False, 720, 480, 224),   # 1.7x 17:9: (720*90+578)//289 & ~3 = 224
            (6, 5, 0x08C0, False, 720, 480, 212),   # 1.8x 17:9: (720*5+34)//17 & ~3 = 212
            (4, 2, 0x08C0, False, 720, 480, 272),   # stock 2.0x (without S16): (720*3+16)//8 & ~3 = 272
        ):
            r2 = bytearray(ram)
            if s16_on:
                apply_design_to_ram(r2, "lcd32dsq_fx30_v1")
            mu, STACK, STUB, STOP = make_thumb_uc(r2)
            mu.mem_write(DRIVE_MODE_ADDR, struct.pack("<H", drv))
            obj = setup_fake_obj(mu, STUB, dsq_code=code, dsq_active=1)
            out_r = STUB + 0x900
            sp = STACK + 0x10000
            mu.mem_write(sp, struct.pack("<4I", 0, out_r, obj, 0))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R1, (out_h << 16) | out_w)
            mu.reg_write(UC_ARM_REG_R2, 2)
            mu.reg_write(UC_ARM_REG_R3, aspect)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x1E2F10 | 1, STOP, count=10000)
            got_h = struct.unpack("<4H", mu.mem_read(out_r, 8))[3]
            self.assertEqual(got_h, exp_h, f"LCD code={code} aspect={aspect} drv={drv:#x} s16={s16_on}")

        # 3. HDMI hdmi_desqueeze_ratio (0x1e33a8): codes 5 (1.7x) & 6 (1.8x) on 1920x1080
        for code, aspect_alt, drv, exp_h in (
            (5, 2, 0x0810, 636),   # 1.7x 16:9 stock: 1920*45/136
            (5, 2, 0x08C0, 752),   # 1.7x 3:2 open gate: 1920*20/51
            (5, 2, 0x0820, 752),   # 1.7x 3:2 open gate PAL
            (6, 2, 0x0810, 600),   # 1.8x 16:9 stock: 1920*5/16
            (6, 2, 0x08C0, 712),   # 1.8x 3:2 open gate: 1920*10/27
            (5, 5, 0x08C0, 596),   # 1.7x 17:9: 1920*90/289
            (6, 5, 0x08C0, 564),   # 1.8x 17:9: 1920*5/17
        ):
            mu, STACK, STUB, STOP = make_thumb_uc(ram)
            mu.mem_write(DRIVE_MODE_ADDR, struct.pack("<H", drv))
            obj = setup_fake_obj(mu, STUB, dsq_code=code, dsq_active=1, aspect=8, aspect_alt=aspect_alt)
            out_r = STUB + 0x900
            mu.mem_write(out_r, struct.pack("<4H", 0, 0, 1920, 1080))
            sp = STACK + 0x10000
            mu.mem_write(sp, struct.pack("<I", obj))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R2, (1080 << 16) | 1920)
            mu.reg_write(UC_ARM_REG_R3, out_r)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x1E33A8 | 1, STOP, count=10000)
            _, y, _, h = struct.unpack("<4H", mu.mem_read(out_r, 8))
            self.assertEqual(h, exp_h, f"HDMI code={code} asp={aspect_alt} drv={drv:#x} got={(y, h)}")

        txt, _ = run_elf_on_ram(elves["d48"], ram)
        self.assertIn("DONE:", txt)
        self.assertEqual(ram, ram0)

    def test_fx30_apply_cli_selftest_dry_run_and_launchers(self):
        apply_py = CT6 / "fx30_apply.py"
        for argv in (
            ["desqueeze-af-check", "--selftest"],
            ["desqueeze-af", "--selftest"],
            ["desqueeze-af-putback", "--selftest"],
            ["anamorphic-17-18x-check", "--selftest"],
            ["anamorphic-17-18x", "--selftest"],
            ["anamorphic-17-18x-putback", "--selftest"],
            ["apply", "--desqueeze-af", "--anamorphic-17-18x", "--selftest"],
            ["putback", "--desqueeze-af", "--anamorphic-17-18x", "--selftest"],
            ["screen", "--desqueeze-af", "--selftest"],
            ["desqueeze-af", "--dry-run"],
            ["anamorphic-17-18x", "--dry-run"],
        ):
            r = subprocess.run([sys.executable, str(apply_py)] + argv, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{argv}: {r.stdout}\n{r.stderr}")

        kit = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        action_args = {tuple(a["args"]) for a in kit["actions"]}
        for req in (
            ("desqueeze-af-check",),
            ("desqueeze-af",),
            ("desqueeze-af-putback",),
            ("anamorphic-17-18x-check",),
            ("anamorphic-17-18x",),
            ("anamorphic-17-18x-putback",),
        ):
            self.assertIn(req, action_args)
        self.assertIn("--desqueeze-af", kit["extra"])
        self.assertIn("--anamorphic-17-18x", kit["extra"])

        for stem in ("desqueeze_af_apply", "desqueeze_af_putback", "anamorphic_17_18x_apply", "anamorphic_17_18x_putback"):
            mac = ROOT / "macos" / f"{stem}.command"
            win = ROOT / "windows" / f"{stem}.cmd"
            self.assertTrue(mac.is_file(), mac)
            self.assertTrue(win.is_file(), win)
            self.assertTrue(os.access(mac, os.X_OK), mac)


if __name__ == "__main__":
    unittest.main()
