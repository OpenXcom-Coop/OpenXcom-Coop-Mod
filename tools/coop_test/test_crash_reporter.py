"""test_crash_reporter.py: the next-launch crash report (issue #253). After a crash the next launch writes the report
zip into <user>/crash-reports at once and then does what the player's setting (options.cfg coopAutoReport) says: Ask
every time (the default) opens the report window over the main menu, Always send uploads the zip to the report relay
and shows the corner notice, Never send only shows the notice ("Crash detected"), whose click opens the same window.
Both crash sources: the marker <user>/crash-pending.json and an unseen crash dump in harness.CRASH_DIR (the lane folder
the game reads through OXC_CRASHLOG_DIR; the row's ledger marks every dump already there seen; the row deletes its own
pair whatever its verdict). Uploads go to report_relay_mock.MockRelay (OXC_REPORT_URL), never the real relay.
One game at a time, GameClient(name, None, d) (no lobby key); user folder crash_reporter_<row> made ONCE per row (a
relaunch reuses it). Rows and their cells:
  NO_CRASH       nothing planted:                 NO_CRASH-menu, -ledger, -crash
  MARKER_ASK     marker, Ask, DON'T SEND, relaunch: MARKER_ASK-window, -zip, -marker, -dont, -again, -crash
  MARKER_ALWAYS  marker, Always, relay 200:       MARKER_ALWAYS-menu, -upload, -notice, -crash
  DUMP_NEVER     dump, Never, notice click, SEND ONCE, relaunch:
                                                  DUMP_NEVER-menu, -zip, -seen, -notice, -window, -send_once, -again, -crash
  DUMP_FAILED    dump, Always, relay 500:         DUMP_FAILED-notice, -crash
  SAME_SECOND    two dumps of one second, Never, relaunch: SAME_SECOND-zips, -crash
Every click waits for its TextButton visible and NOT hidden (`ready`: a click during the popup is dropped). A cell after
a row's -window cell is judged only when that cell passed, else it FAILs "no window" (its actions are not run). A boot
not settled on MainMenuState or the report window within 60 s is a setup failure of its row: ONE CAPTURE line, every
cell not yet judged FAILs "boot".
<row>-crash: no new crash_* in harness.CRASH_DIR since the row began but the row's own pair, and every game of the row
exited 0.
Per row: ONE EVIDENCE line, one PASS/FAIL line per cell, the row verdict. Polls 0.25 s, waits bounded.
One run, in the foreground, no skip path; exit 0 iff every cell passes, else 2.
"""
import ctypes
import glob
import json
import os
import re
import sys
import time
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402

POLL, W_BOOT, W_SETTLE, W_READY, W_LEAVE, W_ZIP, W_NOTICE = 0.25, 60.0, 60.0, 10.0, 10.0, 10.0, 15.0
WINDOW, MENU = "CoopReportState", "MainMenuState"
TITLE = "CRASH DETECTED"                                    # STR_COOP_REPORT_TITLE_CRASH (US = GB)
STATUS = "OpenXcom crashed the last time it ran."           # STR_COOP_REPORT_STATUS_CRASH
CONTENTS = "A report holds the game version, mod list"      # STR_COOP_REPORT_CONTENTS_CRASH, its start
SEND_QUESTION = "Send a report to the developers?"          # STR_COOP_REPORT_SEND_QUESTION
NOT_SENT = "The report was saved on this computer and was not sent."  # STR_COOP_REPORT_NOT_SENT
ASK_BUTTONS = ["ASK EVERY TIME", "ALWAYS SEND", "NEVER SEND", "SEND ONCE", "DON'T SEND", "OPEN FOLDER", "REPORT ON GITHUB"]
ANSWERED_BUTTONS = ["ASK EVERY TIME", "ALWAYS SEND", "NEVER SEND", "SEND ONCE", "OK", "OPEN FOLDER", "REPORT ON GITHUB"]
NOTICE_SENT = "Crash automatically reported to developers"  # STR_COOP_REPORT_NOTICE_CRASH_SENT
NOTICE_SENT_ONCE = "Crash report sent to developers"        # STR_COOP_REPORT_NOTICE_CRASH_SENT_ONCE
NOTICE_CRASH = "Crash detected"                             # STR_COOP_REPORT_NOTICE_CRASH
NOTICE_FAILED = "Auto-report failed. Please report it manually."  # STR_COOP_REPORT_NOTICE_FAILED
NOTICE_CLICK = "Click for details"                          # STR_COOP_REPORT_NOTICE_CLICK
NEXT_LAUNCH_LINE = "previous crash detected"                # the next launch's own log line (never in the crashed log)
ISSUE_URL = "https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues/new?title=%5Bcoop%20crash%5D"
MARKER_TS, MARKER_EXC = "15-08-2026_10-00-00", "0xC0000005"
DUMP_BYTES = b"FAKE-MINIDUMP-CONTENT-FOR-CRASH-REPORT-TEST\n" * 32
LOG_TAGS = ("[coop-ui]", "[COOP]")


