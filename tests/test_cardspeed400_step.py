import importlib.util
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "windows/tools/camera_tests/CT6_memory_read_check"))
sys.path.insert(0, str(ROOT / "windows/tools/camera_tests/CT1_usb_first_contact"))
import ct1_common as c  # noqa: E402
import fx30_apply  # noqa: E402
import fx30_run  # noqa: E402

DESIGN = ROOT / "windows/tools/modding/designs/cardspeed400_fx30_v1.json"
CONTRIB_DESIGN = ROOT / "contrib/fx30/cardspeed400/cardspeed400_fx30_v1.json"
HAS_UNICORN = importlib.util.find_spec("unicorn") is not None


class CardSpeed400Fx30Step(unittest.TestCase):
    def test_libraries_are_present_and_pinned(self):
        for step in ("W36", "W37", "W38"):
            name, sha, _ = fx30_run.WRITE_STEPS[step]
            self.assertEqual(c.sha256((fx30_run.S3 / name).read_bytes()), sha, step)

    def test_level_letters_and_numbers_do_not_collide(self):
        levels = fx30_run.LEVELS
        write_keys = [k for k in levels if k in fx30_run.WRITE_STEPS]
        self.assertEqual(len({levels[k] for k in write_keys}), len(write_keys))
        for step in ("W36", "W37", "W38"):
            self.assertNotIn(levels[step], [levels[k] for k in write_keys if k != step])
        other_letters = {k[0].lower() for k in fx30_run.WRITE_STEPS if k not in ("W36", "W37", "W38")}
        self.assertNotIn("w", other_letters)

    def test_design_sites_inside_guards_and_disjoint_from_full_bypass(self):
        self.assertEqual(DESIGN.read_text(encoding="utf8"), CONTRIB_DESIGN.read_text(encoding="utf8"))
        d = json.loads(DESIGN.read_text(encoding="utf8"))
        g = int(d["guard"]["va"], 16)
        stock = bytes.fromhex(d["guard"]["stock"])
        self.assertEqual(len(stock), d["guard"]["len"])
        self.assertEqual(len(d["sites"]), 2)
        for s in d["sites"]:
            va = int(s["va"], 16)
            self.assertTrue(g <= va and va + 4 <= g + len(stock))
            self.assertEqual(stock[va - g:va - g + 4].hex(), s["stock"])
            # Disjoint from cardspeed_off_fx30_v1 (V19) sites (0x103dc8, 0x103e68)
            self.assertNotIn(va, (0x103DC8, 0x103E68))
        for v19_va in (0x103DC8, 0x103E68):
            self.assertTrue(g <= v19_va and v19_va + 4 <= g + len(stock))
            self.assertEqual(stock[v19_va - g:v19_va - g + 4].hex(), "600200b9")

        dguards = [(int(dg["va"], 16), bytes.fromhex(dg["stock"])) for dg in d["data_guards"]]
        self.assertEqual(len(d["data_sites"]), 8)
        for s in d["data_sites"]:
            va = int(s["va"], 16)
            self.assertEqual(s["stock"], "04")
            self.assertEqual(s["new"], "03")
            matched = [dg for dg in dguards if dg[0] <= va < dg[0] + len(dg[1])]
            self.assertEqual(len(matched), 1)
            gva, gbytes = matched[0]
            self.assertEqual(gbytes[va - gva:va - gva + 1].hex(), s["stock"])
        # 500M (0x307879) and 600M (0x307861) in Normal_AVC_Intra_4K remain untouched at rateClass 4 inside guard
        g4k_va, g4k_bytes = dguards[0]
        self.assertEqual(g4k_bytes[0x307861 - g4k_va], 4)
        self.assertEqual(g4k_bytes[0x307879 - g4k_va], 4)

    def test_plan_and_kit_options_and_launchers(self):
        self.assertEqual(fx30_apply.STEPS["cardspeed400-check"], ("W36",))
        self.assertEqual(fx30_apply.STEPS["cardspeed400"], ("W36", "W37"))
        self.assertEqual(fx30_apply.STEPS["cardspeed400-putback"], ("W38",))
        self.assertIn("cardspeed400", fx30_apply.INDEPENDENT)
        self.assertIn("cardspeed400-check", fx30_apply.READ_ONLY)
        for name in ("cardspeed400_apply", "cardspeed400_putback"):
            mac = ROOT / "macos" / (name + ".command")
            win = ROOT / "windows" / (name + ".cmd")
            self.assertTrue(mac.is_file(), mac)
            self.assertTrue(win.is_file(), win)
        d = json.loads((ROOT / "desktop/kit_options.json").read_text(encoding="utf8"))
        args = [tuple(a["args"]) for a in d["actions"]]
        self.assertIn(("cardspeed400-check",), args)
        self.assertIn(("cardspeed400",), args)
        self.assertIn(("cardspeed400-putback",), args)

    def test_cli_selftest_and_dry_run(self):
        for form in ("cardspeed400-check", "cardspeed400", "cardspeed400-putback"):
            for flag in ("--selftest", "--dry-run"):
                r = subprocess.run(
                    [sys.executable, "-I", "-B", str(ROOT / "windows/tools/camera_tests/CT6_memory_read_check/fx30_apply.py"), form, flag],
                    capture_output=True, text=True, encoding="utf8", errors="replace",
                )
                self.assertEqual(r.returncode, 0, (form, flag, r.stdout[-400:], r.stderr[-400:]))

    @unittest.skipUnless(HAS_UNICORN, "unicorn not installed")
    def test_unicorn_elf_emulation_guards_rollbacks_and_v19_refusal(self):
        sys.path.insert(0, str(ROOT / "contrib/fx30/cardspeed400"))
        import emu_cs400_fx30  # noqa: E402

        design = json.loads(DESIGN.read_text(encoding="utf8"))
        libs = {
            36: str(fx30_run.S3 / fx30_run.WRITE_STEPS["W36"][0]),
            37: str(fx30_run.S3 / fx30_run.WRITE_STEPS["W37"][0]),
            38: str(fx30_run.S3 / fx30_run.WRITE_STEPS["W38"][0]),
        }
        libmpr_env = os.environ.get("FX30_LIBMPR")
        if libmpr_env and Path(libmpr_env).is_file():
            mpr_bytes = Path(libmpr_env).read_bytes()
        else:
            mpr_bytes = emu_cs400_fx30.sparse_libmpr_from_design(design)
        n_checks, fails, _ = emu_cs400_fx30.run_elf_suite(design, libs, mpr_bytes)
        self.assertEqual(fails, [], fails)
        self.assertEqual(n_checks, 32)
        if libmpr_env and Path(libmpr_env).is_file():
            emu_cs400_fx30.verify_applied_process_in_unicorn(Path(libmpr_env), libs)


if __name__ == "__main__":
    unittest.main()
