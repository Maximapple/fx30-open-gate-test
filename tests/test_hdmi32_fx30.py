"""Offline Unicorn ARM32 Thumb-2, AArch64 ELF, and lifecycle tests for FX30 6.01 HDMI 3:2 steps (m43..m48).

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
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R4,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R10,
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
        for fname in ("hdmi32_fx30_v1.json", "hdmi32_pro_fx30_v1.json"):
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


def setup_fake_obj(mu, stub_base: int, dsq_code=0, dsq_active=0, aspect=2, aspect_alt=2, interlace=0):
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
        mu.mem_write(fn_addr, bytes.fromhex("704700bf"))  # bx lr; nop
        mu.mem_write(vtable + off, struct.pack("<I", fn_addr | 1))
        handlers[fn_addr] = val

    def on_stub(uc, addr, size, _):
        if addr in handlers:
            uc.reg_write(UC_ARM_REG_R0, handlers[addr])

    mu.hook_add(UC_HOOK_CODE, on_stub, begin=stub_base + 0x80, end=stub_base + 0x100)
    return obj


class Hdmi32Fx30Tests(unittest.TestCase):
    def test_libraries_present_pinned_case_safe_and_audited(self):
        for step in ("m43", "m44", "m45", "m46", "m47", "m48"):
            name, sha, _ = fx30_run.WRITE_STEPS[step]
            self.assertEqual(name, f"libJit_fx30_hdmi{step[1:]}.so")
            p = fx30_run.S3 / name
            self.assertTrue(p.is_file(), name)
            self.assertEqual(c.sha256(p.read_bytes()), sha, step)
            parse_elf64(p)
        # Ensure case-insensitive filename uniqueness across ALL pinned libraries (macOS/Windows safe)
        names_ci = [nm.lower() for nm, _ in fx30_run.PINS.values()]
        self.assertEqual(len(names_ci), len(set(names_ci)))

    def test_levels_unique_and_zero_design_overlap(self):
        lvls = [fx30_run.LEVELS[k] for k in fx30_run.WRITE_STEPS]
        self.assertEqual(len(lvls), len(set(lvls)))
        for k in ("m43", "m44", "m45", "m46", "m47", "m48"):
            self.assertEqual(fx30_run.LEVELS[k], 3200 + int(k[1:]))

        ours = []
        for fname in ("hdmi32_fx30_v1.json", "hdmi32_pro_fx30_v1.json"):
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

        # Check mutual disjointness between our two designs
        for idx, (da, ma, mb) in enumerate(ours):
            for db, oa, ob in ours[idx + 1 :]:
                if da.endswith("_guard") and db.endswith("_guard"):
                    continue
                if da.endswith("_guard") != db.endswith("_guard") and da.split("_guard")[0] == db.split("_guard")[0]:
                    continue
                self.assertFalse(ma < ob and oa < mb, f"{da} [{ma:#x},{mb:#x}) overlaps {db} [{oa:#x},{ob:#x})")

        # Zero overlap with ALL sibling designs (including S16 lcd32dsq_fx30_v1 and ddxbase)
        for path in sorted(DESIGNS.glob("*.json")):
            if path.name in ("hdmi32_fx30_v1.json", "hdmi32_pro_fx30_v1.json"):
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
        elves = {k: parse_elf64(fx30_run.S3 / fx30_run.WRITE_STEPS[k][0]) for k in ("m43", "m44", "m45", "m46", "m47", "m48")}

        for check_k, apply_k, put_k, design_file in (
            ("m43", "m44", "m45", "hdmi32_fx30_v1.json"),
            ("m46", "m47", "m48", "hdmi32_pro_fx30_v1.json"),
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
            if check_k == "m46":
                # Cave words written first, Hook 1 (0x1e3224) written last
                self.assertEqual(st["dma_writes"][-1], int(d["sites"][-1]["ram_address"], 16) & ~63)

            txt, st = run_elf_on_ram(elves[check_k], ram)
            self.assertEqual(len(st["dma_writes"]), 0)
            self.assertIn("verdict: APPLIED:", txt)

            txt, _ = run_elf_on_ram(elves[apply_k], ram)
            self.assertIn("NOTHING TO DO", txt)

            txt, st = run_elf_on_ram(elves[put_k], ram)
            self.assertIn("DONE:", txt)
            if check_k == "m46":
                # Hooks unhooked first, cave zeroed last
                self.assertEqual(st["dma_writes"][0], int(d["sites"][-1]["ram_address"], 16) & ~63)
            self.assertEqual(ram, ram0)

            txt, _ = run_elf_on_ram(elves[check_k], ram)
            self.assertIn("verdict: READY:", txt)

            # Corrupt a guard -> check NOT READY & apply refuses without writing
            ga = int(d["guards"][0]["ram_address"], 16)
            bad = bytearray(ram0)
            bad[ga - CP_RAM_BASE] ^= 0xFF
            txt, _ = run_elf_on_ram(elves[check_k], bad)
            self.assertIn("verdict: NOT READY:", txt)
            txt, st = run_elf_on_ram(elves[apply_k], bad)
            self.assertIn("nothing is written", txt)
            self.assertEqual(len(st["dma_writes"]), 0)

            # Mid-apply DMA failure -> complete undo back to stock
            fail_ram = bytearray(ram0)
            txt, _ = run_elf_on_ram(elves[apply_k], fail_ram, fail_on_write_num=3)
            self.assertIn("NOT DONE:", txt)
            self.assertEqual(fail_ram, ram0)

            # Readback corruption -> complete undo back to stock
            rb_ram = bytearray(ram0)
            txt, _ = run_elf_on_ram(elves[apply_k], rb_ram, corrupt_readback_after=2)
            self.assertIn("NOT DONE:", txt)
            self.assertEqual(rb_ram, ram0)

        # Verify Unicorn UC_PROT_READ catches guest writes to the read-only DMA buffer
        probe = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        probe.mem_map(0x10000000, 0x1000)
        probe.mem_map(0x30000000, 0x1000, UC_PROT_READ)
        probe.mem_write(0x10000000, struct.pack("<II", 0x39000020, 0xD65F03C0))  # strb w0, [x1]; ret
        probe.reg_write(UC_ARM64_REG_X0, 0xEE)
        probe.reg_write(UC_ARM64_REG_X1, 0x30000000)
        with self.assertRaises(UcError) as ctx:
            probe.emu_start(0x10000000, 0x10000008)
        self.assertEqual(ctx.exception.errno, UC_ERR_WRITE_PROT)

    def test_arm32_picture_ratio_hdmi_desqueeze_and_crop_via_elf_ram(self):
        cpapp = find_cpapp()
        if cpapp is None:
            self.skipTest("FX30 6.01 cpapp-b.bin not present on machine")
        ram0 = make_ram_from_designs(cpapp)
        ram = bytearray(ram0)
        elves = {k: parse_elf64(fx30_run.S3 / fx30_run.WRITE_STEPS[k][0]) for k in ("m44", "m45", "m47", "m48")}
        txt, _ = run_elf_on_ram(elves["m44"], ram)
        self.assertIn("DONE:", txt)

        mu, STACK, STUB, STOP = make_thumb_uc(ram)
        rect_buf = STUB + 0x900

        def call_picture_ratio(panel_w, panel_h, panel_type, aspect_idx, fit):
            sp = STACK + 0x10000
            mu.mem_write(rect_buf, b"\x00" * 8)
            mu.mem_write(sp, struct.pack("<II", fit, rect_buf))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R1, (panel_h << 16) | panel_w)
            mu.reg_write(UC_ARM_REG_R2, panel_type)
            mu.reg_write(UC_ARM_REG_R3, aspect_idx)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x1E3024 | 1, STOP, count=5000)
            return struct.unpack("<4H", mu.mem_read(rect_buf, 8))

        self.assertEqual(call_picture_ratio(1920, 1080, 2, 2, 0), (150, 0, 1620, 1080))
        self.assertEqual(call_picture_ratio(3840, 2160, 2, 2, 0), (300, 0, 3240, 2160))
        self.assertEqual(call_picture_ratio(1920, 1080, 2, 2, 2), (0, 0, 1920, 1080))
        self.assertEqual(call_picture_ratio(1440, 1080, 1, 2, 3), (0, 135, 1440, 810))

        # Test hdmi_desqueeze_ratio (0x1e33a8) across all 4 stock codes on 1920x1080 (active 1620) & 3840x2160
        for code, out_w, panel_w, panel_h, exp_y, exp_h in (
            (1, 1920, 1920, 1080, 48, 984),
            (2, 1920, 1920, 1080, 114, 852),
            (3, 1920, 1920, 1080, 152, 776),
            (4, 1920, 1920, 1080, 220, 640),
            (1, 1620, 1920, 1080, 124, 832),
            (2, 1620, 1920, 1080, 180, 720),
            (3, 1620, 1920, 1080, 212, 656),
            (4, 1620, 1920, 1080, 270, 540),
            (1, 3840, 3840, 2160, 96, 1968),
            (2, 3840, 3840, 2160, 226, 1708),
            (3, 3840, 3840, 2160, 304, 1552),
            (4, 3840, 3840, 2160, 440, 1280),
        ):
            mu, STACK, STUB, STOP = make_thumb_uc(ram)
            obj = setup_fake_obj(mu, STUB, dsq_code=code, dsq_active=1, aspect=8, aspect_alt=2, interlace=0)
            out_r = STUB + 0x900
            mu.mem_write(out_r, struct.pack("<4H", (panel_w - out_w) // 2, 0, out_w, panel_h))
            sp = STACK + 0x10000
            mu.mem_write(sp, struct.pack("<I", obj))
            mu.reg_write(UC_ARM_REG_SP, sp)
            mu.reg_write(UC_ARM_REG_R2, (panel_h << 16) | panel_w)
            mu.reg_write(UC_ARM_REG_R3, out_r)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x1E33A8 | 1, STOP, count=10000)
            _, y, _, h = struct.unpack("<4H", mu.mem_read(out_r, 8))
            self.assertEqual((y, h), (exp_y, exp_h), f"code={code} out_w={out_w}")

        # Verify 2.0x 4:3 centre crop at 0x663ada is disabled cleanly (both paths & with S16 applied)
        for also_s16 in (False, True):
            r_crop = bytearray(ram)
            if also_s16:
                apply_design_to_ram(r_crop, "lcd32dsq_fx30_v1")
            mu, STACK, STUB, STOP = make_thumb_uc(r_crop)
            obj = setup_fake_obj(mu, STUB, dsq_code=4, dsq_active=1)
            rect_a = STUB + 0xB00
            rect_b = STUB + 0xB80
            mu.mem_write(rect_a, b"\x00" * 8 + struct.pack("<HHHHHH", 1920, 1080, 0, 0, 1920, 1080))
            mu.mem_write(rect_b, b"\x00" * 0x20)
            mu.reg_write(UC_ARM_REG_R0, rect_a)
            mu.reg_write(UC_ARM_REG_R1, rect_b)
            mu.reg_write(UC_ARM_REG_R2, obj)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(0x663ADA | 1, STOP, count=5000)
            crop_w = struct.unpack_from("<H", mu.mem_read(rect_a, 0x14), 0x10)[0]
            self.assertEqual(crop_w, 1920)

        # Putback restores exact stock RAM
        txt, _ = run_elf_on_ram(elves["m45"], ram)
        self.assertIn("DONE:", txt)
        self.assertEqual(ram, ram0)

    def test_arm32_hdmi32_pro_cave_and_hooks_via_elf_ram(self):
        cpapp = find_cpapp()
        if cpapp is None:
            self.skipTest("FX30 6.01 cpapp-b.bin not present on machine")
        d = json.loads((DESIGNS / "hdmi32_pro_fx30_v1.json").read_text(encoding="utf8"))
        cave_addr = int(d["summary"]["cave_range"][0], 16)

        ram0 = make_ram_from_designs(cpapp)
        ram = bytearray(ram0)
        elves = {k: parse_elf64(fx30_run.S3 / fx30_run.WRITE_STEPS[k][0]) for k in ("m47", "m48")}
        txt, _ = run_elf_on_ram(elves["m47"], ram)
        self.assertIn("DONE:", txt)
        mu, STACK, STUB, STOP = make_thumb_uc(ram)

        # Test pillarbox_rect_3x2 directly @ cave_addr (first function in cave)
        rect_p = STUB + 0x900
        for (x, y, w, h), exp in (
            ((0, 0, 1920, 1080), (150, 0, 1620, 1080)),
            ((0, 0, 3840, 2160), (300, 0, 3240, 2160)),
            ((150, 0, 1620, 1080), (150, 0, 1620, 1080)),
            ((0, 0, 1440, 1080), (0, 60, 1440, 960)),
        ):
            mu.mem_write(rect_p, struct.pack("<4H", x, y, w, h))
            mu.reg_write(UC_ARM_REG_SP, STACK + 0x10000)
            mu.reg_write(UC_ARM_REG_R0, rect_p)
            mu.reg_write(UC_ARM_REG_LR, STOP | 1)
            mu.emu_start(cave_addr | 1, STOP, count=2000)
            self.assertEqual(struct.unpack("<4H", mu.mem_read(rect_p, 8)), exp)

        # Test Hook 1 @ 0x1e3224 across FX30 open-gate drive modes 0x820/0x880/0x890/0x8c0/0x8d0 & 0x28xx
        for drv, applied_h32, panel_sl, osd_flag, dsq_on, exp_rect, exp_stop in (
            (0x0820, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x2820, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x0880, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x0890, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x08C0, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x08D0, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x28C0, False, 4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x0810, True,  4, 0, False, (150, 0, 1620, 1080), 0x1E3256),
            (0x0810, False, 4, 0, False, (0, 0, 1920, 1080),   0x1E3256),
            (0x0830, False, 4, 0, False, (0, 0, 1920, 1080),   0x1E3256),  # 0x830 is NOT open-gate
            (0x08C0, False, 4, 0, True,  (0, 0, 1920, 1080),   0x1E323A),  # de-squeeze ON -> passes to stock 0x1e323a
            (0x08C0, False, 1, 0, False, (0, 0, 1920, 1080),   0x1E3256),  # non-HDMI sl != 4 -> untouched
            (0x08C0, False, 4, 1, False, (0, 0, 1920, 1080),   0x1E3256),  # osd_flag != 0 -> untouched
        ):
            r2 = bytearray(ram)
            if applied_h32:
                apply_design_to_ram(r2, "hdmi32_fx30_v1")
            mu2, STACK2, STUB2, STOP2 = make_thumb_uc(r2)
            mu2.mem_write(DRIVE_MODE_ADDR, struct.pack("<H", drv))
            obj = setup_fake_obj(mu2, STUB2, dsq_code=(1 if dsq_on else 0), dsq_active=(1 if dsq_on else 0))
            sp = STACK2 + 0x10000
            mu2.mem_write(sp + 0x30, struct.pack("<H", osd_flag))
            mu2.mem_write(sp + 0x38, struct.pack("<4H", 0, 0, 1920, 1080))
            mu2.reg_write(UC_ARM_REG_SP, sp)
            mu2.reg_write(UC_ARM_REG_R10, panel_sl)
            mu2.reg_write(UC_ARM_REG_R9, obj)
            mu2.emu_start(0x1E3224 | 1, exp_stop, count=5000)
            self.assertEqual(mu2.reg_read(UC_ARM_REG_PC), exp_stop)
            self.assertEqual(struct.unpack("<4H", mu2.mem_read(sp + 0x38, 8)), exp_rect)

        # Test Hook 2a @ 0x661f3c + Hook 2b @ 0x662074
        for panel_aspect, drv, dsq_on, exp_rect in (
            (2, 0x08C0, False, (150, 0, 1620, 1080)),  # 16:9 HDMI open gate -> 3:2
            (2, 0x0820, False, (150, 0, 1620, 1080)),  # 16:9 HDMI open gate PAL -> 3:2
            (0, 0x08C0, False, (0, 0, 1440, 1080)),    # 4:3 rear/EVF -> untouched
            (2, 0x0810, False, (0, 0, 1920, 1080)),    # stock drive mode -> untouched
            (2, 0x08C0, True,  (0, 0, 1920, 1080)),    # de-squeeze active -> untouched
        ):
            w_init = 1440 if panel_aspect == 0 else 1920
            mu2, STACK2, STUB2, STOP2 = make_thumb_uc(ram)
            mu2.mem_write(DRIVE_MODE_ADDR, struct.pack("<H", drv))
            obj = setup_fake_obj(mu2, STUB2, dsq_code=(1 if dsq_on else 0), dsq_active=(1 if dsq_on else 0))
            sp = STACK2 + 0x10000
            mu2.mem_write(sp + 0x30, struct.pack("<4H", 0, 0, w_init, 1080))
            mu2.reg_write(UC_ARM_REG_SP, sp)
            mu2.reg_write(UC_ARM_REG_R8, panel_aspect)
            mu2.reg_write(UC_ARM_REG_R4, obj)
            mu2.reg_write(UC_ARM_REG_R0, obj)
            # Load vtable+0x428 into r1 just like 0x661f36 does
            vtable = struct.unpack("<I", mu2.mem_read(obj, 4))[0]
            fn428 = struct.unpack("<I", mu2.mem_read(vtable + 0x428, 4))[0]
            mu2.reg_write(UC_ARM_REG_R1, fn428)
            # Step 2a: 0x661f3c..0x661f40
            mu2.emu_start(0x661F3C | 1, 0x661F40, count=500)
            self.assertEqual(struct.unpack("<I", mu2.mem_read(sp + 0x38, 4))[0], panel_aspect)
            # Step 2b: 0x662074..0x662078
            mu2.reg_write(UC_ARM_REG_R2, 0x12345678)  # verify r2 ([vtable+0x464]) preserved across hook
            mu2.emu_start(0x662074 | 1, 0x662078, count=5000)
            self.assertEqual(struct.unpack("<4H", mu2.mem_read(sp + 0x30, 8)), exp_rect)
            self.assertEqual(mu2.reg_read(UC_ARM_REG_R0), obj)
            self.assertEqual(mu2.reg_read(UC_ARM_REG_R1), sp + 0x30)
            self.assertEqual(mu2.reg_read(UC_ARM_REG_R2), 0x12345678)

        # Putback restores exact stock RAM
        txt, _ = run_elf_on_ram(elves["m48"], ram)
        self.assertIn("DONE:", txt)
        self.assertEqual(ram, ram0)

    def test_fx30_apply_cli_selftest_dry_run_and_launchers(self):
        apply_py = CT6 / "fx30_apply.py"
        for argv in (
            ["hdmi32-check", "--selftest"],
            ["hdmi32", "--selftest"],
            ["hdmi32-putback", "--selftest"],
            ["hdmi32-pro-check", "--selftest"],
            ["hdmi32-pro", "--selftest"],
            ["hdmi32-pro-putback", "--selftest"],
            ["apply", "--hdmi32", "--hdmi32-pro", "--selftest"],
            ["putback", "--hdmi32", "--hdmi32-pro", "--selftest"],
            ["screen", "--hdmi32", "--selftest"],
            ["hdmi32", "--dry-run"],
            ["hdmi32-pro", "--dry-run"],
        ):
            r = subprocess.run([sys.executable, str(apply_py)] + argv, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{argv}: {r.stdout}\n{r.stderr}")

        kit = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        action_args = {tuple(a["args"]) for a in kit["actions"]}
        for req in (("hdmi32-check",), ("hdmi32",), ("hdmi32-putback",), ("hdmi32-pro-check",), ("hdmi32-pro",), ("hdmi32-pro-putback",)):
            self.assertIn(req, action_args)
        self.assertIn("--hdmi32", kit["extra"])
        self.assertIn("--hdmi32-pro", kit["extra"])

        for stem in ("hdmi32_apply", "hdmi32_putback", "hdmi32_pro_apply", "hdmi32_pro_putback"):
            mac = ROOT / "macos" / f"{stem}.command"
            win = ROOT / "windows" / f"{stem}.cmd"
            self.assertTrue(mac.is_file(), mac)
            self.assertTrue(win.is_file(), win)
            self.assertTrue(os.access(mac, os.X_OK), mac)


if __name__ == "__main__":
    unittest.main()
