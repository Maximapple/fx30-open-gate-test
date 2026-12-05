"""Offline Unicorn & structural tests for battpct_fx30_v1 (third-party battery % display & caution skip).

OFFLINE-EMULATED ONLY — NOT YET RUN ON PHYSICAL HARDWARE.
"""

from __future__ import annotations

import hashlib
import json
import os
import struct
import subprocess
import sys
from pathlib import Path

import pytest

try:
    from elftools.elf.elffile import ELFFile
    from unicorn import Uc, UC_ARCH_ARM64, UC_HOOK_CODE, UC_HOOK_INTR, UC_MODE_ARM
    from unicorn.arm64_const import (
        UC_ARM64_REG_CPACR_EL1,
        UC_ARM64_REG_SP,
        UC_ARM64_REG_W0,
        UC_ARM64_REG_W22,
        UC_ARM64_REG_X0,
        UC_ARM64_REG_X1,
        UC_ARM64_REG_X2,
        UC_ARM64_REG_X3,
        UC_ARM64_REG_X8,
        UC_ARM64_REG_X19,
        UC_ARM64_REG_X20,
        UC_ARM64_REG_X21,
        UC_ARM64_REG_X29,
        UC_ARM64_REG_X30,
    )

    HAS_EMU = True
except ImportError:
    HAS_EMU = False


REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_DIR = REPO_ROOT / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
HELPER_DIR = TOOL_DIR / "helper_fx30"
DESIGN_PATH = REPO_ROOT / "windows" / "tools" / "modding" / "designs" / "battpct_fx30_v1.json"
HEADER_PATH = TOOL_DIR / "helper" / "expected_pb_battpct_fx30_v1.h"
BUILD_SCRIPT = REPO_ROOT / "windows" / "tools" / "modding" / "fx30" / "build_battpct_fx30.py"

sys.path.insert(0, str(TOOL_DIR))
sys.path.insert(0, str(TOOL_DIR.parent / "CT1_usb_first_contact"))
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402


EXPECTED_HASHES = {
    "J36": ("libJit_fx30_J36.so", "ce98f91e8edbd10e8d1c0a239a3c92ff8d2e70e2aec71c103680a07478a9fef5"),
    "J37": ("libJit_fx30_J37.so", "af23df66610dfd5d6de13f92431c6312c34055aeeb2941baf9325367a08ce6e7"),
    "J38": ("libJit_fx30_J38.so", "64e9ea572ec1e8a0af07c5d1a235c8d9f7985f9f862f60573686ff5d2304dd62"),
}

EXPECTED_APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
DIRTY_GUARD_ADDR = 0x1D29234

# Verified FX30 6.01 appFw.so slices
CTN_USING = (
    0x1D2922C,
    0x1D292A0,
    bytes.fromhex(
        "fd7bbda9fd030091f35301a9b3830091f40300aae00313aa40e23594af493094"
        "00004039c001003457273094000040396001003560788052a3c30091a2a30091"
        "a1930091a02700b9e080805260cc1fb8a02b00b9e00314aa00710194e00313aa"
        "31e1359420008052f35341a9fd7bc3a8c0035fd6"
    ),
)
START_A = (
    0x2324AF8,
    0x2324B58,
    bytes.fromhex(
        "e00315aa12f41d94815b18941600403976010034e00313aa0df41d9427391894"
        "16004039a09f40b91600162ae00313aad6020052d61e005308f31d94e00315aa"
        "06f31d949600003462788052a15b80520302001400668052b29bea971f242671"
    ),
)
START_B = (
    0x2324F50,
    0x2324FB0,
    bytes.fromhex(
        "e00315aafccfff35fbf21d946a5a18941a0040391a010034e00313aaf6f21d94"
        "103818941a004039e00313aa5a030052f4f11d94e00315aaf2f11d94da000034"
        "df0600716278805241ddff54c15b8052ed000014006680529c9aea971f242671"
    ),
)
PCT_USING = (
    0x26C2FE8,
    0x26C3038,
    bytes.fromhex(
        "8c01005400008052811240b9603a01393f0c0071e8070054c05600b000702b91"
        "00486138610000102088208b00001fd68092403980feff3522b6c09740feff35"
        "803e40b91f000071e0179f1aefffff17"
    ),
)
PCT_SUB = (
    0x26C32A0,
    0x26C32D4,
    bytes.fromhex(
        "3f00007180f240396036013900008052cd00005481924039810000357bb5c097"
        "1f000071e0179f1a811240b9603a01393f0c0071"
    ),
)

