# SPDX-License-Identifier: GPL-3.0-only
"""Offline Unicorn and lifecycle tests for suppress_popups on Sony FX30 (ILME-FX30, firmware 6.01).

Covers Erlla Method 13 as two independent 100% volatile RAM-only appFw.so step sets:
  - hs10bit_fx30_v1 (55 sites in .text seg0, 0x3bd -> 0x407): immediate in RAM
  - ntscpal_fx30_v1 (2 sites, 0x300 / 0x308): warm standby/resume cycles only

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
from __future__ import annotations

import hashlib
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM, Uc
from unicorn import arm64_const as A

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
import fx30_run as F  # noqa: E402

CONTRIB = ROOT / "contrib/fx30/suppress_popups"
DESIGNS = ROOT / "windows/tools/modding/designs"
S3 = CT6 / "helper_fx30"
LIB_MAX = 65520
SEG1_DELTA = 0x10000

NTSC1_SNIP = (0x02324D54, bytes.fromhex(
    "7d2a1894150040b9e00313aa7cf21d94f5300034a0af40b9e00400341f040071e0040054547000f0366300f0944e0491"
    "d6323b91e10314aae00316aae2208052537000f0d5a300b07302079120383194b5061891e10313aae00315aa1c383194"
    "e10314aae00316aae22080520c283194e10313aae00315aa09283194e2208052206300f0e10314aa00703b9180b7c997"
    "206300f0e10313aa00b43b917cb7c99700d490522000a07239b9c99756752e9435000014026080524effff1702618052"
    "4cffff17e00314aaf7fbff97161c0053"
))
NTSC2_SNIP = (0x02325224, bytes.fromhex(
    "49291894150040b9e00313aa48f11d9435040034a0af40b9600300341f04007160030054547000d0366300d0944e0491"
    "d6323b91e10314aae00316aac23e8052537000d0d5a3009073020791ec363194b5061891e10313aae00315aae8363194"
    "e10314aae00316aac23e8052d8263194e10313aae00315aad5263194c23e8052ccfeff170260805271ffff1702618052"
    "6fffff17df06007121060054e2808052"
))
HS_REC_SNIP = (0x01CCC494, bytes.fromhex(
    "e00313aa066c2a94ffd20271e1020054a0778052e30313aaa2130191a1030191a04300b9e0808052a0830829e00315aa"
    "47ffff970d0000149fbe007180fdff549f4a0f7140fdff54d3ffff17e00313aaef6b2a94e103162ae00313aa61d12b94"
    "e00313aaee6b2a94a046409101c440b9e00315aa"
))
HS_FMT_SNIP = (0x01CDB4F8, bytes.fromhex(
    "e00313aaed2f2a94dfd2027181040054a07780529642409195424091b8030191a04300b9e0808052b5223d91e20318aa"
    "a0830829c0aa47f9010040f9230040f9e10315aa60003fd6a04740b91f1c107160020054c0aa47f9b7130191e30318aa"
    "e20317aa010040f9240440f9e10315aa80003fd6a04b40b91f1c107100010054c0aa47f9e30317aae20313aa010040f9"
    "240440f9e10315aa80003fd68046409101c440b9e00314aa"
))
HS_GET1_SNIP = (0x01E55B58, bytes.fromhex("140040b9e00313aafc2e31949f120071a14e8052a07780520000811af35341a9fd7bc3a8c0035fd6"))
HS_GET3_SNIP = (0x01E55C50, bytes.fromhex("130040b9e00314aabe2e31947f220071800000547f420071e080805241000054a0778052f35341a9fd7bc3a8c0035fd6"))
HS_GET5_SNIP = (0x01E55CF0, bytes.fromhex("e00313aa972e31949f120071a1778052e0808052f35341a92000801afd7bc3a8c0035fd6"))
HS_OP5_SNIP = (0x020550C0, bytes.fromhex("fd7bbea9fd030091f30b00f9f30300aa600000b4a5778052a0fdff97e00313aaf30b40f9fd7bc2a8c0035fd6"))


def _build_appfw_pages(design: dict, patched: bool = False) -> dict[int, bytearray]:
    pages: dict[int, bytearray] = {}

    def put_bytes(off: int, data: bytes) -> None:
        for i, b in enumerate(data):
            p = (off + i) & ~0xFFF
            if p not in pages:
                pages[p] = bytearray(b"\x00" * 0x1000)
            pages[p][(off + i) & 0xFFF] = b

    for g in design["guards"]:
        put_bytes(int(g["file_off"], 16), bytes.fromhex(g["expected"]))
    for p in design["patches"]:
        put_bytes(int(p["file_off"], 16), bytes.fromhex(p["new" if patched else "old"]))
    return pages


def _read_appfw(pages: dict[int, bytearray], off: int, n: int) -> bytes:
    return bytes(pages[(off + i) & ~0xFFF][(off + i) & 0xFFF] for i in range(n))


def _va_to_foff(va: int) -> int:
    return va if va < 0x03D23D38 else va - SEG1_DELTA


def _emulate_pb_elf(so_path: Path, pages: dict[int, bytearray], fail_on_pwrite_idx: int | None = None) -> tuple[str, int]:
    AP_BASE = 0x10000000
    SEG0_END = AP_BASE + 0x03D14000
    SEG1_BEG = AP_BASE + 0x03D24000
    SEG1_END = AP_BASE + 0x09DC9000
    ELF_BASE = 0x20000000
    STACK_TOP = 0x210F0000
    STOP_ADDR = 0x22000000

    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    mu.mem_map(ELF_BASE, 0x40000)
    mu.mem_map(0x21000000, 0x100000)
    mu.mem_map(STOP_ADDR, 0x1000)
    mu.mem_write(STOP_ADDR, b"\xc0\x03\x5f\xd6")

    raw = so_path.read_bytes()
    with so_path.open("rb") as f:
        ef = ELFFile(f)
        for seg in ef.iter_segments():
            if seg["p_type"] == "PT_LOAD":
                mu.mem_write(ELF_BASE + seg["p_vaddr"], raw[seg["p_offset"]:seg["p_offset"] + seg["p_filesz"]])
        rela = ef.get_section_by_name(".rela.dyn")
        if rela:
            for r in rela.iter_relocations():
                if r["r_info_type"] == 1027:
                    mu.mem_write(ELF_BASE + r["r_offset"], struct.pack("<Q", ELF_BASE + r["r_addend"]))
        ia_sec = ef.get_section_by_name(".init_array")
        ia = mu.mem_read(ELF_BASE + ia_sec["sh_addr"], ia_sec["sh_size"])
        inits = [struct.unpack_from("<Q", ia, i)[0] for i in range(0, len(ia), 8) if struct.unpack_from("<Q", ia, i)[0]]

    maps_bytes = (
        f"{AP_BASE:x}-{SEG0_END:x} r-xp 00000000 00:00 1 /usr/lib/appFw.so\n"
        f"{SEG1_BEG:x}-{SEG1_END:x} rw-p 03d14000 00:00 1 /usr/lib/appFw.so\n"
    ).encode("ascii")
    fds: dict[int, tuple[str, int]] = {}
    nxt = [10]
    out = bytearray()
    pwrite_calls = [0]

    def cstr(ptr: int) -> str:
        b = bytearray()
        while len(b) < 256:
            ch = mu.mem_read(ptr + len(b), 1)[0]
            if ch == 0:
                break
            b.append(ch)
        return b.decode("utf8", errors="replace")

    def on_intr(uc, intno, _ud):
        if intno != 2:
            uc.emu_stop()
            return
        nr = uc.reg_read(A.UC_ARM64_REG_X8)
        x0, x1, x2, x3 = (uc.reg_read(r) for r in (A.UC_ARM64_REG_X0, A.UC_ARM64_REG_X1, A.UC_ARM64_REG_X2, A.UC_ARM64_REG_X3))
        if nr == 56:
            path = cstr(x1)
            fd = nxt[0]
            nxt[0] += 1
            fds[fd] = (path, 0)
            uc.reg_write(A.UC_ARM64_REG_X0, fd)
        elif nr == 57:
            fds.pop(x0, None)
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr == 63:
            path, pos = fds.get(x0, ("", 0))
            if path == "/proc/self/maps":
                chunk = maps_bytes[pos:pos + x2]
                mu.mem_write(x1, chunk)
                fds[x0] = (path, pos + len(chunk))
                uc.reg_write(A.UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(A.UC_ARM64_REG_X0, 0)
        elif nr == 64:
            out.extend(mu.mem_read(x1, x2))
            uc.reg_write(A.UC_ARM64_REG_X0, x2)
        elif nr == 67:
            off = _va_to_foff(x3 - AP_BASE)
            mu.mem_write(x1, _read_appfw(pages, off, x2))
            uc.reg_write(A.UC_ARM64_REG_X0, x2)
        elif nr == 68:
            pwrite_calls[0] += 1
            if fail_on_pwrite_idx is not None and pwrite_calls[0] == fail_on_pwrite_idx:
                uc.reg_write(A.UC_ARM64_REG_X0, (-5) & 0xFFFFFFFFFFFFFFFF)
                return
            off = _va_to_foff(x3 - AP_BASE)
            buf = bytes(mu.mem_read(x1, x2))
            for i, b in enumerate(buf):
                p = (off + i) & ~0xFFF
                if p not in pages:
                    pages[p] = bytearray(b"\x00" * 0x1000)
                pages[p][(off + i) & 0xFFF] = b
            uc.reg_write(A.UC_ARM64_REG_X0, x2)
        elif nr == 175:
            uc.reg_write(A.UC_ARM64_REG_X0, 0)
        else:
            uc.reg_write(A.UC_ARM64_REG_X0, (-38) & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, on_intr)
    for fn in inits:
        mu.reg_write(A.UC_ARM64_REG_SP, STACK_TOP)
        mu.reg_write(A.UC_ARM64_REG_X30, STOP_ADDR)
        mu.emu_start(fn, STOP_ADDR, count=500000)
    return out.decode("utf8", errors="replace"), pwrite_calls[0]


def _patch_snippet(base: int, snip: bytes, patches: list[dict]) -> bytes:
    buf = bytearray(snip)
    for p in patches:
        va = int(p["va"], 16)
        if base <= va < base + len(buf):
            buf[va - base:va - base + 4] = bytes.fromhex(p["new"])
    return bytes(buf)


def _emu_ntsc_site(snip_tuple: tuple[int, bytes], patch_list: list[dict], patched: bool, w21: int, sys_val: int) -> tuple[str, int | None]:
    base, snip = snip_tuple
    code = _patch_snippet(base, snip, patch_list) if patched else snip
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    for mbase in (0x2324000, 0x2325000, 0x7000000):
        mu.mem_map(mbase, 0x1000)
    mu.mem_write(base, code)
    start = base + 0x10
    stop_caution = 0x2324B44 if base == 0x02324D54 else 0x2325070
    stop_skip = 0x2325380 if base == 0x02324D54 else 0x23252B8
    for a in (stop_caution, stop_skip):
        mu.mem_write(a, b"\xc0\x03\x5f\xd6")
    mu.reg_write(A.UC_ARM64_REG_SP, 0x7000800)
    mu.reg_write(A.UC_ARM64_REG_X29, 0x7000000)
    mu.mem_write(0x70000AC, struct.pack("<I", sys_val))
    mu.reg_write(A.UC_ARM64_REG_W21, w21)
    mu.reg_write(A.UC_ARM64_REG_W22, 0)
    mu.reg_write(A.UC_ARM64_REG_X30, stop_skip)

    outcome: list[tuple[str, int | None]] = []

    def on_code(uc, addr, _sz, _ud):
        if addr == stop_caution:
            outcome.append(("caution", uc.reg_read(A.UC_ARM64_REG_W2)))
            uc.emu_stop()
        elif addr == stop_skip:
            outcome.append(("skipped", None))
            uc.emu_stop()

    mu.hook_add(UC_HOOK_CODE, on_code)
    mu.emu_start(start, stop_skip + 4, count=64)
    return outcome[0] if outcome else ("timeout", None)


class SuppressPopupsFX30Tests(unittest.TestCase):
    def _load(self, name: str) -> tuple[dict, dict]:
        d = json.loads((DESIGNS / f"{name}.json").read_text(encoding="utf8"))
        c_d = json.loads((CONTRIB / f"{name}.json").read_text(encoding="utf8"))
        return d, c_d

    def test_designs_headers_elfs_and_leak_scan(self):
        leak_needles = (
            b"/" + b"Users/",
            b"." + b"paradev",
            b"camera_" + b"private",
            b"D08D601F" + b"53D9",
        )
        step_map = {
            "hs10bit_fx30_v1": ("HS36", "HS37", "HS38", 55, 15, "7d03d2eb3f09fb00668efbb5d2a5867a"),
            "ntscpal_fx30_v1": ("NP36", "NP37", "NP38", 2, 5, "726849e8947abb8c883ade2dfa4571c8"),
        }
        for name, (k36, k37, k38, n_patches, n_guards, build_id) in step_map.items():
            d, c_d = self._load(name)
            self.assertEqual(d, c_d)
            self.assertEqual(len(d["patches"]), n_patches)
            self.assertEqual(len(d["guards"]), n_guards)
            self.assertIn("OFFLINE-EMULATED ONLY", d["status"])
            self.assertFalse(d["persistent_writes"])

            hdr = (CONTRIB / f"expected_pb_{name}.h").read_text(encoding="utf8")
            self.assertIn(f'#define PB_DESIGN "{name}"', hdr)
            self.assertIn(f'#define PB_BUILD_ID "{build_id}"', hdr)

            for k in (k36, k37, k38):
                so_name, pin_sha, _ = F.WRITE_STEPS[k]
                so_path = S3 / so_name
                self.assertTrue(so_path.is_file(), so_name)
                raw = so_path.read_bytes()
                self.assertLessEqual(len(raw), LIB_MAX, so_name)
                self.assertEqual(hashlib.sha256(raw).hexdigest(), pin_sha, so_name)
                with so_path.open("rb") as f:
                    ef = ELFFile(f)
                    dyn = ef.get_section_by_name(".dynamic")
                    needed = [t.needed for t in dyn.iter_tags() if t.entry.d_tag == "DT_NEEDED"] if dyn else []
                    self.assertEqual(needed, [], so_name)
                for needle in leak_needles:
                    self.assertNotIn(needle, raw, f"leak {needle!r} in {so_name}")

    def test_zero_overlap_with_all_existing_designs(self):
        ours: list[tuple[int, int, str]] = []
        for name in ("hs10bit_fx30_v1", "ntscpal_fx30_v1"):
            d, _ = self._load(name)
            for p in d["patches"]:
                off = int(p["file_off"], 16)
                ours.append((off, off + 4, f"{name}:{p['id']}"))
        for i, (s1, e1, n1) in enumerate(ours):
            for s2, e2, n2 in ours[i + 1:]:
                self.assertFalse(s1 < e2 and s2 < e1, f"{n1} overlaps {n2}")
        for jp in DESIGNS.glob("*.json"):
            if jp.stem in ("hs10bit_fx30_v1", "ntscpal_fx30_v1"):
                continue
            doc = json.loads(jp.read_text(encoding="utf8"))
            for key in ("patches", "s0_patches", "ds_patches"):
                for item in doc.get(key, []):
                    if not isinstance(item, dict) or item.get("binary", "appFw.so") != "appFw.so" or "file_off" not in item:
                        continue
                    off = int(str(item["file_off"]), 16)
                    ln = len(bytes.fromhex(item["old"].replace("0x", ""))) if isinstance(item.get("old"), str) else int(item.get("length", 4))
                    for s1, e1, n1 in ours:
                        self.assertFalse(s1 < off + ln and off < e1, f"{n1} overlaps {jp.name} @ {off:#x}")

    def test_unicorn_elf_check_apply_putback_refusal_rollback(self):
        saved_which = F.WHICH
        try:
            for name, (k36, k37, k38) in (
                ("hs10bit_fx30_v1", ("HS36", "HS37", "HS38")),
                ("ntscpal_fx30_v1", ("NP36", "NP37", "NP38")),
            ):
                d, _ = self._load(name)
                stock_pages = _build_appfw_pages(d, patched=False)
                pages = {k: bytearray(v) for k, v in stock_pages.items()}

                F.WHICH = k36
                so36 = S3 / F.WRITE_STEPS[k36][0]
                txt36, wr36 = _emulate_pb_elf(so36, pages)
                self.assertEqual(wr36, 0)
                r36 = F.write_result(txt36.encode("utf8"))
                self.assertTrue(r36["complete"])
                self.assertEqual(r36["s3"]["outcome"], "READY")
                self.assertTrue(r36["s3"]["ok"])

                F.WHICH = k37
                so37 = S3 / F.WRITE_STEPS[k37][0]
                txt37, _ = _emulate_pb_elf(so37, pages)
                r37 = F.write_result(txt37.encode("utf8"))
                self.assertTrue(r37["complete"])
                self.assertEqual(r37["s3"]["outcome"], "DONE")
                self.assertTrue(r37["s3"]["ok"])
                for p in d["patches"]:
                    self.assertEqual(_read_appfw(pages, int(p["file_off"], 16), 4), bytes.fromhex(p["new"]))
                for g in d["guards"]:
                    self.assertEqual(_read_appfw(pages, int(g["file_off"], 16), g["len"]), bytes.fromhex(g["expected"]))

                F.WHICH = k36
                txt36_app, _ = _emulate_pb_elf(so36, pages)
                self.assertEqual(F.write_result(txt36_app.encode("utf8"))["s3"]["outcome"], "APPLIED")

                F.WHICH = k37
                txt37_idem, wr37_idem = _emulate_pb_elf(so37, pages)
                self.assertEqual(wr37_idem, 0)
                self.assertEqual(F.write_result(txt37_idem.encode("utf8"))["s3"]["outcome"], "NOTHING TO DO")

                F.WHICH = k38
                so38 = S3 / F.WRITE_STEPS[k38][0]
                txt38, _ = _emulate_pb_elf(so38, pages)
                r38 = F.write_result(txt38.encode("utf8"))
                self.assertTrue(r38["complete"])
                self.assertEqual(r38["s3"]["outcome"], "DONE")
                self.assertEqual(pages, stock_pages)

                txt38_idem, wr38_idem = _emulate_pb_elf(so38, pages)
                self.assertEqual(wr38_idem, 0)
                self.assertEqual(F.write_result(txt38_idem.encode("utf8"))["s3"]["outcome"], "NOTHING TO DO")

                bad_pages = {k: bytearray(v) for k, v in stock_pages.items()}
                g_off = int(d["guards"][1]["file_off"], 16)
                bad_pages[g_off & ~0xFFF][g_off & 0xFFF] ^= 0xFF
                F.WHICH = k37
                txt_ref, wr_ref = _emulate_pb_elf(so37, bad_pages)
                self.assertEqual(wr_ref, 0)
                self.assertIn("!! refused:", txt_ref)

                rb_pages = {k: bytearray(v) for k, v in stock_pages.items()}
                txt_rb, _ = _emulate_pb_elf(so37, rb_pages, fail_on_pwrite_idx=2)
                self.assertIn("NOT DONE: a step failed; every site this run touched was put back", txt_rb)
                self.assertEqual(rb_pages, stock_pages)
        finally:
            F.WHICH = saved_which

    def test_unicorn_execution_proof_ntscpal_and_hs10bit(self):
        d_ntsc, _ = self._load("ntscpal_fx30_v1")
        d_hs, _ = self._load("hs10bit_fx30_v1")

        for snip in (NTSC1_SNIP, NTSC2_SNIP):
            self.assertEqual(_emu_ntsc_site(snip, d_ntsc["patches"], False, w21=1, sys_val=0), ("caution", 0x300))
            self.assertEqual(_emu_ntsc_site(snip, d_ntsc["patches"], False, w21=1, sys_val=1), ("caution", 0x308))
            self.assertEqual(_emu_ntsc_site(snip, d_ntsc["patches"], True, w21=1, sys_val=0), ("skipped", None))
            self.assertEqual(_emu_ntsc_site(snip, d_ntsc["patches"], True, w21=1, sys_val=1), ("skipped", None))

        # hs10bit Rec Setting caller (0x1ccc4a0)
        for patched, expected in ((False, "caution_0x3bd"), (True, "skipped")):
            base, snip = HS_REC_SNIP
            code = _patch_snippet(base, snip, d_hs["patches"]) if patched else snip
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x1CCC000, 0x1000)
            mu.mem_map(0x7000000, 0x2000)
            mu.mem_write(base, code)
            mu.mem_write(0x01CCC4FC, b"\xc0\x03\x5f\xd6")
            mu.reg_write(A.UC_ARM64_REG_SP, 0x7001800)
            mu.reg_write(A.UC_ARM64_REG_X29, 0x7001000)
            mu.reg_write(A.UC_ARM64_REG_W23, 0xB4)
            seen = []

            def on_rec(uc, addr, _sz, _ud):
                if addr == 0x01CCC4A8:
                    seen.append(f"caution_{uc.reg_read(A.UC_ARM64_REG_W0):#x}")
                    uc.emu_stop()
                elif addr == 0x01CCC4FC:
                    seen.append("skipped")
                    uc.emu_stop()

            mu.hook_add(UC_HOOK_CODE, on_rec)
            mu.emu_start(0x01CCC49C, 0x01CCC500, count=32)
            self.assertEqual(seen, [expected])

        # hs10bit File Format 0xb4 caller (0x1cdb504)
        for patched, expected in ((False, "caution_0x3bd"), (True, "skipped")):
            base, snip = HS_FMT_SNIP
            code = _patch_snippet(base, snip, d_hs["patches"]) if patched else snip
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x1CDB000, 0x1000)
            mu.mem_map(0x7000000, 0x2000)
            mu.mem_write(base, code)
            mu.mem_write(0x01CDB594, b"\xc0\x03\x5f\xd6")
            mu.reg_write(A.UC_ARM64_REG_SP, 0x7001800)
            mu.reg_write(A.UC_ARM64_REG_X29, 0x7001000)
            mu.reg_write(A.UC_ARM64_REG_W22, 0xB4)
            seen = []

            def on_fmt(uc, addr, _sz, _ud):
                if addr == 0x01CDB50C:
                    seen.append(f"caution_{uc.reg_read(A.UC_ARM64_REG_W0):#x}")
                    uc.emu_stop()
                elif addr == 0x01CDB594:
                    seen.append("skipped")
                    uc.emu_stop()

            mu.hook_add(UC_HOOK_CODE, on_fmt)
            mu.emu_start(0x01CDB500, 0x01CDB598, count=32)
            self.assertEqual(seen, [expected])

        # Getter 1 (csel on w20 == 4)
        for patched, w20, want in ((False, 4, 0x3BD), (True, 4, 0x407), (False, 0, 0x275), (True, 0, 0x275)):
            base, snip = HS_GET1_SNIP
            code = _patch_snippet(base, snip, d_hs["patches"]) if patched else snip
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x1E55000, 0x1000)
            mu.mem_map(0x7000000, 0x2000)
            mu.mem_write(base, code)
            stop = 0x7001900
            mu.mem_write(stop, b"\xc0\x03\x5f\xd6")
            mu.reg_write(A.UC_ARM64_REG_SP, 0x7001000)
            mu.mem_write(0x7001008, struct.pack("<Q", stop))
            mu.reg_write(A.UC_ARM64_REG_X30, stop)
            mu.reg_write(A.UC_ARM64_REG_W20, w20)
            mu.emu_start(0x01E55B64, stop, count=16)
            self.assertEqual(mu.reg_read(A.UC_ARM64_REG_W0), want)

        # Getter 3 (b.eq #0x1e55c70 on w19 in (8, 0x10))
        for patched, w19, want in ((False, 8, 0x3BD), (True, 8, 0x407), (False, 0, 0x407)):
            base, snip = HS_GET3_SNIP
            code = _patch_snippet(base, snip, d_hs["patches"]) if patched else snip
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x1E55000, 0x1000)
            mu.mem_map(0x7000000, 0x2000)
            mu.mem_write(base, code)
            stop = 0x7001900
            mu.mem_write(stop, b"\xc0\x03\x5f\xd6")
            mu.reg_write(A.UC_ARM64_REG_SP, 0x7001000)
            mu.mem_write(0x7001008, struct.pack("<Q", stop))
            mu.reg_write(A.UC_ARM64_REG_X30, stop)
            mu.reg_write(A.UC_ARM64_REG_W19, w19)
            mu.emu_start(0x01E55C5C, stop, count=16)
            self.assertEqual(mu.reg_read(A.UC_ARM64_REG_W0), want)

        # Getter 5 (csel w0, w1, w0, eq on w20 == 4)
        for patched, w20, want in ((False, 4, 0x3BD), (True, 4, 0x407), (False, 0, 0x407)):
            base, snip = HS_GET5_SNIP
            code = _patch_snippet(base, snip, d_hs["patches"]) if patched else snip
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x1E55000, 0x1000)
            mu.mem_map(0x7000000, 0x2000)
            mu.mem_write(base, code)
            stop = 0x7001900
            mu.mem_write(stop, b"\xc0\x03\x5f\xd6")
            mu.reg_write(A.UC_ARM64_REG_SP, 0x7001000)
            mu.mem_write(0x7001008, struct.pack("<Q", stop))
            mu.reg_write(A.UC_ARM64_REG_X30, stop)
            mu.reg_write(A.UC_ARM64_REG_W20, w20)
            mu.emu_start(0x01E55CF8, stop, count=16)
            self.assertEqual(mu.reg_read(A.UC_ARM64_REG_W0), want)

        # Option-row init wrapper (0x020550d4: w5 = 0x3bd -> 0x407 passed to 0x02054758)
        for patched, want in ((False, 0x3BD), (True, 0x407)):
            base, snip = HS_OP5_SNIP
            code = _patch_snippet(base, snip, d_hs["patches"]) if patched else snip
            mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
            mu.mem_map(0x2055000, 0x1000)
            mu.mem_map(0x2054000, 0x1000)
            mu.mem_map(0x7000000, 0x2000)
            mu.mem_write(base, code)
            stop = 0x7001900
            mu.mem_write(stop, b"\xc0\x03\x5f\xd6")
            mu.mem_write(0x02054758, b"\xc0\x03\x5f\xd6")
            mu.reg_write(A.UC_ARM64_REG_SP, 0x7001800)
            mu.reg_write(A.UC_ARM64_REG_X30, stop)
            mu.reg_write(A.UC_ARM64_REG_X0, 0x7001500)
            mu.emu_start(base, 0x020550D8, count=16)
            self.assertEqual(mu.reg_read(A.UC_ARM64_REG_W5), want)

    def test_cli_selftest_dry_run_desktop_launchers_and_docs(self):
        ui = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        act_args = [tuple(a["args"]) for a in ui["actions"]]
        for flag in ("--suppress-popups-check", "--suppress-hs10bit-only", "--suppress-hs10bit-putback",
                     "--suppress-ntsc-pal-only", "--suppress-ntsc-pal-putback", "--suppress-popups-only", "--suppress-popups-putback"):
            self.assertIn((flag,), act_args)
        box_args = [tuple(b["args"]) for b in ui["boxes"]]
        self.assertIn(("--suppress-hs10bit",), box_args)
        self.assertIn(("--suppress-ntsc-pal",), box_args)
        for flag in ("--suppress-hs10bit", "--suppress-ntsc-pal", "--suppress-popups"):
            self.assertIn(flag, ui["extra"])

        for rel in ("macos/suppress_popups_check.command", "macos/suppress_popups_apply.command", "macos/suppress_popups_putback.command",
                    "windows/suppress_popups_check.cmd", "windows/suppress_popups_apply.cmd", "windows/suppress_popups_putback.cmd"):
            self.assertTrue((ROOT / rel).is_file(), rel)

        readme = (ROOT / "README.md").read_text(encoding="utf8")
        c_readme = (CONTRIB / "README.md").read_text(encoding="utf8")
        for doc in (readme, c_readme):
            self.assertIn("OFFLINE-EMULATED ONLY", doc)
            self.assertIn("warm standby/resume", doc)
            self.assertIn("immediately in RAM", doc)

        for cmd in (
            ["--suppress-popups-check", "--selftest"],
            ["--suppress-popups-only", "--selftest"],
            ["--suppress-popups-putback", "--selftest"],
            ["--suppress-hs10bit-check", "--selftest"],
            ["--suppress-hs10bit-only", "--selftest"],
            ["--suppress-hs10bit-putback", "--selftest"],
            ["--suppress-ntsc-pal-check", "--selftest"],
            ["--suppress-ntsc-pal-only", "--selftest"],
            ["--suppress-ntsc-pal-putback", "--selftest"],
            ["--suppress-popups-only", "--popup-mode", "hs10bit", "--dry-run"],
            ["--suppress-popups-only", "--popup-mode", "ntsc-pal", "--dry-run"],
            ["apply", "--suppress-popups", "--selftest"],
            ["apply", "--suppress-hs10bit", "--suppress-ntsc-pal", "--dry-run"],
        ):
            r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), *cmd],
                               capture_output=True, text=True, encoding="utf8", errors="replace", timeout=60)
            self.assertEqual(r.returncode, 0, f"{cmd}: {r.stderr[-400:]}")