class BootMiss(Exception):
    """a boot did not settle on MainMenuState or the prompt: setup failure of the row"""


def short(e, n=300):
    return ("%s: %s" % (type(e).__name__, e))[:n]


def js(v):
    return json.dumps(v, sort_keys=True, default=str)


def q(g, obj):
    try:
        return g.cmd(obj)
    except Exception as e:  # a dead or gone game is a value
        return {"error": short(e, 200)}


def bare(name):
    return (name or "").replace("class OpenXcom::", "")


def stack(g):
    return [bare(s) for s in q(g, {"cmd": "get_state"}).get("states", [])]


def lw(g):
    r = q(g, {"cmd": "list_widgets"})
    return bare(r.get("state")) if r.get("ok") else "error: %s" % r.get("error"), r.get("widgets") or []


def captions(widgets):
    return [[bare(w.get("type")), w.get("text"), w.get("visible"), w.get("hidden"), w.get("interactive")]
            for w in widgets if "text" in w]


def cpu_now():
    from ctypes import wintypes
    ft = [wintypes.FILETIME() for _ in range(3)]
    ctypes.windll.kernel32.GetSystemTimes(*[ctypes.byref(f) for f in ft])
    return [(f.dwHighDateTime << 32) | f.dwLowDateTime for f in ft]


def cpu_pct(a, b):
    idle, total = b[0] - a[0], (b[1] - a[1]) + (b[2] - a[2])
    return round(100.0 * (total - idle) / total, 1) if total > 0 else None


def npath(p):
    return os.path.normcase(os.path.abspath(p)) if p else None


def read_bytes(p):
    try:
        with open(p, "rb") as f:
            return f.read()
    except OSError:
        return None


def listing(d):
    out = []
    for root, _dirs, files in os.walk(d):
        out += [os.path.relpath(os.path.join(root, n), d).replace("\\", "/") for n in files]
    return sorted(out)


def log_lines(d, tags=LOG_TAGS, n=None):
    p = os.path.join(d, "openxcom.log")
    if not os.path.exists(p):
        return []
    with open(p, encoding="utf-8", errors="replace") as f:
        lines = [ln.rstrip("\n").split("\t")[-1][:200] for ln in f if tags is None or any(t in ln for t in tags)]
    return lines[-n:] if n else lines


def crash_names():
    d = harness.CRASH_DIR
    return set(n for n in os.listdir(d) if n.startswith("crash_")) if os.path.isdir(d) else set()


def zips(d):
    return sorted(glob.glob(os.path.join(d, "crash-reports", "crash-*.zip")))


def zip_read(p):
    z = {"path": p}
    try:
        with zipfile.ZipFile(p) as zf:
            z["members"] = sorted(zf.namelist())
            for m in ("crash.dmp", "crash-log.txt"):
                if m in z["members"]:
                    z[m] = zf.read(m)
            if "crash-info.json" in z["members"]:
                z["info"] = json.loads(zf.read("crash-info.json").decode("utf-8", errors="replace"))
    except Exception as e:
        z["error"] = short(e, 200)
    return z


def ledger(d):
    p = os.path.join(d, "crash-seen.json")
    if not os.path.exists(p):
        return None
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        return "unreadable: %s" % short(e, 120)


