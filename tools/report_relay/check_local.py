"""Local check of the report relay (src/index.js): runs it under `wrangler dev` against a mock Discord.

Nothing leaves this machine. The script starts a mock Discord on 127.0.0.1, then starts the relay with
`npx --offline wrangler@4.173.1 dev` (from the npm cache; --offline makes npx fail rather than download) and points
every webhook secret at the mock with `--var`, which overrides anything in a .dev.vars file. It sends reports of every
kind, checks what the relay answers and what reached the mock, prints one PASS or FAIL line per row and stops wrangler.

    py -3 tools/report_relay/check_local.py

Exit status 0 when every row passes, 1 otherwise.
"""
import http.client
import http.server
import io
import json
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import zipfile
import zlib

RELAY_DIR = os.path.dirname(os.path.abspath(__file__))
WRANGLER = "wrangler@4.173.1"
VERSION = "2.0.290.0-nightly"
FEATURE_TAG = "1300000000000000001"
OLD_HOOK = "/api/webhooks/1/old-channel"
FEEDBACK_HOOK = "/api/webhooks/2/feedback-forum"
# Smaller limits than the deployed ones, so the size rows send little data.
LOCAL_MAX_IMAGE_BYTES = 3000000
LOCAL_MAX_UPLOAD_BYTES = 2000000


# ---------------------------------------------------------------- mock Discord

def parse_multipart(body, boundary):
    """the parts of a multipart/form-data body, checking the framing strictly"""
    delim = b"--" + boundary.encode()
    end = b"\r\n" + delim + b"--\r\n"
    if not body.startswith(delim + b"\r\n") or not body.endswith(end):
        raise ValueError("multipart framing broken")
    parts = []
    for raw in body[len(delim) + 2:len(body) - len(end)].split(b"\r\n" + delim + b"\r\n"):
        head, sep, data = raw.partition(b"\r\n\r\n")
        if not sep:
            raise ValueError("part without a header block")
        headers = {}
        for line in head.decode().split("\r\n"):
            k, _, v = line.partition(":")
            headers[k.strip().lower()] = v.strip()
        disp = headers.get("content-disposition", "")
        name = re.search(r'name="([^"]*)"', disp)
        filename = re.search(r'filename="([^"]*)"', disp)
        parts.append({"name": name.group(1) if name else None, "filename": filename.group(1) if filename else None,
                      "type": headers.get("content-type"), "data": data})
    return parts


class MockDiscord:
    """Answers Discord webhook calls like Discord does, records each one, and can be told to fail some."""

    def __init__(self):
        self.requests = []
        self.refuse_tags = False    # a message that carries applied_tags gets 400 code 10087
        self.fail_bundle = False    # a thread message with a file gets 500
        self._lock = threading.Lock()
        self._next_id = 1400000000000000000
        mock = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                status, answer = mock._answer(self.path, dict(self.headers.items()), body)
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()

    def reset(self):
        with self._lock:
            self.requests = []
        self.refuse_tags = False
        self.fail_bundle = False

    def taken(self):
        with self._lock:
            return list(self.requests)

    def _answer(self, path, headers, body):
        url = urllib.parse.urlsplit(path)
        query = dict(urllib.parse.parse_qsl(url.query))
        ctype = headers.get("Content-Type", "")
        rec = {"path": url.path, "query": query, "ctype": ctype, "length": headers.get("Content-Length"),
               "body": body, "payload": None, "files": [], "error": None}
        try:
            if ctype.startswith("multipart/form-data"):
                boundary = ctype.split("boundary=", 1)[1]
                parts = parse_multipart(body, boundary)
                if parts[0]["name"] != "payload_json":
                    raise ValueError("first part is not payload_json")
                rec["payload"] = json.loads(parts[0]["data"])
                rec["files"] = parts[1:]
            elif ctype.startswith("application/json"):
                rec["payload"] = json.loads(body)
            else:
                raise ValueError("unexpected content type " + ctype)
        except (ValueError, IndexError, json.JSONDecodeError) as err:
            rec["error"] = str(err)
        with self._lock:
            self.requests.append(rec)
            self._next_id += 1
            msg_id = str(self._next_id)
            if rec["error"]:
                status, answer = 400, {"message": "Cannot parse: " + rec["error"], "code": 50109}
            elif self.refuse_tags and rec["payload"].get("applied_tags"):
                status, answer = 400, {"message": "Unknown Tag", "code": 10087}
            elif self.fail_bundle and "thread_id" in query and rec["files"]:
                status, answer = 500, {"message": "mock failure", "code": 0}
            elif "thread_id" in query:
                status, answer = 200, {"id": msg_id, "channel_id": query["thread_id"]}
            elif rec["payload"].get("thread_name"):
                self._next_id += 1
                status, answer = 200, {"id": msg_id, "channel_id": str(self._next_id)}
            else:
                status, answer = 200, {"id": msg_id, "channel_id": "1000"}
        rec["status"] = status
        rec["answer"] = answer
        return status, answer


