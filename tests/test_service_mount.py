import contextlib
import io
import struct
import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "windows/tools/camera_tests/CT6_memory_read_check"))
import fx30_apply  # noqa: E402  (adds CT1 folder to sys.path)
import ct1_common as c  # noqa: E402
import fx30_run  # noqa: E402
import one_session as osn  # noqa: E402

R = fx30_run.R


class ServiceMountTests(unittest.TestCase):
    def _run_known_answer(self, fault=None):
        lib = fx30_run.use("check")

        def body(session, cam, _lib):
            fx30_run.known_answer(session, cam)

        return R.simulate(lib, body, fault=fault)

    def test_premounted_unit_sends_zero_mount_packets(self):
        session, sim, stopped = self._run_known_answer()
        self.assertIsNone(stopped)
        self.assertEqual(R.sent(session), ["SET_FILE_PATH", "GET_FILE2"])
        self.assertEqual(sim.mount_log, [])
        self.assertNotIn("jiritsu_mount", session.results)

        lib = fx30_run.use("check")
        session, sim, stopped = R.simulate(lib, R.body_run)
        self.assertIsNone(stopped)
        self.assertEqual(sim.mount_log, [])
        self.assertNotIn("JIRITSU_MOUNT", R.sent(session))

    def test_unmounted_unit_mounts_once_completes_and_unmounts_in_finally(self):
        session, sim, stopped = self._run_known_answer(fault="nomount")
        self.assertIsNone(stopped)
        self.assertEqual(
            R.sent(session),
            ["SET_FILE_PATH", "GET_FILE2", "JIRITSU_MOUNT", "SET_FILE_PATH", "GET_FILE2", "JIRITSU_MOUNT"],
        )
        self.assertEqual(sim.mount_log, ["0000", "0001"])
        self.assertFalse(sim.mounted)
        self.assertEqual(sim.unexpected, [])
        self.assertEqual(session.results["jiritsu_mount"], {"status": R.ST_OK, "unmount_status": R.ST_OK})

    def test_unmounted_unit_full_check_and_one_session_plan(self):
        lib = fx30_run.use("check")
        session, sim, stopped = R.simulate(lib, R.body_run, fault="nomount")
        names = R.sent(session)
        self.assertIsNone(stopped)
        self.assertEqual(sim.unexpected, [])
        self.assertEqual(sim.mount_log, ["0000", "0001"])
        self.assertFalse(sim.mounted)
        self.assertNotIn("/tmp/jiritsu/libJit.so", sim.fs)
        self.assertEqual(names.count("JIRITSU_MOUNT"), 2)
        self.assertLess(names.index("JIRITSU_MOUNT"), names.index("SET_FILE2"))
        self.assertEqual(names[-1], "JIRITSU_MOUNT")

        plan = fx30_apply.one_session_plan(fx30_apply.STEPS["apply"], True)
        _, ad = fx30_apply.kit_adapter(plan)
        libs = osn.libraries(plan, ad)
        s_multi, sim_multi, stop_multi = osn.simulate(
            plan, libs, ad, fault="nomount", judge=lambda step, facts: (True, "ok", False)
        )
        multi_names = R.sent(s_multi)
        self.assertIsNone(stop_multi)
        self.assertEqual(sim_multi.unexpected, [])
        self.assertEqual(s_multi.results["one_session"]["done"], len(plan))
        self.assertEqual(sim_multi.mount_log, ["0000", "0001"])
        self.assertEqual(multi_names.count("JIRITSU_MOUNT"), 2)
        self.assertEqual(multi_names[-1], "JIRITSU_MOUNT")
        self.assertFalse(sim_multi.mounted)

    def test_mid_session_failure_still_unmounts_in_finally(self):
        lib = fx30_run.use("check")

        def body(session, cam, _lib):
            fx30_run.known_answer(session, cam)
            raise c.StopTest("mid-session failure")

        session, sim, stopped = R.simulate(lib, body, fault="nomount")
        self.assertEqual(stopped, "mid-session failure")
        self.assertEqual(sim.mount_log, ["0000", "0001"])
        self.assertFalse(sim.mounted)
        self.assertEqual(R.sent(session)[-1], "JIRITSU_MOUNT")

        session_busy, sim_busy, stopped_busy = R.simulate(lib, R.body_run, files={"/tmp/jbusy": b""}, fault="nomount")
        self.assertIsNotNone(stopped_busy)
        self.assertEqual(R.sent(session_busy).count("SET_FILE2"), 0)
        self.assertEqual(sim_busy.mount_log, ["0000", "0001"])
        self.assertFalse(sim_busy.mounted)

    def test_failed_and_transport_error_mount_stop_cleanly_without_unmount(self):
        lib = fx30_run.use("check")
        for fault in ("mountfail", "mountdead"):
            session, sim, stopped = R.simulate(lib, R.body_run, fault=fault)
            self.assertIsNotNone(stopped)
            self.assertIn("JIRITSU_MOUNT", stopped)
            self.assertEqual(sim.mount_log, ["0000"])
            self.assertEqual(R.sent(session), ["SET_FILE_PATH", "GET_FILE2", "JIRITSU_MOUNT"])
            self.assertNotIn("SET_FILE2", R.sent(session))
            self.assertFalse(sim.mounted)

    def test_guard_payload_rules_and_stateful_mount_guards(self):
        lib = fx30_run.use("check")
        rules = R.rules(lib)
        for form, allowed in (
            (b"\x00\x00", True),
            (b"\x00\x01", True),
            (b"\x01\x00", False),
            (b"\x01\x01", False),
            (b"\x00", False),
            (b"", False),
            (b"\x00\x00\x00", False),
        ):
            pkt = struct.pack("<HH", 0x1001, R.JIRITSU_MOUNT) + form
            if allowed:
                self.assertEqual(c.classify_service_packet(c.PFUNC_ADJUST, pkt, rules), "JIRITSU_MOUNT")
            else:
                with self.assertRaises(c.GuardRefusal):
                    c.classify_service_packet(c.PFUNC_ADJUST, pkt, rules)

        with self.assertRaises(c.GuardRefusal):
            c.classify_service_packet(c.PFUNC_ADJUST, b"\x01\x10\x03\x40\x00", rules)

        g = R.Guard.__new__(R.Guard)
        g.mounted, g.rules = False, rules
        with self.assertRaises(c.GuardRefusal):
            R.Guard.send(g, c.PFUNC_ADJUST, struct.pack("<HH", 0x1001, R.JIRITSU_MOUNT) + b"\x00\x01")
        g.mounted = True
        with self.assertRaises(c.GuardRefusal):
            R.Guard.send(g, c.PFUNC_ADJUST, struct.pack("<HH", 0x1001, R.JIRITSU_MOUNT) + b"\x00\x00")
        with mock.patch.object(c.ServiceGuard, "send", side_effect=RuntimeError("USB drop")):
            with self.assertRaises(RuntimeError):
                R.Guard.send(g, c.PFUNC_ADJUST, struct.pack("<HH", 0x1001, R.JIRITSU_MOUNT) + b"\x00\x01")
        self.assertFalse(g.mounted)

    def test_status_text_and_readonly_closing_notes(self):
        for code in (0x10000004, 0x10000005, 0x1000000D, 0x1000000E):
            self.assertIn(code, R.STATUS_TEXT)
            self.assertNotIn("not a status this script knows", R.text(code))

        lib = fx30_run.use("check")
        s_nomount, _sim, stopped = R.simulate(lib, R.body_run, fault="nomount")
        self.assertIsNone(stopped)
        note_nm = fx30_run.readonly_closing_note(s_nomount)
        self.assertIn("/tmp/jiritsu was temporarily created and removed", note_nm)

        s_unmount_fail, _sim2, stopped2 = R.simulate(lib, R.body_run, fault="unmountfail")
        self.assertIsNone(stopped2)
        note_uf = fx30_run.readonly_closing_note(s_unmount_fail)
        self.assertIn("0x1000000e", note_uf)
        self.assertIn("/tmp/jiritsu may remain", note_uf)

        with contextlib.redirect_stdout(io.StringIO()):
            g = R.Guard.__new__(R.Guard)
            g.mounted = True

            class FailingCam:
                def _sendAdjustControlPacket(self, _cat, _code, _payload):
                    raise RuntimeError("USB disconnect")

            s_err = c.Session("sim", write=False, test="CT6")
            s_err.results["jiritsu_mount"] = {"status": R.ST_OK}
            R.release_service_partition(s_err, FailingCam(), g)
            self.assertIn("RuntimeError: USB disconnect", fx30_run.readonly_closing_note(s_err))


if __name__ == "__main__":
    unittest.main()
