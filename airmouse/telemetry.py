"""Anonymous reports about how AirMouse works and what goes wrong, for the developer's dashboard.

Off until the user says yes: the first start asks once (app_base.py), «Подробнее» → «Данные»
switches it at any time (advanced.py). docs/TELEMETRY.md lists every field and the server contract.

What can be sent is only what this module builds itself: the program and system versions, the
interface language, the country part of the system locale (ru_RU → RU), the mode and design in
use, session length, frame rate, click counts and errors (type, short message, the file / line /
function of each frame). Paths are cut to file names, the home folder and user name are masked.
Camera frames, screenshots, typed text, files, window titles, the cursor position and the
precise location are never collected here, and _clean() drops any value that is not a short
number, flag or text, so a picture cannot slip in by mistake.

Events wait in memory and are posted in batches from a background thread as JSON over HTTPS.
What could not be sent (no network, server not up yet) is kept in telemetry-queue.json next to
the settings, at most MAX_QUEUE events, and goes with the next start.

Environment:
    AIRMOUSE_TELEMETRY_URL   another address (http only for localhost, for a test server)
    AIRMOUSE_TELEMETRY=0     never send, whatever the setting says (also DO_NOT_TRACK=1)
"""

import json
import os
import platform
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from . import __version__, settings as settings_module

DEFAULT_URL = "https://ams.veranix.xyz/api/v1/events"
SCHEMA = 1
MAX_QUEUE = 200          # events kept on disk while the server cannot be reached
BATCH = 50               # events per request
SEND_DELAY = 5.0         # seconds to gather more events after one arrives
IDLE_FLUSH = 300.0       # send what is waiting at least this often
TIMEOUT = 5.0            # seconds for one request
MAX_TEXT = 300           # characters of any text value
MAX_FRAMES = 25          # traceback frames of an error

ON, OFF, UNASKED = "on", "off", ""


def url():
    return os.environ.get("AIRMOUSE_TELEMETRY_URL") or DEFAULT_URL


def blocked_by_environment():
    if os.environ.get("AIRMOUSE_TELEMETRY", "").strip().lower() in ("0", "off", "false", "no"):
        return True
    return os.environ.get("DO_NOT_TRACK", "").strip() == "1"


def allowed_url(address):
    """HTTPS anywhere; plain HTTP only to this computer (a local test server)."""
    parts = urllib.parse.urlsplit(address)
    if parts.scheme == "https" and parts.hostname:
        return True
    return parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")


def queue_file():
    return Path(settings_module.SETTINGS_DIR) / "telemetry-queue.json"


# -- what is sent ------------------------------------------------------------------------------

def _mask(text):
    """text without the home folder, the user name or long runs of it."""
    text = str(text)
    home = str(Path.home())
    if home and len(home) > 3:
        text = text.replace(home, "~").replace(home.replace("\\", "/"), "~")
    user = os.environ.get("USERNAME") or os.environ.get("USER") or ""
    if len(user) >= 3:
        text = text.replace(user, "<user>")
    return text[:MAX_TEXT]


def _clean(value, depth=0):
    """value if it is safe to send (short text, number, flag, small lists / dicts of those), else None."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return round(value, 3) if value == value and abs(value) != float("inf") else None
    if isinstance(value, str):
        return _mask(value)
    if depth < 3 and isinstance(value, dict):
        out = {}
        for k, v in list(value.items())[:40]:
            v = _clean(v, depth + 1)
            if v is not None:
                out[str(k)[:40]] = v
        return out
    if depth < 3 and isinstance(value, (list, tuple)):
        items = [_clean(v, depth + 1) for v in value[:MAX_FRAMES]]
        return [v for v in items if v is not None]
    return None          # bytes, arrays (camera frames), objects: never


def _frame_file(filename):
    """airmouse/tracker.py for the program's own files, the bare name for everything else."""
    parts = Path(filename).parts
    if "airmouse" in parts:
        return "/".join(parts[len(parts) - 1 - parts[::-1].index("airmouse"):])
    return Path(filename).name