# ---------------------------------------------------------------- wrangler dev

class Relay:
    """The relay under `wrangler dev`, with its secrets and vars given on the command line."""

    def __init__(self, variables, log_dir, label):
        self.port = free_port()
        self.log_path = os.path.join(log_dir, "wrangler-%s.log" % label)
        npx = shutil.which("npx.cmd" if os.name == "nt" else "npx") or "npx"
        cmd = [npx, "--offline", WRANGLER, "dev", "--ip", "127.0.0.1", "--port", str(self.port),
               "--inspector-port", str(free_port()), "--show-interactive-dev-session=false"]
        for key, value in variables.items():
            cmd += ["--var", "%s:%s" % (key, value)]
        env = dict(os.environ, WRANGLER_SEND_METRICS="false", WRANGLER_HIDE_BANNER="true")
        self._log = open(self.log_path, "wb")
        self.proc = subprocess.Popen(cmd, cwd=RELAY_DIR, env=env, stdout=self._log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=(os.name != "nt"))
        deadline = time.time() + 120
        while time.time() < deadline:
            if self.proc.poll() is not None:
                break
            try:
                conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=2)
                conn.request("GET", "/")
                conn.getresponse().read()
                conn.close()
                return
            except OSError:
                time.sleep(0.5)
        self.stop()
        with open(self.log_path, "rb") as f:
            tail = f.read()[-2000:].decode(errors="replace")
        raise RuntimeError("wrangler dev did not start; log %s:\n%s" % (self.log_path, tail))

    def stop(self):
        if self.proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
            else:
                os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(timeout=30)
        self._log.close()

    def post(self, body, headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        headers = dict(headers)
        headers.setdefault("Content-Length", str(len(body)))
        headers["CF-Connecting-IP"] = next_ip()  # one rate-limit bucket per request
        conn.request("POST", "/report", body=body, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode(errors="replace").strip()
        conn.close()
        return resp.status, text


def free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


_ip = [0]


def next_ip():
    _ip[0] += 1
    return "10.77.%d.%d" % (_ip[0] // 250, _ip[0] % 250 + 1)


# ---------------------------------------------------------------- report builders

def make_png(width, height, rgb, pad=0):
    """a valid RGB PNG filled with one colour, plus `pad` bytes of a private ancillary chunk"""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    row = b"\x00" + bytes(rgb) * width
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    out += chunk(b"IDAT", zlib.compress(row * height))
    if pad:
        out += chunk(b"pdNg", os.urandom(pad))
    return out + chunk(b"IEND", b"")


def make_zip(text):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("description.txt", text)
    return buf.getvalue()


def shots(n, pad=0):
    return [make_png(32 + i, 20 + i, ((i * 37) % 256, (i * 91) % 256, (i * 53) % 256), pad) for i in range(n)]


def feedback(kind, description, contact="", pngs=(), zip_bytes=None, meta=None, parts=None, ctype=None):
    """the body and headers of a bug report or feature request in the game's format"""
    if meta is None:  # raw UTF-8, not \u escapes: 4000 emoji take 16000 bytes, under the 32 KiB cap
        meta = json.dumps({"description": description, "contact": contact,
                           "screens": ["GeoscapeState"] * len(pngs)}, ensure_ascii=False).encode()
    if zip_bytes is None:
        zip_bytes = make_zip("%s\n%s" % (kind, description))
    body = meta + b"".join(pngs) + zip_bytes
    if parts is None:
        parts = ",".join(["meta:%d" % len(meta)] + ["png:%d" % len(p) for p in pngs] + ["zip:%d" % len(zip_bytes)])
    headers = {"X-Report-Kind": kind, "X-Game-Version": VERSION,
               "Content-Type": ctype or "application/x-oxc-feedback"}
    if parts is not False:
        headers["X-Report-Parts"] = parts
    return body, headers, zip_bytes


def old_report(kind, data, ctype, report_id=None):
    headers = {"X-Report-Kind": kind, "X-Game-Version": VERSION, "Content-Type": ctype}
    if report_id:
        headers["X-Report-Id"] = report_id
    return data, headers


# ---------------------------------------------------------------- checks

class Fail(Exception):
    pass


def expect(cond, what):
    if not cond:
        raise Fail(what)


def expect_eq(got, want, what):
    if got != want:
        raise Fail("%s: got %r, want %r" % (what, short(got), short(want)))


def short(v):
    if isinstance(v, (bytes, str)) and len(v) > 160:
        return v[:160] + (b"..." if isinstance(v, bytes) else "...")
    return v


def check_post(rec, thread_name, description, contact_field, pngs, tag):
    """message 1: the forum post with its embed and screenshots"""
    expect(rec["error"] is None, "message 1 unreadable: %s" % rec["error"])
    expect_eq(rec["path"], FEEDBACK_HOOK, "message 1 webhook")
    expect_eq(rec["query"], {"wait": "true"}, "message 1 query")
    p = rec["payload"]
    expect_eq(p.get("thread_name"), thread_name, "thread name")
    if tag:
        expect_eq(p.get("applied_tags"), [tag], "applied_tags")
    else:
        expect("applied_tags" not in p, "applied_tags sent without a tag secret: %r" % p.get("applied_tags"))
    expect_eq(p.get("allowed_mentions"), {"parse": []}, "allowed_mentions")
    expect_eq(len(p.get("embeds", [])), 1, "embed count")
    embed = p["embeds"][0]
    expect_eq(embed.get("description"), description, "embed description")
    expect_eq(embed.get("fields"), [{"name": "Contact", "value": contact_field},
                                    {"name": "Game version", "value": VERSION}], "embed fields")
    expect(isinstance(embed.get("color"), int), "embed colour missing")
    names = ["screen-%02d.png" % (i + 1) for i in range(len(pngs))]
    expect_eq(p.get("attachments"), [{"id": i, "filename": n} for i, n in enumerate(names)], "attachments")
    expect_eq([f["name"] for f in rec["files"]], ["files[%d]" % i for i in range(len(pngs))], "file part names")
    expect_eq([f["filename"] for f in rec["files"]], names, "file names")
    expect_eq([f["type"] for f in rec["files"]], ["image/png"] * len(pngs), "file types")
    for i, f in enumerate(rec["files"]):
        expect(f["data"] == pngs[i], "screenshot %d bytes differ" % (i + 1))


def check_bundle(rec, thread_id, kind, zip_bytes):
    """message 2: the report zip in the post's thread"""
    expect(rec["error"] is None, "message 2 unreadable: %s" % rec["error"])
    expect_eq(rec["path"], FEEDBACK_HOOK, "message 2 webhook")
    expect_eq(rec["query"], {"wait": "true", "thread_id": thread_id}, "message 2 query")
    p = rec["payload"]
    expect_eq(p.get("content"), "Report bundle", "message 2 content")
    expect_eq(p.get("allowed_mentions"), {"parse": []}, "message 2 allowed_mentions")
    expect_eq(len(rec["files"]), 1, "message 2 file count")
    f = rec["files"][0]
    expect(re.fullmatch(r"%s-%s-\d{8}T\d{6}Z\.zip" % (kind, re.escape(VERSION)), f["filename"] or ""),
           "zip name %r" % f["filename"])
    expect_eq(p.get("attachments"), [{"id": 0, "filename": f["filename"]}], "message 2 attachments")
    expect_eq((f["name"], f["type"]), ("files[0]", "application/zip"), "zip part")
    expect(f["data"] == zip_bytes, "zip bytes differ")


def send_full(relay, mock, kind, description, contact="", pngs=(), thread_name=None, contact_field=None, tag=None):
    """send one report that must be posted whole, and check both messages"""
    mock.reset()
    body, headers, zip_bytes = feedback(kind, description, contact, pngs)
    status, text = relay.post(body, headers)
    expect_eq(status, 204, "relay status (answer %r)" % text)
    reqs = mock.taken()
    expect_eq(len(reqs), 2, "requests to Discord")
    check_post(reqs[0], thread_name, description, contact_field or contact or "none given", list(pngs), tag)
    check_bundle(reqs[1], reqs[0]["answer"]["channel_id"], kind, zip_bytes)
    return reqs


def refused(relay, mock, body, headers, status, what):
    mock.reset()
    got, text = relay.post(body, headers)
    expect_eq(got, status, "%s: relay status (answer %r)" % (what, text))
    expect_eq(len(mock.taken()), 0, "%s: requests to Discord" % what)
    return text


def main_framing(body, ctype, report_id):
    """today's desync message, rebuilt from the bytes the relay writes, with the boundary and time replaced"""
    filename = "desync-%s-TIMESTAMP-%s.zip" % (VERSION, report_id)
    payload = json.dumps({"content": "**Desync report** from version `%s`, desync id `%s`" % (VERSION, report_id),
                          "allowed_mentions": {"parse": []}, "attachments": [{"id": 0, "filename": filename}]},
                         separators=(",", ":"))
    b = "BOUNDARY"
    head = ("--%s\r\nContent-Disposition: form-data; name=\"payload_json\"\r\nContent-Type: application/json\r\n\r\n"
            "%s\r\n--%s\r\nContent-Disposition: form-data; name=\"files[0]\"; filename=\"%s\"\r\n"
            "Content-Type: %s\r\n\r\n") % (b, payload, b, filename, ctype)
    return head.encode() + body + ("\r\n--%s--\r\n" % b).encode()


def row1(relay, mock):
    """desync zip: one request to the old webhook, framing identical to today's"""
    mock.reset()
    data = make_zip("desync bundle")
    report_id = "0123abcd4567ef89"
    status, text = relay.post(*old_report("desync", data, "application/zip", report_id))
    expect_eq(status, 204, "relay status (answer %r)" % text)
    reqs = mock.taken()
    expect_eq(len(reqs), 1, "requests to Discord")
    rec = reqs[0]
    expect_eq((rec["path"], rec["query"]), (OLD_HOOK, {"wait": "true"}), "webhook")
    boundary = rec["ctype"].split("boundary=", 1)[1]
    expect(re.fullmatch(r"oxcrelay[0-9a-f]{32}", boundary), "boundary %r" % boundary)
    expect_eq(rec["length"], str(len(rec["body"])), "Content-Length")
    got = re.sub(rb"\d{8}T\d{6}Z", b"TIMESTAMP", rec["body"].replace(boundary.encode(), b"BOUNDARY"))
    want = main_framing(data, "application/zip", report_id)
    expect(got == want, "framing differs:\n got  %r\n want %r" % (got[:400], want[:400]))


def row2(relay, mock):
    """bug with no screenshots: post without files or tag, zip in the thread"""
    send_full(relay, mock, "bug", "TEST bug: the base screen froze\nafter I clicked twice.\n\nSteps: open a base.",
              "player#1234", (), thread_name="Bug: TEST bug: the base screen froze")


def row3(relay, mock):
    """feature with 10 screenshots: files in order, thread name, embed, fields, tag, mentions off, zip in thread"""
    description = "  \nTEST feature: let me rename bases\nfrom the geoscape.\n**Bold** stays as typed."
    send_full(relay, mock, "feature", description, "", shots(10),
              thread_name="Feature: TEST feature: let me rename bases", contact_field="none given", tag=FEATURE_TAG)


def row4(relay, mock):
    """11 screenshots refused"""
    body, headers, _ = feedback("bug", "TEST eleven shots", "", shots(11))
    refused(relay, mock, body, headers, 400, "11 png")


def row5(relay, mock):
    """part sizes that do not add up to Content-Length refused"""
    pngs = shots(2)
    body, headers, z = feedback("bug", "TEST sizes", "", pngs)
    meta_len = len(body) - len(z) - sum(len(p) for p in pngs)
    over = "meta:%d,png:%d,png:%d,zip:%d" % (meta_len, len(pngs[0]), len(pngs[1]), len(z) + 1)
    under = "meta:%d,png:%d,png:%d,zip:%d" % (meta_len, len(pngs[0]), len(pngs[1]) - 1, len(z))
    refused(relay, mock, body, dict(headers, **{"X-Report-Parts": over}), 400, "sum one over")
    refused(relay, mock, body, dict(headers, **{"X-Report-Parts": under}), 400, "sum one under")


def row6(relay, mock):
    """blank description refused"""
    for text in ("", "  \n \t\r\n ", "\n\n"):
        body, headers, _ = feedback("bug", text, "me", shots(1))
        refused(relay, mock, body, headers, 400, "description %r" % text)


def row7(relay, mock):
    """message 2 failing: 200 with the text, and a note attempt in the thread"""
    mock.reset()
    mock.fail_bundle = True
    body, headers, _ = feedback("bug", "TEST bundle failure", "", shots(2))
    status, text = relay.post(body, headers)
    expect_eq((status, text), (200, "post created, bundle not attached"), "relay answer")
    reqs = mock.taken()
    expect_eq(len(reqs), 3, "requests to Discord (post, bundle, note)")
    thread = reqs[0]["answer"]["channel_id"]
    expect_eq((reqs[0]["status"], reqs[1]["status"]), (200, 500), "post and bundle answers")
    expect_eq(reqs[1]["query"], {"wait": "true", "thread_id": thread}, "bundle query")
    note = reqs[2]
    expect_eq(note["query"], {"wait": "true", "thread_id": thread}, "note query")
    expect(not note["files"] and note["payload"] and note["payload"].get("content"), "note has no text or has a file")
    expect_eq(note["payload"].get("allowed_mentions"), {"parse": []}, "note allowed_mentions")


def row8(relay, mock):
    """a tag refusal (400 code 10087) posts again without tags"""
    mock.reset()
    mock.refuse_tags = True
    pngs = shots(3)
    body, headers, z = feedback("feature", "TEST tag refused", "x", pngs)
    status, text = relay.post(body, headers)
    expect_eq(status, 204, "relay status (answer %r)" % text)
    reqs = mock.taken()
    expect_eq(len(reqs), 3, "requests to Discord (post with tag, post without, bundle)")
    expect_eq((reqs[0]["status"], reqs[0]["payload"].get("applied_tags")), (400, [FEATURE_TAG]), "first post")
    check_post(reqs[1], "Feature: TEST tag refused", "TEST tag refused", "x", pngs, None)
    check_bundle(reqs[2], reqs[1]["answer"]["channel_id"], "feature", z)


def row9(relay_no_feedback, mock):
    """feedback secret missing: 503 for the new kinds, desync still posted"""
    body, headers, _ = feedback("feature", "TEST no secret", "", shots(1))
    refused(relay_no_feedback, mock, body, headers, 503, "feature without its secret")
    body, headers, _ = feedback("bug", "TEST no secret", "", ())
    refused(relay_no_feedback, mock, body, headers, 503, "bug without its secret")
    mock.reset()
    status, text = relay_no_feedback.post(*old_report("desync", make_zip("d"), "application/zip"))
    expect_eq(status, 204, "desync status (answer %r)" % text)
    reqs = mock.taken()
    expect_eq([r["path"] for r in reqs], [OLD_HOOK], "desync webhook")


def row10(relay, mock):
    """thread names: blank first lines, control characters, 100-character cut, no usable line"""
    send_full(relay, mock, "bug", "\n   \n\tFirst real line\nsecond line", "", (), thread_name="Bug: First real line")
    send_full(relay, mock, "bug", "Crash\x07 on\x1b load\x7f!\nmore", "", (), thread_name="Bug: Crash on load!")
    send_full(relay, mock, "feature", "A" * 300, "", (), thread_name="Feature: " + "A" * 91, tag=FEATURE_TAG)
    bugs = "\U0001F41B" * 150
    reqs = send_full(relay, mock, "bug", bugs, "", (), thread_name="Bug: " + "\U0001F41B" * 95)
    expect_eq(len(reqs[0]["payload"]["thread_name"]), 100, "thread name code points")
    send_full(relay, mock, "bug", "\x07\x08\n\x1b", "", (), thread_name="Bug report")
    send_full(relay, mock, "feature", "\x07", "", (), thread_name="Feature request", tag=FEATURE_TAG)


def row11(relay, mock):
    """kind bug with a zip, the old form, is refused; content types stay per kind"""
    refused(relay, mock, *old_report("bug", make_zip("old bug"), "application/zip"), 415, "bug with a zip")
    refused(relay, mock, *old_report("feature", make_zip("zip"), "application/zip"), 415, "feature with a zip")
    body, headers, _ = feedback("desync", "x", "", ())
    refused(relay, mock, body, headers, 415, "desync in the feedback format")


def row12(relay, mock):
    """limits: 4000 and 100 code points, meta 32 KiB, image total, zip size"""
    send_full(relay, mock, "bug", "\U0001F41B" * 4000, "\u00e9" * 100, (),
              thread_name="Bug: " + "\U0001F41B" * 95)
    body, headers, _ = feedback("bug", "\U0001F41B" * 4001, "", ())
    refused(relay, mock, body, headers, 400, "description 4001 code points")
    body, headers, _ = feedback("bug", "ok", "\u00e9" * 101, ())
    refused(relay, mock, body, headers, 400, "contact 101 code points")
    meta = json.dumps({"description": "ok", "contact": "", "screens": ["x" * 33000]}).encode()
    body, headers, _ = feedback("bug", None, meta=meta)
    refused(relay, mock, body, headers, 413, "meta over 32 KiB")
    pngs = shots(10, pad=LOCAL_MAX_IMAGE_BYTES // 10)
    body, headers, _ = feedback("bug", "TEST big images", "", pngs)
    refused(relay, mock, body, headers, 413, "images over the limit")
    body, headers, _ = feedback("bug", "TEST big zip", "", (), zip_bytes=os.urandom(LOCAL_MAX_UPLOAD_BYTES + 1))
    refused(relay, mock, body, headers, 413, "zip over the limit")


def row13(relay, mock):
    """malformed parts header or meta refused"""
    body, headers, z = feedback("bug", "TEST parts", "", shots(1))
    n = len(body)
    for parts in (False, "", "png:%d,meta:1,zip:1" % (n - 2), "meta:%d,png:1" % (n - 1), "meta:1,png:x,zip:%d" % n,
                  "meta:1,png:-1,zip:%d" % n, "meta:1,zip:1,zip:%d" % (n - 2), "meta:%d,zip:0" % n,
                  "meta:0,zip:%d" % n, "meta:1,png:1,zip:%d junk" % (n - 2)):
        refused(relay, mock, body, dict(headers, **{"X-Report-Parts": parts}) if parts is not False else
                {k: v for k, v in headers.items() if k != "X-Report-Parts"}, 400, "parts %r" % parts)
    for meta in (b"not json", b"[1,2]", b'{"contact":"x"}', b'{"description":5}', b'{"description":"a","contact":7}',
                 b'{"description":"\xff"}'):
        body, headers, _ = feedback("bug", None, meta=meta)
        refused(relay, mock, body, headers, 400, "meta %r" % meta)


ROWS = [row1, row2, row3, row4, row5, row6, row7, row8, None, row10, row11, row12, row13]


def run_row(n, fn, *args):
    title = fn.__doc__.strip()
    try:
        fn(*args)
        print("ROW %d PASS %s" % (n, title), flush=True)
        return True
    except Fail as err:
        print("ROW %d FAIL %s: %s" % (n, title, err), flush=True)
    except Exception as err:  # a crash in one row must not stop the others
        print("ROW %d FAIL %s: %s: %s" % (n, title, type(err).__name__, err), flush=True)
    return False


def main():
    log_dir = tempfile.mkdtemp(prefix="relay-check-")
    print("wrangler logs in %s" % log_dir, flush=True)
    mock = MockDiscord()
    common = {
        "DISCORD_WEBHOOK_URL": mock.base + OLD_HOOK,
        "FEEDBACK_TAG_BUG": "",
        "FEEDBACK_TAG_FEATURE": FEATURE_TAG,
        "FEEDBACK_MAX_IMAGE_BYTES": str(LOCAL_MAX_IMAGE_BYTES),
        "MAX_UPLOAD_BYTES": str(LOCAL_MAX_UPLOAD_BYTES),
    }
    results = []
    try:
        relay = Relay(dict(common, DISCORD_FEEDBACK_WEBHOOK_URL=mock.base + FEEDBACK_HOOK), log_dir, "main")
        try:
            for n, fn in enumerate(ROWS, 1):
                if fn:
                    results.append(run_row(n, fn, relay, mock))
        finally:
            relay.stop()
        relay = Relay(dict(common, DISCORD_FEEDBACK_WEBHOOK_URL=""), log_dir, "no-feedback-secret")
        try:
            results.append(run_row(9, row9, relay, mock))
        finally:
            relay.stop()
    finally:
        mock.close()
    failed = results.count(False)
    print("check_local: %d rows passed, %d failed" % (results.count(True), failed), flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
