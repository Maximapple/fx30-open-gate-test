import hashlib, json, struct, unittest
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
CT6 = ROOT / 'windows/tools/camera_tests/CT6_memory_read_check'
sys.path.insert(0, str(CT6))
import fx30_run as R
import fx30_apply as A

class LutCustomKeysTests(unittest.TestCase):
    def test_libs_pinned_size_arch_dt_needed_and_clean(self):
        entries = [('LK16', 'libJit_fx30_lutck_apply.so', '541802483f77349e2dc9231e41245d25774033a159e4f8a52665be6678fd3de1', 'lutck_fx30_v1'), ('LK17', 'libJit_fx30_lutck_putback.so', '4b1b6b0539222f54498ddcdba6e0d5db9498eb25f2a85edd82da916a1136b926', 'lutck_fx30_v1')]
        for step_key, fn, want_sha, design in entries:
            p = CT6 / 'helper_fx30' / fn
            self.assertTrue(p.is_file(), str(p))
            b = p.read_bytes()
            self.assertLessEqual(len(b), 65520)
            self.assertEqual(hashlib.sha256(b).hexdigest(), want_sha)
            self.assertEqual(struct.unpack_from('<H', b, 18)[0], 183)
            e_phoff = struct.unpack_from('<Q', b, 0x20)[0]
            e_phentsize, e_phnum = struct.unpack_from('<HH', b, 0x36)
            needed = 0
            for i in range(e_phnum):
                pt, _, po, _, _, fs, _, _ = struct.unpack_from('<IIQQQQQQ', b, e_phoff + i * e_phentsize)
                if pt == 2:
                    for off in range(po, po + fs, 16):
                        tag, _ = struct.unpack_from('<qQ', b, off)
                        if tag == 0: break
                        if tag == 1: needed += 1
            self.assertEqual(needed, 0)
            for tok in (b'/Users/', b'.paradev', b'D08D601F53D9'):
                self.assertNotIn(tok, b)
            self.assertIn(step_key, R.WRITE_STEPS)
            self.assertEqual(R.PINS[step_key], (fn, want_sha))
            self.assertIn(step_key, R.LEVELS)
            d = json.loads((ROOT / 'windows/tools/modding/designs' / f'{design}.json').read_text())
            self.assertTrue(d['ram_only'])
            self.assertTrue(d['still_flags_zero'])
            self.assertIn('OFFLINE-EMULATED ONLY', d['status'])

    def test_cli_steps_registered(self):
        for cli, want_steps in [('lut-custom-keys', ['LK16']), ('lut-custom-keys-putback', ['LK17'])]:
            self.assertIn(cli, A.STEPS)
            self.assertEqual(A.STEPS[cli], tuple(want_steps))

    def test_no_level_collisions(self):
        vals = list(R.LEVELS.values())
        self.assertEqual(len(vals), len(set(vals)), 'duplicate level number in LEVELS')

if __name__ == '__main__':
    unittest.main()
