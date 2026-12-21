"""Anonymous reports (telemetry.py): nothing without consent, nothing private, nothing lost offline."""

import json
import os
import shutil
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import numpy as np

from airmouse import settings, telemetry
from airmouse.settings import Settings


class Recorder:
    """A sender that keeps the bodies; answers with `result` (True sent, False try later, None refused)."""

    def __init__(self, result=True):
        self.result = result
        self.bodies = []

    def __call__(self, address, body, timeout):
        self.bodies.append(json.loads(json.dumps(body)))    # must be plain JSON
        return self.result


class TelemetryTest(unittest.TestCase):
    def setUp(self):
        self.saved = settings.SETTINGS_DIR, settings.SETTINGS_FILE
        self.dir = Path(tempfile.mkdtemp())
        settings.SETTINGS_DIR = self.dir / "AirMouse"
        settings.SETTINGS_FILE = settings.SETTINGS_DIR / "settings.json"
        env = {k: v for k, v in os.environ.items()
               if k not in ("AIRMOUSE_TELEMETRY", "AIRMOUSE_TELEMETRY_URL", "DO_NOT_TRACK")}
        self.env = mock.patch.dict(os.environ, env, clear=True)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        settings.SETTINGS_DIR, settings.SETTINGS_FILE = self.saved
        shutil.rmtree(self.dir, ignore_errors=True)

    def client(self, answer=telemetry.ON, result=True):
        sender = Recorder(result)
        return telemetry.Telemetry(Settings(telemetry=answer), sender=sender, start_thread=False), sender

    # -- consent --

    def test_off_and_unasked_send_nothing(self):
        for answer in (telemetry.OFF, telemetry.UNASKED):
            t, sender = self.client(answer)
            t.track("window_open")
            t.report_exception(ValueError("x"), "ui")
            self.assertEqual(t.flush(), 0)
            t.close()
            self.assertEqual(sender.bodies, [])
            self.assertFalse(telemetry.queue_file().exists())

    def test_environment_blocks_even_when_allowed(self):
        for name, value in (("AIRMOUSE_TELEMETRY", "0"), ("DO_NOT_TRACK", "1")):
            with mock.patch.dict(os.environ, {name: value}):
                t, sender = self.client()
                t.track("window_open")
                t.flush()
                self.assertEqual(sender.bodies, [])

    def test_plain_http_only_to_this_computer(self):
        self.assertTrue(telemetry.allowed_url("https://ams.veranix.xyz/api/v1/events"))
        self.assertTrue(telemetry.allowed_url("http://127.0.0.1:8787/api/v1/events"))
        self.assertFalse(telemetry.allowed_url("http://ams.veranix.xyz/api/v1/events"))
        with mock.patch.dict(os.environ, {"AIRMOUSE_TELEMETRY_URL": "http://example.com/x"}):
            t, sender = self.client()
            t.track("window_open")
            t.flush()
            self.assertEqual(sender.bodies, [])

    def test_turning_off_forgets_the_id_and_the_queue(self):
        t, sender = self.client(result=False)
        t.set_enabled(True)
        self.assertEqual(len(t.settings.telemetry_id), 32)
        t.track("window_open")
        t.close()
        self.assertTrue(telemetry.queue_file().exists())
        t.set_enabled(False)
        self.assertEqual(t.settings.telemetry, telemetry.OFF)
        self.assertEqual(t.settings.telemetry_id, "")
        self.assertFalse(telemetry.queue_file().exists())

    # -- what goes --

    def test_batch_shape(self):
        t, sender = self.client()
        t.track("tracking_session", mode="hand", seconds=12.5, fps_avg=29.7, left_clicks=3)
        self.assertEqual(t.flush(), 1)
        body = sender.bodies[0]
        self.assertEqual(body["schema"], telemetry.SCHEMA)
        self.assertEqual(len(body["install_id"]), 32)
        self.assertEqual(body["env"]["app_version"], telemetry.__version__)
        self.assertIn(body["env"]["os"], ("Windows", "Linux", "Darwin"))
        self.assertEqual(body["events"][0]["event"], "tracking_session")
        self.assertEqual(body["events"][0]["data"]["left_clicks"], 3)
        t.flush()
        self.assertEqual(len(sender.bodies), 1, "a sent event does not go twice")

    def test_pictures_and_objects_are_dropped(self):
        t, sender = self.client()
        frame = np.zeros((480, 640, 3), np.uint8)
        t.track("x", frame=frame, raw=b"\x00" * 100, obj=object(), ok=1, nested={"img": frame, "n": 2})
        t.flush()
        data = sender.bodies[0]["events"][0]["data"]
        self.assertEqual(data, {"ok": 1, "nested": {"n": 2}})

    def test_paths_and_user_name_are_masked(self):
        home = str(Path.home())
        with mock.patch.dict(os.environ, {"USER": "secretname", "USERNAME": "secretname"}):
            text = telemetry._clean(f"cannot open {home}/Videos/secretname.txt")
        self.assertNotIn(home, text)
        self.assertNotIn("secretname", text)
        self.assertLessEqual(len(telemetry._clean("x" * 5000)), telemetry.MAX_TEXT)

    def test_error_frames_have_no_folders(self):
        try:
            raise RuntimeError("camera 0 not found")
        except RuntimeError as exc:
            details = telemetry.error_details(exc, "tracker")
        self.assertEqual(details["type"], "RuntimeError")
        self.assertEqual(details["where"], "tracker")
        self.assertEqual(details["frames"][-1]["file"], "test_telemetry.py")
        self.assertEqual(telemetry._frame_file("/home/u/x/airmouse/tracker.py"), "airmouse/tracker.py")
        self.assertEqual(telemetry._frame_file("C:\\Users\\u\\site-packages\\cv2\\__init__.py"
                                               .replace("\\", os.sep)), "__init__.py")

    def test_country_comes_from_the_locale_only(self):
        if os.name == "nt":
            self.skipTest("Windows reads the locale from the system")
        for lang, country in (("ru_RU.UTF-8", "RU"), ("uz_UZ.UTF-8@latin", "UZ"), ("C.UTF-8", ""), ("", "")):
            with mock.patch.dict(os.environ, {"LANG": lang}, clear=False):
                os.environ.pop("LC_ALL", None)
                os.environ.pop("LC_MESSAGES", None)
                self.assertEqual(telemetry._country(), country, lang)

    # -- offline --

    def test_kept_on_disk_while_the_server_is_away(self):
        t, sender = self.client(result=False)
        for i in range(telemetry.MAX_QUEUE + 30):
            t.track("n", i=i)
        t.close()
        saved = json.loads(telemetry.queue_file().read_text(encoding="utf-8"))
        self.assertEqual(len(saved), telemetry.MAX_QUEUE)
        self.assertEqual(saved[-1]["data"]["i"], telemetry.MAX_QUEUE + 29)

        again, sender2 = self.client()
        again.settings.telemetry_id = t.settings.telemetry_id
        self.assertEqual(again.flush(), telemetry.MAX_QUEUE)
        self.assertEqual(len(sender2.bodies), telemetry.MAX_QUEUE // telemetry.BATCH)
        self.assertFalse(telemetry.queue_file().exists())

    def test_refused_batch_is_not_retried(self):
        t, sender = self.client(result=None)
        t.track("bad")
        self.assertEqual(t.flush(), 0)
        t.flush()
        self.assertEqual(len(sender.bodies), 1)

    def test_one_report_per_exception(self):
        t, sender = self.client()
        saved = telemetry._client
        telemetry._client = t
        try:
            exc = KeyError("k")
            telemetry.report_exception(exc, "tracker")
            telemetry.report_exception(exc, "main")
        finally:
            telemetry._client = saved
        t.flush()
        self.assertEqual(len(sender.bodies[0]["events"]), 1)

    # -- over the wire --

    def test_posts_json_to_a_local_server(self):
        received = []

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                received.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            address = f"http://127.0.0.1:{server.server_port}/api/v1/events"
            with mock.patch.dict(os.environ, {"AIRMOUSE_TELEMETRY_URL": address}):
                t = telemetry.Telemetry(Settings(telemetry=telemetry.ON), start_thread=False)
                t.track("window_open", autostart=False)
                self.assertEqual(t.flush(), 1)
            self.assertEqual(received[0]["events"][0]["event"], "window_open")
            self.assertIs(telemetry.post("http://127.0.0.1:1/none", {}, 0.5), False)   # no server: try later
        finally:
            server.shutdown()
            server.server_close()

    def test_settings_keep_the_answer(self):
        s = Settings(telemetry=telemetry.ON, telemetry_id="a" * 32)
        s.save()
        self.assertEqual(Settings.load().telemetry, telemetry.ON)
        self.assertEqual(Settings.load().telemetry_id, "a" * 32)


if __name__ == "__main__":
    unittest.main()
