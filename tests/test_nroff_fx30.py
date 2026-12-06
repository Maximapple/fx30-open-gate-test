"""Offline tests and Unicorn emulation for FX30 6.01 Video Noise Reduction Off (nr_off / nr_off_all).

Always runs (no firmware files required):
  - Design JSONs (nrvoff_fx30_v1, nrsoff_fx30_v1, lim28off_fx30_v1, nrslim28off_fx30_v1), disjointness
    from all existing FX30 designs/steps/levels, generated C headers, SHA-256 library pins, ELF ABI checks
  - fx30_run / fx30_apply / desktop/kit_options.json / launcher wiring and one-session dry-run/selftest
  - Full AArch64 Unicorn emulation of all 8 compiled .so binaries (Y16, Y17, U16, U17, Z16, Z17, Q16, Q17):
    apply, idempotency, putback, shared-word conflict refusal, guard/site refusals, and readback rollbacks

Runs additionally when FX30 6.01 cpapp-b.bin is provided via FX30_CPAPP_B (or windows/work/extracted/...):
  - Full ARM32 Thumb-2 Unicorn execution on real cpapp-b.bin patched by the actual compiled AArch64 ELFs
    (Y16/Y17 CamNrv, U16/U17 CamNrOnOff, Z16/Z17 S_LIM28_ONOFF, Q16/Q17 combined, plus bit-exact putback).
"""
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
BASE = 0x108000
BSS_RAM_END = 0x1C00000

sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CT6.parent / "CT1_usb_first_contact"))
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

try:
    from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_MODE_ARM, UC_MODE_THUMB, UC_HOOK_CODE, UC_HOOK_INTR
    from unicorn import arm_const as R32
    from unicorn import arm64_const as A64
    HAS_UNICORN = True
except ImportError:
    HAS_UNICORN = False

try:
    import Cryptodome  # noqa: F401
    HAS_CRYPTO = True
except ImportError:
    try:
        import Crypto  # noqa: F401
        HAS_CRYPTO = True
    except ImportError:
        HAS_CRYPTO = False

NR_DESIGNS = {
    "Y": ("nrvoff_fx30_v1", 0x155D6CC, "00010000"),
    "U": ("nrsoff_fx30_v1", 0x1B3DF98, "00010000"),
    "Z": ("lim28off_fx30_v1", 0x1B3DF98, "00000001"),
    "Q": ("nrslim28off_fx30_v1", 0x1B3DF98, "00010001"),
}
NR_STEPS = tuple(k + s for k in ("Y", "U", "Z", "Q") for s in ("16", "17"))


