"""Offline tests for FX30 6.01 dualbaseiso_fx30_v1 (800 <-> 2500 toggle).

OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
"""
import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
DESIGN_PATH = ROOT / "windows/tools/modding/designs/dualbaseiso_fx30_v1.json"
HELPER = ROOT / "windows/tools/camera_tests/CT6_memory_read_check/helper_fx30"
CONTRIB = ROOT / "contrib/fx30/dualbaseiso"

EXPECTED_SHA = {
    "libJit_fx30_q36.so": (17272, "e1ce0f70a37292ccc0cce1c8df454196adfcbe8217f769292329c89931dcfb0a"),
    "libJit_fx30_q37.so": (18824, "f8fb7c7c0d6a790f44c8bfabdd7bba90c7924f47a252236a5dc1e16bdf41a782"),
    "libJit_fx30_q38.so": (18856, "9ec3d0def02d304a76ac93ac2203cda8590af69e49e6335fd36e1227173092eb"),
}


def test_design_metadata():
    d = json.loads(DESIGN_PATH.read_text(encoding="utf8"))
    assert d["design"] == "dualbaseiso_fx30_v1"
    assert d["build"] == "fx30_601"
    assert d["artifact_sha256"]["appFw.so"] == "72d9136ff0ace1a10220f3da354fb61b1b8aa61236b62f5a42d5cbe4afb24883"
    assert len(d["patches"]) > 0


def test_pinned_helper_libs():
    for name, (sz, sha) in EXPECTED_SHA.items():
        p = HELPER / name
        assert p.is_file(), f"missing {p}"
        raw = p.read_bytes()
        assert len(raw) == sz, f"{name} size mismatch"
        assert hashlib.sha256(raw).hexdigest() == sha, f"{name} sha mismatch"


def test_zero_leaks():
    forbidden = (b"/" + b"Users" + b"/", b"." + b"paradev", b"D08D" + b"601F53D9")
    for p in (
        DESIGN_PATH,
        CONTRIB / "README.md",
        CONTRIB / "build_dualbaseiso.py",
        CONTRIB / "expected_pb_dualbaseiso_fx30_v1.h",
        CONTRIB / "dualbaseiso_fx30_v1.json",
        *(HELPER / n for n in EXPECTED_SHA),
    ):
        raw = p.read_bytes()
        for tok in forbidden:
            assert tok not in raw, f"leak {tok!r} in {p}"


def test_unicorn_roundtrip():
    appfw = os.environ.get("FX30_APPFW")
    if not appfw or not Path(appfw).is_file():
        pytest.skip("set FX30_APPFW to run live Unicorn emulation against appFw.so")
    sys.path.insert(0, str(CONTRIB))
    import build_dualbaseiso as B  # noqa: E402

    z = Path(appfw).read_bytes()
    cave_new, _, hook_specs, _, _, _ = B.build_artifacts(z)
    built = {
        f"q{lv}": (
            HELPER / f"libJit_fx30_q{lv}.so",
            EXPECTED_SHA[f"libJit_fx30_q{lv}.so"][1],
            EXPECTED_SHA[f"libJit_fx30_q{lv}.so"][0],
        )
        for lv in (36, 37, 38)
    }
    log = []
    B.emu_logic(z, cave_new, hook_specs, log)
    B.emu_elf(z, built, cave_new, hook_specs, log)
    assert len(log) == 2 and all(x.startswith("PASS ") for x in log)
