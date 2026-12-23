"""A local stand-in for the report relay (tools/report_relay), for tests of the reports the game uploads: desync and crash
reports, bug reports and feature requests.

The game sends a report to OXC_REPORT_URL when it is set (CoopReport.cpp); under the test harness it sends nothing
otherwise, so a test never posts to the real channel. MockRelay listens on 127.0.0.1, records every request
(method, path, headers, body) and answers each with `status` (200 by default; set it to test a failed upload)
after `delay` seconds (0 by default; set it to hold the game's upload open). A request is recorded as soon as its body
has arrived, before the delay. hold() keeps every answer back until release() (60 s at most).

    with MockRelay() as relay:
        os.environ["OXC_REPORT_URL"] = relay.url
        ...spawn the game, raise a report...
        req = relay.wait(1)[0]
        parts = split_feedback(req)   # a bug report or feature request
"""
import http.server
import json
import re
import threading
import time


class MockRelay:
    def __init__(self, status=200, delay=0.0):
        self.status = status
        self.delay = delay
        self._open = threading.Event()
        self._open.set()
        self.requests = []
        self._lock = threading.Lock()
        relay = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                with relay._lock:
                    relay.requests.append({"method": "POST", "path": self.path,
                                           "headers": {k.lower(): v for k, v in self.headers.items()}, "body": body,
                                           "answered": relay.status})
                    status = relay.status
                    delay = relay.delay
                if delay > 0:
                    time.sleep(delay)
                relay._open.wait(60)
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                payload = b'{"ok":true}' if status < 400 else b'{"error":"mock failure"}'
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/report" % self._server.server_address[1]
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._server.shutdown()
        self._server.server_close()

    def hold(self):
        self._open.clear()

    def release(self):
        self._open.set()

    def count(self):
        with self._lock:
            return len(self.requests)

    def wait(self, n, timeout=15.0, poll=0.1):
        """the first n requests once at least n arrived (or what arrived by the timeout)"""
        t0 = time.time()
        while time.time() - t0 < timeout:
            with self._lock:
                if len(self.requests) >= n:
                    return list(self.requests[:n])
            time.sleep(poll)
        with self._lock:
            return list(self.requests)


def split_feedback(req):
    """A recorded bug report or feature request split by its X-Report-Parts header:
    {"sizes": [...], "meta_raw": bytes, "meta": the parsed JSON or None, "pngs": [bytes, ...], "zip": bytes}.
    None when the header is missing, does not parse (meta first, png parts, zip last) or does not add up to the body."""
    body = req.get("body") or b""
    items = (req.get("headers") or {}).get("x-report-parts", "").split(",")
    sizes = []
    for i, item in enumerate(items):
        m = re.match(r"^(meta|png|zip):(\d+)$", item.strip())
        want = "meta" if i == 0 else ("zip" if i == len(items) - 1 else "png")
        if not m or m.group(1) != want or len(items) < 2:
            return None
        sizes.append(int(m.group(2)))
    if sum(sizes) != len(body):
        return None
    parts, at = [], 0
    for n in sizes:
        parts.append(body[at:at + n])
        at += n
    try:
        meta = json.loads(parts[0].decode("utf-8"))
    except ValueError:
        meta = None
    return {"sizes": sizes, "meta_raw": parts[0], "meta": meta, "pngs": parts[1:-1], "zip": parts[-1]}