def _find_cpapp():
    candidates = []
    if os.environ.get("FX30_CPAPP_B"):
        candidates.append(Path(os.environ["FX30_CPAPP_B"]))
    candidates.append(ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8/cpapp-b.bin")
    candidates.append(ROOT / "windows/work/extracted/fx30_601/0700_part_image/dev/nflasha8_unpacked/cpapp-b.bin")
    for p in candidates:
        if p.is_file():
            return p
    return None


def _elf_needed(so_path):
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
    return mu, SOB, STUB, BUF, PHYS, STACK, STOP, init


def _run_write_elf(so_path, ram, fail_readback_after=None):
    mu, _SOB, STUB, BUF, PHYS, STACK, STOP, init = _load_elf_arm64(so_path)
    st = {"out": bytearray(), "writes": [], "alloc": 0, "n_writes": 0, "corrupt_next_read": False, "fds": {}}
    X = lambda n: getattr(A64, "UC_ARM64_REG_X%d" % n)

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
            if d == 0:
                assert dst == PHYS and src >= BASE and src + n <= BASE + len(ram)
                data = bytearray(ram[src - BASE:src - BASE + n])
                if st["corrupt_next_read"]:
                    for i in range(len(data)):
                        data[i] ^= 0x55
                    st["corrupt_next_read"] = False
                uc.mem_write(BUF, bytes(data))
            elif d == 1:
                assert src == PHYS and n == 64 and (dst & 63) == 0
                old_line = bytes(ram[dst - BASE:dst - BASE + 64])
                new_line = bytes(uc.mem_read(BUF, 64))
                diffs = [i for i in range(64) if old_line[i] != new_line[i]]
                ram[dst - BASE:dst - BASE + 64] = new_line
                st["writes"].append((dst, diffs))
                st["n_writes"] += 1
                if fail_readback_after is not None and st["n_writes"] == fail_readback_after:
                    st["corrupt_next_read"] = True
            else:
                raise AssertionError("bad DMA dir %d" % d)
            uc.reg_write(X(0), 0)

    def hook_svc(uc, _i, _):
        nr, a0, a1, a2, a3, a4, a5 = (uc.reg_read(X(i)) for i in (8, 0, 1, 2, 3, 4, 5))
        if nr == 56:
            raw = uc.mem_read(a1, 128)
            path = raw[:raw.index(0)].decode()
            if path == "/dev/mem":
                r = 4
            elif path.endswith("readcheck_result.txt"):
                r = 3
            elif path.startswith("/proc/"):
                r = 5
                st["fds"][5] = [b"im.elf\x00", 0]
            else:
                r = -2
        elif nr == 63:
            if a0 in st["fds"]:
                buf, pos = st["fds"][a0]
                chunk = buf[pos:pos + a2]
                if chunk:
                    uc.mem_write(a1, chunk)
                st["fds"][a0][1] = pos + len(chunk)
                r = len(chunk)
            else:
                r = 0
        elif nr == 64:
            if a0 == 3:
                st["out"].extend(uc.mem_read(a1, a2))
            r = a2
        elif nr == 57:
            st["fds"].pop(a0, None)
            r = 0
        elif nr == 222:
            assert a4 == 4 and a5 == PHYS
            r = BUF
        elif nr in (61, 78, 160, 215, 172, 173, 174, 175, 176, 177):
            r = 0 if nr != 172 else 100
        else:
            raise AssertionError("unexpected syscall %d" % nr)
        uc.reg_write(X(0), r & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_CODE, hook_code, begin=STUB, end=STUB + 64)
    mu.hook_add(UC_HOOK_INTR, hook_svc)
    for fn in init:
        mu.reg_write(A64.UC_ARM64_REG_SP, STACK + 0xF0000)
        mu.reg_write(A64.UC_ARM64_REG_X30, STOP)
        mu.emu_start(fn, STOP)
    assert st["alloc"] == 0
    return st["out"].decode(), st


def _build_stock_ram(cpapp_bytes=None):
    buf = bytearray(BSS_RAM_END - BASE)
    if cpapp_bytes is not None:
        buf[:len(cpapp_bytes)] = cpapp_bytes
    else:
        for _, (design_name, _, _) in NR_DESIGNS.items():
            doc = json.loads((DES / f"{design_name}.json").read_text(encoding="utf-8"))
            for g in doc["guards"]:
                ga = int(g["ram_address"], 16) - BASE
                b = bytes.fromhex(g["bytes"])
                buf[ga:ga + len(b)] = b
    return buf


def _eval_thumb_nrv(ram):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(BASE, len(ram))
    mu.mem_write(BASE, bytes(ram))
    SCRATCH, STACK, STOP = 0x3000000, 0x4000000, 0x5000000
    for base, sz in ((SCRATCH, 0x100000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(base, sz)
    mu.mem_write(SCRATCH + 0x1000, b"\xaa" * 0x2000)
    mu.reg_write(R32.UC_ARM_REG_SP, STACK + 0x80000)
    mu.reg_write(R32.UC_ARM_REG_FP, SCRATCH + 0x1000)
    mu.reg_write(R32.UC_ARM_REG_R0, 1)
    mu.reg_write(R32.UC_ARM_REG_R1, 1)
    mu.reg_write(R32.UC_ARM_REG_R3, 0x16BC)
    mu.reg_write(R32.UC_ARM_REG_R5, 0x16BD)
    mu.reg_write(R32.UC_ARM_REG_R6, SCRATCH + 0x4000)
    hits = []

    def hk(uc, addr, _sz, _):
        if addr == 0x46C532:
            hits.append("bypass_zero")
        elif addr == 0x46C538:
            hits.append("after_nr_mode")
            uc.emu_stop()

    mu.hook_add(UC_HOOK_CODE, hk)
    mu.emu_start(0x46C724 | 1, STOP, count=60)
    return hits, bytes(mu.mem_read(SCRATCH + 0x1000 + 0x16BC, 3))


def _eval_thumb_nrs(ram):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(BASE, len(ram))
    mu.mem_write(BASE, bytes(ram))
    SCRATCH, STACK, STOP = 0x3000000, 0x4000000, 0x5000000
    for base, sz in ((SCRATCH, 0x100000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(base, sz)
    p1, p2, p4 = SCRATCH + 0x20000, SCRATCH + 0x21000, SCRATCH + 0x23000
    mu.mem_write(p1, b"\x55" * 0x100)
    mu.mem_write(p2, b"\x00" * 0x200)
    mu.mem_write(p2 + 0x62, b"\x01")
    mu.mem_write(p4, b"\x00" * 0x100)
    mu.reg_write(R32.UC_ARM_REG_SP, STACK + 0x80000)
    mu.reg_write(R32.UC_ARM_REG_LR, STOP | 1)
    mu.reg_write(R32.UC_ARM_REG_R0, p1)
    mu.reg_write(R32.UC_ARM_REG_R1, 0x1B3DE20)
    mu.reg_write(R32.UC_ARM_REG_R2, p2)
    mu.reg_write(R32.UC_ARM_REG_R3, p4)
    branch = []

    def hk(uc, addr, _sz, _):
        if addr == 0x343FD2:
            branch.append("bypass_zero")
        elif addr == 0x344022:
            branch.append("normal_calc")
            uc.emu_stop()
        elif addr == 0x3441C2:
            branch.append("after_zero")
            uc.emu_stop()

    mu.hook_add(UC_HOOK_CODE, hk)
    mu.emu_start(0x343ED4 | 1, STOP, count=2000)
    out0, out4, out8 = struct.unpack("<III", mu.mem_read(p1, 12))
    out12 = struct.unpack("<H", mu.mem_read(p1 + 0x12, 2))[0]
    return branch, (out0, out4, out8, out12)


def _eval_thumb_lim28(ram):
    mu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    mu.mem_map(BASE, len(ram))
    mu.mem_write(BASE, bytes(ram))
    # Seed runtime LIM28 enable byte for sl=0 in table 0x13a03f8 + 0x40
    mu.mem_write(0x13A03F8 + 0x40, b"\x01")
    SCRATCH, STACK, STOP = 0x3000000, 0x4000000, 0x5000000
    for base, sz in ((SCRATCH, 0x100000), (STACK, 0x100000), (STOP, 0x1000)):
        mu.mem_map(base, sz)
    p1, p2, p3, p4 = SCRATCH + 0x10000, SCRATCH + 0x11000, SCRATCH + 0x12000, SCRATCH + 0x13000
    mu.mem_write(p1, b"\x00" * 0x100)
    mu.mem_write(p2, b"\xaa" * 0x100)
    mu.mem_write(p3, b"\x00" * 0x200)
    mu.mem_write(p3 + 0x62, b"\x01")
    mu.mem_write(p3 + 0x174, b"\x01")
    mu.mem_write(p3 + 0x84, struct.pack("<H", 0xFFFF))
    mu.mem_write(p4, struct.pack("<H", 0xFFFF))
    sp = STACK + 0x80000
    mu.mem_write(sp, struct.pack("<I", 0x1B3DE20))
    mu.reg_write(R32.UC_ARM_REG_SP, sp)
    mu.reg_write(R32.UC_ARM_REG_LR, STOP | 1)
    mu.reg_write(R32.UC_ARM_REG_R0, p1)
    mu.reg_write(R32.UC_ARM_REG_R1, p2)
    mu.reg_write(R32.UC_ARM_REG_R2, p3)
    mu.reg_write(R32.UC_ARM_REG_R3, p4)

    def hk(uc, addr, _sz, _):
        if addr in (0x88DD88, 0x829F4A, 0x82A02E):
            uc.reg_write(R32.UC_ARM_REG_R0, 0)
            uc.reg_write(R32.UC_ARM_REG_PC, uc.reg_read(R32.UC_ARM_REG_LR))

    mu.hook_add(UC_HOOK_CODE, hk)
    mu.emu_start(0x34E1C8 | 1, STOP, count=2000)
    return struct.unpack("<I", mu.mem_read(p2, 4))[0]


class TestNroffFx30(unittest.TestCase):
    def test_designs_headers_disjointness_and_pins(self):
        self.assertEqual(len(fx30_run.LEVELS), len(set(fx30_run.LEVELS.values())))
        for prefix, base_lvl in (("Y", 1900), ("U", 2000), ("Z", 2100), ("Q", 2200)):
            self.assertEqual(fx30_run.LEVELS[prefix + "16"], base_lvl + 16)
            self.assertEqual(fx30_run.LEVELS[prefix + "17"], base_lvl + 17)

        other_sites = set()
        for p in DES.glob("*.json"):
            if p.stem in {d for d, _, _ in NR_DESIGNS.values()}:
                continue
            doc = json.loads(p.read_text(encoding="utf-8"))
            for s in doc.get("sites", []):
                a = s.get("ram_address") or s.get("addr")
                if a:
                    other_sites.add(int(a, 16))
        self.assertNotIn(0x155D6CC, other_sites)
        self.assertNotIn(0x1B3DF98, other_sites)

        for prefix, (design_name, ram_addr, new_hex) in NR_DESIGNS.items():
            doc = json.loads((DES / f"{design_name}.json").read_text(encoding="utf-8"))
            self.assertEqual(doc["build"], "fx30_601")
            self.assertEqual(doc["kind"], "ram_words")
            self.assertEqual(len(doc["sites"]), 1)
            self.assertEqual(int(doc["sites"][0]["ram_address"], 16), ram_addr)
            self.assertEqual(doc["sites"][0]["old"], "00000000")
            self.assertEqual(doc["sites"][0]["new"], new_hex)
            self.assertEqual(len(doc["guards"]), 4)
            self.assertTrue((HLP / f"expected_words_{design_name}.h").is_file())
            for lvl in ("16", "17"):
                step = prefix + lvl
                self.assertIn(step, fx30_run.WRITE_STEPS)
                fname, pin, _ = fx30_run.WRITE_STEPS[step]
                self.assertEqual(fx30_run.PINS[step], (fname, pin))
                so_path = HFX / fname
                self.assertTrue(so_path.is_file(), f"missing {so_path}")
                self.assertEqual(hashlib.sha256(so_path.read_bytes()).hexdigest(), pin)
                self.assertEqual(_elf_needed(so_path), ["libsencore.so"])

    def test_wiring_cli_launchers_and_kit_options(self):
        self.assertEqual(fx30_apply.STEPS["nr-off"], ("Y16", "U16"))
        self.assertEqual(fx30_apply.STEPS["nr-putback"], ("U17", "Y17"))
        self.assertEqual(fx30_apply.nr_steps(True, False, False, False, False, standalone=True), ("Y16", "U16"))
        self.assertEqual(fx30_apply.nr_steps(False, False, False, False, False, standalone=True), ("U17", "Y17"))
        self.assertEqual(fx30_apply.nr_steps(True, True, False, False, True, standalone=True), ("Y16", "Q16"))
        self.assertEqual(fx30_apply.nr_steps(False, True, False, False, True, standalone=True), ("Q17", "Y17"))
        self.assertEqual(fx30_apply.nr_steps(True, False, True, False, False, standalone=True), ("Y16",))
        self.assertEqual(fx30_apply.nr_steps(True, False, False, True, False, standalone=True), ("U16",))
        self.assertEqual(fx30_apply.nr_steps(True, False, False, False, True, standalone=True), ("Z16",))

        ko = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf-8"))
        action_args = [tuple(a["args"]) for a in ko["actions"]]
        for want in (
            ("nr-off",),
            ("nr-putback",),
            ("nr-off", "--nr-off", "--lim28-off"),
            ("nr-putback", "--nr-off", "--lim28-off"),
        ):
            self.assertIn(want, action_args)
        box_args = [tuple(b["args"]) for b in ko["boxes"]]
        for want in (("--nrv-off",), ("--nrs-off",), ("--lim28-off",)):
            self.assertIn(want, box_args)
        for flag in ("--nr-off", "--nrv-off", "--nrs-off", "--lim28-off"):
            self.assertIn(flag, ko["extra"])
        for name in ("nr_off_apply", "nr_off_putback", "nr_off_all_apply", "nr_off_all_putback"):
            self.assertTrue((ROOT / "macos" / (name + ".command")).is_file(), name)
            self.assertTrue((ROOT / "windows" / (name + ".cmd")).is_file(), name)

        r_bad = subprocess.run(
            [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), "ddxbase-check", "--nr-off"],
            capture_output=True, text=True, encoding="utf-8",
        )
        self.assertNotEqual(r_bad.returncode, 0)

    @unittest.skipUnless(HAS_CRYPTO, "pycryptodomex/pycryptodome not installed")
    def test_apply_cli_dry_run_and_selftest(self):
        for args in (
            ["nr-off", "--dry-run"],
            ["nr-off", "--selftest"],
            ["nr-putback", "--selftest"],
            ["nr-off", "--nr-off", "--lim28-off", "--selftest"],
            ["nr-putback", "--nr-off", "--lim28-off", "--selftest"],
            ["nr-off", "--nrv-off", "--selftest"],
            ["nr-off", "--nrs-off", "--selftest"],
            ["nr-off", "--lim28-off", "--selftest"],
            ["apply", "--nr-off", "--lim28-off", "--dry-run"],
            ["apply", "--nr-off", "--lim28-off", "--selftest"],
            ["apply", "--57", "--nr-off", "--dry-run"],
            ["putback", "--nr-off", "--lim28-off", "--dry-run"],
        ):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py")] + args,
                capture_output=True, text=True, encoding="utf-8",
            )
            self.assertEqual(r.returncode, 0, f"{args}: {r.stdout}\n{r.stderr}")

    @unittest.skipUnless(HAS_UNICORN, "unicorn not installed")
    def test_aarch64_elf_emulation_full_lifecycle(self):
        cp_path = _find_cpapp()
        stock = _build_stock_ram(cp_path.read_bytes() if cp_path else None)

        for prefix, (design_name, ram_addr, new_hex) in NR_DESIGNS.items():
            doc = json.loads((DES / f"{design_name}.json").read_text(encoding="utf-8"))
            so16 = HFX / fx30_run.WRITE_STEPS[prefix + "16"][0]
            so17 = HFX / fx30_run.WRITE_STEPS[prefix + "17"][0]

            ram = bytearray(stock)
            out, st = _run_write_elf(so16, ram)
            self.assertIn("DONE: every site holds the target bytes (apply)", out)
            self.assertEqual(len(st["writes"]), 1)
            self.assertEqual(st["writes"][0][0], ram_addr & ~63)
            self.assertEqual(ram[ram_addr - BASE:ram_addr - BASE + 4], bytes.fromhex(new_hex))

            # Idempotency
            out2, st2 = _run_write_elf(so16, ram)
            self.assertIn("NOTHING TO DO", out2)
            self.assertEqual(len(st2["writes"]), 0)
            applied_snap = bytes(ram)

            # Dirty / shared-word conflict refusal (e.g. trying Z16 while U16 holds shared word)
            if prefix == "U":
                bad = bytearray(applied_snap)
                o_z, s_z = _run_write_elf(HFX / fx30_run.WRITE_STEPS["Z16"][0], bad)
                self.assertEqual(len(s_z["writes"]), 0)
                self.assertEqual(bytes(bad), applied_snap)
                self.assertIn("nothing is written", o_z)

            # Putback
            out3, st3 = _run_write_elf(so17, ram)
            self.assertIn("DONE: every site holds the target bytes (put back)", out3)
            self.assertEqual(len(st3["writes"]), 1)
            self.assertEqual(bytes(ram), bytes(stock))

            # Guard flip & dirty site refusals on both apply and putback
            for so, base_img in ((so16, bytes(stock)), (so17, applied_snap)):
                for g in doc["guards"]:
                    ga = int(g["ram_address"], 16) - BASE
                    gb = bytes.fromhex(g["bytes"])
                    for off in (0, len(gb) - 1):
                        bad = bytearray(base_img)
                        bad[ga + off] ^= 0x01
                        snap = bytes(bad)
                        o, s = _run_write_elf(so, bad)
                        self.assertEqual(len(s["writes"]), 0)
                        self.assertEqual(bytes(bad), snap)
                        self.assertIn("nothing is written", o)
                bad = bytearray(base_img)
                bad[ram_addr - BASE] ^= 0xFF
                snap = bytes(bad)
                o, s = _run_write_elf(so, bad)
                self.assertEqual(len(s["writes"]), 0)
                self.assertEqual(bytes(bad), snap)
                self.assertIn("nothing is written", o)

                # Readback failure rollback
                bad = bytearray(base_img)
                o, _ = _run_write_elf(so, bad, fail_readback_after=1)
                self.assertEqual(bytes(bad), base_img)
                self.assertTrue("put back" in o or "rolled" in o or "did not stick" in o, o)

    @unittest.skipUnless(HAS_UNICORN, "unicorn not installed")
    def test_arm32_thumb2_cpapp_end_to_end(self):
        cp_path = _find_cpapp()
        if cp_path is None:
            self.skipTest("FX30 6.01 cpapp-b.bin not present (set FX30_CPAPP_B to enable real-firmware ARM32 emulation)")
        cp = cp_path.read_bytes()
        doc = json.loads((DES / "nrvoff_fx30_v1.json").read_text(encoding="utf-8"))
        self.assertEqual(hashlib.sha256(cp).hexdigest(), doc["artifact_sha256"])

        stock = _build_stock_ram(cp)

        # Stock baseline
        hits_s, dnr_s = _eval_thumb_nrv(stock)
        self.assertEqual(hits_s, ["after_nr_mode"])
        self.assertNotEqual(dnr_s, b"\x00\x00\x00")
        br_s, _ = _eval_thumb_nrs(stock)
        self.assertEqual(br_s, ["normal_calc"])
        self.assertEqual(_eval_thumb_lim28(stock), 1)

        # Y16 (nrvoff) + U16 (nrsoff)
        ram = bytearray(stock)
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Y16"][0], ram)
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["U16"][0], ram)
        hits_y, dnr_y = _eval_thumb_nrv(ram)
        self.assertEqual(hits_y, ["bypass_zero", "after_nr_mode"])
        self.assertEqual(dnr_y, b"\x00\x00\x00")
        br_u, out_u = _eval_thumb_nrs(ram)
        self.assertEqual(br_u, ["bypass_zero", "after_zero"])
        self.assertEqual(out_u, (0, 0, 0, 0))
        self.assertEqual(_eval_thumb_lim28(ram), 1)

        # Putback U17 then Y17 -> stock
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["U17"][0], ram)
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Y17"][0], ram)
        self.assertEqual(ram, stock)

        # Z16 (lim28off) alone
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Z16"][0], ram)
        self.assertEqual(_eval_thumb_lim28(ram), 0)
        br_z, _ = _eval_thumb_nrs(ram)
        self.assertEqual(br_z, ["normal_calc"])
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Z17"][0], ram)
        self.assertEqual(ram, stock)

        # Y16 + Q16 (nrvoff + nrslim28off)
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Y16"][0], ram)
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Q16"][0], ram)
        hits_yq, dnr_yq = _eval_thumb_nrv(ram)
        self.assertEqual(hits_yq, ["bypass_zero", "after_nr_mode"])
        self.assertEqual(dnr_yq, b"\x00\x00\x00")
        br_q, out_q = _eval_thumb_nrs(ram)
        self.assertEqual(br_q, ["bypass_zero", "after_zero"])
        self.assertEqual(out_q, (0, 0, 0, 0))
        self.assertEqual(_eval_thumb_lim28(ram), 0)

        # Putback Q17 then Y17 -> bit-exact stock
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Q17"][0], ram)
        _run_write_elf(HFX / fx30_run.WRITE_STEPS["Y17"][0], ram)
        self.assertEqual(ram, stock)


if __name__ == "__main__":
    unittest.main()
