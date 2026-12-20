import hashlib
import struct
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


class Wave26BFx30Tests(unittest.TestCase):
    def test_hfr_fallback_pinned_clean_and_wired(self):
        entries = [
            ("HF16", "libJit_fx30_hfr_cp_apply.so", "0c1eba185242427108bfa4edfa3c1d5575991bc65b6673f5936406d14de27212", 1),
            ("HF17", "libJit_fx30_hfr_cp_putback.so", "35ee5a0a0173c990060a8bf95f45e397a5c48f747a850fd0e13efef4dd16843f", 1),
            ("HM16", "libJit_fx30_hfr_mpr_apply.so", "fef7989265e37eea48c11db36f40db03b918e068011b75f21006e2dc7955ed95", 0),
            ("HM17", "libJit_fx30_hfr_mpr_putback.so", "046079cc268a6d235fd3996969aaebcdf47d13825dda32c94dcd2129cf853050", 0),
        ]
        for step, fn, want_sha, want_needed in entries:
            b = (CT6 / "helper_fx30" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            self.assertEqual(_dt_needed(b), want_needed)
            for tok in LEAK_TOKS:
                self.assertNotIn(tok, b)
            self.assertEqual(R.WRITE_STEPS[step][:2], (fn, want_sha))
            self.assertEqual(R.PINS[step], (fn, want_sha))
        self.assertEqual(A.STEPS["hfr-fallback"], ("HF16", "HM16"))
        self.assertEqual(A.STEPS["hfr-fallback-putback"], ("HM17", "HF17"))


if __name__ == "__main__":
    unittest.main()