# ---- the planted crash sources (the marker CrossPlatform::crashDump writes, a crash log pair as CrashHandler
# writes it; the crash folder is harness.CRASH_DIR) ----
def plant_marker(user_dir, ts, exc="0xC0000005"):
    dump = os.path.join(user_dir, ts + ".dmp")
    log = os.path.join(user_dir, "openxcom.log")
    with open(dump, "wb") as f:
        f.write(b"FAKE-MINIDUMP-CONTENT-FOR-CRASH-REPORT-TEST\n" * 32)
    if not os.path.exists(log):
        with open(log, "w", encoding="utf-8") as f:
            f.write("stub openxcom.log planted by test_crash_reporter\n")
    marker = os.path.join(user_dir, "crash-pending.json")
    with open(marker, "w", encoding="utf-8") as f:
        json.dump({"timestamp": ts, "dump": dump, "log": log,
                   "version": "Extended 8.4.2 (crash-report-test)", "exception": exc}, f, indent=2)
    return marker


def fab_crashlog(nonce, stamp=None):
    os.makedirs(harness.CRASH_DIR, exist_ok=True)
    base = "crash_%s_123_%d" % (stamp or time.strftime("%Y%m%d_%H%M%S"), nonce)
    dmp = os.path.join(harness.CRASH_DIR, base + ".dmp")
    log = os.path.join(harness.CRASH_DIR, base + ".log")
    with open(dmp, "wb") as f:
        f.write(b"FAKE-VEH-MINIDUMP-%d\n" % nonce * 16)
    with open(log, "w", encoding="utf-8") as f:
        f.write("==== Crash/Log ====\nUNHANDLED SEH. Code = 0xC0000005 (fabricated VEH crashlog)\nMods: xcom1\n")
    return dmp, log


def write_ledger(user_dir):
    """the row's ledger: baseline one minute ago, every crash_*.dmp already in the lane folder seen"""
    seen = sorted(n for n in crash_names() if n.endswith(".dmp"))
    with open(os.path.join(user_dir, "crash-seen.json"), "w", encoding="utf-8") as f:
        json.dump({"baseline": int(time.time()) - 60, "seen": seen}, f)
    return len(seen)


# ---- driving the game ----
def rs(g):
    """report_state: the setting, the corner notice, the report window on top, the raise record"""
    return q(g, {"cmd": "report_state"})


def settle(g, timeout=W_SETTLE):
    """poll list_widgets until the top is the report window or the main menu (exact names: GoToMainMenuState is
    neither) -> ("window" | "menu" | None, the tops seen)"""
    seq, t0 = [], time.time()
    while time.time() - t0 < timeout:
        st = lw(g)[0]
        if not seq or seq[-1][0] != st:
            seq.append([st, round(time.time() - t0, 2)])
        if st in (WINDOW, MENU):
            return ("window" if st == WINDOW else "menu"), seq
        time.sleep(POLL)
    return None, seq


def ready(g, label, timeout=W_READY):
    """seconds until the TextButton captioned `label` is visible and not hidden, or None"""
    t0, hidden_seen = time.time(), False
    while time.time() - t0 < timeout:
        bs = [w for w in lw(g)[1] if bare(w.get("type")) == "TextButton" and w.get("text") == label]
        if bs and bs[0].get("visible") and not bs[0].get("hidden"):
            return round(time.time() - t0, 2), hidden_seen
        hidden_seen = hidden_seen or bool(bs and bs[0].get("hidden"))
        time.sleep(POLL)
    return None, hidden_seen


def press(g, label, leaving):
    """ready, click_widget {match: label.lower()}, then wait <= 10 s for `leaving` to leave the top; returns the evidence"""
    ev = {"label": label}
    ev["ready s"], ev["hidden seen"] = ready(g, label)
    if ev["ready s"] is None:
        ev["error"] = "not ready within %.0f s" % W_READY
        ev["top"] = lw(g)[0]
        return ev
    rep = q(g, {"cmd": "click_widget", "match": label.lower()})
    ev["click"] = {k: rep.get(k) for k in ("ok", "text", "error") if k in rep}
    t0 = time.time()
    while time.time() - t0 < W_LEAVE:
        st = lw(g)[0]
        if st != leaving:
            ev["left s"], ev["top"] = round(time.time() - t0, 2), st
            return ev
        time.sleep(POLL)
    ev["error"], ev["top"] = "%s still on top after %.0f s" % (leaving, W_LEAVE), lw(g)[0]
    return ev


def wait_zip(d):
    t0 = time.time()
    while time.time() - t0 < W_ZIP and not zips(d):
        time.sleep(POLL)
    return zips(d)


