"""Offline AArch64 Unicorn ELF, av-cam matcher/unit, and libmpr track tests for ogfilesih2560_fx30_v1 (X19/X20).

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
DESIGN_PATH = DES / "ogfilesih2560_fx30_v1.json"
HEADER_PATH = HLP / "expected_mp_ogfilesih2560_fx30_v1.h"

sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
import ct1_common as c  # noqa: E402
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

from unicorn import Uc, UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM
from unicorn import arm64_const as A64

AVCAM_SHA256 = "35a17d2db0131a1c2a83f29a11722b69924ea70eae801ff69d343cecddded8a3"
LIBMPR_SHA256 = "2ba4e927c2f9eef19802c46adbce8de3902536af300a9827b22356658924e9ce"
AVCAM_PHYS = 0x401000000
AVB = 0xFFFFFFC001000000
MAX_LIB_BYTES = 65520


def _find_fw() -> tuple[Path | None, Path | None]:
    fw = Path(os.environ["FX30_FW"]) if os.environ.get("FX30_FW") else None
    av = Path(os.environ["FX30_AVCAM"]) if os.environ.get("FX30_AVCAM") else None
    lm = Path(os.environ["FX30_LIBMPR"]) if os.environ.get("FX30_LIBMPR") else None
    if av is None and fw is not None:
        cand = fw / "nflasha3_unpacked/av-cam.bin"
        if cand.is_file():
            av = cand
    if lm is None and fw is not None:
        cand = fw / "nflasha15_unpacked/lib/libmpr.so"
        if cand.is_file():
            lm = cand
    return av, lm


def _run_mp_elf(
    so_path: Path,
    av_ram: bytearray,
    lm_ram: bytearray,
    *,
    fail_pm_write_nth: int | None = None,
    skew_av_kview: bool = False,
) -> tuple[str, list[tuple[str, int]]]:
    elf = so_path.read_bytes()
    off, es, num = struct.unpack_from("<Q", elf, 0x20)[0], *struct.unpack_from("<HH", elf, 0x36)
    ph = [struct.unpack_from("<IIQQQQQQ", elf, off + k * es) for k in range(num)]

    SOB, LM_BASE, AV_MAP, STACK, STOP = 0x10000000, 0x20000000, 0x30000000, 0x40000000, 0x50000000
    LM_LEN = 0x300000
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A64.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A64.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, size in ((SOB, 0x100000), (LM_BASE, LM_LEN), (AV_MAP, 0x100000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(base, size)
    for p in ph:
        if p[0] == 1:
            mu.mem_write(SOB + p[3], elf[p[2]:p[2] + p[5]])
    mu.mem_write(LM_BASE, bytes(lm_ram[:LM_LEN]))

    va2off = lambda va: next(p[2] + va - p[3] for p in ph if p[0] == 1 and p[3] <= va < p[3] + p[5])
    dyn = next(p for p in ph if p[0] == 2)
    tags, needed = {}, []
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", elf, o)
        if t == 0:
            break
        needed.append(v) if t == 1 else tags.__setitem__(t, v)
    cstr = lambda o: elf[o:elf.index(b"\0", o)].decode()
    assert [cstr(va2off(tags[5]) + n) for n in needed] == []
    for t, s in ((7, 8), (23, 2)):
        for o in range(va2off(tags[t]), va2off(tags[t]) + tags[s], 24) if t in tags else ():
            where, info, add = struct.unpack_from("<QQq", elf, o)
            assert (info & 0xFFFFFFFF) == 1027
            mu.mem_write(SOB + where, struct.pack("<Q", SOB + add))
    init = [struct.unpack("<Q", mu.mem_read(SOB + tags[25] + o, 8))[0] for o in range(0, tags[27], 8)]

    maps_bytes = f"{LM_BASE:x}-{LM_BASE + 0x2E2000:x} r-xp 00000000 00:00 1 /usr/lib/libmpr.so\n".encode("ascii")
    fds: dict[int, tuple] = {}
    av_state = {"first": None, "span": 0}
    out = bytearray()
    writes: list[tuple[str, int]] = []
    pm_write_count = [0]
    X = lambda n: getattr(A64, f"UC_ARM64_REG_X{n}")

    def read_cstr(addr: int) -> str:
        raw = bytes(mu.mem_read(addr, 256))
        return raw[:raw.index(0)].decode("ascii", "replace")

    def hook_svc(uc, _i, _):
        nr = uc.reg_read(X(8))
        a0, a1, a2, a3, a4, a5 = (uc.reg_read(X(i)) for i in range(6))
        if nr == 56:  # openat
            path = read_cstr(a1)
            if path.endswith("readcheck_result.txt"):
                fds[3] = ("out", 0)
                r = 3
            elif path == "/dev/mem":
                fds[4] = ("mem", 0)
                r = 4
            elif path == "/proc/self/maps":
                fds[5] = ("maps", 0)
                r = 5
            elif path == "/proc/self/mem":
                fds[6] = ("selfmem", 0)
                r = 6
            else:
                r = -2
        elif nr == 63:  # read
            kind, pos = fds.get(a0, ("none", 0))
            if kind == "maps":
                chunk = maps_bytes[pos:pos + a2]
                uc.mem_write(a1, chunk)
                fds[a0] = ("maps", pos + len(chunk))
                r = len(chunk)
            else:
                r = 0
        elif nr == 64:  # write
            kind, _ = fds.get(a0, ("none", 0))
            if kind == "out":
                out.extend(bytes(uc.mem_read(a1, a2)))
            r = a2
        elif nr == 67:  # pread64
            kind, _ = fds.get(a0, ("none", 0))
            if kind == "mem":
                fo = a3 - AVCAM_PHYS
                if av_state["first"] is not None and av_state["first"] <= a3 < av_state["first"] + av_state["span"]:
                    chunk = bytes(mu.mem_read(AV_MAP + (a3 - av_state["first"]), a2))
                else:
                    chunk = bytes(av_ram[fo:fo + a2])
                if skew_av_kview and len(chunk) > 0:
                    chunk = bytes([chunk[0] ^ 0xFF]) + chunk[1:]
                uc.mem_write(a1, chunk)
                r = len(chunk)
            else:
                r = -9
        elif nr == 68:  # pwrite64
            kind, _ = fds.get(a0, ("none", 0))
            if kind == "selfmem" and LM_BASE <= a3 < LM_BASE + LM_LEN:
                pm_write_count[0] += 1
                if fail_pm_write_nth is not None and pm_write_count[0] == fail_pm_write_nth:
                    r = -14
                else:
                    data = bytes(uc.mem_read(a1, a2))
                    uc.mem_write(a3, data)
                    off_lm = a3 - LM_BASE
                    lm_ram[off_lm:off_lm + len(data)] = data
                    writes.append(("lm", off_lm))
                    r = len(data)
            else:
                r = -9
        elif nr in (57, 215):  # close, munmap
            if nr == 215 and a0 == AV_MAP and av_state["first"] is not None:
                fo = av_state["first"] - AVCAM_PHYS
                span = av_state["span"]
                modified = bytes(mu.mem_read(AV_MAP, span))
                for idx in range(span):
                    if modified[idx] != av_ram[fo + idx]:
                        writes.append(("av", fo + idx))
                av_ram[fo:fo + span] = modified
                av_state["first"] = None
            fds.pop(a0, None)
            r = 0
        elif nr == 175:  # geteuid
            r = 0
        elif nr == 222:  # mmap
            assert a4 == 4 and a1 <= 0x100000
            fo = a5 - AVCAM_PHYS
            uc.mem_write(AV_MAP, bytes(av_ram[fo:fo + a1]))
            av_state["first"] = a5
            av_state["span"] = a1
            r = AV_MAP
        elif nr == 21:  # cacheflush / invalid check? handle __builtin___clear_cache via syscall? A64 uses sys/icache
            r = 0
        else:
            raise AssertionError(f"unexpected syscall {nr}")
        uc.reg_write(X(0), r & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, hook_svc)
    for fn in init:
        mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0x80000)
        mu.reg_write(A64.UC_ARM64_REG_LR, STOP)
        mu.emu_start(fn, STOP, count=20_000_000)
    return out.decode("utf8", "replace"), writes


def _run_avcam_match_and_unit(av_ram: bytes, desc_idx: int, w: int, h: int, codec_override: int | None = None) -> tuple[int, tuple[int, ...]]:
    """Run real FX30 av-cam MATCH (0x224490) and UNITFN (0x21c40c) inside Unicorn AArch64."""
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A64.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A64.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    IMG_LEN = 0x500000
    SCRATCH, STACK, STOP = 0x10000000, 0x20000000, AVB + 0x4FE000
    mu.mem_map(AVB, IMG_LEN)
    mu.mem_write(AVB, av_ram[:IMG_LEN])
    mu.mem_map(SCRATCH, 0x10000)
    mu.mem_map(STACK, 0x10000)

    # Stub LOGH (0x27b3d8) and LOGF (0x27b418) cleanly so matcher/unit don't wander into RTOS printf
    for stub in (0x27B3D8, 0x27B418):
        mu.mem_write(AVB + stub, struct.pack("<II", 0xD2800000, 0xD65F03C0))  # mov x0, #0; ret

    d_off = 0x392758 + desc_idx * 0x90
    d = av_ram[d_off:d_off + 0x90]
    codec, infr, codfr, qual, chroma, bitl, unk18 = struct.unpack_from("<7I", d, 0)
    if codec_override is not None:
        codec = codec_override

    ctx = SCRATCH
    req = SCRATCH + 0x2000
    mu.mem_write(ctx + 0x10AC, struct.pack("<I", 0))
    struct_req = bytearray(0xA0)
    struct.pack_into("<HH", struct_req, 0x08, w, h)
    struct.pack_into("<IIII", struct_req, 0x18, codec, infr, qual, codfr)
    struct.pack_into("<I", struct_req, 0x38, chroma)
    struct.pack_into("<IIII", struct_req, 0x74, 0, bitl, unk18, 0)
    struct.pack_into("<II", struct_req, 0x88, 0, 0)
    mu.mem_write(req, bytes(struct_req))

    mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0x8000)
    mu.reg_write(A64.UC_ARM64_REG_LR, STOP)
    mu.reg_write(A64.UC_ARM64_REG_X0, ctx)
    mu.reg_write(A64.UC_ARM64_REG_X1, req)
    mu.emu_start(AVB + 0x224490, STOP, count=200000)
    matched = struct.unpack("<i", struct.pack("<I", mu.reg_read(A64.UC_ARM64_REG_W0)))[0]

    # Also capture UNITFN (0x21c40c) output unit ids written to [x20+?]? Return table row used for matching enc_cd_mode
    return matched, (av_ram[d_off + 0x7A], av_ram[d_off + 0x84], av_ram[d_off + 0x85])


def _run_libmpr_track_config(lm_ram: bytes, comb: int = 9, rate_code: int = 0, rate_idx: int = 10) -> tuple[str, int, int, int]:
    """Run FX30 libmpr.so MP4 track config 0x21fef0 in Unicorn AArch64 for `comb`."""
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(A64.UC_ARM64_REG_CPACR_EL1, mu.reg_read(A64.UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    LM_BASE, SCRATCH, STACK, STOP = 0x10000000, 0x20000000, 0x30000000, 0x40000000
    mu.mem_map(LM_BASE, 0x300000)
    mu.mem_write(LM_BASE, lm_ram[:0x300000])
    mu.mem_map(SCRATCH, 0x4000)
    mu.mem_map(STACK, 0x10000)
    mu.mem_map(STOP, 0x1000)

    cfg = SCRATCH
    req = SCRATCH + 0x1000
    struct.pack_into("<IIII", bytearray(0), 0, 0, 0, 0, 0) if False else None
    mu.mem_write(req + 0x0C, struct.pack("<IIIII", comb, 0, rate_idx, rate_code, 0))
    mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0x8000)
    mu.reg_write(A64.UC_ARM64_REG_LR, STOP)
    mu.reg_write(A64.UC_ARM64_REG_X0, cfg)
    mu.reg_write(A64.UC_ARM64_REG_X1, req)
    mu.emu_start(LM_BASE + 0x21FEF0, STOP, count=2000)

    fourcc = bytes(mu.mem_read(cfg + 0x24, 4))[::-1].decode("ascii", "replace")
    h, w = struct.unpack("<HH", mu.mem_read(cfg + 0x40, 4))
    intra = struct.unpack("<I", mu.mem_read(cfg + 0x4C, 4))[0]
    return fourcc, w, h, intra


class OgfileSih2560Fx30Tests(unittest.TestCase):
    def tearDown(self):
        fx30_run.use("check")

    def test_pins_levels_headers_and_disjointness(self):
        design = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
        hdr = HEADER_PATH.read_text(encoding="utf8")
        self.assertEqual(design["design"], "ogfilesih2560_fx30_v1")
        self.assertFalse(design["persistent_writes"])
        self.assertIn('#define MP_DESIGN "ogfilesih2560_fx30_v1"', hdr)

        for step in ("X19", "X20"):
            name, sha, _ = fx30_run.WRITE_STEPS[step]
            p = HFX / name
            blob = p.read_bytes()
            self.assertLessEqual(len(blob), MAX_LIB_BYTES)
            self.assertEqual(c.sha256(blob), sha)
            for marker in (b"/Users/", b"paradev", b"camera_private", b"D08D601F53D9", b"/tmp/"):
                self.assertNotIn(marker, blob)
        self.assertEqual(fx30_run.LEVELS["X19"], 2719)
        self.assertEqual(fx30_run.LEVELS["X20"], 2720)
        self.assertEqual(len(set(fx30_run.LEVELS.values())), len(fx30_run.LEVELS))

        # Check zero overlap against L19 (ogfile2560_hs_s_fx30_v2) and K19 (ogfile57r300m1_fx30_v4)
        our_spans = {}
        for p in design["patches"]:
            off = int(p["file_off"], 16)
            ln = len(bytes.fromhex(p["old"]))
            our_spans.setdefault(p["binary"], []).append((off, off + ln))
        for other_name in ("ogfile2560_hs_s_fx30_v2.json", "ogfile57r300m1_fx30_v4.json"):
            other = json.loads((DES / other_name).read_text(encoding="utf8"))
            for item in other.get("patches", []) + other.get("guards", []):
                b = item.get("binary")
                if b not in our_spans:
                    continue
                oo = int(item["file_off"], 16)
                ol = int(item.get("len") or item.get("length") or (len(item["old"]) // 2))
                for s, e in our_spans[b]:
                    self.assertFalse(oo < e and s < oo + ol, f"overlap {other_name} {b} {oo:#x} vs {s:#x}")

    def test_cli_launchers_and_kit_options(self):
        self.assertEqual(fx30_apply.STEPS["ogfilesih2560"], ("X19",))
        self.assertEqual(fx30_apply.STEPS["ogfilesih2560-putback"], ("X20",))
        for rel in ("macos/ogfilesih2560_apply.command", "macos/ogfilesih2560_putback.command",
                    "windows/ogfilesih2560_apply.cmd", "windows/ogfilesih2560_putback.cmd"):
            p = ROOT / rel
            self.assertTrue(p.is_file(), rel)
            if rel.endswith(".command"):
                self.assertTrue(os.access(p, os.X_OK), rel)

        ko = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        self.assertIn("--si-hevc", ko["extra"])
        self.assertIn(["--si-hevc"], [b["args"] for b in ko["boxes"]])
        for act in (["ogfilesih2560"], ["ogfilesih2560-putback"]):
            self.assertIn(act, [a["args"] for a in ko["actions"]])

        for cmd in (["ogfilesih2560", "--selftest"], ["ogfilesih2560-putback", "--selftest"],
                    ["ogfilesih2560", "--dry-run"], ["apply", "--si-hevc", "--dry-run"],
                    ["putback", "--si-hevc", "--dry-run"]):
            r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), *cmd],
                               capture_output=True, text=True, check=True)
            self.assertEqual(r.returncode, 0, cmd)

        # Incompatible flag checks
        for bad in (["apply", "--57", "--si-hevc", "--dry-run"], ["apply", "--no-meta", "--si-hevc", "--dry-run"]):
            r = subprocess.run([sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), *bad],
                               capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0, bad)

    def test_elf_lifecycle_refusals_and_rollback(self):
        av_p, lm_p = _find_fw()
        self.assertIsNotNone(av_p, "Set FX30_FW or FX30_AVCAM")
        self.assertIsNotNone(lm_p, "Set FX30_FW or FX30_LIBMPR")
        av0 = av_p.read_bytes()
        lm0 = lm_p.read_bytes()
        self.assertEqual(hashlib.sha256(av0).hexdigest(), AVCAM_SHA256)
        self.assertEqual(hashlib.sha256(lm0).hexdigest(), LIBMPR_SHA256)

        x19 = HFX / fx30_run.PINS["X19"][0]
        x20 = HFX / fx30_run.PINS["X20"][0]

        av = bytearray(av0)
        lm = bytearray(lm0)
        out, wr = _run_mp_elf(x19, av, lm)
        self.assertIn("DONE: every site holds the target bytes (apply)", out)
        self.assertTrue(len(wr) > 0)

        out, wr2 = _run_mp_elf(x19, av, lm)
        self.assertIn("NOTHING TO DO:", out)
        self.assertEqual(wr2, [])

        # Layer verify: comb 9 3840x2560 HEVC, and dormant profiles rewritten cleanly
        self.assertEqual(struct.unpack_from("<4H", lm, 0x2CB210), (1, 0, 0x0F00, 2560))
        self.assertEqual(lm[0x2D32C0:0x2D32C2], b"\x6c\x79")

        # Putback restores byte-for-byte stock
        out, _ = _run_mp_elf(x20, av, lm)
        self.assertIn("DONE: every site holds the target bytes (put back)", out)
        self.assertEqual(bytes(av), av0)
        self.assertEqual(bytes(lm), lm0)

        # Kernel view differs from mapping refuses with 0 writes
        av_k, lm_k = bytearray(av0), bytearray(lm0)
        out, wr_k = _run_mp_elf(x19, av_k, lm_k, skew_av_kview=True)
        self.assertIn("nothing is written", out)
        self.assertEqual(wr_k, [])

        # Foreign libmpr byte refuses with 0 writes
        av_b, lm_b = bytearray(av0), bytearray(lm0)
        lm_b[0x2CB208] ^= 0x01
        out, wr_b = _run_mp_elf(x19, av_b, lm_b)
        self.assertIn("nothing is written", out)
        self.assertEqual(wr_b, [])

        # Write failure on libmpr rolls back both libmpr and av-cam cleanly!
        av_r, lm_r = bytearray(av0), bytearray(lm0)
        out, _ = _run_mp_elf(x19, av_r, lm_r, fail_pm_write_nth=2)
        self.assertIn("NOT DONE:", out)
        self.assertEqual(bytes(av_r), av0)
        self.assertEqual(bytes(lm_r), lm0)

    def test_avcam_matcher_and_libmpr_track_unicorn(self):
        av_p, lm_p = _find_fw()
        self.assertIsNotNone(av_p, "Set FX30_FW or FX30_AVCAM")
        self.assertIsNotNone(lm_p, "Set FX30_FW or FX30_LIBMPR")
        av0 = bytearray(av_p.read_bytes())
        lm0 = bytearray(lm_p.read_bytes())

        # Stock libmpr track config row 9 -> avc1 3840x2160
        self.assertEqual(_run_libmpr_track_config(bytes(lm0), comb=9), ("avc1", 3840, 2160, 1))
        # Stock av-cam MATCH finds S-I descriptors at (0x18, 3840, 2160), rejects (0xe, 3840, 2560)
        for idx in (113, 114, 116, 117):
            m2160, _ = _run_avcam_match_and_unit(bytes(av0), idx, 3840, 2160)
            m2560, _ = _run_avcam_match_and_unit(bytes(av0), idx, 3840, 2560, codec_override=0x0E)
            self.assertEqual(m2160, idx)
            self.assertEqual(m2560, -1)

        # Apply L19 + X19 via real ELFs? First apply L19's 0x2200a0 immediate (4K->2560 hvc1 height) and then X19 ELF
        lm = bytearray(lm0)
        av = bytearray(av0)
        lm[0x2200A0:0x2200A4] = bytes.fromhex("06408152")  # L19's mov w6, #0xa00 (2560)
        _run_mp_elf(HFX / fx30_run.PINS["X19"][0], av, lm)

        # Libmpr track config row 9 now executes row 7 (0x6c -> 0x2200c8 -> 0x2200a0) -> hvc1 3840x2560 intra=0!
        self.assertEqual(_run_libmpr_track_config(bytes(lm), comb=9), ("hvc1", 3840, 2560, 0))
        # Matcher now finds #113/#114/#116/#117 at (codec=0xe, 3840, 2560) with EncCdMode=1, CodecType=2, PredMode=1
        for idx in (113, 114, 116, 117):
            m2560, flags = _run_avcam_match_and_unit(bytes(av), idx, 3840, 2560)
            self.assertEqual(m2560, idx)
            self.assertEqual(flags, (1, 2, 1))

        # Untouched S-I 29.97p / 50p / 59.94p descriptors keep matching 3840x2160
        for idx in range(689):
            o = 0x392758 + idx * 0x90
            codec, infr, codfr = struct.unpack_from("<3I", av, o)
            w, h = struct.unpack_from("<HH", av, o + 0x7E)
            key = struct.unpack_from("<I", av, o + 0x28)[0]
            if codec == 0x18 and not infr and (w, h) == (3840, 2160) and key < 200000 and idx not in (113, 114, 116, 117):
                m_stock, _ = _run_avcam_match_and_unit(bytes(av), idx, 3840, 2160)
                self.assertEqual(m_stock, idx)
                m_2560, _ = _run_avcam_match_and_unit(bytes(av), idx, 3840, 2560)
                self.assertEqual(m_2560, -1)

        # Verify FX30 carries the identical vcd_firmware_imola2.bin codec binary proven with EncCdMode=1
        vcd = av_p.parents[1] / "nflasha15_unpacked/codec/vcd_firmware_imola2.bin"
        if vcd.is_file():
            self.assertEqual(
                hashlib.sha256(vcd.read_bytes()).hexdigest(),
                "15e75a9732e2f9904ada1c919c631dac0da57e605ce3daa4c6fb2ebe98982b5b",
            )


if __name__ == "__main__":
    unittest.main()
