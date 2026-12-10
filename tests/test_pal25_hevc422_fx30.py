"""Offline tests & Unicorn emulation for pal25_hevc_422_fx30_v1 (ILME-FX30 6.01 PAL 25p HEVC 4:2:2 10-bit, H36/H37/H38).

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
DES = ROOT / "windows/tools/modding/designs"
HLP = CT6 / "helper"
HFX = CT6 / "helper_fx30"
DESIGN_PATH = DES / "pal25_hevc_422_fx30_v1.json"
HEADER_PATH = HLP / "expected_mp_pal25_hevc_422_fx30_v1.h"
BUILD_SCRIPT = ROOT / "windows/tools/modding/fx30/build_pal25_hevc422_fx30.py"

sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
import ct1_common as c  # noqa: E402
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

from elftools.elf.elffile import ELFFile
from capstone import Cs, CS_ARCH_ARM64, CS_MODE_ARM
from unicorn import Uc, UC_ARCH_ARM64, UC_HOOK_INTR, UC_MODE_ARM, UC_PROT_EXEC, UC_PROT_READ, UC_PROT_WRITE
from unicorn import arm64_const as A64

EXPECTED_APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
EXPECTED_HASHES = {
    "H36": ("libJit_fx30_H36.so", "c02330976887d3c81c0adce86b4221bcc2de8641b8e4a68fae76dd1b803ae22d"),
    "H37": ("libJit_fx30_H37.so", "eef5cecd939e130f5a7f5947d46a659006389966eb4a1b04042e305b555b9afc"),
    "H38": ("libJit_fx30_H38.so", "0ec7310406beb52a79513732b93c9cecd13d4844f86373ff5a91ea07614d9376"),
}

CONV_SLICE = (
    0x2E6CE50,
    0x2E6CE94,
    bytes.fromhex(
        "e0008052a00200b908000014a0008052fdffff1760008052fbffff1740008052"
        "f9ffff17bf0200b9f35341a9f55b42a9f76343a9f96b44a9fb7345a9fd7bc8a8"
        "c0035fd6"
    ),
)
MPR_SLICE = (
    0x2E71C10,
    0x2E71D84,
    bytes.fromhex(
        "71ffff1780008052a08304b94a000014001f40b9e00400341f040071e0040054"
        "f55800d0db0800d0b53a2a917b333b91e10315aae0031baaa249845214590090"
        "7a49009094c21691720404945a071891e10314aae0031aaa6e040494e10315aa"
        "e0031baaa24984525ef40394e10314aae0031aaa5bf40394a2498452c00800d0"
        "e10315aa00703b91d2839c97c00800d0e10314aa00b43b91ce839c9700d49052"
        "2000a0728b859c97a841019422000014a0008052d5ffff17e0008052d3ffff17"
        "001f40b9600300341f04007180040054f55800d0db0800d0b53a2a917b333b91"
        "e10315aae0031baa624b8452145900907a49009094c21691460404945a071891"
        "e10314aae0031aaa42040494e10315aae0031baa624b845232f40394e10314aa"
        "e0031aaa2ff40394624b8452d4ffff17bf8304b9001b40b9000400511f640071"
        "a8100054e158009021301c9120486038610000102088208b00001fd640008052"
        "aaffff17001f40b9600400341f04007120030054"
    ),
)

AP_BASE = 0x10000000
AP_SPLIT = 0x10001000
AP_END = 0x13D10000
ELF_BASE = 0x20000000
STACK_BASE = 0x21000000
STACK_SIZE = 0x20000


def _find_appfw() -> Path | None:
    cands = []
    if os.environ.get("FX30_APPFW"):
        cands.append(Path(os.environ["FX30_APPFW"]))
    if os.environ.get("FX30_FW"):
        fw = Path(os.environ["FX30_FW"])
        cands.append(fw / "nflasha15_unpacked/lib/appFw.so")
        cands.append(fw / "nflasha15/lib/appFw.so")
    cands.append(ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha15_unpacked/lib/appFw.so")
    cands.append(ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha15/lib/appFw.so")
    for p in cands:
        if p.is_file():
            return p
    return None


def _build_sparse_appfw_pages() -> dict[int, bytearray]:
    design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
    pages: dict[int, bytearray] = {}

    def put_bytes(off: int, data: bytes) -> None:
        for i, b in enumerate(data):
            addr = off + i
            pg = addr & ~0xFFF
            if pg not in pages:
                pages[pg] = bytearray(0x1000)
            pages[pg][addr & 0xFFF] = b

    for g in design["guards"]:
        put_bytes(int(g["va"], 16), bytes.fromhex(g["bytes"]))
    for p in design["patches"]:
        put_bytes(int(p["va"], 16), bytes.fromhex(p["old"]))
    put_bytes(CONV_SLICE[0], CONV_SLICE[2])
    put_bytes(MPR_SLICE[0], MPR_SLICE[2])
    return pages


def _emulate_elf(
    so_path: Path,
    pages: dict[int, bytearray],
    *,
    include_maps: bool = True,
    split_maps: bool = True,
    fail_mprotect_on: int | None = None,
    fail_mprotect_from: int | None = None,
) -> tuple[str, list[tuple[int, int, int]]]:
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A64.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A64.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    mu.mem_map(ELF_BASE, 0x20000)
    mu.mem_map(STACK_BASE, STACK_SIZE)

    for pg, buf in sorted(pages.items()):
        prot = UC_PROT_READ if pg == 0 else (UC_PROT_READ | UC_PROT_EXEC)
        mu.mem_map(AP_BASE + pg, 0x1000, prot)
        mu.mem_write(AP_BASE + pg, bytes(buf))

    init_arr_sec = None
    with so_path.open("rb") as f:
        elf = ELFFile(f)
        for seg in elf.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                mu.mem_write(ELF_BASE + seg["p_vaddr"], seg.data())
        for sec in elf.iter_sections():
            if sec["sh_type"] == "SHT_RELA":
                for rel in sec.iter_relocations():
                    if rel["r_info_type"] == 1027:
                        mu.mem_write(ELF_BASE + rel["r_offset"], struct.pack("<Q", ELF_BASE + rel["r_addend"]))
        sec = elf.get_section_by_name(".init_array")
        if sec is not None:
            init_arr_sec = (sec["sh_addr"], sec["sh_size"])

    init_arr: list[int] = []
    if init_arr_sec is not None:
        raw_ia = bytes(mu.mem_read(ELF_BASE + init_arr_sec[0], init_arr_sec[1]))
        for off in range(0, len(raw_ia), 8):
            val = struct.unpack_from("<Q", raw_ia, off)[0]
            if val:
                init_arr.append(val)

    if not include_maps:
        maps_bytes = b"7f00000000-7f00010000 r-xp 00000000 00:00 1 /usr/lib/libsencore.so\n"
    elif split_maps:
        maps_bytes = (
            f"{AP_BASE:x}-{AP_SPLIT:x} r--p 00000000 00:00 1 /usr/lib/appFw.so\n"
            f"{AP_SPLIT:x}-{AP_END:x} r-xp 00001000 00:00 1 /usr/lib/appFw.so\n"
        ).encode("ascii")
    else:
        maps_bytes = f"{AP_BASE:x}-{AP_END:x} r-xp 00000000 00:00 1 /usr/lib/appFw.so\n".encode("ascii")

    fds: dict[int, tuple[str, int]] = {}
    next_fd = [10]
    result_buf = bytearray()
    mprotect_calls: list[tuple[int, int, int]] = []

    def read_cstr(addr: int) -> str:
        out = bytearray()
        while True:
            b = bytes(mu.mem_read(addr + len(out), 1))[0]
            if b == 0 or len(out) > 256:
                break
            out.append(b)
        return out.decode("ascii", "replace")

    def on_intr(uc, _intno, _ud):
        nr = uc.reg_read(A64.UC_ARM64_REG_X8)
        x0 = uc.reg_read(A64.UC_ARM64_REG_X0)
        x1 = uc.reg_read(A64.UC_ARM64_REG_X1)
        x2 = uc.reg_read(A64.UC_ARM64_REG_X2)

        if nr == 56:  # openat
            path = read_cstr(x1)
            fd = next_fd[0]
            next_fd[0] += 1
            if path.endswith("/proc/self/maps"):
                fds[fd] = ("maps", 0)
            elif path.endswith("/readcheck_result.txt"):
                fds[fd] = ("out", 0)
            else:
                fd = -2
            uc.reg_write(A64.UC_ARM64_REG_X0, fd & 0xFFFFFFFFFFFFFFFF)
        elif nr == 63:  # read
            kind, pos = fds.get(x0, ("none", 0))
            if kind == "maps":
                chunk = maps_bytes[pos : pos + x2]
                uc.mem_write(x1, chunk)
                fds[x0] = ("maps", pos + len(chunk))
                uc.reg_write(A64.UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif nr == 64:  # write
            kind, _ = fds.get(x0, ("none", 0))
            if kind == "out":
                result_buf.extend(bytes(uc.mem_read(x1, x2)))
            uc.reg_write(A64.UC_ARM64_REG_X0, x2)
        elif nr == 57:  # close
            fds.pop(x0, None)
            uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif nr == 175:  # geteuid
            uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        elif nr == 226:  # mprotect
            mprotect_calls.append((x0 - AP_BASE, x1, x2))
            idx = len(mprotect_calls)
            if (fail_mprotect_on is not None and idx == fail_mprotect_on) or (
                fail_mprotect_from is not None and idx >= fail_mprotect_from
            ):
                uc.reg_write(A64.UC_ARM64_REG_X0, (-13) & 0xFFFFFFFFFFFFFFFF)
            else:
                uc_prot = 0
                if x2 & 1:
                    uc_prot |= UC_PROT_READ
                if x2 & 2:
                    uc_prot |= UC_PROT_WRITE
                if x2 & 4:
                    uc_prot |= UC_PROT_EXEC
                uc.mem_protect(x0, x1, uc_prot)
                uc.reg_write(A64.UC_ARM64_REG_X0, 0)
        else:
            uc.reg_write(A64.UC_ARM64_REG_X0, (-38) & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.reg_write(A64.UC_ARM64_REG_SP, STACK_BASE + STACK_SIZE - 0x1000)
    sentinel = ELF_BASE + 0x1F000
    mu.mem_write(sentinel, b"\xd5\x03\x20\x1f")
    for fn in init_arr:
        mu.reg_write(A64.UC_ARM64_REG_X0, 0)
        mu.reg_write(A64.UC_ARM64_REG_X30, sentinel)
        mu.emu_start(fn, sentinel, count=500000)

    for pg, buf in pages.items():
        buf[:] = bytes(mu.mem_read(AP_BASE + pg, 0x1000))

    return result_buf.decode("utf8", "replace"), mprotect_calls


def _exec_conv(pages: dict[int, bytearray], entry_off: int) -> int:
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    pg = CONV_SLICE[0] & ~0xFFF
    mu.mem_map(AP_BASE + pg, 0x1000)
    mu.mem_write(AP_BASE + pg, bytes(pages[pg]))
    mu.mem_map(0x30000000, 0x4000)
    sp = 0x30002000
    x21 = 0x30000100
    ret_addr = 0x30003000
    mu.mem_write(x21, struct.pack("<I", 0xCAFEBABE))
    mu.mem_write(sp + 8, struct.pack("<Q", ret_addr))
    mu.mem_write(ret_addr, b"\xd5\x03\x20\x1f")
    mu.reg_write(A64.UC_ARM64_REG_SP, sp)
    mu.reg_write(A64.UC_ARM64_REG_X21, x21)
    mu.emu_start(AP_BASE + entry_off, ret_addr, count=200)
    return struct.unpack("<I", mu.mem_read(x21, 4))[0]


def _exec_mpr(pages: dict[int, bytearray], entry_off: int, chroma: int) -> int:
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    pg = MPR_SLICE[0] & ~0xFFF
    mu.mem_map(AP_BASE + pg, 0x1000)
    mu.mem_write(AP_BASE + pg, bytes(pages[pg]))
    mu.mem_map(0x30000000, 0x4000)
    x24 = 0x30000100
    x29 = 0x30001000
    mu.mem_write(x24 + 0x1C, struct.pack("<I", chroma))
    mu.mem_write(x29 + 0x480, struct.pack("<I", 0xDEADBEEF))
    mu.reg_write(A64.UC_ARM64_REG_X24, x24)
    mu.reg_write(A64.UC_ARM64_REG_X29, x29)
    mu.emu_start(AP_BASE + entry_off, AP_BASE + 0x2E71D44, count=200)
    return struct.unpack("<I", mu.mem_read(x29 + 0x480, 4))[0]


class Pal25Hevc422Fx30Tests(unittest.TestCase):
    def tearDown(self):
        fx30_run.use("check")

    def test_pins_levels_and_elf_audit(self):
        for step, (fname, sha) in EXPECTED_HASHES.items():
            self.assertIn(step, fx30_run.WRITE_STEPS)
            self.assertEqual(fx30_run.WRITE_STEPS[step][:2], (fname, sha))
            self.assertEqual(fx30_run.PINS[step], (fname, sha))
            p = HFX / fname
            self.assertTrue(p.is_file(), f"Missing {p}")
            data = p.read_bytes()
            self.assertLessEqual(len(data), 65520)
            self.assertEqual(c.sha256(data), sha)
            for marker in (b"/Users/", b"paradev", b"camera_private", b"D08D601F53D9", b"/tmp/"):
                self.assertNotIn(marker, data)
            self.assertIn(step, fx30_run.LEVELS)
            md = Cs(CS_ARCH_ARM64, CS_MODE_ARM)
            with p.open("rb") as f:
                elf = ELFFile(f)
                needed = [
                    t.needed
                    for s in elf.iter_sections()
                    if s["sh_type"] == "SHT_DYNAMIC"
                    for t in s.iter_tags()
                    if t.entry.d_tag == "DT_NEEDED"
                ]
                relocs = [
                    rel["r_info_type"]
                    for s in elf.iter_sections()
                    if s["sh_type"] == "SHT_RELA"
                    for rel in s.iter_relocations()
                ]
                text = elf.get_section_by_name(".text")
                insns = list(md.disasm(text.data(), text["sh_addr"]))
            self.assertEqual(needed, [])
            self.assertEqual(set(relocs), {1027})
            if step == "H36":
                self.assertFalse(any(i.mnemonic in ("dc", "ic") for i in insns))
            else:
                self.assertTrue(any(i.mnemonic == "dc" for i in insns))
                self.assertTrue(any(i.mnemonic == "ic" for i in insns))

        self.assertEqual(len(fx30_run.LEVELS), len(set(fx30_run.LEVELS.values())))
        step_keys_lower = [k.lower() for k in fx30_run.WRITE_STEPS]
        self.assertEqual(len(step_keys_lower), len(set(step_keys_lower)))

    def test_design_header_and_no_overlap(self):
        self.assertTrue(BUILD_SCRIPT.is_file())
        design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
        self.assertEqual(design["design"], "pal25_hevc_422_fx30_v1")
        self.assertFalse(design["persistent_writes"])
        self.assertEqual(design["artifact_sha256"]["appFw.so"], EXPECTED_APPFW_SHA256)
        self.assertEqual(len(design["patches"]), 2)
        self.assertEqual(len(design["guards"]), 5)

        hdr = HEADER_PATH.read_text(encoding="utf8")
        self.assertIn('#define MP_DESIGN "pal25_hevc_422_fx30_v1"', hdr)

        our_spans = [
            (int(g["va"], 16), g["length"]) for g in design["guards"]
        ] + [
            (int(p["va"], 16), p["length"]) for p in design["patches"]
        ]
        for g in design["guards"]:
            off = int(g["va"], 16)
            self.assertEqual(off % 16, 0)
            self.assertLessEqual(g["length"], 16)
            for p in design["patches"]:
                poff = int(p["va"], 16)
                self.assertFalse(off < poff + p["length"] and poff < off + g["length"])

        for jf in sorted(DES.glob("*.json")):
            if jf == DESIGN_PATH:
                continue
            other = json.loads(jf.read_text(encoding="utf8"))
            for key in ("patches", "sites", "guards"):
                for item in other.get(key, []):
                    if item.get("binary") == "appFw.so" or other.get("target_library") == "appFw.so":
                        o_off = int(item.get("va") or item.get("file_off") or item.get("off"), 16)
                        o_len = int(item.get("length") or (len(item["old"]) // 2))
                        self.assertFalse(any(o_off < s + n and s < o_off + o_len for s, n in our_spans))

    def test_launchers_kit_options_and_apply_cli(self):
        for rel in (
            "macos/pal25_hevc422_check.command",
            "macos/pal25_hevc422_apply.command",
            "macos/pal25_hevc422_putback.command",
            "windows/pal25_hevc422_check.cmd",
            "windows/pal25_hevc422_apply.cmd",
            "windows/pal25_hevc422_putback.cmd",
        ):
            p = ROOT / rel
            self.assertTrue(p.is_file(), rel)
            if rel.endswith(".command"):
                self.assertTrue(os.access(p, os.X_OK), rel)

        ko = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        action_args = [a["args"] for a in ko["actions"]]
        self.assertIn(["pal25-hevc422-check"], action_args)
        self.assertIn(["pal25-hevc422"], action_args)
        self.assertIn(["pal25-hevc422-putback"], action_args)
        self.assertIn(["--pal25-hevc422"], [b["args"] for b in ko["boxes"]])
        self.assertIn("--pal25-hevc422", ko["extra"])

        self.assertEqual(fx30_apply.one_session_plan(fx30_apply.STEPS["pal25-hevc422"], True), ("check", "H36", "H37"))
        self.assertEqual(fx30_apply.one_session_plan(fx30_apply.STEPS["pal25-hevc422-check"], True), ("check", "H36"))
        self.assertEqual(fx30_apply.one_session_plan(fx30_apply.STEPS["pal25-hevc422-putback"], False), ("H38",))

        for args in (
            ["pal25-hevc422-check", "--dry-run"],
            ["pal25-hevc422-check", "--selftest"],
            ["pal25-hevc422", "--dry-run"],
            ["pal25-hevc422-putback", "--dry-run"],
            ["pal25-hevc422", "--selftest"],
            ["apply", "--pal25-hevc422", "--dry-run"],
            ["putback", "--pal25-hevc422", "--dry-run"],
            ["apply", "--pal25-hevc422", "--selftest"],
        ):
            res = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), *args], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"{args}: {res.stdout}\n{res.stderr}")

    def test_unicorn_elf_lifecycle_refusals_and_rollback(self):
        h36 = HFX / "libJit_fx30_H36.so"
        h37 = HFX / "libJit_fx30_H37.so"
        h38 = HFX / "libJit_fx30_H38.so"

        pages = _build_sparse_appfw_pages()
        snap_stock = {pg: bytes(buf) for pg, buf in pages.items()}

        out, mp = _emulate_elf(h36, pages)
        self.assertEqual(mp, [])
        fx30_run.use("H36")
        self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], "READY")

        out, mp = _emulate_elf(h37, pages)
        self.assertEqual(len(mp), 4)
        fx30_run.use("H37")
        self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], "DONE")
        snap_applied = {pg: bytes(buf) for pg, buf in pages.items()}

        out, mp = _emulate_elf(h36, pages)
        self.assertEqual(mp, [])
        fx30_run.use("H36")
        self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], "APPLIED")

        out, mp = _emulate_elf(h37, pages)
        self.assertEqual(mp, [])
        fx30_run.use("H37")
        self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], "NOTHING TO DO")

        out, mp = _emulate_elf(h38, pages)
        self.assertEqual(len(mp), 4)
        fx30_run.use("H38")
        self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], "DONE")
        self.assertEqual({pg: bytes(buf) for pg, buf in pages.items()}, snap_stock)

        out, mp = _emulate_elf(h38, pages)
        self.assertEqual(mp, [])
        self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], "NOTHING TO DO")

        for step, elf_p, want in (("H36", h36, "NOT READY"), ("H37", h37, "NOTHING WRITTEN"), ("H38", h38, "NOTHING WRITTEN")):
            out, mp = _emulate_elf(elf_p, pages, include_maps=False)
            self.assertEqual(mp, [])
            fx30_run.use(step)
            self.assertEqual(fx30_run.check_result(out.encode("utf8"))["s3"]["outcome"], want)

        design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
        for g in design["guards"]:
            dirty = {pg: bytearray(buf) for pg, buf in snap_stock.items()}
            off = int(g["va"], 16)
            dirty[off & ~0xFFF][off & 0xFFF] ^= 0x01
            out36, mp36 = _emulate_elf(h36, dirty)
            out37, mp37 = _emulate_elf(h37, dirty)
            self.assertEqual(mp36, [])
            self.assertEqual(mp37, [])
            fx30_run.use("H36")
            self.assertEqual(fx30_run.check_result(out36.encode("utf8"))["s3"]["outcome"], "NOT READY")
            fx30_run.use("H37")
            self.assertEqual(fx30_run.check_result(out37.encode("utf8"))["s3"]["outcome"], "NOTHING WRITTEN")

        partial = {pg: bytearray(buf) for pg, buf in snap_stock.items()}
        partial[0x2E6CE6C & ~0xFFF][0x2E6CE6C & 0xFFF : (0x2E6CE6C & 0xFFF) + 4] = bytes.fromhex("e0008052")
        out36, _ = _emulate_elf(h36, partial)
        fx30_run.use("H36")
        self.assertEqual(fx30_run.check_result(out36.encode("utf8"))["s3"]["outcome"], "PARTLY APPLIED")

        rb_pages = {pg: bytearray(buf) for pg, buf in snap_stock.items()}
        out37_rb, _ = _emulate_elf(h37, rb_pages, fail_mprotect_on=3)
        fx30_run.use("H37")
        self.assertEqual(fx30_run.check_result(out37_rb.encode("utf8"))["s3"]["outcome"], "NOT DONE (everything put back)")
        self.assertEqual({pg: bytes(buf) for pg, buf in rb_pages.items()}, snap_stock)

        rb_pages2 = {pg: bytearray(buf) for pg, buf in snap_applied.items()}
        out38_rb, _ = _emulate_elf(h38, rb_pages2, fail_mprotect_on=3)
        fx30_run.use("H38")
        self.assertEqual(fx30_run.check_result(out38_rb.encode("utf8"))["s3"]["outcome"], "NOT DONE (everything put back)")
        self.assertEqual({pg: bytes(buf) for pg, buf in rb_pages2.items()}, snap_applied)

        rb_pages3 = {pg: bytearray(buf) for pg, buf in snap_stock.items()}
        out_inc, _ = _emulate_elf(h37, rb_pages3, fail_mprotect_from=3)
        self.assertEqual(fx30_run.check_result(out_inc.encode("utf8"))["s3"]["outcome"], "UNDO INCOMPLETE")

    def test_unicorn_firmware_execution_stock_vs_applied(self):
        pages = _build_sparse_appfw_pages()
        self.assertEqual(_exec_conv(pages, 0x2E6CE6C), 2)
        self.assertEqual(_exec_conv(pages, 0x2E6CE5C), 5)
        self.assertEqual(_exec_conv(pages, 0x2E6CE64), 3)
        self.assertEqual(_exec_conv(pages, 0x2E6CE74), 0)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=1), 2)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=0), 0)
        self.assertEqual(_exec_mpr(pages, 0x2E71C20, chroma=1), 7)
        self.assertEqual(_exec_mpr(pages, 0x2E71C20, chroma=0), 5)

        _emulate_elf(HFX / "libJit_fx30_H37.so", pages)
        self.assertEqual(_exec_conv(pages, 0x2E6CE6C), 7)
        self.assertEqual(_exec_conv(pages, 0x2E6CE5C), 5)
        self.assertEqual(_exec_conv(pages, 0x2E6CE64), 3)
        self.assertEqual(_exec_conv(pages, 0x2E6CE74), 0)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=1), 7)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=0), 0)
        self.assertEqual(_exec_mpr(pages, 0x2E71C20, chroma=1), 7)
        self.assertEqual(_exec_mpr(pages, 0x2E71C20, chroma=0), 5)

        _emulate_elf(HFX / "libJit_fx30_H38.so", pages)
        self.assertEqual(_exec_conv(pages, 0x2E6CE6C), 2)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=1), 2)

    def test_real_appfw_file_end_to_end(self):
        appfw = _find_appfw()
        self.assertIsNotNone(appfw, "Set FX30_APPFW or FX30_FW to FX30 6.01 firmware")
        raw = appfw.read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), EXPECTED_APPFW_SHA256)

        needed_pages = {0, 0x2E6C000, 0x2E71000}
        pages = {pg: bytearray(raw[pg : pg + 0x1000]) for pg in needed_pages}
        self.assertEqual(_exec_conv(pages, 0x2E6CE6C), 2)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=1), 2)

        out36, _ = _emulate_elf(HFX / "libJit_fx30_H36.so", pages)
        fx30_run.use("H36")
        self.assertEqual(fx30_run.check_result(out36.encode("utf8"))["s3"]["outcome"], "READY")

        out37, _ = _emulate_elf(HFX / "libJit_fx30_H37.so", pages)
        fx30_run.use("H37")
        self.assertEqual(fx30_run.check_result(out37.encode("utf8"))["s3"]["outcome"], "DONE")
        self.assertEqual(_exec_conv(pages, 0x2E6CE6C), 7)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=1), 7)
        self.assertEqual(_exec_mpr(pages, 0x2E71CD0, chroma=0), 0)

        out38, _ = _emulate_elf(HFX / "libJit_fx30_H38.so", pages)
        fx30_run.use("H38")
        self.assertEqual(fx30_run.check_result(out38.encode("utf8"))["s3"]["outcome"], "DONE")
        for pg in needed_pages:
            self.assertEqual(bytes(pages[pg]), raw[pg : pg + 0x1000])


if __name__ == "__main__":
    unittest.main()