AP_BASE = 0x10000000
AP_END = 0x13D20000
ELF_BASE = 0x20000000


def _emulate_caution_using(patched: bool) -> list[int]:
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.reg_write(UC_ARM64_REG_CPACR_EL1, uc.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, sz in (
        (0x1D29000, 0x1000),
        (0x1D85000, 0x1000),
        (0x2932000, 0x2000),
        (0x293B000, 0x1000),
        (0x2AA1000, 0x1000),
        (0x7000000, 0x10000),
    ):
        uc.mem_map(base, sz)

    code = bytearray(CTN_USING[2])
    if patched:
        p = next(x for x in design["patches"] if x["id"] == "CTN-using")
        rel = int(p["file_off"], 16) - CTN_USING[0]
        code[rel : rel + 4] = bytes.fromhex(p["new"])
    uc.mem_write(CTN_USING[0], bytes(code))

    ret_insn = b"\xc0\x03\x5f\xd6"
    for addr in (0x1D85684, 0x2932FB0, 0x293B904, 0x2AA1750, 0x2AA1B44):
        uc.mem_write(addr, ret_insn)
    ng_ptr, acc_ptr = 0x7001000, 0x7001010
    uc.mem_write(ng_ptr, b"\x01")
    uc.mem_write(acc_ptr, b"\x00")

    dialogs: list[int] = []
    done = 0x7002000
    uc.mem_write(done, ret_insn)

    def on_code(mu, addr, _sz, _ud):
        if addr == 0x293B904:
            mu.reg_write(UC_ARM64_REG_X0, ng_ptr)
        elif addr == 0x2932FB0:
            mu.reg_write(UC_ARM64_REG_X0, acc_ptr)
        elif addr == 0x1D85684:
            x1 = mu.reg_read(UC_ARM64_REG_X1)
            dialogs.append(struct.unpack("<I", mu.mem_read(x1, 4))[0])
        elif addr == done:
            mu.emu_stop()

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.reg_write(UC_ARM64_REG_SP, 0x700E000)
    uc.reg_write(UC_ARM64_REG_X0, 0x7003000)
    uc.reg_write(UC_ARM64_REG_X30, done)
    uc.emu_start(CTN_USING[0], done + 4, count=300)
    return dialogs


def _emulate_startup_caution(which: str, patched: bool) -> bool:
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.reg_write(UC_ARM64_REG_CPACR_EL1, uc.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, sz in (
        (0x1DCB000, 0x1000),
        (0x2324000, 0x2000),
        (0x2932000, 0x2000),
        (0x293B000, 0x1000),
        (0x2AA1000, 0x1000),
        (0x7000000, 0x10000),
    ):
        uc.mem_map(base, sz)

    sl = START_A if which == "A" else START_B
    pid = "CTN-start-A" if which == "A" else "CTN-start-B"
    code = bytearray(sl[2])
    if patched:
        p = next(x for x in design["patches"] if x["id"] == pid)
        rel = int(p["file_off"], 16) - sl[0]
        code[rel : rel + 4] = bytes.fromhex(p["new"])
    uc.mem_write(sl[0], bytes(code))

    ret_insn = b"\xc0\x03\x5f\xd6"
    for addr in (0x1DCBA18, 0x2324B40, 0x2324B4C, 0x2324FA4, 0x2325354, 0x2932FB0, 0x293B904, 0x2AA1750, 0x2AA1B44):
        uc.mem_write(addr, ret_insn)
    ng_ptr, acc_ptr = 0x7001000, 0x7001010
    uc.mem_write(ng_ptr, b"\x01")
    uc.mem_write(acc_ptr, b"\x00")

    triggered = [False]

    def on_code(mu, addr, _sz, _ud):
        if addr == 0x293B904:
            mu.reg_write(UC_ARM64_REG_X0, ng_ptr)
        elif addr == 0x2932FB0:
            mu.reg_write(UC_ARM64_REG_X0, acc_ptr)
        elif addr == 0x1DCBA18:
            mu.reg_write(UC_ARM64_REG_X0, 0)
        elif addr in (0x2325354, 0x2324B40):
            triggered[0] = True
            mu.emu_stop()
        elif addr in (0x2324B4C, 0x2324FA4):
            mu.emu_stop()

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.reg_write(UC_ARM64_REG_SP, 0x700D000)
    uc.reg_write(UC_ARM64_REG_X29, 0x700D100)
    uc.mem_write(0x700D100 + 0x9C, struct.pack("<I", 0))
    uc.reg_write(UC_ARM64_REG_X19, 0x7004000)
    uc.reg_write(UC_ARM64_REG_X21, 0x7005000)
    uc.reg_write(UC_ARM64_REG_W22, 1)
    start_pc = 0x2324AF8 if which == "A" else 0x2324F54
    uc.emu_start(start_pc, sl[1], count=300)
    return triggered[0]


def _emulate_percentage_using(patched: bool) -> int:
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.reg_write(UC_ARM64_REG_CPACR_EL1, uc.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, sz in ((0x16F0000, 0x1000), (0x26C2000, 0x2000), (0x7000000, 0x10000)):
        uc.mem_map(base, sz)

    code = bytearray(PCT_USING[2])
    if patched:
        p = next(x for x in design["patches"] if x["id"] == "PCT-using-1")
        rel = int(p["file_off"], 16) - PCT_USING[0]
        code[rel : rel + 4] = bytes.fromhex(p["new"])
    uc.mem_write(PCT_USING[0], bytes(code))
    uc.mem_write(0x16F08A8, b"\xc0\x03\x5f\xd6")
    uc.mem_write(0x26C2FF8, b"\xc0\x03\x5f\xd6")

    out_obj, in_obj = 0x7002000, 0x7003000
    uc.mem_write(in_obj + 0x10, struct.pack("<I", 1))
    uc.mem_write(in_obj + 0x24, b"\x01")
    uc.mem_write(in_obj + 0x3C, struct.pack("<I", 0))
    uc.mem_write(out_obj + 0x4E, b"\x7f")

    def on_code(mu, addr, _sz, _ud):
        if addr == 0x16F08A8:
            mu.reg_write(UC_ARM64_REG_W0, 0)
        elif addr == 0x26C2FF8:
            mu.emu_stop()

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.reg_write(UC_ARM64_REG_SP, 0x700E000)
    uc.reg_write(UC_ARM64_REG_X19, out_obj)
    uc.reg_write(UC_ARM64_REG_X20, in_obj)
    uc.emu_start(0x26C3018, 0x26C2FFC, count=200)
    return uc.mem_read(out_obj + 0x4E, 1)[0]


def _emulate_percentage_sub(patched: bool) -> int:
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.reg_write(UC_ARM64_REG_CPACR_EL1, uc.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, sz in ((0x16F0000, 0x1000), (0x26C3000, 0x1000), (0x7000000, 0x10000)):
        uc.mem_map(base, sz)

    code = bytearray(PCT_SUB[2])
    if patched:
        p = next(x for x in design["patches"] if x["id"] == "PCT-sub-1")
        rel = int(p["file_off"], 16) - PCT_SUB[0]
        code[rel : rel + 4] = bytes.fromhex(p["new"])
    uc.mem_write(PCT_SUB[0], bytes(code))
    uc.mem_write(0x16F08A8, b"\xc0\x03\x5f\xd6")
    uc.mem_write(0x26C32D0, b"\xc0\x03\x5f\xd6")

    out_obj, in_obj = 0x7002000, 0x7003000
    uc.mem_write(in_obj + 0x10, struct.pack("<I", 1))
    uc.mem_write(in_obj + 0x24, b"\x01")
    uc.mem_write(out_obj + 0x4E, b"\x7f")

    def on_code(mu, addr, _sz, _ud):
        if addr == 0x16F08A8:
            mu.reg_write(UC_ARM64_REG_W0, 0)
        elif addr == 0x26C32D0:
            mu.emu_stop()

    uc.hook_add(UC_HOOK_CODE, on_code)
    uc.reg_write(UC_ARM64_REG_SP, 0x700E000)
    uc.reg_write(UC_ARM64_REG_X19, out_obj)
    uc.reg_write(UC_ARM64_REG_X20, in_obj)
    uc.emu_start(0x26C32B4, 0x26C32D4, count=200)
    return uc.mem_read(out_obj + 0x4E, 1)[0]


def _make_fake_appfw_mem() -> bytearray:
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    appfw_mem = bytearray(AP_END - AP_BASE)
    for g in design["guards"]:
        off = int(g["va"], 16)
        raw = bytes.fromhex(g["bytes"])
        appfw_mem[off : off + len(raw)] = raw
    for p in design["patches"]:
        off = int(p["va"], 16)
        raw = bytes.fromhex(p["old"])
        appfw_mem[off : off + len(raw)] = raw
    return appfw_mem


def _emulate_pb_elf(so_path: Path, appfw_mem: bytearray, dirty_guard: bool = False) -> str:
    mu = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    mu.reg_write(UC_ARM64_REG_CPACR_EL1, mu.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    mu.mem_map(ELF_BASE, 0x20000)
    mu.mem_map(0x21000000, 0x10000)

    init_arr_sec = None
    with open(so_path, "rb") as f:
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

    init_arr = []
    if init_arr_sec is not None:
        raw_ia = bytes(mu.mem_read(ELF_BASE + init_arr_sec[0], init_arr_sec[1]))
        for off in range(0, len(raw_ia), 8):
            val = struct.unpack_from("<Q", raw_ia, off)[0]
            if val:
                init_arr.append(val)

    maps_bytes = f"{AP_BASE:x}-{AP_END:x} r-xp 00000000 00:00 1 /usr/lib/appFw.so\n".encode("ascii")
    guard_mem = bytearray(appfw_mem)
    if dirty_guard:
        guard_mem[DIRTY_GUARD_ADDR] ^= 0xFF

    fds: dict[int, tuple[str, int]] = {}
    next_fd = [10]
    result_buf = bytearray()

    def on_intr(uc, _intno, _ud):
        nr = uc.reg_read(UC_ARM64_REG_X8)
        x0 = uc.reg_read(UC_ARM64_REG_X0)
        x1 = uc.reg_read(UC_ARM64_REG_X1)
        x2 = uc.reg_read(UC_ARM64_REG_X2)
        x3 = uc.reg_read(UC_ARM64_REG_X3)

        def read_cstr(addr: int) -> str:
            out = bytearray()
            while True:
                b = bytes(uc.mem_read(addr + len(out), 1))[0]
                if b == 0 or len(out) > 256:
                    break
                out.append(b)
            return out.decode("ascii", "replace")

        if nr == 56:  # openat
            p = read_cstr(x1)
            fd = next_fd[0]
            next_fd[0] += 1
            if p.endswith("/proc/self/maps"):
                fds[fd] = ("maps", 0)
            elif p.endswith("/proc/self/mem"):
                fds[fd] = ("mem", 0)
            elif "readcheck_result.txt" in p:
                fds[fd] = ("out", 0)
            else:
                fd = -2
            uc.reg_write(UC_ARM64_REG_X0, fd & 0xFFFFFFFFFFFFFFFF)
        elif nr == 63:  # read
            kind, pos = fds.get(x0, ("none", 0))
            if kind == "maps":
                chunk = maps_bytes[pos : pos + x2]
                uc.mem_write(x1, chunk)
                fds[x0] = ("maps", pos + len(chunk))
                uc.reg_write(UC_ARM64_REG_X0, len(chunk))
            else:
                uc.reg_write(UC_ARM64_REG_X0, 0)
        elif nr == 64:  # write
            kind, _ = fds.get(x0, ("none", 0))
            if kind == "out":
                result_buf.extend(bytes(uc.mem_read(x1, x2)))
            uc.reg_write(UC_ARM64_REG_X0, x2)
        elif nr == 67:  # pread64
            off = x3 - AP_BASE
            if 0 <= off and off + x2 <= len(guard_mem):
                uc.mem_write(x1, bytes(guard_mem[off : off + x2]))
                uc.reg_write(UC_ARM64_REG_X0, x2)
            else:
                uc.reg_write(UC_ARM64_REG_X0, (-14) & 0xFFFFFFFFFFFFFFFF)
        elif nr == 68:  # pwrite64
            off = x3 - AP_BASE
            if 0 <= off and off + x2 <= len(guard_mem):
                guard_mem[off : off + x2] = bytes(uc.mem_read(x1, x2))
                uc.reg_write(UC_ARM64_REG_X0, x2)
            else:
                uc.reg_write(UC_ARM64_REG_X0, (-14) & 0xFFFFFFFFFFFFFFFF)
        elif nr == 57:  # close
            fds.pop(x0, None)
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif nr == 175:  # geteuid
            uc.reg_write(UC_ARM64_REG_X0, 0)
        elif nr == 93:  # exit
            uc.emu_stop()
        else:
            uc.reg_write(UC_ARM64_REG_X0, (-38) & 0xFFFFFFFFFFFFFFFF)

    mu.hook_add(UC_HOOK_INTR, on_intr)
    mu.reg_write(UC_ARM64_REG_SP, 0x2100E000)
    sentinel = ELF_BASE + 0x1F000
    mu.mem_write(sentinel, b"\xd5\x03\x20\x1f")
    for fn in init_arr:
        mu.reg_write(UC_ARM64_REG_X0, 0)
        mu.reg_write(UC_ARM64_REG_X30, sentinel)
        mu.emu_start(fn, sentinel, count=500000)
    if not dirty_guard:
        appfw_mem[:] = guard_mem
    return result_buf.decode("utf-8", "replace")


def test_pins_and_levels():
    for step, (fname, expected_sha) in EXPECTED_HASHES.items():
        assert step in fx30_run.WRITE_STEPS
        rec = fx30_run.WRITE_STEPS[step]
        assert rec[0] == fname
        assert rec[1] == expected_sha
        assert fx30_run.PINS[step] == (fname, expected_sha)
        so_file = HELPER_DIR / fname
        assert so_file.is_file(), f"Missing {so_file}"
        actual_sha = hashlib.sha256(so_file.read_bytes()).hexdigest()
        assert actual_sha == expected_sha
        assert step in fx30_run.LEVELS

    vals = [fx30_run.LEVELS[k] for k in fx30_run.WRITE_STEPS]
    assert len(vals) == len(set(vals))
    lower_keys = [k.lower() for k in fx30_run.WRITE_STEPS]
    assert len(lower_keys) == len(set(lower_keys))


def test_design_and_header_consistency():
    assert BUILD_SCRIPT.is_file()
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    assert design["design"] == "battpct_fx30_v1"
    assert design["artifact_sha256"]["appFw.so"] == EXPECTED_APPFW_SHA256
    assert len(design["patches"]) == 6
    assert len(design["guards"]) == 7

    hdr = HEADER_PATH.read_text(encoding="utf-8")
    assert '#define PB_DESIGN "battpct_fx30_v1"' in hdr
    assert "#define PB_N_S0 13" in hdr
    assert "#define PB_N_DS 0" in hdr
    for p in design["patches"]:
        assert p["va"] in hdr


def test_launchers_and_kit_options():
    for rel in (
        "macos/battpct_apply.command",
        "macos/battpct_putback.command",
        "windows/battpct_apply.cmd",
        "windows/battpct_putback.cmd",
    ):
        p = REPO_ROOT / rel
        assert p.is_file(), f"Missing launcher {rel}"
        if rel.endswith(".command"):
            assert os.access(p, os.X_OK), f"Launcher not executable: {rel}"

    ko = json.loads((REPO_ROOT / "desktop" / "kit_options.json").read_text(encoding="utf-8"))
    action_args = [a["args"] for a in ko["actions"]]
    assert ["battpct-check"] in action_args
    assert ["battpct"] in action_args
    assert ["battpct-putback"] in action_args
    box_args = [b["args"] for b in ko["boxes"]]
    assert ["--batt-pct"] in box_args
    assert "--batt-pct" in ko["extra"]


def test_fx30_apply_plans_and_cli_selftest():
    assert fx30_apply.STEPS["battpct-check"] == ("J36",)
    assert fx30_apply.STEPS["battpct"] == ("J36", "J37")
    assert fx30_apply.STEPS["battpct-putback"] == ("J38",)
    assert fx30_apply.one_session_plan(fx30_apply.STEPS["battpct"], True) == ("check", "J36", "J37")
    assert fx30_apply.one_session_plan(fx30_apply.STEPS["battpct-check"], False) == ("J36",)
    assert fx30_apply.one_session_plan(fx30_apply.STEPS["battpct-putback"], False) == ("J38",)

    og_plus_bp = fx30_apply.one_session_plan(fx30_apply.STEPS["apply"] + fx30_apply.STEPS["battpct"], True)
    assert og_plus_bp[0] == "check"
    assert og_plus_bp[-2:] == ("J36", "J37")

    pb_plus_bp = fx30_apply.one_session_plan(fx30_apply.STEPS["battpct-putback"] + fx30_apply.STEPS["putback"], False)
    assert pb_plus_bp[0] == "J38"

    for args in (
        ["battpct", "--selftest"],
        ["battpct", "--dry-run"],
        ["battpct-check", "--dry-run"],
        ["battpct-putback", "--dry-run"],
        ["apply", "--batt-pct", "--dry-run"],
        ["putback", "--batt-pct", "--dry-run"],
        ["apply", "--batt-pct", "--selftest"],
    ):
        res = subprocess.run(
            [sys.executable, "-I", "-B", str(TOOL_DIR / "fx30_apply.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"fx30_apply {args} failed: {res.stdout}\n{res.stderr}"


def test_fx30_apply_refuses_invalid_battpct_combinations():
    for bad_args in (
        ["battpct", "--batt-pct", "--dry-run"],
        ["ddxbase-check", "--batt-pct", "--dry-run"],
        ["cardspeed-check", "--batt-pct", "--dry-run"],
    ):
        res = subprocess.run(
            [sys.executable, "-I", "-B", str(TOOL_DIR / "fx30_apply.py"), *bad_args],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode != 0


@pytest.mark.skipif(not HAS_EMU, reason="unicorn/pyelftools not installed")
def test_unicorn_battpct_caution_behavior():
    assert _emulate_caution_using(patched=False) == [0x3C3]
    assert _emulate_caution_using(patched=True) == []

    assert _emulate_startup_caution("A", patched=False) is True
    assert _emulate_startup_caution("A", patched=True) is False
    assert _emulate_startup_caution("B", patched=False) is True
    assert _emulate_startup_caution("B", patched=True) is False


@pytest.mark.skipif(not HAS_EMU, reason="unicorn/pyelftools not installed")
def test_unicorn_battpct_percentage_behavior():
    assert _emulate_percentage_using(patched=False) == 0
    assert _emulate_percentage_using(patched=True) == 1
    assert _emulate_percentage_sub(patched=False) == 0
    assert _emulate_percentage_sub(patched=True) == 1


@pytest.mark.skipif(not HAS_EMU, reason="unicorn/pyelftools not installed")
def test_unicorn_elf_pb_lifecycle_and_guard_refusal():
    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    j36 = HELPER_DIR / "libJit_fx30_J36.so"
    j37 = HELPER_DIR / "libJit_fx30_J37.so"
    j38 = HELPER_DIR / "libJit_fx30_J38.so"

    appfw_mem = _make_fake_appfw_mem()

    # 1. Read-only check -> READY, all 6 sites remain stock
    out_chk = _emulate_pb_elf(j36, appfw_mem)
    assert "verdict: READY" in out_chk
    for p in design["patches"]:
        va = int(p["va"], 16)
        assert appfw_mem[va : va + p["length"]] == bytes.fromhex(p["old"])

    # 2. Apply -> DONE, all 6 sites hold target bytes
    out_app = _emulate_pb_elf(j37, appfw_mem)
    assert "DONE: every site holds the target bytes (apply)" in out_app
    for p in design["patches"]:
        va = int(p["va"], 16)
        assert appfw_mem[va : va + p["length"]] == bytes.fromhex(p["new"])

    # 3. Re-apply -> NOTHING TO DO
    out_reapp = _emulate_pb_elf(j37, appfw_mem)
    assert "NOTHING TO DO" in out_reapp

    # 4. Putback -> DONE, all 6 sites restored to stock
    out_pb = _emulate_pb_elf(j38, appfw_mem)
    assert "DONE: every site holds the target bytes (put back)" in out_pb
    for p in design["patches"]:
        va = int(p["va"], 16)
        assert appfw_mem[va : va + p["length"]] == bytes.fromhex(p["old"])

    # 5. Dirty guard -> NOT READY on check, refused with zero writes on apply
    out_dirty_chk = _emulate_pb_elf(j36, appfw_mem, dirty_guard=True)
    assert "verdict: NOT READY" in out_dirty_chk
    assert "DIFFERS" in out_dirty_chk

    out_dirty_app = _emulate_pb_elf(j37, appfw_mem, dirty_guard=True)
    assert "!! refused: a guard or a site is not as it must be" in out_dirty_app
    for p in design["patches"]:
        va = int(p["va"], 16)
        assert appfw_mem[va : va + p["length"]] == bytes.fromhex(p["old"])


def test_real_fx30_appfw_if_present():
    appfw_env = os.environ.get("FX30_APPFW", "")
    if not appfw_env or not Path(appfw_env).is_file():
        pytest.skip("FX30_APPFW not set")
    raw = Path(appfw_env).read_bytes()
    assert hashlib.sha256(raw).hexdigest() == EXPECTED_APPFW_SHA256

    design = json.loads(DESIGN_PATH.read_text(encoding="utf-8"))
    for g in design["guards"]:
        off = int(g["va"], 16)
        assert raw[off : off + g["length"]] == bytes.fromhex(g["bytes"])
    for p in design["patches"]:
        off = int(p["va"], 16)
        assert raw[off : off + p["length"]] == bytes.fromhex(p["old"])

    for start, end, expected_slice in (CTN_USING, START_A, START_B, PCT_USING, PCT_SUB):
        assert raw[start:end] == expected_slice