def wait_notice(g, lines, timeout=W_NOTICE):
    """report_state until the corner notice shows exactly `lines` (<= timeout s) -> the last notice"""
    t0, n = time.time(), {}
    while time.time() - t0 < timeout:
        n = rs(g).get("notice") or {}
        if n.get("visible") and n.get("lines") == lines:
            break
        time.sleep(POLL)
    return n


def pressed(w):
    """the window's setting buttons that are drawn pressed"""
    return [b.get("text") for b in (w or {}).get("buttons") or [] if b.get("pressed")]


def captions_of(w):
    return [b.get("text") for b in (w or {}).get("buttons") or []]


def upload_ok(req, zip_path):
    """one relay request -> (ok, evidence): POST /report, crash headers, the zip's bytes"""
    h, body = req.get("headers") or {}, req.get("body") or b""
    zb = read_bytes(zip_path) if zip_path else None
    chk = {"POST /report": req.get("method") == "POST" and req.get("path") == "/report",
           "kind crash": h.get("x-report-kind") == "crash",
           "version": bool(re.match(r"^[0-9A-Za-z._+-]{1,64}$", h.get("x-game-version") or "")),
           "zip type": h.get("content-type") == "application/zip",
           "no id": "x-report-id" not in h,
           "body = zip": zb is not None and body == zb}
    return all(chk.values()), {"failed": [k for k, v in chk.items() if not v], "headers": h, "body bytes": len(body),
                               "zip bytes": len(zb or b"")}


class Row:
    def __init__(self, rid, cells):
        self.rid, self.cells, self.res, self.games, self.own, self.pair = rid, cells, {}, [], set(), ()
        self.t0, self.cpu0, self.crash0, self.d = time.time(), cpu_now(), crash_names(), None
        self.ev = {"boots": [], "presses": [], "logs": {}, "rc": []}

    def cell(self, cid, label, ok, seen=None):
        if cid not in self.res:
            self.res[cid] = (bool(ok), label if ok else "%s (seen: %s)" % (label, js(seen)[:400]))

    def rest(self, why, crash_too=False):
        for c in self.cells:
            if c not in self.res and (crash_too or not c.endswith("-crash")):
                self.res[c] = (False, why)

    def boot(self, name, d, relay_url=None):
        g = GameClient(name, None, d)
        self.games.append(g)
        t0, b = time.time(), {"name": name}
        self.ev["boots"].append(b)
        old = os.environ.pop("OXC_REPORT_URL", None)
        try:
            if relay_url:
                os.environ["OXC_REPORT_URL"] = relay_url
            g.spawn()
        finally:
            os.environ.pop("OXC_REPORT_URL", None)
            if old is not None:
                os.environ["OXC_REPORT_URL"] = old
        try:
            g.connect(timeout=W_BOOT)
            t1 = time.time()
            which, seq = settle(g)
        except Exception as e:
            t1, which, seq = time.time(), None, [["error", short(e)]]
        b.update({"spawn->connect s": round(t1 - t0, 2), "connect->settle s": round(time.time() - t1, 2), "settled": which,
                  "tops": seq})
        self.t_boot = (t0, time.time())
        if which is None:
            raise BootMiss(g)
        return g, which

    def shut(self, g):
        if g.proc is None or any(r[0] == g.name for r in self.ev["rc"]):
            return
        err = None
        try:
            g.shutdown()
        except Exception as e:
            err = short(e, 200)
        self.ev["rc"].append([g.name, g.proc.poll(), err])
        self.ev["logs"][g.name] = log_lines(g.user_dir)

    def window(self, g, which, cid, zs, send_state, mode_pressed, buttons):
        """a report window cell; on a miss every later cell but -crash FAILs "no window" (no vacuous pass)"""
        w = rs(g).get("window") or {}
        zp = zs[0] if len(zs) == 1 else None
        url = w.get("githubUrl") or ""
        chk = {"top": which == "window" and lw(g)[0] == WINDOW, "kind": w.get("kind") == "crash",
               "title": w.get("title") == TITLE, "status": w.get("status") == STATUS,
               "send line": w.get("sendState") == send_state, "contents": (w.get("contents") or "").startswith(CONTENTS),
               "buttons": captions_of(w) == buttons, "pressed": pressed(w) == [mode_pressed],
               "zipPath": zp is not None and npath(w.get("zipPath")) == zp,
               "githubUrl": url.startswith(ISSUE_URL) and url.endswith("&template=bug_report.md")}
        self.ev[cid] = {k: w.get(k) for k in ("kind", "title", "status", "sendState", "zipPath", "mode")}
        self.ev[cid].update({"buttons": captions_of(w), "pressed": pressed(w), "githubUrl": url[:100]})
        ok = all(chk.values())
        self.cell(cid, "top %s: kind crash, %r, status %r, send line %r, the contents text, buttons %s, only %r pressed, "
                  "zipPath = the zip, a GitHub new-issue URL" % (WINDOW, TITLE, STATUS, send_state, buttons, mode_pressed),
                  ok, [k for k, v in chk.items() if not v])
        if not ok:
            self.rest("no window (%s failed)" % cid)
        return ok