def error_details(exc, where):
    """The fields of an "error" event for an exception: type, short message, frames (file, line, function)."""
    frames = traceback.extract_tb(exc.__traceback__)[-MAX_FRAMES:] if exc.__traceback__ else []
    return {
        "where": where,
        "type": type(exc).__name__,
        "message": str(exc),
        "frames": [{"file": _frame_file(f.filename), "line": f.lineno, "func": f.name} for f in frames],
    }


def _system_locale():
    """The system locale, such as "ru-RU" (Windows: the user's format setting, Linux: LANG)."""
    name = ""
    if sys.platform == "win32":
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(85)
            if ctypes.windll.kernel32.GetUserDefaultLocaleName(buf, 85):
                name = buf.value
        except (AttributeError, OSError):
            pass
    else:
        name = os.environ.get("LC_ALL") or os.environ.get("LC_MESSAGES") or os.environ.get("LANG") or ""
    return name.split(".")[0].split("@")[0].replace("_", "-")[:16]


def _country():
    """The country part of the system locale (ru_RU → "RU"), or "". Not the location of the computer."""
    parts = _system_locale().split("-")
    region = parts[-1] if len(parts) > 1 else ""
    return region.upper() if len(region) == 2 and region.isalpha() else ""


def environment():
    """The same for every event of this start: program, system, language and country."""
    info = {
        "app_version": __version__,
        "build": "frozen" if getattr(sys, "frozen", False) else "source",
        "os": platform.system(),
        "os_release": platform.release(),
        "os_version": platform.version()[:60],
        "arch": platform.machine(),
        "python": platform.python_version(),
        "locale": _system_locale(),
        "country": _country(),
    }
    if sys.platform.startswith("linux"):
        info["session_type"] = os.environ.get("XDG_SESSION_TYPE", "")
        info["desktop"] = os.environ.get("XDG_CURRENT_DESKTOP", "")[:40]
    return info


# -- sending -----------------------------------------------------------------------------------

def _ssl_context():
    import ssl      # here, not at the top: a build without TLS still starts, it just cannot send
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except (ImportError, OSError):
        return ssl.create_default_context()


def post(address, body, timeout=TIMEOUT):
    """POST body (a dict) as JSON. True when the server took it, False to keep it for later,
    None when the server refused it for good (4xx other than 408 / 429: sending again will not help)."""
    data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(address, data=data, method="POST", headers={
        "Content-Type": "application/json", "User-Agent": f"AirMouse/{__version__}"})
    try:
        context = _ssl_context() if address.startswith("https:") else None
        with urllib.request.urlopen(request, timeout=timeout, context=context) as response:
            return 200 <= response.status < 300
    except urllib.error.HTTPError as exc:
        if 400 <= exc.code < 500 and exc.code not in (408, 429):
            return None
        return False
    except (OSError, ValueError, ImportError):
        return False


