"""Opt-in telemetry: off by default, scrubbing, and queueing without any real network."""

import shutil
import tempfile
import unittest
from pathlib import Path

from airmouse import settings, telemetry
from airmouse.telemetry import _Telemetry, scrub_traceback


class ScrubTest(unittest.TestCase):
    def test_windows_path_reduced_to_filename(self):
        tb = 'Traceback (most recent call last):\n  File "C:\\Users\\Ivan\\app\\tracker.py", line 9, in run\n    boom()\nValueError: x'
        out = scrub_traceback(tb)
        self.assertNotIn("Ivan", out)
        self.assertNotIn("C:\\Users", out)
        self.assertIn('File "tracker.py"', out)
        self.assertIn("ValueError: x", out)

    def test_posix_path_reduced(self):
        out = scrub_traceback('  File "/home/alice/AirMouse/airmouse/face.py", line 1, in f')
        self.assertNotIn("alice", out)
        self.assertIn('File "face.py"', out)

    def test_limit(self):
        self.assertLessEqual(len(scrub_traceback("x\n" * 5000, limit=100)), 100)


class TelemetryBehaviourTest(unittest.TestCase):
    def setUp(self):
        # Keep the install-id file out of the real settings dir.
        self.saved = settings.SETTINGS_DIR
        self.dir = Path(tempfile.mkdtemp())
        settings.SETTINGS_DIR = self.dir
        telemetry._INSTALL_ID_FILE = self.dir / "install_id"
        self.t = _Telemetry()
        self.sent = []
        self.t._send = self.sent.append       # never touch the network in tests

    def tearDown(self):
        settings.SETTINGS_DIR = self.saved
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_off_by_default_sends_nothing(self):
        self.t.event("app_started")
        self.t.report_error("where", ValueError("x"))
        self.assertFalse(self.t.enabled)
        self.assertEqual(self.sent, [])

    def test_empty_endpoint_keeps_it_off(self):
        self.t.configure(True, endpoint="")
        self.assertFalse(self.t.enabled)
        self.t.event("app_started")
        self.assertEqual(self.sent, [])

    def test_enabled_queues_and_sends_common_fields(self):
        self.t.configure(True, endpoint="https://example.test/e")
        self.assertTrue(self.t.enabled)
        self.t.event("tracking_started", mode="hand")
        self.t.flush(timeout=2)
        self.assertEqual(len(self.sent), 1)
        payload = self.sent[0]
        self.assertEqual(payload["event"], "tracking_started")
        self.assertEqual(payload["mode"], "hand")
        for key in ("install_id", "app_version", "os", "arch", "python", "ts"):
            self.assertIn(key, payload)

    def test_error_report_is_scrubbed(self):
        self.t.configure(True, endpoint="https://example.test/e")
        try:
            raise RuntimeError("secret /home/bob/x failed")
        except RuntimeError as exc:
            self.t.report_error("tracker", exc)
        self.t.flush(timeout=2)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["event"], "error")
        self.assertEqual(self.sent[0]["kind"], "RuntimeError")

    def test_install_id_is_stable(self):
        self.t.configure(True, endpoint="https://example.test/e")
        first = self.t._common["install_id"]
        again = _Telemetry()
        again._send = lambda p: None
        again.configure(True, endpoint="https://example.test/e")
        self.assertEqual(first, again._common["install_id"])


class SettingsFieldTest(unittest.TestCase):
    def test_telemetry_defaults_off(self):
        from airmouse.settings import Settings
        self.assertFalse(Settings().telemetry)


if __name__ == "__main__":
    unittest.main()