def zip_ok(z, members, dmp_bytes, source, extra=None):
    info = z.get("info") or {}
    ok = (not z.get("error") and set(members) <= set(z.get("members") or []) and z.get("crash.dmp") == dmp_bytes
          and (info.get("crash") or {}).get("source") == source)
    for k, v in (extra or {}).items():
        ok = ok and v
    return ok


def ev_zip(z):
    info = z.get("info") or {}
    return {"path": z.get("path"), "members": z.get("members"), "error": z.get("error"), "report": info.get("report"),
            "source": (info.get("crash") or {}).get("source"), "crash": info.get("crash"), "crash.dmp bytes": len(z.get("crash.dmp") or b""),
            "crash-log.txt bytes": len(z.get("crash-log.txt") or b"")}


# ---- rows ----
def row_no_crash(r):
    d = r.d = make_user_dir("crash_reporter_no_crash")
    g, which = r.boot("reporter-no_crash", d)
    ts, tset = r.t_boot
    st, led, state = stack(g), ledger(d), rs(g)
    r.ev.update({"stack": st, "ledger": led, "raiseCount": state.get("raiseCount")})
    r.cell("NO_CRASH-menu", "%s; get_state holds no %s; no report raised" % (MENU, WINDOW),
           which == "menu" and st[-1:] == [MENU] and WINDOW not in st and state.get("raiseCount") == 0,
           {"settled": which, "stack": st, "raiseCount": state.get("raiseCount")})
    base = led.get("baseline") if isinstance(led, dict) else None
    ok = (isinstance(led, dict) and isinstance(base, int) and not isinstance(base, bool)
          and ts - 5 <= base <= tset + 5 and led.get("seen") == [])
    r.cell("NO_CRASH-ledger", "crash-seen.json a JSON object; baseline an integer in [spawn - 5, settle + 5]; seen []",
           ok,
           {"ledger": led, "spawn": int(ts), "settle": int(tset)})


def row_marker_ask(r):
    """the default setting (Ask every time): the window over the main menu, DON'T SEND, a relaunch asks nothing"""
    d = r.d = make_user_dir("crash_reporter_marker_ask")
    marker = plant_marker(d, MARKER_TS, MARKER_EXC)
    g, which = r.boot("reporter-marker_ask", d)
    zs = wait_zip(d)
    z = zip_read(zs[0]) if len(zs) == 1 else {}
    r.ev["zip"] = ev_zip(z)
    if not r.window(g, which, "MARKER_ASK-window", [npath(p) for p in zs], SEND_QUESTION, "ASK EVERY TIME", ASK_BUTTONS):
        return
    ok = len(zs) == 1 and zip_ok(z, ("crash-info.json", "crash.dmp", "openxcom.log"), DUMP_BYTES, "crashdump-marker",
                                 {"report": (z.get("info") or {}).get("report") == "crash",
                                  "exc": ((z.get("info") or {}).get("crash") or {}).get("exception") == MARKER_EXC})
    r.cell("MARKER_ASK-zip", "exactly one crash-reports/crash-*.zip, written at launch, holding crash-info.json, "
           "crash.dmp (= the planted dump), openxcom.log; report crash, source crashdump-marker, crash.exception %s"
           % MARKER_EXC, ok, {"zips": zs})
    r.cell("MARKER_ASK-marker", "crash-pending.json gone", not os.path.exists(marker), {"marker": os.path.exists(marker)})
    pe = press(g, "DON'T SEND", WINDOW)
    r.ev["presses"].append(pe)
    state = rs(g)
    n = state.get("notice") or {}
    r.cell("MARKER_ASK-dont", "DON'T SEND: top %s; no corner notice; the setting still Ask (0)" % MENU,
           pe.get("top") == MENU and not n.get("visible") and state.get("mode") == 0,
           {"press": pe, "notice": n, "mode": state.get("mode")})
    r.shut(g)
    g2, which2 = r.boot("reporter-marker_ask-2", d)
    st2, state2 = stack(g2), rs(g2)
    r.cell("MARKER_ASK-again", "relaunch of the same folder settles on %s: no window, no report raised, still one zip" % MENU,
           which2 == "menu" and WINDOW not in st2 and state2.get("raiseCount") == 0 and len(zips(d)) == 1,
           {"settled": which2, "stack": st2, "raiseCount": state2.get("raiseCount"), "zips": zips(d)})


