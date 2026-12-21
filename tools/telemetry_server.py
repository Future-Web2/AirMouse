"""A small receiver for AirMouse's anonymous reports, to try telemetry before the real server is up,
and a starting point for it (docs/TELEMETRY.md has the contract).

    python tools/telemetry_server.py [--port 8787] [--out telemetry.jsonl]

then start AirMouse with
    AIRMOUSE_TELEMETRY_URL=http://127.0.0.1:8787/api/v1/events python main.py

POST /api/v1/events   a batch: each event is written as one line of --out (with the batch's env)
GET  /api/v1/stats    counts by event, version, OS and country, and the last errors

Only the standard library. The client's IP address is not written anywhere.
"""

import argparse
import json
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MAX_BODY = 512 * 1024
SCHEMA = 1


def valid(body):
    return (isinstance(body, dict) and body.get("schema") == SCHEMA and isinstance(body.get("install_id"), str)
            and isinstance(body.get("events"), list) and isinstance(body.get("env"), dict)
            and all(isinstance(e, dict) and isinstance(e.get("event"), str) for e in body["events"]))


def make_handler(out):
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            if self.path.rstrip("/") != "/api/v1/events":
                return self._reply(404, {"error": "not found"})
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MAX_BODY:
                return self._reply(413, {"error": "too large"})
            try:
                body = json.loads(self.rfile.read(length))
            except ValueError:
                return self._reply(400, {"error": "not json"})
            if not valid(body):
                return self._reply(400, {"error": "bad batch"})
            received = round(time.time(), 3)
            with out.open("a", encoding="utf-8") as f:
                for event in body["events"]:
                    f.write(json.dumps({
                        "received": received, "install_id": body["install_id"], "session_id": body.get("session_id"),
                        "env": body["env"], "context": body.get("context", {}), **event,
                    }, ensure_ascii=False) + "\n")
            self._reply(200, {"accepted": len(body["events"])})

        def do_GET(self):
            if self.path.rstrip("/") != "/api/v1/stats":
                return self._reply(404, {"error": "not found"})
            events, versions, systems, countries, installs, errors = Counter(), Counter(), Counter(), Counter(), set(), []
            if out.exists():
                for line in out.read_text(encoding="utf-8").splitlines():
                    e = json.loads(line)
                    events[e["event"]] += 1
                    versions[e["env"].get("app_version")] += 1
                    systems[f'{e["env"].get("os")} {e["env"].get("os_release")}'] += 1
                    countries[e["env"].get("country") or "?"] += 1
                    installs.add(e["install_id"])
                    if e["event"] == "error":
                        errors.append(e)
            self._reply(200, {"installs": len(installs), "events": events, "versions": versions, "systems": systems,
                              "countries": countries, "last_errors": errors[-20:]})

        def _reply(self, code, data):
            payload = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, fmt, *args):     # no client addresses in the log
            print(time.strftime("%H:%M:%S"), fmt % args)

        def address_string(self):
            return "-"

    return Handler


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--out", type=Path, default=Path("telemetry.jsonl"))
    args = parser.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(args.out))
    print(f"http://127.0.0.1:{args.port}/api/v1/events  →  {args.out}")
    server.serve_forever()


if __name__ == "__main__":
    main()
