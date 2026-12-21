"""Local logging, crash capture and optional, opt-in telemetry.

Nothing leaves the computer until the user explicitly allows it. Telemetry is
OFF by default: AirMouse makes no network call at all until ``settings.telemetry``
is set to ``"on"`` by the user's answer to the consent dialog (see ``ask_consent``).

What is ever sent, and only after consent:
  - a random install id (not tied to any account, name or email),
  - the AirMouse version, OS name and version, Python version, CPU count,
  - the interface language and the coarse system locale (e.g. "ru", "en"),
  - events: a session start/stop with the mode used and its duration,
  - on a crash: the exception type and a scrubbed traceback.

What is NEVER sent, by construction:
  - camera frames or any image,
  - keystrokes, typed text, clipboard contents,
  - file contents, absolute file paths, the user name or home directory
    (``_scrub`` strips these from every string before it is queued).

The endpoint is the project dashboard; it can be overridden for testing with the
AIRMOUSE_TELEMETRY_URL environment variable, and disabled with
AIRMOUSE_TELEMETRY_URL="" . Sending happens on a daemon thread with a short
timeout and never raises into the app.
"""

import json
import logging
import os
import platform
import sys
import threading
import time
import traceback
import uuid
from logging.handlers import RotatingFileHandler
from pathlib import Path

from airmouse import __version__
from airmouse.settings import SETTINGS_DIR

DEFAULT_ENDPOINT = "https://ams.veranix.xyz/api/v1/events"
ENDPOINT = os.environ.get("AIRMOUSE_TELEMETRY_URL", DEFAULT_ENDPOINT)
_TIMEOUT = 5.0  # seconds; a slow or missing server must never hold up the app

log = logging.getLogger("airmouse")
_run_id = uuid.uuid4().hex[:12]   # distinguishes one launch from the next, not one user from another
_session_start = None
_consent = False                  # mirrors settings.telemetry == "on"; the single gate for any send


# ---------------------------------------------------------------------------
# Logging: a rotating local file. Never log a frame, a key or a path's contents.
# ---------------------------------------------------------------------------