def row_marker_always(r):
    """Always send: no window; the zip goes to the relay; the corner notice says it was reported"""
    d = r.d = make_user_dir("crash_reporter_marker_always", options={"coopAutoReport": 1})
    plant_marker(d, MARKER_TS, MARKER_EXC)
    with MockRelay() as relay:
        g, which = r.boot("reporter-marker_always", d, relay.url)
        reqs = relay.wait(1)
        zs = wait_zip(d)
        st = stack(g)
        r.cell("MARKER_ALWAYS-menu", "top %s, no %s; one request at the relay; one zip" % (MENU, WINDOW),
               which == "menu" and WINDOW not in st and len(reqs) == 1 and len(zs) == 1,
               {"settled": which, "stack": st, "requests": len(reqs), "zips": zs})
        ok, ev = upload_ok(reqs[0], zs[0]) if len(reqs) == 1 and len(zs) == 1 else (False, {"requests": len(reqs)})
        r.cell("MARKER_ALWAYS-upload", "POST /report: X-Report-Kind crash, an X-Game-Version, application/zip, no "
               "X-Report-Id, the body = the zip's bytes", ok, ev)
        n = wait_notice(g, [NOTICE_SENT, NOTICE_CLICK])
        r.cell("MARKER_ALWAYS-notice", "the corner notice: %r, %r" % (NOTICE_SENT, NOTICE_CLICK),
               n.get("visible") and n.get("lines") == [NOTICE_SENT, NOTICE_CLICK], n)


def row_dump_never(r):
    """Never send: no window, nothing sent, the notice "Crash detected"; its click opens the window; SEND ONCE sends"""
    d = r.d = make_user_dir("crash_reporter_dump_never", options={"coopAutoReport": 2})
    r.ev["ledger seen at plant"] = write_ledger(d)
    dmp, log = fab_crashlog(99011)
    r.pair, name = (dmp, log), os.path.basename(dmp)
    r.own = {name, os.path.basename(log)}
    dbytes, lbytes = read_bytes(dmp), read_bytes(log)
    with MockRelay() as relay:
        g, which = r.boot("reporter-dump_never", d, relay.url)
        zs = wait_zip(d)
        n = wait_notice(g, [NOTICE_CRASH, NOTICE_CLICK])
        st = stack(g)
        r.cell("DUMP_NEVER-menu", "top %s, no %s; nothing sent" % (MENU, WINDOW),
               which == "menu" and WINDOW not in st and relay.count() == 0,
               {"settled": which, "stack": st, "requests": relay.count()})
        z = zip_read(zs[0]) if len(zs) == 1 else {}
        r.ev["zip"] = ev_zip(z)
        ok = len(zs) == 1 and zip_ok(z, ("crash-info.json", "crash.dmp", "crash-log.txt", "openxcom.log"), dbytes,
                                     "veh-crashlog", {"log": z.get("crash-log.txt") == lbytes})
        r.cell("DUMP_NEVER-zip", "exactly one zip holding crash-info.json, crash.dmp, crash-log.txt (= the fabricated "
               "pair's bytes), openxcom.log; source veh-crashlog", ok, {"zips": zs})
        led = ledger(d)
        sn = led.get("seen") if isinstance(led, dict) else None
        r.cell("DUMP_NEVER-seen", "%s in crash-seen.json seen" % name, isinstance(sn, list) and name in sn,
               {"seen has it": bool(sn) and name in sn})
        r.cell("DUMP_NEVER-notice", "the corner notice: %r, %r" % (NOTICE_CRASH, NOTICE_CLICK),
               n.get("visible") and n.get("lines") == [NOTICE_CRASH, NOTICE_CLICK], n)
        click = q(g, {"cmd": "report_click_notice"})
        t0 = time.time()
        while time.time() - t0 < W_LEAVE and lw(g)[0] != WINDOW:
            time.sleep(POLL)
        r.ev["click"] = click
        if not r.window(g, "window" if lw(g)[0] == WINDOW else "menu", "DUMP_NEVER-window", [npath(p) for p in zs],
                        NOT_SENT, "NEVER SEND", ANSWERED_BUTTONS):
            return
        pe = press(g, "SEND ONCE", WINDOW)
        r.ev["presses"].append(pe)
        reqs = relay.wait(1)
        n2 = wait_notice(g, [NOTICE_SENT_ONCE, NOTICE_CLICK])
        ok, ev = upload_ok(reqs[0], zs[0]) if len(reqs) == 1 and len(zs) == 1 else (False, {"requests": len(reqs)})
        mode = rs(g).get("mode")
        r.cell("DUMP_NEVER-send_once", "SEND ONCE: top %s; one request (as MARKER_ALWAYS-upload); the notice %r; the "
               "setting still Never (2)" % (MENU, NOTICE_SENT_ONCE),
               pe.get("top") == MENU and ok and n2.get("lines") == [NOTICE_SENT_ONCE, NOTICE_CLICK] and mode == 2,
               {"press": pe, "upload": ev, "notice": n2, "mode": mode})
        r.shut(g)
        g2, which2 = r.boot("reporter-dump_never-2", d, relay.url)
        time.sleep(1.0)
        state2 = rs(g2)
        r.cell("DUMP_NEVER-again", "relaunch settles on %s: no report raised, no new request, still one zip" % MENU,
               which2 == "menu" and state2.get("raiseCount") == 0 and relay.count() == 1 and len(zips(d)) == 1,
               {"settled": which2, "raiseCount": state2.get("raiseCount"), "requests": relay.count(), "zips": zips(d)})


