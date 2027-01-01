"""Live check of the deployed report relay: sends test bug reports and feature requests through it.

Every request the relay accepts becomes a real post in the Discord forum channel, so run this only on purpose and
delete the posts afterwards. Every description starts with "TEST:". The script holds nothing secret: it needs only
the relay's URL.

    py -3 tools/report_relay/check_live.py https://<worker>.<subdomain>.workers.dev/report

It sends, and prints the relay's answer and the time taken for each:
  1. a bug report with no screenshots;
  2. a feature request with 10 screenshots;
  3. a search for the largest screenshot total the post accepts: 10 screenshots of equal size, halving the range
     between --low and --high until it is narrower than --step. A refusal prints the relay's reason, which says
     whether the relay's own FEEDBACK_MAX_IMAGE_BYTES or Discord refused it.
It waits --pause seconds between requests (13 by default) to stay under the relay's limit of 10 reports a minute
from one address, and waits and repeats a request the relay answers with 429 or 503.

The relay posts the screenshots before it reads the zip, so the rest of the upload waits while Discord takes the
post. --zip-bytes adds that many random bytes to every request's zip, to time a request as large as the game's,
whose zip holds a copy of each screenshot. An answer of 200 "post created, bundle not attached" means the post
was made but its zip was not.

Options: --skip-search, --only-search, --low BYTES, --high BYTES, --step BYTES, --pause SECONDS, --zip-bytes BYTES.
"""
import argparse
import http.client
import io
import json
import os
import struct
import sys
import time
import urllib.parse
import zipfile
import zlib

VERSION = "0.0.0-relaycheck"


def make_png(index, size=0):
    """a 320x200 PNG with colour bands and `index` white blocks, padded to `size` bytes when that is larger"""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
    width, height = 320, 200
    base = ((index * 67) % 200 + 30, (index * 131) % 200 + 30, (index * 29) % 200 + 30)
    rows = []
    for y in range(height):
        shade = y * 50 // height
        colour = bytes(max(0, c - shade) for c in base)
        row = bytearray(colour * width)
        if 80 <= y < 120:
            for n in range(index):
                x0 = 10 + n * 30
                row[x0 * 3:(x0 + 20) * 3] = b"\xff" * 60
        rows.append(b"\x00" + bytes(row))
    out = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
    out += chunk(b"IDAT", zlib.compress(b"".join(rows), 9))
    pad = size - len(out) - 12 - 12  # the padding chunk and IEND
    if pad > 0:
        out += chunk(b"pdNg", os.urandom(pad))
    return out + chunk(b"IEND", b"")


def make_zip(filler=0):
    """a small zip, plus a stored member of `filler` random bytes (the game's zip holds copies of the screenshots)"""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("description.txt", "TEST bundle from the relay live check.\n")
        if filler:
            z.writestr("filler.bin", os.urandom(filler), compress_type=zipfile.ZIP_STORED)
    return buf.getvalue()


class Sender:
    def __init__(self, url, pause, zip_filler):
        self.url = urllib.parse.urlsplit(url)
        self.pause = pause
        self.zip_filler = zip_filler
        self.last = 0.0

    def send(self, kind, description, contact, pngs):
        meta = json.dumps({"description": description, "contact": contact,
                           "screens": ["GeoscapeState"] * len(pngs)}, ensure_ascii=False).encode()
        zip_bytes = make_zip(self.zip_filler)
        body = meta + b"".join(pngs) + zip_bytes
        parts = ",".join(["meta:%d" % len(meta)] + ["png:%d" % len(p) for p in pngs] + ["zip:%d" % len(zip_bytes)])
        headers = {"X-Report-Kind": kind, "X-Game-Version": VERSION, "Content-Type": "application/x-oxc-feedback",
                   "X-Report-Parts": parts, "Content-Length": str(len(body)), "User-Agent": "oxc-relay-check"}
        while True:
            wait = self.last + self.pause - time.time()
            if wait > 0:
                time.sleep(wait)
            self.last = time.time()
            t0 = time.time()
            try:
                conn_type = http.client.HTTPSConnection if self.url.scheme == "https" else http.client.HTTPConnection
                conn = conn_type(self.url.netloc, timeout=180)
                conn.request("POST", self.url.path or "/report", body=body, headers=headers)
                resp = conn.getresponse()
                status, text = resp.status, resp.read().decode(errors="replace").strip()
                retry = resp.getheader("Retry-After")
                conn.close()
            except OSError as err:
                status, text, retry = 0, "%s: %s" % (type(err).__name__, err), None
            took = time.time() - t0
            if status in (429, 503) and retry:
                print("    %d %r, waiting %s s and sending again" % (status, text, retry), flush=True)
                time.sleep(float(retry))
                continue
            return status, text, took, len(body)


def report(label, result):
    status, text, took, size = result
    print("%s: status %d %r, %d bytes sent in %.1f s" % (label, status, text, size, took), flush=True)
    return status in (200, 204)


def search(sender, low, high, step):
    """the largest total of 10 equal screenshots that the post accepts, between low and high"""
    def accepted(total):
        pngs = [make_png(i + 1, total // 10) for i in range(10)]
        real = sum(len(p) for p in pngs)
        return report("  search %d bytes of screenshots" % real,
                      sender.send("bug", "TEST: screenshot size search, %d bytes in 10 screenshots" % real, "", pngs))

    if accepted(high):
        print("3. search: accepted at the top of the range, %d bytes" % high, flush=True)
        return
    if not accepted(low):
        print("3. search: refused already at the bottom of the range, %d bytes; run again with a lower --low" % low,
              flush=True)
        return
    while high - low > step:
        mid = (low + high) // 2
        if accepted(mid):
            low = mid
        else:
            high = mid
    print("3. search: largest accepted %d bytes, smallest refused %d bytes" % (low, high), flush=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("url", help="the relay's /report URL")
    ap.add_argument("--skip-search", action="store_true")
    ap.add_argument("--only-search", action="store_true")
    ap.add_argument("--low", type=int, default=10 * 1024 * 1024)
    ap.add_argument("--high", type=int, default=25 * 1024 * 1024)
    ap.add_argument("--step", type=int, default=256 * 1024)
    ap.add_argument("--pause", type=float, default=13.0)
    ap.add_argument("--zip-bytes", type=int, default=0)
    args = ap.parse_args()
    sender = Sender(args.url, args.pause, args.zip_bytes)
    ok = True
    if not args.only_search:
        ok &= report("1. bug, no screenshots", sender.send(
            "bug", "TEST: bug report with no screenshots.\nSecond line, **bold** as typed.", "relay check", []))
        ok &= report("2. feature, 10 screenshots", sender.send(
            "feature", "TEST: feature request with 10 screenshots.\nEach shows its number as white blocks.", "",
            [make_png(i + 1) for i in range(10)]))
    if not args.skip_search:
        search(sender, args.low, args.high, args.step)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
