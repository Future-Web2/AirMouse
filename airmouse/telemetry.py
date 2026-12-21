"""Optional, opt-in telemetry: anonymous usage and error reports.

AirMouse makes **no** network calls unless the user turns this on. It is off by
default (`Settings.telemetry is False`) and stays off until the user agrees. When
it is off, every function here is a no-op and nothing leaves the computer.

What it is for: understanding how often AirMouse is used, which modes, on which
operating systems and in which broad regions, and which errors people hit — so
the project can be improved. The region is derived on the **server** from the
request's IP; the client never collects or sends location, and never the IP.

What is **never** sent: camera frames or any image, the contents of the notebook
or widgets, file paths, the account/host name, the mouse position, or anything
that identifies the person. Reports are tied only to a random install id that is
generated locally and means nothing outside this database.

Transport: events are queued and sent from a background daemon thread over HTTPS
with a short timeout. Any failure (no network, server down, endpoint not ready)
is swallowed — telemetry must never slow down or crash the app. The server
(dashboard at ams.veranix.xyz) is out of scope for the client; see docs/TELEMETRY.md
for the payload schema and the endpoint contract.
"""

import json
import os
import platform
import queue
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

from .settings import SETTINGS_DIR
from .version import __version__

# Where reports go. Overridable with the AIRMOUSE_TELEMETRY_URL environment
# variable (set it to "" to force telemetry off regardless of the setting).
# The subdomain/dashboard is created by the project owner; until it answers,
# every send simply fails quietly and the app is unaffected.
DEFAULT_ENDPOINT = "https://ams.veranix.xyz/api/v1/events"

_TIMEOUT = 4            # seconds per HTTPS request
_QUEUE_MAX = 200        # drop events rather than grow memory without bound
_INSTALL_ID_FILE = SETTINGS_DIR / "install_id"


def _endpoint():
    env = os.environ.get("AIRMOUSE_TELEMETRY_URL")
    if env is not None:
        return env.strip()
    return DEFAULT_ENDPOINT


def _install_id():
    """A random id for this installation, stored locally. Not tied to the user."""
    try:
        return _INSTALL_ID_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        new = uuid.uuid4().hex
        try:
            SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
            _INSTALL_ID_FILE.write_text(new, encoding="utf-8")
        except OSError:
            pass
        return new


def scrub_traceback(text, limit=4000):
    """Keep an exception's shape, drop anything private.

    Absolute paths (which contain the account name) are reduced to the file name,
    so "C:\\Users\\Ivan\\AppData\\...\\tracker.py" becomes "tracker.py".
    """
    out = []
    for line in str(text).splitlines():
        stripped = line.strip()
        if stripped.startswith('File "'):
            rest = stripped[len('File "'):]
            path, _, tail = rest.partition('"')
            name = path.replace("\\", "/").rsplit("/", 1)[-1]
            out.append('  File "%s"%s' % (name, tail))
        else:
            out.append(line)
    return "\n".join(out)[:limit]


class _Telemetry:
    def __init__(self):
        self._enabled = False
        self._endpoint = ""
        self._install_id = ""
        self._queue = queue.Queue(maxsize=_QUEUE_MAX)
        self._thread = None
        self._common = {}

    def configure(self, enabled, endpoint=None):
        """Turn telemetry on or off. Off (the default) means nothing is ever sent."""
        self._endpoint = (endpoint if endpoint is not None else _endpoint()) or ""
        self._enabled = bool(enabled) and bool(self._endpoint)
        if not self._enabled:
            return
        self._install_id = _install_id()
        self._common = {
            "install_id": self._install_id,
            "app_version": __version__,
            "os": platform.system().lower(),       # "windows" / "linux"
            "os_release": platform.release(),
            "arch": platform.machine().lower(),     # "amd64" / "x86_64"
            "python": platform.python_version(),
        }
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._worker, name="telemetry", daemon=True)
            self._thread.start()

    @property
    def enabled(self):
        return self._enabled

    def event(self, name, **fields):
        """Queue an event. A no-op when telemetry is off; never raises."""
        if not self._enabled:
            return
        payload = dict(self._common)
        payload["event"] = str(name)
        payload["ts"] = int(time.time())
        payload.update(fields)
        try:
            self._queue.put_nowait(payload)
        except queue.Full:
            pass

    def report_error(self, where, exc_or_text):
        """Queue a scrubbed error report. A no-op when telemetry is off."""
        if not self._enabled:
            return
        if isinstance(exc_or_text, BaseException):
            import traceback
            text = "".join(traceback.format_exception_only(type(exc_or_text), exc_or_text))
            kind = type(exc_or_text).__name__
        else:
            text, kind = str(exc_or_text), ""
        self.event("error", where=str(where), kind=kind, detail=scrub_traceback(text, 500))

    def flush(self, timeout=3):
        """Best-effort: give the worker a moment to send what is queued."""
        if not self._enabled:
            return
        deadline = time.monotonic() + timeout
        while not self._queue.empty() and time.monotonic() < deadline:
            time.sleep(0.05)

    # -- background sender ------------------------------------------------

    def _worker(self):
        while True:
            payload = self._queue.get()
            try:
                self._send(payload)
            except Exception:
                pass          # telemetry failure must never surface to the user
            finally:
                self._queue.task_done()

    def _send(self, payload):
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._endpoint, data=data, method="POST",
            headers={"Content-Type": "application/json",
                     "User-Agent": "AirMouse/%s" % __version__},
        )
        try:
            with urllib.request.urlopen(req, timeout=_TIMEOUT):
                pass
        except (urllib.error.URLError, OSError, ValueError):
            pass              # no network / server not ready: drop it silently


_TELEMETRY = _Telemetry()

# Module-level convenience API.
configure = _TELEMETRY.configure
event = _TELEMETRY.event
report_error = _TELEMETRY.report_error
flush = _TELEMETRY.flush


def is_enabled():
    return _TELEMETRY.enabled


def install_excepthooks():
    """Report uncaught exceptions (main thread and other threads) when telemetry is on."""
    prev = sys.excepthook

    def hook(exc_type, exc, tb):
        try:
            import traceback
            report_error("uncaught", scrub_traceback("".join(
                traceback.format_exception(exc_type, exc, tb))))
            flush(1)
        except Exception:
            pass
        prev(exc_type, exc, tb)

    sys.excepthook = hook

    if hasattr(threading, "excepthook"):
        prev_thread = threading.excepthook

        def thook(args):
            try:
                report_error("thread", args.exc_value or args.exc_type.__name__)
            except Exception:
                pass
            prev_thread(args)

        threading.excepthook = thook