def row_dump_failed(r):
    """Always send, the relay answers 500: the notice asks for a manual report"""
    d = r.d = make_user_dir("crash_reporter_dump_failed", options={"coopAutoReport": 1})
    r.ev["ledger seen at plant"] = write_ledger(d)
    dmp, log = fab_crashlog(99012)
    r.pair, name = (dmp, log), os.path.basename(dmp)
    r.own = {name, os.path.basename(log)}
    with MockRelay(status=500) as relay:
        g, which = r.boot("reporter-dump_failed", d, relay.url)
        reqs = relay.wait(1)
        n = wait_notice(g, [NOTICE_CRASH, NOTICE_FAILED, NOTICE_CLICK])
        r.cell("DUMP_FAILED-notice", "top %s; one request (answered 500); the notice %r, %r, %r"
               % (MENU, NOTICE_CRASH, NOTICE_FAILED, NOTICE_CLICK),
               which == "menu" and len(reqs) == 1 and n.get("lines") == [NOTICE_CRASH, NOTICE_FAILED, NOTICE_CLICK],
               {"settled": which, "requests": len(reqs), "notice": n})


def row_same_second(r):
    """two crashes within one second: a launch reports one of them, the next launch the other, each in a zip of its own"""
    d = r.d = make_user_dir("crash_reporter_same_second", options={"coopAutoReport": 2})
    r.ev["ledger seen at plant"] = write_ledger(d)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    r.pair = fab_crashlog(99013, stamp) + fab_crashlog(99014, stamp)
    r.own = {os.path.basename(p) for p in r.pair}
    want = sorted([read_bytes(r.pair[0]), read_bytes(r.pair[2])])
    seen = []
    for n in (1, 2):
        g, _which = r.boot("reporter-same_second-%d" % n, d)
        seen.append([rs(g).get("raiseCount"), [os.path.basename(p) for p in wait_zip(d)]])
        r.shut(g)
    zs = zips(d)
    r.cell("SAME_SECOND-zips", "each launch raised one report; two zips named by that second, one per dump",
           [s[0] for s in seen] == [1, 1] and sorted(zip_read(p).get("crash.dmp") or b"" for p in zs) == want
           and all(os.path.basename(p).startswith("crash-" + stamp) for p in zs), {"stamp": stamp, "per launch": seen})


