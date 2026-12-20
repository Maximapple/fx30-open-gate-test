"""Offline tests for FX30 6.01 FX2-style AWB priority (AW16/AW17, AE16/AE17).

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
HELPER = CT6 / "helper_fx30"
DESIGNS = ROOT / "windows/tools/modding/designs"
sys.path.insert(0, str(CT6))
import fx30_run as run_mod  # noqa: E402
import fx30_apply as app_mod  # noqa: E402

EXPECTED = {
    "AW16": ("libJit_fx30_awb97a.so", 16576, "307edd68d50b0888ea36b2e2739d81f94e6ca765ee656a8f883e3553b315d4ec"),
    "AW17": ("libJit_fx30_awb97p.so", 16592, "b0c954723e76df077d8a123ec09602ec088428d84752c15aceb655d0112aeb12"),
    "AE16": ("libJit_fx30_awb88a.so", 16576, "48078c969c6e30edd91b6aabcf15be16e1d3dc9f58d18ced7a9b082ec2c6935b"),
    "AE17": ("libJit_fx30_awb88p.so", 16592, "7da6efdfb604067902e2914c42a8d26183939f66882ef78762aaaf6c8935cb74"),
}
STEPS_MAP = {
    "awbprio": ("AW16",),
    "awbprio-putback": ("AW17",),
    "awbprio-88": ("AE16",),
    "awbprio-88-putback": ("AE17",),
}
LEVEL_MAP = {"AW16": 7116, "AW17": 7117, "AE16": 7216, "AE17": 7217}


def _dt_needed(raw: bytes) -> list:
    e_phoff = struct.unpack_from("<Q", raw, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", raw, 0x36)
    phs = [struct.unpack_from("<IIQQQQQQ", raw, e_phoff + k * e_phentsize) for k in range(e_phnum)]
    dyn = next(p for p in phs if p[0] == 2)
    tags, needed = {}, []
    for o in range(dyn[2], dyn[2] + dyn[5], 16):
        t, v = struct.unpack_from("<qQ", raw, o)
        if t == 0:
            break
        needed.append(v) if t == 1 else tags.__setitem__(t, v)
    va2off = lambda va: next(p[2] + va - p[3] for p in phs if p[0] == 1 and p[3] <= va < p[3] + p[5])
    strtab = va2off(tags[5])
    return [raw[strtab + n:raw.index(b"\0", strtab + n)].decode() for n in needed]


def test_pins_elf_and_unique_levels():
    assert len(set(run_mod.WRITE_STEPS)) == len(run_mod.WRITE_STEPS)
    other_lower = {k.lower() for k in run_mod.WRITE_STEPS if k not in EXPECTED}
    for k in EXPECTED:
        assert k.lower() not in other_lower
    assert len(set(run_mod.LEVELS.values())) == len(run_mod.LEVELS)
    for k, (fname, sz, sha) in EXPECTED.items():
        assert run_mod.WRITE_STEPS[k][:2] == (fname, sha)
        assert run_mod.LEVELS[k] == LEVEL_MAP[k]
        p = HELPER / fname
        assert p.is_file()
        raw = p.read_bytes()
        assert len(raw) == sz <= 65520
        assert hashlib.sha256(raw).hexdigest() == sha
        assert _dt_needed(raw) == ["libsencore.so"]
    for cmd, seq in STEPS_MAP.items():
        assert app_mod.STEPS[cmd] == seq
        assert cmd in app_mod.INDEPENDENT


def test_awbprio_designs_volatile_only():
    for design, preset, white in (
        ("awbprio97_fx30_v1", "erlla-97", 97),
        ("awbprio88_fx30_v1", "fx2-stock-88", 88),
    ):
        d = json.loads((DESIGNS / f"{design}.json").read_text(encoding="utf8"))
        assert d["volatile_ram_only"] is True
        assert d["in_backup_block"] is False
        assert d["preset"] == preset
        assert d["ambience"] == -1
        assert d["standard"] == 0
        assert d["white"] == white
        assert len(d["sites"]) == 3
        assert len(d["guards"]) == 4
        for s in d["sites"]:
            assert int(s["ram_address"], 16) % 4 == 0