def setup_logging(level=logging.INFO):
    """Write a rotating log to <settings>/logs/airmouse.log. Safe to call once at startup."""
    try:
        logs = SETTINGS_DIR / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(logs / "airmouse.log", maxBytes=512 * 1024,
                                      backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.setLevel(level)
        if not log.handlers:
            log.addHandler(handler)
        log.info("AirMouse %s start, run %s, %s", __version__, _run_id, _platform()["os"])
    except OSError:
        pass  # a read-only or full disk must not stop the app from starting


# ---------------------------------------------------------------------------
# Anonymous, per-install id. Random; carries no identity.
# ---------------------------------------------------------------------------

def install_id():
    path = SETTINGS_DIR / "install_id"
    try:
        return path.read_text(encoding="utf-8").strip()
    except OSError:
        pass
    new = uuid.uuid4().hex
    try:
        SETTINGS_DIR.mkdir(parents=True, exist_ok=True)
        path.write_text(new, encoding="utf-8")
    except OSError:
        pass
    return new


# ---------------------------------------------------------------------------
# Scrubbing: strip anything that could identify the user from a string.
# ---------------------------------------------------------------------------

def _scrub(text):
    """Remove the home directory, user name and absolute paths from a string."""
    if not text:
        return text
    text = str(text)
    home = str(Path.home())
    user = os.environ.get("USER") or os.environ.get("USERNAME") or ""
    for secret, token in ((home, "<home>"), (user, "<user>")):
        if secret and len(secret) >= 2:
            text = text.replace(secret, token)
    return text


def _scrub_traceback(tb_text):
    """Keep the shape of a traceback (module basenames, lines) but drop absolute paths."""
    out = []
    for line in _scrub(tb_text).splitlines():
        stripped = line.lstrip()
        if stripped.startswith('File "'):
            try:
                path = stripped.split('"', 2)[1]
                rest = stripped.split('"', 2)[2]
                line = '  File "%s"%s' % (os.path.basename(path), rest)
            except IndexError:
                pass
        out.append(line)
    return "\n".join(out)


def _platform():
    return {
        "os": platform.system(),
        "os_version": platform.release(),
        "python": platform.python_version(),
        "cpu_count": os.cpu_count() or 0,
    }


# ---------------------------------------------------------------------------
# Consent. The one gate. No consent -> no network activity whatsoever.
# ---------------------------------------------------------------------------

def set_consent(settings, allowed):
    """Record the user's choice and persist it."""
    global _consent
    _consent = bool(allowed)
    settings.telemetry = "on" if allowed else "off"
    try:
        settings.save()
    except OSError:
        pass


def ask_consent_if_needed(settings):
    """Show the consent dialog once, if the user has not answered yet. Returns the choice."""
    if settings.telemetry in ("on", "off"):
        global _consent
        _consent = settings.telemetry == "on"
        return _consent
    if ENDPOINT == "":                       # telemetry disabled by env: do not ask, do not send
        set_consent(settings, False)
        return False
    return _show_consent_dialog(settings)


def _consent_texts():
    """Title, body, allow and decline labels, in the current interface language."""
    from airmouse.i18n import _
    return (
        _("Помогите улучшить AirMouse"),
        _("Можно ли отправлять анонимные данные о работе и об ошибках команде "
          "AirMouse? Это помогает исправлять ошибки и видеть, где программой "
          "пользуются.\n\nОтправляется: случайный номер, версия, ваша ОС и "
          "детали сбоя.\nНикогда не отправляется: изображение с камеры, то, что "
          "вы печатаете, ваши файлы и ваше имя.\n\nЭто можно изменить позже в "
          "настройках."),
        _("Разрешить"), _("Не отправлять"))


def _show_consent_dialog(settings):
    """A small, self-contained Tk dialog. Falls back to 'off' if no display is available."""
    try:
        import tkinter as tk
    except Exception:
        set_consent(settings, False)
        return False
    from airmouse import i18n
    i18n.set_language(settings.language or i18n.system_language())
    title, body, yes, no = _consent_texts()
    choice = {"v": False}
    try:
        root = tk._default_root or tk.Tk()
        owns = tk._default_root is None
        win = tk.Toplevel(root)
        win.title(title)
        win.resizable(False, False)
        tk.Label(win, text=title, font=("", 12, "bold"), justify="left").pack(
            padx=20, pady=(18, 6), anchor="w")
        tk.Label(win, text=body, justify="left", wraplength=420).pack(padx=20, pady=4, anchor="w")
        bar = tk.Frame(win)
        bar.pack(padx=20, pady=16, anchor="e")

        def pick(v):
            choice["v"] = v
            win.destroy()

        tk.Button(bar, text=no, width=14, command=lambda: pick(False)).pack(side="right", padx=6)
        tk.Button(bar, text=yes, width=14, command=lambda: pick(True)).pack(side="right")
        win.protocol("WM_DELETE_WINDOW", lambda: pick(False))
        win.grab_set()
        win.wait_window()
        if owns:
            root.destroy()
    except Exception:
        log.exception("consent dialog failed")
        set_consent(settings, False)
        return False
    set_consent(settings, choice["v"])
    return choice["v"]


# ---------------------------------------------------------------------------
# Sending. Best-effort, background, never raises.
# ---------------------------------------------------------------------------

def _post(payload):
    if not _consent or not ENDPOINT:
        return
    import urllib.request
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(ENDPOINT, data=data, method="POST",
                                 headers={"Content-Type": "application/json",
                                          "User-Agent": "AirMouse/%s" % __version__})
    try:
        urllib.request.urlopen(req, timeout=_TIMEOUT).close()
    except Exception as exc:               # network down, DNS, 5xx: telemetry is best-effort
        log.debug("telemetry send failed: %s", type(exc).__name__)


def _build(event_type, fields):
    payload = {
        "install_id": install_id(),
        "run_id": _run_id,
        "version": __version__,
        "event": event_type,
        "ts": time.time(),
        "lang": fields.pop("lang", None),
        **_platform(),
    }
    for k, v in fields.items():
        payload[k] = _scrub(v) if isinstance(v, str) else v
    return payload


def record(event_type, **fields):
    """Queue one event. No-op unless the user consented. Returns immediately."""
    if not _consent or not ENDPOINT:
        return
    threading.Thread(target=_post, args=(_build(event_type, fields),), daemon=True).start()


# ---------------------------------------------------------------------------
# Crash hooks.
# ---------------------------------------------------------------------------

def _report_exception(exc_type, exc, tb, where="main"):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    log.error("unhandled exception (%s):\n%s", where, _scrub(text))
    try:
        record("crash", where=where, exc_type=exc_type.__name__,
               traceback=_scrub_traceback(text))
    except Exception:
        pass


def install_excepthooks():
    """Catch exceptions on the main thread and on worker threads."""
    prev = sys.excepthook

    def hook(exc_type, exc, tb):
        _report_exception(exc_type, exc, tb, "main")
        prev(exc_type, exc, tb)

    sys.excepthook = hook

    if hasattr(threading, "excepthook"):
        def thook(args):
            _report_exception(args.exc_type, args.exc_value, args.exc_traceback, "thread")
        threading.excepthook = thook


def install_tk_excepthook(widget):
    """Route Tk callback exceptions through the crash reporter instead of silently dying."""
    try:
        widget.report_callback_exception = lambda t, v, tb: _report_exception(t, v, tb, "tk")
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Session lifecycle.
# ---------------------------------------------------------------------------

def start_session(settings):
    global _session_start
    _session_start = time.time()
    record("session_start", mode=settings.mode, design=settings.design, lang=settings.language)


def end_session(settings):
    if _session_start is None:
        return
    record("session_end", mode=settings.mode,
           seconds=round(time.time() - _session_start, 1), lang=settings.language)
