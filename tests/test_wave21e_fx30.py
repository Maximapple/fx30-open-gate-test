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


class Wave21EFX30Tests(unittest.TestCase):
    def test_libs_pinned_clean_and_unique_levels(self):
        entries = [
            ("HD16", "libJit_fx30_hd1080_apply.so", "224720bb1db17d6acdf0f09e4657ab48a9a9a385dd5fc0f1142de38924728585"),
            ("HD17", "libJit_fx30_hd1080_putback.so", "92a0c0409716338abdd061977f26f743f4b22683bf84b6f42d292f862fcc522a"),
            ("VD16", "libJit_fx30_vdsq_apply.so", "ee15e7f7e50948417f59550d2804f40a6a0e01ebc182bbae14c3bc555b230a7f"),
            ("VD17", "libJit_fx30_vdsq_putback.so", "b4cbdc70a93bde2b3c0224bf6968df2a6987c433497b628fb646c15863439154"),
        ]
        for step, fn, want_sha in entries:
            b = (CT6 / "helper_fx30" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            for tok in (b"/Users/", b".paradev", b"D08D601F53D9"):
                self.assertNotIn(tok, b)
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertIn(step, R.LEVELS)
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))

        hd = json.loads((ROOT / "windows/tools/modding/designs/oversampled_1080p60_fx30_v1.json").read_text())
        self.assertTrue(hd["ram_only"])
        self.assertEqual(len(hd["guards"]), 13)
        self.assertEqual(len(hd["writes"]), 13)
        self.assertEqual(hd["w_off"], "0x40")
        self.assertEqual(hd["h_off"], "0x42")
        self.assertIn("OFFLINE-EMULATED ONLY", hd["status"])

        vd = json.loads((ROOT / "windows/tools/modding/designs/fx30_vdsq_proto_v1.json").read_text())
        self.assertTrue(vd["ram_only"])
        self.assertEqual(vd["cave_ram"], "0xb79b00")
        self.assertEqual(vd["cave_size_bytes"], 144)
        self.assertTrue(any("lcd32dsq_fx30_v1" in c for c in vd["conflicts_with"]))
        self.assertIn("OFFLINE-EMULATED ONLY", vd["status"])

        lcd = (CT6 / "helper/expected_words_lcd32dsq_fx30_v1.h").read_text().lower()
        self.assertIn("0x1e2f10", lcd)

    def test_cli_opt_in_dry_run(self):
        for cmd, step in (
            ("oversampled-1080p60", "HD16"),
            ("oversampled-1080p60-putback", "HD17"),
            ("vdsq-proto", "VD16"),
            ("vdsq-proto-putback", "VD17"),
        ):
            self.assertEqual(A.STEPS[cmd], (step,))
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), cmd, "--dry-run"],
                capture_output=True, text=True, check=True,
            )
            self.assertIn(step, r.stdout)
            self.assertIn("OFFLINE-EMULATED ONLY", r.stdout)


if __name__ == "__main__":
    unittest.main()
