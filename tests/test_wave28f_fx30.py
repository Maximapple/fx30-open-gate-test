import hashlib
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import fx30_run as R
import fx30_apply as A

LEAK_TOKS = (b"/Us" + b"ers/", b".par" + b"adev", b"D08D60" + b"1F53D9")


def _dt_needed(so_bytes: bytes) -> int:
    e_phoff = struct.unpack_from("<Q", so_bytes, 0x20)[0]
    e_phentsize, e_phnum = struct.unpack_from("<HH", so_bytes, 0x36)
    n = 0
    for i in range(e_phnum):
        pt, _, po, _, _, fs, _, _ = struct.unpack_from("<IIQQQQQQ", so_bytes, e_phoff + i * e_phentsize)
        if pt == 2:
            for off in range(po, po + fs, 16):
                tag, _ = struct.unpack_from("<qQ", so_bytes, off)
                if tag == 0:
                    break
                if tag == 1:
                    n += 1
    return n


class Wave28FFx30Tests(unittest.TestCase):
    def test_rt300_pinned_clean_and_wired(self):
        entries = [
            ("RT16", "libJit_fx30_rt300_apply.so", "885f2a8a1e0ad3126f4d575372d06d8154628a94efb98e930af48d4e1501c12a", 8516, 0),
            ("RT17", "libJit_fx30_rt300_putback.so", "9f54b3a828774b6109c313d33f99659b5a3995baae22e87fb1fd947074ee73b7", 8517, 0),
        ]
        for step, fn, want_sha, want_lvl, want_needed in entries:
            b = (CT6 / "helper_fx30" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            self.assertEqual(_dt_needed(b), want_needed)
            for tok in LEAK_TOKS:
                self.assertNotIn(tok, b)
            self.assertEqual(R.WRITE_STEPS[step][:2], (fn, want_sha))
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertEqual(R.LEVELS[step], want_lvl)
        self.assertEqual(A.STEPS["og-remaintime-300m"], ("RT16",))
        self.assertEqual(A.STEPS["og-remaintime-300m-putback"], ("RT17",))
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))

    def test_cli_dry_run(self):
        for cmd, step in (("og-remaintime-300m", "RT16"), ("og-remaintime-300m-putback", "RT17")):
            r = subprocess.run(
                [sys.executable, "-I", "-B", str(CT6 / "fx30_apply.py"), cmd, "--dry-run"],
                capture_output=True, text=True, check=True,
            )
            self.assertIn(step, r.stdout)
            self.assertIn("OFFLINE-EMULATED ONLY", r.stdout)


if __name__ == "__main__":
    unittest.main()
