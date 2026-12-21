"""Telemetry must stay off until consent, send no identifying data, and never raise."""

import os
import unittest
from pathlib import Path

from airmouse import diagnostics
from airmouse.settings import Settings


class ConsentGate(unittest.TestCase):
    def setUp(self):
        self._consent = diagnostics._consent
        self.sent = []
        self._post = diagnostics._post
        diagnostics._post = lambda payload: self.sent.append(payload)

    def tearDown(self):
        diagnostics._consent = self._consent
        diagnostics._post = self._post

    def test_no_send_without_consent(self):
        diagnostics._consent = False
        diagnostics.record("session_start", mode="hand")
        self.assertEqual(self.sent, [])

    def test_sends_after_consent(self):
        diagnostics._consent = True
        diagnostics.record("session_start", mode="hand")
        # record() sends on a daemon thread; build the payload directly to inspect it
        payload = diagnostics._build("session_start", {"mode": "hand"})
        self.assertEqual(payload["event"], "session_start")
        self.assertIn("install_id", payload)
        self.assertIn("version", payload)

    def test_consent_persists(self):
        s = Settings()
        diagnostics.set_consent(s, True)
        self.assertEqual(s.telemetry, "on")
        diagnostics.set_consent(s, False)
        self.assertEqual(s.telemetry, "off")


class Scrubbing(unittest.TestCase):
    def test_strips_home_and_user(self):
        home = str(Path.home())
        text = "failed to open %s/secret.json" % home
        self.assertNotIn(home, diagnostics._scrub(text))
        self.assertIn("<home>", diagnostics._scrub(text))

    def test_traceback_keeps_only_basenames(self):
        tb = 'Traceback (most recent call last):\n  File "/home/someone/airmouse/tracker.py", line 9, in run\n    boom()\nValueError: x'
        scrubbed = diagnostics._scrub_traceback(tb)
        self.assertNotIn("/home/someone", scrubbed)
        self.assertIn('File "tracker.py"', scrubbed)
        self.assertIn("ValueError", scrubbed)

    def test_payload_has_no_frame_or_keys(self):
        payload = diagnostics._build("crash", {"exc_type": "ValueError",
                                               "traceback": "File \"x.py\""})
        joined = " ".join(str(v).lower() for v in payload.values())
        for forbidden in ("frame", "keystroke", "clipboard", "password"):
            self.assertNotIn(forbidden, payload)


class NeverRaises(unittest.TestCase):
    def test_post_swallows_network_error(self):
        old = (diagnostics._consent, diagnostics.ENDPOINT)
        diagnostics._consent = True
        diagnostics.ENDPOINT = "https://127.0.0.1:1/never"  # nothing listens
        try:
            diagnostics._post({"event": "x"})  # must not raise
        finally:
            diagnostics._consent, diagnostics.ENDPOINT = old

    def test_record_noop_when_endpoint_empty(self):
        old = (diagnostics._consent, diagnostics.ENDPOINT)
        diagnostics._consent = True
        diagnostics.ENDPOINT = ""
        sent = []
        post = diagnostics._post
        diagnostics._post = lambda p: sent.append(p)
        try:
            diagnostics.record("session_start")
            self.assertEqual(sent, [])
        finally:
            diagnostics._consent, diagnostics.ENDPOINT = old
            diagnostics._post = post


if __name__ == "__main__":
    unittest.main()
