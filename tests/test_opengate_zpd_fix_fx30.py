import hashlib
import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import fx30_apply as A
import fx30_run as R


class OpenGateZpdFixAndWave20FX30Tests(unittest.TestCase):
    def test_zpd_libs_pinned_clean_and_unique_levels(self):
        entries = [
            ("ZP16", "libJit_fx30_zpd_apply.so", "d51f0de2a59b4abe6c05bd7e4ba4462066180d7c95a462f373d5efc963133a28"),
            ("ZP17", "libJit_fx30_zpd_putback.so", "f3ce25123133b2c64c90101f94754b5419b62018c736f5d8d79d694e25a45780"),
        ]
        for step, fn, want_sha in entries:
            p = CT6 / "helper_fx30" / fn
            b = p.read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            for tok in (b"/Users/", b".paradev", b"D08D601F53D9"):
                self.assertNotIn(tok, b)
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertIn(step, R.LEVELS)
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))
        d = json.loads((ROOT / "windows/tools/modding/designs/opengate_zpd_fix_fx30_v1.json").read_text())
        self.assertTrue(d["ram_only"])
        self.assertEqual(len(d["sites"]), 7)
        self.assertIn("OFFLINE-EMULATED ONLY", d["status"])

    def test_apply_57_defaults_to_volatile_kv43(self):
        self.assertEqual(A.K57["L16"], "KV43")
        self.assertEqual(A.K57["L17"], "KV44")
        self.assertEqual(A.K57_LEGACY["L16"], "K16")
        self.assertEqual(A.K57_LEGACY["L17"], "K17")
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), "apply", "--57", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("KV43", r.stdout)
        self.assertNotIn("K16  apply", r.stdout)
        r_leg = subprocess.run(
            [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), "apply", "--57", "--legacy-nvram-k16", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("K16", r_leg.stdout)

    def test_zpd_cli_and_collect_selftest(self):
        self.assertEqual(A.STEPS["opengate-zpd-fix"], ("ZP16",))
        self.assertEqual(A.STEPS["opengate-zpd-fix-putback"], ("ZP17",))
        r = subprocess.run(
            [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), "apply", "--zpd-fix", "--dry-run"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("ZP16", r.stdout)
        rc = subprocess.run(
            [sys.executable, "-I", "-B", str(CT6 / "fx30_collect.py"), "--selftest"],
            capture_output=True, text=True, check=True,
        )
        self.assertIn("all checks passed", rc.stdout)


if __name__ == "__main__":
    unittest.main()
