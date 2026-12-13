import io
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "windows/tools/camera_tests/CT6_memory_read_check"))
import fx30_apply  # noqa: E402


class Fx30ApplyFlagsTests(unittest.TestCase):
    def test_firmware_shown_flag_and_interactive(self):
        buf = io.StringIO()
        with mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), redirect_stdout(buf):
            self.assertEqual(fx30_apply.firmware_shown(fx30_apply.FIRMWARE), fx30_apply.FIRMWARE)
        self.assertIn("--firmware", buf.getvalue())

        with mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as cm:
                fx30_apply.firmware_shown("9.99")
        self.assertIn("Nothing was sent", str(cm.exception))

        with mock.patch("builtins.input", return_value=f" {fx30_apply.FIRMWARE} "):
            self.assertEqual(fx30_apply.firmware_shown(None), fx30_apply.FIRMWARE)

    def test_confirmed_flag_and_interactive(self):
        with mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), redirect_stdout(io.StringIO()):
            self.assertTrue(fx30_apply.confirmed(True))

        with mock.patch("builtins.input", return_value="YES"):
            self.assertTrue(fx30_apply.confirmed(False))
        with mock.patch("builtins.input", return_value="no"):
            self.assertFalse(fx30_apply.confirmed(False))

    def test_main_accepts_firmware_and_yes_without_prompting(self):
        called = []
        with mock.patch.object(sys, "argv", ["fx30_apply.py", "apply", "--firmware", fx30_apply.FIRMWARE, "-y"]), \
                mock.patch("builtins.input", side_effect=AssertionError("unexpected input")), \
                mock.patch.object(fx30_apply, "one_session_apply", side_effect=lambda *a: called.append(a)), \
                redirect_stdout(io.StringIO()):
            fx30_apply.main()
        self.assertEqual(len(called), 1)
        self.assertEqual(called[0][0], "apply")


if __name__ == "__main__":
    unittest.main()
