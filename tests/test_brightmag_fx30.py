"""Offline Unicorn & structural tests for brightmag_fx30_v1 (Focus Magnifier during Bright Monitoring).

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
        UC_ARM64_REG_W21,
        UC_ARM64_REG_X0,
        UC_ARM64_REG_X1,
        UC_ARM64_REG_X2,
        UC_ARM64_REG_X3,
        UC_ARM64_REG_X8,
        UC_ARM64_REG_X19,
        UC_ARM64_REG_X20,
        UC_ARM64_REG_X30,
    )

    HAS_EMU = True
except ImportError:
    HAS_EMU = False


REPO_ROOT = Path(__file__).resolve().parent.parent
TOOL_DIR = REPO_ROOT / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
HELPER_DIR = TOOL_DIR / "helper_fx30"
DESIGN_PATH = REPO_ROOT / "windows" / "tools" / "modding" / "designs" / "brightmag_fx30_v1.json"
HEADER_PATH = TOOL_DIR / "helper" / "expected_pb_brightmag_fx30_v1.h"
BUILD_SCRIPT = REPO_ROOT / "windows" / "tools" / "modding" / "fx30" / "build_brightmag_fx30.py"

sys.path.insert(0, str(TOOL_DIR))
sys.path.insert(0, str(TOOL_DIR.parent / "CT1_usb_first_contact"))
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402


EXPECTED_HASHES = {
    "R36": ("libJit_fx30_R36.so", "9e57f51cf73a9854b28d525050e898810e37e11465b4d011360f90b9ac88b6df"),
    "R37": ("libJit_fx30_R37.so", "b2a410e5db42219b0e58b1680834179cc3fbb26b26f20effa348ad95d4cb3282"),
    "R38": ("libJit_fx30_R38.so", "e2305f1ee60561d0af2f5a92f415a23a7f775686702cb527dbfe13e419ca7c2f"),
}

EXPECTED_APPFW_SHA256 = "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
PATCH_ADDR = 0x01D1C63C
PATCH_OLD = bytes.fromhex("c1000054")  # b.ne #0x1d1c654
PATCH_NEW = bytes.fromhex("1f2003d5")  # nop
DIRTY_GUARD_ADDR = 0x01D1C628

# Verified FX30 6.01 appFw.so slice: set_monitor_brightness_seq focus-mag branch (0x1D1C620..0x1D1C678)
CALLER_SLICE = (
    0x1D1C620,
    0x1D1C678,
    bytes.fromhex(
        "e00313aa14ed2a94e00313aaa12b2994806236910b2cea971f1c0072c1000054"
        "800240f9010840f9e00314aa20003fd6deffff17e00313aa3b153694a1e9ff97"
        "150040b9e00313aa3a143694bf0a0071c0faff54f3ffff17"
    ),
)

AP_BASE = 0x10000000
AP_END = 0x13D20000
ELF_BASE = 0x20000000


def _ret_insn() -> bytes:
    return struct.pack("<I", 0xD65F03C0)


def _run_caller_sim(patched: bool, focus_mag_active: bool) -> dict:
    uc = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
    uc.reg_write(UC_ARM64_REG_CPACR_EL1, uc.reg_read(UC_ARM64_REG_CPACR_EL1) | (3 << 20))
    for base, size in (
        (0x17A7000, 0x1000),
        (0x1D16000, 0x1000),
        (0x1D1C000, 0x2000),
        (0x2767000, 0x1000),
        (0x27D7000, 0x1000),
        (0x2AA1000, 0x1000),
        (0x7000000, 0x10000),
    ):
        uc.mem_map(base, size)

    start, _end, code = CALLER_SLICE
    if patched:
        code_arr = bytearray(code)
        off = PATCH_ADDR - start
        assert code_arr[off : off + 4] == PATCH_OLD
        code_arr[off : off + 4] = PATCH_NEW
        code = bytes(code_arr)
    uc.mem_write(start, code)

    # Stubs for callees & return target
    open_bright_mon_fn = 0x1D1C900
    for stub in (0x27D7A74, 0x27674B0, 0x17A7660, 0x2AA1B44, 0x1D16CE0, 0x2AA1750, open_bright_mon_fn, 0x1D1C5C8):
        uc.mem_write(stub, _ret_insn())

    # Fake objects: x19 (seq ctx), x20 (mon obj with vtable[+0x10] -> open_bright_mon_fn), mode_ptr -> 2
    x19_obj = 0x7001000
    x20_obj = 0x7002000
    vtable = 0x7003000
    mode_ptr = 0x7004000
    uc.mem_write(x20_obj, struct.pack("<Q", vtable))
    uc.mem_write(vtable + 0x10, struct.pack("<Q", open_bright_mon_fn))
    uc.mem_write(mode_ptr, struct.pack("<I", 2))

    uc.reg_write(UC_ARM64_REG_SP, 0x700F000)
    uc.reg_write(UC_ARM64_REG_X19, x19_obj)
    uc.reg_write(UC_ARM64_REG_X20, x20_obj)
    uc.reg_write(UC_ARM64_REG_W21, 2)

    events: list[str] = []

    def hook(uc_inst, addr, _size, _ud):
        if addr == 0x17A7660:
            uc_inst.reg_write(UC_ARM64_REG_W0, 1 if focus_mag_active else 0)
        elif addr == 0x1D16CE0:
            uc_inst.reg_write(UC_ARM64_REG_X0, mode_ptr)
        elif addr == open_bright_mon_fn:
            events.append("open_bright_mon")
        elif addr == 0x1D1C5C8:
            events.append("done")
            uc_inst.emu_stop()

    uc.hook_add(UC_HOOK_CODE, hook)
    uc.emu_start(start, 0x1D1C5C8 + 4, count=1000)
    return {"events": events, "opened": "open_bright_mon" in events}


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
    assert design["design"] == "brightmag_fx30_v1"
    assert design["artifact_sha256"]["appFw.so"] == EXPECTED_APPFW_SHA256
    assert len(design["patches"]) == 1
    assert len(design["guards"]) == 4

    p = design["patches"][0]
    assert int(p["va"], 16) == PATCH_ADDR
    assert bytes.fromhex(p["old"]) == PATCH_OLD
    assert bytes.fromhex(p["new"]) == PATCH_NEW

    hdr = HEADER_PATH.read_text(encoding="utf-8")
    assert '#define PB_DESIGN "brightmag_fx30_v1"' in hdr
    assert "0x1d1c63c" in hdr
    assert "#define PB_N_S0 5" in hdr
    assert "#define PB_N_DS 0" in hdr


def test_launchers_and_kit_options():
    for rel in (
        "macos/brightmag_apply.command",
        "macos/brightmag_putback.command",
        "windows/brightmag_apply.cmd",
        "windows/brightmag_putback.cmd",
    ):
        p = REPO_ROOT / rel
        assert p.is_file(), f"Missing launcher {rel}"
        if rel.endswith(".command"):
            assert os.access(p, os.X_OK), f"Launcher not executable: {rel}"

    ko = json.loads((REPO_ROOT / "desktop" / "kit_options.json").read_text(encoding="utf-8"))
    action_args = [a["args"] for a in ko["actions"]]
    assert ["brightmag-check"] in action_args
    assert ["brightmag"] in action_args
    assert ["brightmag-putback"] in action_args
    box_args = [b["args"] for b in ko["boxes"]]
    assert ["--bright-mag"] in box_args
    assert "--bright-mag" in ko["extra"]


def test_fx30_apply_plans_and_cli_selftest():
    assert fx30_apply.STEPS["brightmag-check"] == ("R36",)
    assert fx30_apply.STEPS["brightmag"] == ("R36", "R37")
    assert fx30_apply.STEPS["brightmag-putback"] == ("R38",)
    assert fx30_apply.one_session_plan(fx30_apply.STEPS["brightmag"], True) == ("check", "R36", "R37")
    assert fx30_apply.one_session_plan(fx30_apply.STEPS["brightmag-check"], False) == ("R36",)
    assert fx30_apply.one_session_plan(fx30_apply.STEPS["brightmag-putback"], False) == ("R38",)

    og_plus_bm = fx30_apply.one_session_plan(fx30_apply.STEPS["apply"] + fx30_apply.STEPS["brightmag"], True)
    assert og_plus_bm[0] == "check"
    assert og_plus_bm[-2:] == ("R36", "R37")

    pb_plus_bm = fx30_apply.one_session_plan(fx30_apply.STEPS["brightmag-putback"] + fx30_apply.STEPS["putback"], False)
    assert pb_plus_bm[0] == "R38"

    for args in (
        ["brightmag", "--selftest"],
        ["brightmag", "--dry-run"],
        ["brightmag-check", "--dry-run"],
        ["brightmag-putback", "--dry-run"],
        ["apply", "--bright-mag", "--dry-run"],
        ["putback", "--bright-mag", "--dry-run"],
        ["apply", "--bright-mag", "--selftest"],
    ):
        res = subprocess.run(
            [sys.executable, "-I", "-B", str(TOOL_DIR / "fx30_apply.py"), *args],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, f"fx30_apply {args} failed: {res.stdout}\n{res.stderr}"


def test_fx30_apply_refuses_invalid_brightmag_combinations():
    for bad_args in (
        ["brightmag", "--bright-mag", "--dry-run"],
        ["ddxbase-check", "--bright-mag", "--dry-run"],
        ["cardspeed-check", "--bright-mag", "--dry-run"],
    ):
        res = subprocess.run(
            [sys.executable, "-I", "-B", str(TOOL_DIR / "fx30_apply.py"), *bad_args],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode != 0


@pytest.mark.skipif(not HAS_EMU, reason="unicorn/pyelftools not installed")
def test_unicorn_brightmag_caller_behavior():
    stock_inactive = _run_caller_sim(patched=False, focus_mag_active=False)
    assert stock_inactive["opened"] is True

    stock_active = _run_caller_sim(patched=False, focus_mag_active=True)
    assert stock_active["opened"] is False

    patched_active = _run_caller_sim(patched=True, focus_mag_active=True)
    assert patched_active["opened"] is True

    patched_inactive = _run_caller_sim(patched=True, focus_mag_active=False)
    assert patched_inactive["opened"] is True


@pytest.mark.skipif(not HAS_EMU, reason="unicorn/pyelftools not installed")
def test_unicorn_elf_pb_lifecycle_and_guard_refusal():
    r36 = HELPER_DIR / "libJit_fx30_R36.so"
    r37 = HELPER_DIR / "libJit_fx30_R37.so"
    r38 = HELPER_DIR / "libJit_fx30_R38.so"

    appfw_mem = _make_fake_appfw_mem()

    # 1. Read-only check on stock -> READY, zero writes
    out_chk = _emulate_pb_elf(r36, appfw_mem)
    assert "verdict: READY" in out_chk
    assert appfw_mem[PATCH_ADDR : PATCH_ADDR + 4] == PATCH_OLD

    # 2. Apply on stock -> DONE, patch written cleanly
    out_app = _emulate_pb_elf(r37, appfw_mem)
    assert "DONE: every site holds the target bytes (apply)" in out_app
    assert appfw_mem[PATCH_ADDR : PATCH_ADDR + 4] == PATCH_NEW

    # 3. Re-apply idempotency -> NOTHING TO DO
    out_reapp = _emulate_pb_elf(r37, appfw_mem)
    assert "NOTHING TO DO" in out_reapp
    assert appfw_mem[PATCH_ADDR : PATCH_ADDR + 4] == PATCH_NEW

    # 4. Putback from applied -> DONE, old bytes restored
    out_pb = _emulate_pb_elf(r38, appfw_mem)
    assert "DONE: every site holds the target bytes (put back)" in out_pb
    assert appfw_mem[PATCH_ADDR : PATCH_ADDR + 4] == PATCH_OLD

    # 5. Dirty guard refusal -> NOT READY on check, refused with zero writes on apply
    out_dirty_chk = _emulate_pb_elf(r36, appfw_mem, dirty_guard=True)
    assert "verdict: NOT READY" in out_dirty_chk
    assert "DIFFERS" in out_dirty_chk

    out_dirty_app = _emulate_pb_elf(r37, appfw_mem, dirty_guard=True)
    assert "!! refused: a guard or a site is not as it must be" in out_dirty_app
    assert appfw_mem[PATCH_ADDR : PATCH_ADDR + 4] == PATCH_OLD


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

    start, end, expected_slice = CALLER_SLICE
    assert raw[start:end] == expected_slice