class Telemetry:
    """Collects events and sends them while the user allows it. Safe to call from any thread."""

    def __init__(self, settings, sender=post, start_thread=True):
        self.settings = settings
        self.sender = sender
        self.session_id = uuid.uuid4().hex
        self.started = time.time()
        self._env = None
        self._events = []
        self._lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._start_thread = start_thread
        if self.enabled:
            self._load_queue()
            self._ensure_thread()

    @property
    def enabled(self):
        return self.settings.telemetry == ON and not blocked_by_environment() and allowed_url(url())

    def set_enabled(self, on):
        """The user's answer. Turning it off forgets the anonymous id and everything not sent yet."""
        self.settings.telemetry = ON if on else OFF
        if on:
            self._install_id()
            self._ensure_thread()
            self.track("telemetry_enabled")
        else:
            self.settings.telemetry_id = ""
            with self._lock:
                self._events.clear()
            try:
                queue_file().unlink()
            except OSError:
                pass

    def _install_id(self):
        """A random id for this installation, so the dashboard can count users. Not tied to the computer."""
        if not self.settings.telemetry_id:
            self.settings.telemetry_id = uuid.uuid4().hex
        return self.settings.telemetry_id

    # -- events --

    def track(self, name, **data):
        if not self.enabled:
            return
        if self._env is None:
            self._env = environment()
        event = {
            "event": str(name)[:40],
            "ts": round(time.time(), 3),
            "uptime": round(time.time() - self.started, 1),
            "data": _clean(data) or {},
        }
        with self._lock:
            self._events.append(event)
            del self._events[:-MAX_QUEUE]
        self._wake.set()

    def report_exception(self, exc, where):
        self.track("error", **error_details(exc, where))

    def report_message(self, message, where):
        """An error that reached the user only as text (the tracker's error line)."""
        self.track("error", where=where, type="message", message=message, frames=[])

    # -- background sending --

    def _ensure_thread(self):
        if self._start_thread and (self._thread is None or not self._thread.is_alive()):
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, name="AirMouseTelemetry", daemon=True)
            self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            self._wake.wait(IDLE_FLUSH)
            if self._stop.is_set():
                break
            self._stop.wait(SEND_DELAY)       # gather what comes right after
            self._wake.clear()
            self.flush()

    def flush(self, timeout=TIMEOUT):
        """Send what is waiting, BATCH at a time. Returns how many events went."""
        sent = 0
        while self.enabled:
            with self._lock:
                batch = self._events[:BATCH]
            if not batch:
                break
            body = {
                "schema": SCHEMA,
                "install_id": self._install_id(),
                "session_id": self.session_id,
                "sent_at": round(time.time(), 3),
                "env": self._env or environment(),
                "context": {"ui_language": self.settings.language, "design": self.settings.design,
                            "mode": self.settings.mode},
                "events": batch,
            }
            result = self.sender(url(), body, timeout)
            if result is False:
                break
            with self._lock:          # taken (True) or refused for good (None): either way not again
                self._events = self._events[len(batch):] if self._events[:len(batch)] == batch else [
                    e for e in self._events if e not in batch]
            if result:
                sent += len(batch)
        return sent

    def close(self, timeout=2.0):
        """At exit: one quick try to send, then keep the rest on disk for the next start."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(timeout)
        if self.enabled:
            self.flush(timeout)
            self._save_queue()

    def _load_queue(self):
        try:
            saved = json.loads(queue_file().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(saved, list):
            with self._lock:
                self._events = [e for e in saved if isinstance(e, dict)][-MAX_QUEUE:] + self._events
        try:
            queue_file().unlink()
        except OSError:
            pass

    def _save_queue(self):
        with self._lock:
            events = self._events[-MAX_QUEUE:]
        path = queue_file()
        try:
            if not events:
                path.unlink(missing_ok=True)
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(events, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, path)
        except OSError:
            pass


# -- one client for the whole program ----------------------------------------------------------

_client = None
_hooks_installed = False


def init(settings):
    """Create the client for this start (called by the window) and catch errors of every thread."""
    global _client
    if _client is None:
        _client = Telemetry(settings)
    else:
        _client.settings = settings
    install_hooks()
    return _client


def client():
    return _client


def track(name, **data):
    if _client is not None:
        _client.track(name, **data)


def report_exception(exc, where):
    """Report exc once, however many hooks see it on its way up."""
    if _client is None or getattr(exc, "_airmouse_reported", False):
        return
    try:
        exc._airmouse_reported = True
    except AttributeError:
        pass
    try:
        _client.report_exception(exc, where)
    except Exception:     # a report must never cause an error of its own
        pass


def report_message(message, where):
    if _client is not None:
        _client.report_message(message, where)


def shutdown(timeout=2.0):
    if _client is not None:
        _client.close(timeout)


def install_hooks():
    """Errors nobody caught, in the main thread and in the others, become reports too."""
    global _hooks_installed
    if _hooks_installed:
        return
    _hooks_installed = True
    previous = sys.excepthook

    def excepthook(exc_type, exc, tb):
        if exc is not None and not issubclass(exc_type, KeyboardInterrupt):
            report_exception(exc, "main")
        previous(exc_type, exc, tb)
    sys.excepthook = excepthook

    previous_thread = threading.excepthook

    def thread_hook(args):
        if args.exc_value is not None and not issubclass(args.exc_type, SystemExit):
            report_exception(args.exc_value, "thread:" + (args.thread.name if args.thread else "?"))
        previous_thread(args)
    threading.excepthook = thread_hook
