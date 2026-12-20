import hashlib, json, struct, subprocess, sys, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / "windows/tools/camera_tests/CT6_memory_read_check"
sys.path.insert(0, str(CT6))
import fx30_run as R
import fx30_apply as A


class Wave24AFx30Tests(unittest.TestCase):
    def test_libs_pinned_size_arch_and_clean(self):
        entries = [('DC16', 'libJit_fx30_dcal_apply.so', 'da6e7230a58b84422d21108d47831d9e1eecaebe43ac69e2514a95be9d115e6d', 'dcal_warm_fx30_v1'), ('DC17', 'libJit_fx30_dcal_putback.so', '7efa312efeb093df4c2759ee7ce2b61951fd1665d46e3324d879d52de74b3e8b', 'dcal_warm_fx30_v1'), ('DP16', 'libJit_fx30_dsqpp_apply.so', 'a8ac555ddee1a5768cdd26237d6f59fe9269e89534cc6905a79bdfcc11991af5', 'dsqpp_fx30_v1'), ('DP17', 'libJit_fx30_dsqpp_putback.so', '19a0e32454007e5f52c21c41928906ba946d939f63edb34ff5dcce6c4b0434be', 'dsqpp_fx30_v1'), ('VN16', 'libJit_fx30_vnroff_apply.so', '8c7bcf4616249f33b5b645d9871a5c709df4d74add5bc5099b8258c7b8c835f2', 'vnroff_fx30_v1'), ('VN17', 'libJit_fx30_vnroff_putback.so', '663c8cb2914f113a4742bd97d6a6c94a4a37a5b49cd8be0df435544c9bbe80a6', 'vnroff_fx30_v1')]
        for step, fn, want_sha, design in entries:
            b = (CT6 / "helper_fx30" / fn).read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from("<H", b, 18)[0], 183)
            for tok in (b"/Users/", b".paradev", b"D08D601F53D9"):
                self.assertNotIn(tok, b, fn)
            self.assertEqual(R.PINS[step], (fn, want_sha))
            self.assertIn(step, R.LEVELS)
            self.assertIn(step, R.WRITE_STEPS)
            d = json.loads((ROOT / "windows/tools/modding/designs" / f"{design}.json").read_text())
            self.assertTrue(d["ram_only"])
            self.assertIn("OFFLINE-EMULATED ONLY", d["status"])
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)))
        keys = [k.lower() for k in R.WRITE_STEPS]
        self.assertEqual(len(keys), len(set(keys)))

    def test_cli_opt_in_dry_run(self):
        for cmd, step in (
            ("lcd-display-cal", "DC16"),
            ("lcd-display-cal-putback", "DC17"),
            ("desqueeze-photo-protect", "DP16"),
            ("desqueeze-photo-protect-putback", "DP17"),
            ("video-nr-off", "VN16"),
            ("video-nr-off-putback", "VN17"),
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