def capture(g, d):
    alive = g is not None and g.proc is not None and g.proc.poll() is None
    st, ws = lw(g) if alive else ("not running (rc %s)" % (g.proc.poll() if g is not None and g.proc else None), [])
    return {"get_state": stack(g) if alive else None, "list_widgets": {"state": st, "captions": captions(ws)},
            "listing": listing(d) if d else None, "openxcom.log tail": log_lines(d, tags=None, n=40) if d else None}


def run_row(rid, cells, fn):
    r = Row(rid, cells)
    try:
        fn(r)
    except BootMiss as e:
        print("CAPTURE %s: %s" % (rid, js(capture(e.args[0], r.d))), flush=True)
        r.rest("boot", crash_too=True)
    except Exception as e:
        r.ev["error"] = short(e, 400)
        r.rest("error: %s" % short(e, 200))
    finally:
        for g in r.games:
            r.shut(g)
        new = sorted(crash_names() - r.crash0 - r.own)
        r.cell(rid + "-crash", "CRASH: no new crash_* file in harness.CRASH_DIR but the row's own pair; every game exited 0",
               not new and all(x[1] == 0 for x in r.ev["rc"]), {"new": new, "rc": r.ev["rc"]})
        for p in r.pair:
            try:
                os.remove(p)
            except OSError as e:
                r.ev.setdefault("pair delete", []).append(short(e, 120))
    r.ev.update({"listing": listing(r.d) if r.d else None, "ledger at end": ledger(r.d) if r.d else None, "own pair": sorted(r.own),
                 "wall s": round(time.time() - r.t0, 1),
                 "cpu %": cpu_pct(r.cpu0, cpu_now())})
    print("EVIDENCE %s: %s" % (rid, js(r.ev)), flush=True)
    for c in cells:
        ok, label = r.res.get(c, (False, "not judged"))
        print("%s %s: %s" % ("PASS" if ok else "FAIL", c, label), flush=True)
    fails = [c for c in cells if not r.res.get(c, (False,))[0]]
    print(("PASS %s" % rid) if not fails else ("FAIL %s: %s" % (rid, " ".join(fails))), flush=True)
    return {c: r.res.get(c, (False,))[0] for c in cells}, r.ev["wall s"]


ROWS = (
    ("NO_CRASH", ["NO_CRASH-menu", "NO_CRASH-ledger", "NO_CRASH-crash"], row_no_crash),
    ("MARKER_ASK", ["MARKER_ASK-window", "MARKER_ASK-zip", "MARKER_ASK-marker", "MARKER_ASK-dont", "MARKER_ASK-again",
                    "MARKER_ASK-crash"], row_marker_ask),
    ("MARKER_ALWAYS", ["MARKER_ALWAYS-menu", "MARKER_ALWAYS-upload", "MARKER_ALWAYS-notice", "MARKER_ALWAYS-crash"],
     row_marker_always),
    ("DUMP_NEVER", ["DUMP_NEVER-menu", "DUMP_NEVER-zip", "DUMP_NEVER-seen", "DUMP_NEVER-notice", "DUMP_NEVER-window",
                    "DUMP_NEVER-send_once", "DUMP_NEVER-again", "DUMP_NEVER-crash"], row_dump_never),
    ("DUMP_FAILED", ["DUMP_FAILED-notice", "DUMP_FAILED-crash"], row_dump_failed),
    ("SAME_SECOND", ["SAME_SECOND-zips", "SAME_SECOND-crash"], row_same_second),
)


def main():
    t0, c0, results, walls = time.time(), cpu_now(), {}, {}
    print("[test_crash_reporter] slot %d, CRASH_DIR %s (%d crash_* files), exe %s" % (
        harness.HARNESS_SLOT, harness.CRASH_DIR, len(crash_names()), harness.EXE), flush=True)
    for rid, cells, fn in ROWS:
        try:
            res, walls[rid] = run_row(rid, cells, fn)
        except Exception as e:  # never reached by design; a row that cannot even report fails whole
            print("FAIL %s: row harness error %s" % (rid, short(e, 300)), flush=True)
            res = {c: False for c in cells}
        results.update(res)
    failed = [c for c, ok in results.items() if not ok]
    print("\ntest_crash_reporter: %d/%d cells passed (fail=%s) walls %s in %.1fs, cpu %s %%" % (
        len(results) - len(failed), len(results), failed, js(walls), time.time() - t0, cpu_pct(c0, cpu_now())), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
