"""Offline tests for FX30 6.01 volatile Movie-only HsTypeToIndex & volatile og57cp (OFFLINE-EMULATED ONLY — not yet tested on physical hardware)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

from elftools.elf.elffile import ELFFile

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows" / "tools" / "camera_tests" / "CT6_memory_read_check"
CONTRIB = ROOT / "contrib" / "fx30_volatile_og57cp"
sys.path.insert(0, str(CT6))
sys.path.insert(0, str(CONTRIB))

import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402
import ct1_common as c  # noqa: E402
import verify_volatile_hstype as vvh  # noqa: E402


class VolatileHsTypeFX30Tests(unittest.TestCase):
    def test_libraries_pinned_elf_size_and_unique_levels(self):
        expected_steps = {
            "VH41": ("libJit_fx30_vol_hstype_apply.so", 6041),
            "VH42": ("libJit_fx30_vol_hstype_putback.so", 6042),
            "KV43": ("libJit_fx30_og57cp_vol_apply.so", 6143),
            "KV44": ("libJit_fx30_og57cp_vol_putback.so", 6144),
        }
        for step, (fname, lvl) in expected_steps.items():
            name, sha, _ = fx30_run.WRITE_STEPS[step]
            self.assertEqual(name, fname)
            self.assertEqual(fx30_run.PINS[step], (name, sha))
            self.assertEqual(fx30_run.LEVELS[step], lvl)

            lib_s3 = fx30_run.S3 / name
            lib_contrib = CONTRIB / name
            self.assertTrue(lib_s3.is_file(), f"missing {lib_s3}")
            self.assertTrue(lib_contrib.is_file(), f"missing {lib_contrib}")
            raw = lib_s3.read_bytes()
            self.assertEqual(raw, lib_contrib.read_bytes(), f"{name} mismatch between S3 and contrib")
            self.assertLessEqual(len(raw), 65520)
            self.assertEqual(c.sha256(raw), sha, step)

            with open(lib_s3, "rb") as f:
                ef = ELFFile(f)
                self.assertEqual(ef["e_machine"], "EM_AARCH64")
                self.assertEqual(ef["e_type"], "ET_DYN")
                dyn = ef.get_section_by_name(".dynamic")
                needed = [t.needed for t in dyn.iter_tags("DT_NEEDED")] if dyn else []
                soname = [t.soname for t in dyn.iter_tags("DT_SONAME")] if dyn else []
                self.assertEqual(needed, ["libsencore.so"], name)
                self.assertEqual(soname, ["libJit.so"], name)

        self.assertEqual(len(fx30_run.LEVELS), len(set(fx30_run.LEVELS.values())))
        names = [v[0].lower() for v in fx30_run.PINS.values()]
        self.assertEqual(len(names), len(set(names)))

    def test_write_result_contract_for_new_steps(self):
        prev = fx30_run.WHICH
        try:
            for step, lvl in (("VH41", "41"), ("VH42", "42"), ("KV43", "43"), ("KV44", "44")):
                fx30_run.WHICH = step
                payload, mode = fx30_run.run_helper(b"")
                self.assertEqual(mode, "canned")
                facts = fx30_run.write_result(payload)
                self.assertTrue(facts["header_ok"], step)
                self.assertTrue(facts["complete"], step)
                self.assertTrue(facts["s3"]["ok"], step)
                self.assertEqual(facts["s3"]["outcome"], "DONE", step)
                self.assertIn(f"readcheck 1 level {lvl}", payload.decode())
        finally:
            fx30_run.WHICH = prev

    def test_forms_launchers_and_kit_options(self):
        self.assertEqual(fx30_apply.STEPS["vol-hstype"], ("VH41",))
        self.assertEqual(fx30_apply.STEPS["vol-hstype-putback"], ("VH42",))
        self.assertEqual(fx30_apply.STEPS["apply57-vol"], ("K5", "KV43", "K19"))
        self.assertEqual(fx30_apply.STEPS["putback57-vol"], ("K20", "KV44", "K6"))

        for stem in (
            "vol_hstype_apply",
            "vol_hstype_putback",
            "open_gate_57k_vol_apply",
            "open_gate_57k_vol_putback",
        ):
            mac = ROOT / "macos" / f"{stem}.command"
            win = ROOT / "windows" / f"{stem}.cmd"
            self.assertTrue(mac.is_file() and os.access(mac, os.X_OK), mac)
            self.assertTrue(win.is_file() and b"\r\n" in win.read_bytes(), win)

        opts = json.loads((ROOT / "desktop" / "kit_options.json").read_text(encoding="utf8"))
        by_name = {entry["name"]: entry for entry in opts["actions"]}
        for label, arg in (
            ("Open gate 57k volatile apply", "apply57-vol"),
            ("Volatile HsTypeToIndex apply", "vol-hstype"),
        ):
            self.assertEqual(by_name[label]["args"], [arg])
            self.assertIn("OFFLINE-EMULATED ONLY", by_name[label]["text"])
        self.assertEqual(by_name["Open gate 57k volatile putback"]["args"], ["putback57-vol"])
        self.assertEqual(by_name["Volatile HsTypeToIndex putback"]["args"], ["vol-hstype-putback"])

    def test_designs_disjoint_from_other_cpapp_patches(self):
        standalone = json.loads((CONTRIB / "volatile_hstype_fx30_601.json").read_text(encoding="utf8"))
        combined = json.loads((CONTRIB / "og57cp_volatile_fx30_v1.json").read_text(encoding="utf8"))
        vvh.verify_design_metadata(standalone, combined)
        text_spans = [(int(p["ram_address"], 16), 4) for p in standalone["patches"]]
        for base in (ROOT / "contrib", ROOT / "windows" / "tools" / "modding" / "designs"):
            for jf in sorted(base.rglob("*.json")):
                if jf.parent == CONTRIB or jf.name == "og57cp_fx30_v1.json":
                    continue
                data = json.loads(jf.read_text(encoding="utf8"))
                if not isinstance(data, dict):
                    continue
                for key in ("patches", "sites"):
                    items = data.get(key, [])
                    if not isinstance(items, list):
                        continue
                    for p in items:
                        if isinstance(p, dict) and "ram_address" in p:
                            try:
                                a = int(str(p["ram_address"]), 16)
                            except ValueError:
                                continue
                            n = p.get("length", len(p.get("old", "")) // 2 or 4)
                            self.assertFalse(any(a < s + m and s < a + n for s, m in text_spans), f"{jf.name} overlaps {a:#x}")

    def test_apply_selftest_and_dry_run(self):
        for form in ("vol-hstype", "vol-hstype-putback", "apply57-vol", "putback57-vol"):
            for flag in ("--selftest", "--dry-run"):
                subprocess.run(
                    [sys.executable, "-B", str(CT6 / "fx30_apply.py"), form, flag],
                    capture_output=True,
                    text=True,
                    check=True,
                )

    def test_unicorn_emulation_and_repro(self):
        standalone = json.loads((CONTRIB / "volatile_hstype_fx30_601.json").read_text(encoding="utf8"))
        combined = json.loads((CONTRIB / "og57cp_volatile_fx30_v1.json").read_text(encoding="utf8"))
        cp_path = vvh.find_cpapp(None)
        cp_bytes = cp_path.read_bytes() if cp_path is not None else None
        if cp_bytes is not None:
            vvh.verify_firmware_and_designs(cp_bytes, standalone, combined)
            vvh.verify_arm32_unicorn(cp_bytes, standalone)
        vvh.verify_arm64_helpers(standalone, combined, cp_bytes)
        vvh.verify_reproducibility()


if __name__ == "__main__":
    unittest.main()
