"""test_report_flow.py: the desync and crash report window, its setting buttons and the uploads (issue #253), on one
game at the main menu. Reports are raised through the test hooks (report_show, report_raise) for zips the test writes;
uploads go to report_relay_mock.MockRelay (OXC_REPORT_URL), never the real relay. One boot (user folder report_flow).
Rows and their cells:
  RADIO   the setting buttons ("For future reports:") act as one radio group that starts on the player's setting:
     RADIO-preset  for each setting (report_set_mode 0, 1, 2) a new window shows exactly that button pressed, and
                   DON'T SEND leaves the setting as it was
     RADIO-kept    opening and closing a window without touching the buttons leaves options.cfg byte-equal
     RADIO-one     from Ask: ALWAYS SEND -> only ALWAYS SEND pressed and the setting Always; NEVER SEND -> only NEVER
                   SEND pressed and the setting Never
     RADIO-saved   DON'T SEND then writes coopAutoReport: 2 to options.cfg, and the next window starts on NEVER SEND
  ALWAYS  Always send, the relay answers 200:
     ALWAYS-upload  a battle desync zip: one POST /report with X-Report-Kind desync, X-Report-Id = the desync id,
                    an X-Game-Version, application/zip, the body = the zip's bytes; no window
     ALWAYS-notice  the corner notice "Desync detected and automatically reported to developers", "Click for details"
     ALWAYS-window  its click opens the window: kind battle, the status starts "Your game is fine", the send line
                    says it was sent, no SEND ONCE, OK closes it, only ALWAYS SEND pressed
     ALWAYS-world   a campaign desync zip: X-Report-Kind campaign-desync, its desync id
  FAILED  Always send, the relay answers 500:
     FAILED-notice     the notice "Desync detected", "Auto-report failed. Please report it manually.", "Click for
                       details"
     FAILED-send_once  its click opens the window with the failed send line and SEND ONCE; with the relay back at 200
                       SEND ONCE sends the zip again and the notice says "Desync report sent to developers"
  ASK     Ask every time: the window opens on top; DON'T SEND closes it, sends nothing, shows no notice (ASK-dont)
  NEVER   Never send: nothing sent; the notice "Desync detected and repaired" for a repaired desync and "Desync
          detected" for one that was not (NEVER-notice)
  NAMES   four desync reports, desync texts and campaign desync reports, written directly after each other (report_write):
     NAMES-desync, NAMES-campaign  four zips of each kind, each holding its own report, in the order of their names
     NAMES-text                    four texts, each its own
  no_crash  no new crash_* file in harness.CRASH_DIR and the game exited 0
A boot not settled on MainMenuState within 60 s fails every cell "boot" with ONE CAPTURE line. Polls 0.25 s, waits
bounded. ONE EVIDENCE line per row, one PASS/FAIL line per cell. One run, in the foreground, no skip path; exit 0 iff
every cell passes, else 2.
"""
import json
import os
import re
import sys
import time
import zipfile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402

POLL, W_BOOT, W_SETTLE, W_STEP, W_NOTICE, W_QUIET = 0.25, 60.0, 60.0, 10.0, 15.0, 2.0
WINDOW, MENU = "CoopReportState", "MainMenuState"
MODE_LABELS = ["ASK EVERY TIME", "ALWAYS SEND", "NEVER SEND"]
REPAIRED = "Your game is fine and you can keep playing."      # STR_COOP_REPORT_STATUS_*_REPAIRED, its start
SENT = "The report was sent to the developers. Thank you!"     # STR_COOP_REPORT_SENT
FAILED_LINE = "The report could not be sent automatically."    # STR_COOP_REPORT_FAILED, its start
N_SENT = "Desync detected and automatically reported to developers"  # STR_COOP_REPORT_NOTICE_DESYNC_SENT
N_SENT_ONCE = "Desync report sent to developers"               # STR_COOP_REPORT_NOTICE_DESYNC_SENT_ONCE
N_REPAIRED = "Desync detected and repaired"                    # STR_COOP_REPORT_NOTICE_DESYNC_REPAIRED
N_DESYNC = "Desync detected"                                   # STR_COOP_REPORT_NOTICE_DESYNC
N_FAILED = "Auto-report failed. Please report it manually."    # STR_COOP_REPORT_NOTICE_FAILED
N_CLICK = "Click for details"                                  # STR_COOP_REPORT_NOTICE_CLICK
ID_BATTLE, ID_WORLD, ID_FAILED = "0123456789abcdef", "fedcba9876543210", "00112233aabbccdd"
q, js, short, lw = tcr.q, tcr.js, tcr.short, tcr.lw


class Stop(Exception):
    """a step's wait timed out: the row ends here"""


def rs(g):
    return q(g, {"cmd": "report_state"})


def win(g):
    return rs(g).get("window") or {}


def pressed(w):
    return [b.get("text") for b in w.get("buttons") or [] if b.get("pressed")]


def caps(w):
    return [b.get("text") for b in w.get("buttons") or []]


def wait(what, pred, timeout=W_STEP):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return round(time.time() - t0, 2)
        time.sleep(POLL)
    raise Stop("%s not within %.0f s" % (what, timeout))


def wait_window(g):
    return wait("the report window on top", lambda: lw(g)[0] == WINDOW)


def click(g, label):
    """one click on the window's TextButton `label` once it is shown (a click during the window's popup is dropped)"""
    t, _hidden = tcr.ready(g, label)
    if t is None:
        raise Stop("%s not shown within %.0f s" % (label, tcr.W_READY))
    r = q(g, {"cmd": "click_widget", "match": label.lower()})
    if r.get("ok") is not True:
        raise Stop("click_widget %r: %s" % (label, js(r)))
    return r


def close(g, label):
    click(g, label)
    wait("%s to close the window" % label, lambda: lw(g)[0] == MENU)


def options_text(g):
    try:
        with open(os.path.join(g.user_dir, "options.cfg"), "rb") as f:
            return f.read()
    except OSError:
        return b""


def cfg_mode(raw):
    m = re.search(rb"^\s*coopAutoReport:\s*(\d+)\s*$", raw, re.M)
    return int(m.group(1)) if m else None


def make_zip(g, kind, name):
    folder = os.path.join(g.user_dir, "crash-reports" if kind == "crash" else "desync-reports")
    os.makedirs(folder, exist_ok=True)
    p = os.path.join(folder, name)
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("desync-info.json", '{"report": "desync", "test": "%s"}' % name)
        zf.writestr("openxcom.log", "report flow test %s\n" % name * 50)
    return p


def raise_report(g, kind, rid, zip_path, repaired=True):
    q(g, {"cmd": "report_hide_notice"})
    r = q(g, {"cmd": "report_raise", "kind": kind, "reportId": rid, "zipPath": zip_path, "repaired": repaired,
              "githubUrl": "https://github.com/OpenXcom-Coop/OpenXcom-Coop-Mod/issues/new?title=report-flow-test"})
    if r.get("ok") is not True:
        raise Stop("report_raise: %s" % js(r))


def wait_notice(g, lines):
    try:
        wait("the notice %r" % lines, lambda: (rs(g).get("notice") or {}).get("lines") == lines
             and (rs(g).get("notice") or {}).get("visible") is True, W_NOTICE)
    except Stop:
        pass
    return rs(g).get("notice") or {}


def upload_checks(req, kind, rid, zip_path):
    h, body = req.get("headers") or {}, req.get("body") or b""
    zb = tcr.read_bytes(zip_path)
    chk = {"POST /report": req.get("method") == "POST" and req.get("path") == "/report",
           "kind": h.get("x-report-kind") == kind, "id": h.get("x-report-id") == rid,
           "version": bool(re.match(r"^[0-9A-Za-z._+-]{1,64}$", h.get("x-game-version") or "")),
           "zip type": h.get("content-type") == "application/zip", "body = zip": zb is not None and body == zb}
    return all(chk.values()), {"failed": [k for k, v in chk.items() if not v], "headers": h, "body bytes": len(body),
                               "zip bytes": len(zb or b"")}


class Row:
    def __init__(self, rid, cells):
        self.rid, self.cells, self.res, self.ev, self.t0 = rid, cells, {}, {}, time.time()

    def cell(self, cid, label, ok, seen=None):
        if cid not in self.res:
            self.res[cid] = (bool(ok), label if ok else "%s (seen: %s)" % (label, js(seen)[:500]))

    def end(self, results, err=None):
        for c in self.cells:
            if c not in self.res:
                self.res[c] = (False, err or "not judged")
        self.ev["wall s"] = round(time.time() - self.t0, 1)
        print("EVIDENCE %s: %s" % (self.rid, js(self.ev)), flush=True)
        for c in self.cells:
            ok, label = self.res[c]
            print("%s %s: %s" % ("PASS" if ok else "FAIL", c, label), flush=True)
            results[c] = ok
        fails = [c for c in self.cells if not self.res[c][0]]
        print(("PASS %s" % self.rid) if not fails else ("FAIL %s: %s" % (self.rid, " ".join(fails))), flush=True)


def row_radio(g, relay, results):
    r = Row("RADIO", ["RADIO-preset", "RADIO-kept", "RADIO-one", "RADIO-saved"])
    try:
        seen = []
        for m in (0, 1, 2):
            q(g, {"cmd": "report_set_mode", "mode": m})
            before = options_text(g)
            q(g, {"cmd": "report_show", "kind": "battle", "outcome": "pending"})
            wait_window(g)
            w = win(g)
            close(g, "DON'T SEND")
            after = options_text(g)
            seen.append({"mode": m, "pressed": pressed(w), "mode after": rs(g).get("mode"), "cfg mode": cfg_mode(after),
                         "cfg equal": before == after})
        r.ev["preset"] = seen
        r.cell("RADIO-preset", "for settings 0 / 1 / 2 the window starts with exactly %s pressed; DON'T SEND keeps the "
               "setting" % MODE_LABELS,
               all(s["pressed"] == [MODE_LABELS[s["mode"]]] and s["mode after"] == s["mode"] for s in seen), seen)
        r.cell("RADIO-kept", "opening and closing without a button click leaves options.cfg byte-equal (coopAutoReport "
               "as set)", all(s["cfg equal"] and s["cfg mode"] == s["mode"] for s in seen), seen)
        q(g, {"cmd": "report_set_mode", "mode": 0})
        q(g, {"cmd": "report_show", "kind": "battle", "outcome": "pending"})
        wait_window(g)
        steps = []
        for label, want in (("ALWAYS SEND", 1), ("NEVER SEND", 2)):
            click(g, label)
            try:
                wait("only %s pressed" % label, lambda: pressed(win(g)) == [label], 5.0)
            except Stop as e:
                steps.append({"wait": str(e)})
            w = win(g)
            steps.append({"clicked": label, "pressed": pressed(w), "mode": rs(g).get("mode"), "top": lw(g)[0]})
        r.ev["one"] = steps
        r.cell("RADIO-one", "ALWAYS SEND -> only it pressed, setting 1; NEVER SEND -> only it pressed, setting 2; the "
               "window stays open",
               len(steps) == 2 and steps[0]["pressed"] == ["ALWAYS SEND"] and steps[0]["mode"] == 1
               and steps[1]["pressed"] == ["NEVER SEND"] and steps[1]["mode"] == 2
               and all(s.get("top") == WINDOW for s in steps), steps)
        close(g, "DON'T SEND")
        saved = cfg_mode(options_text(g))
        q(g, {"cmd": "report_show", "kind": "battle", "outcome": "pending"})
        wait_window(g)
        again = pressed(win(g))
        close(g, "DON'T SEND")
        r.ev["saved"] = {"cfg mode": saved, "next window pressed": again}
        r.cell("RADIO-saved", "DON'T SEND writes coopAutoReport: 2; the next window starts on NEVER SEND",
               saved == 2 and again == ["NEVER SEND"], r.ev["saved"])
        r.ev["requests"] = relay.count()
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_always(g, relay, results):
    r = Row("ALWAYS", ["ALWAYS-upload", "ALWAYS-notice", "ALWAYS-window", "ALWAYS-world"])
    try:
        relay.status = 200
        q(g, {"cmd": "report_set_mode", "mode": 1})
        n0 = relay.count()
        zb = make_zip(g, "battle", "desync-flow-battle.zip")
        raise_report(g, "battle", ID_BATTLE, zb)
        reqs = relay.wait(n0 + 1)[n0:]
        ok, ev = upload_checks(reqs[0], "desync", ID_BATTLE, zb) if len(reqs) == 1 else (False, {"requests": len(reqs)})
        r.cell("ALWAYS-upload", "one POST: desync, id %s, a version, application/zip, the zip's bytes; no window"
               % ID_BATTLE, ok and lw(g)[0] == MENU, {"upload": ev, "top": lw(g)[0]})
        n = wait_notice(g, [N_SENT, N_CLICK])
        r.ev["notice"] = n
        r.cell("ALWAYS-notice", "the notice %r, %r" % (N_SENT, N_CLICK), n.get("lines") == [N_SENT, N_CLICK], n)
        r.ev["click"] = q(g, {"cmd": "report_click_notice"})
        wait_window(g)
        w = win(g)
        r.ev["window"] = {"kind": w.get("kind"), "status": w.get("status"), "sendState": w.get("sendState"),
                          "buttons": caps(w), "pressed": pressed(w), "reportId": w.get("reportId")}
        r.cell("ALWAYS-window", "the click opens the window: kind battle, id %s, status %r..., send line %r, buttons "
               "without SEND ONCE and with OK, only ALWAYS SEND pressed" % (ID_BATTLE, REPAIRED, SENT),
               w.get("kind") == "battle" and w.get("reportId") == ID_BATTLE
               and (w.get("status") or "").startswith(REPAIRED) and w.get("sendState") == SENT
               and caps(w) == MODE_LABELS + ["OK", "OPEN FOLDER", "REPORT ON GITHUB"] and pressed(w) == ["ALWAYS SEND"],
               r.ev["window"])
        close(g, "OK")
        n1 = relay.count()
        zw = make_zip(g, "world", "campaign-desync-flow.zip")
        raise_report(g, "world", ID_WORLD, zw)
        reqs = relay.wait(n1 + 1)[n1:]
        ok, ev = upload_checks(reqs[0], "campaign-desync", ID_WORLD, zw) if len(reqs) == 1 else (False, {"requests": len(reqs)})
        r.cell("ALWAYS-world", "a campaign desync: one POST, campaign-desync, id %s, the zip's bytes" % ID_WORLD, ok, ev)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_failed(g, relay, results):
    r = Row("FAILED", ["FAILED-notice", "FAILED-send_once"])
    try:
        relay.status = 500
        q(g, {"cmd": "report_set_mode", "mode": 1})
        n0 = relay.count()
        zf = make_zip(g, "battle", "desync-flow-failed.zip")
        raise_report(g, "battle", ID_FAILED, zf)
        reqs = relay.wait(n0 + 1)[n0:]
        n = wait_notice(g, [N_DESYNC, N_FAILED, N_CLICK])
        r.ev["first"] = {"requests": len(reqs), "answered": [x.get("answered") for x in reqs], "notice": n}
        r.cell("FAILED-notice", "one POST answered 500; the notice %r, %r, %r" % (N_DESYNC, N_FAILED, N_CLICK),
               len(reqs) == 1 and n.get("lines") == [N_DESYNC, N_FAILED, N_CLICK], r.ev["first"])
        relay.status = 200
        q(g, {"cmd": "report_click_notice"})
        wait_window(g)
        w = win(g)
        click(g, "SEND ONCE")
        wait("SEND ONCE to close the window", lambda: lw(g)[0] == MENU)
        reqs = relay.wait(n0 + 2)[n0 + 1:]
        ok, ev = upload_checks(reqs[0], "desync", ID_FAILED, zf) if len(reqs) == 1 else (False, {"requests": len(reqs)})
        n2 = wait_notice(g, [N_SENT_ONCE, N_CLICK])
        r.ev["second"] = {"window": {"sendState": w.get("sendState"), "buttons": caps(w)}, "upload": ev, "notice": n2,
                          "mode": rs(g).get("mode")}
        r.cell("FAILED-send_once", "the window says the send failed and offers SEND ONCE; SEND ONCE sends the zip again "
               "(answered 200); the notice %r; the setting still Always" % N_SENT_ONCE,
               (w.get("sendState") or "").startswith(FAILED_LINE) and "SEND ONCE" in caps(w) and ok
               and n2.get("lines") == [N_SENT_ONCE, N_CLICK] and rs(g).get("mode") == 1, r.ev["second"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_ask(g, relay, results):
    r = Row("ASK", ["ASK-dont"])
    try:
        relay.status = 200
        q(g, {"cmd": "report_set_mode", "mode": 0})
        n0 = relay.count()
        za = make_zip(g, "battle", "desync-flow-ask.zip")
        raise_report(g, "battle", ID_BATTLE, za)
        wait_window(g)
        w = win(g)
        close(g, "DON'T SEND")
        time.sleep(W_QUIET)
        n = rs(g).get("notice") or {}
        r.ev = {"window": {"kind": w.get("kind"), "buttons": caps(w), "pressed": pressed(w)}, "requests +": relay.count() - n0,
                "notice": n}
        r.cell("ASK-dont", "the window opens (SEND ONCE / DON'T SEND, only ASK EVERY TIME pressed); DON'T SEND closes "
               "it; nothing sent and no notice within %.0f s" % W_QUIET,
               w.get("kind") == "battle" and "SEND ONCE" in caps(w) and "DON'T SEND" in caps(w)
               and pressed(w) == ["ASK EVERY TIME"] and relay.count() == n0 and not n.get("visible"), r.ev)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_never(g, relay, results):
    r = Row("NEVER", ["NEVER-notice"])
    try:
        q(g, {"cmd": "report_set_mode", "mode": 2})
        n0 = relay.count()
        zn = make_zip(g, "battle", "desync-flow-never.zip")
        raise_report(g, "battle", ID_BATTLE, zn, repaired=True)
        a = wait_notice(g, [N_REPAIRED, N_CLICK])
        raise_report(g, "battle", ID_BATTLE, zn, repaired=False)
        b = wait_notice(g, [N_DESYNC, N_CLICK])
        time.sleep(W_QUIET)
        r.ev = {"repaired": a, "not repaired": b, "requests +": relay.count() - n0, "top": lw(g)[0]}
        r.cell("NEVER-notice", "no window, nothing sent; the notice %r for a repaired desync and %r for one that was not"
               % (N_REPAIRED, N_DESYNC),
               a.get("lines") == [N_REPAIRED, N_CLICK] and b.get("lines") == [N_DESYNC, N_CLICK]
               and relay.count() == n0 and lw(g)[0] == MENU, r.ev)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_names(g, _relay, results):
    """last: the campaign desync reports it writes stay pending"""
    r = Row("NAMES", ["NAMES-desync", "NAMES-text", "NAMES-campaign"])
    folder = os.path.join(g.user_dir, "desync-reports")
    before = set(os.listdir(folder))
    rep = q(g, {"cmd": "report_write", "count": 4})
    new = sorted(n for n in os.listdir(folder) if n not in before)

    def values(pattern, read):
        return [read(os.path.join(folder, n)) for n in new if re.match(pattern, n)]

    def desync(p):
        with zipfile.ZipFile(p) as zf:
            return json.loads(zf.read("desync-info.json").decode("utf-8"))["desync"]

    def text(p):
        with open(p, encoding="utf-8") as f:
            return f.read()
    r.ev = {"reply": {k: rep.get(k) for k in ("ok", "error")}, "new": new}
    got = values(r"desync-\d{8}-\d{6}(_\d+)?\.zip$", lambda p: desync(p).get("seq"))
    r.cell("NAMES-desync", "four desync zips, one per report", got == [0, 1, 2, 3], got)
    got = values(r"desync-\d{8}-\d{6}-host-test(_\d+)?\.yaml$", text)
    r.cell("NAMES-text", "four desync texts, one per text", got == ["text %d" % i for i in range(4)], got)
    got = values(r"campaign-desync-\d{8}-\d{6}(_\d+)?\.zip$", lambda p: (desync(p).get("checksums") or {}).get("test"))
    r.cell("NAMES-campaign", "four campaign desync zips, one per report", got == [0, 1, 2, 3], got)
    r.end(results)


ROWS = (row_radio, row_always, row_failed, row_ask, row_never, row_names)
ALL_CELLS = ["RADIO-preset", "RADIO-kept", "RADIO-one", "RADIO-saved", "ALWAYS-upload", "ALWAYS-notice", "ALWAYS-window",
             "ALWAYS-world", "FAILED-notice", "FAILED-send_once", "ASK-dont", "NEVER-notice", "NAMES-desync",
             "NAMES-text", "NAMES-campaign", "no_crash"]


def main():
    t0, c0, crash0, results = time.time(), tcr.cpu_now(), tcr.crash_names(), {}
    print("[test_report_flow] slot %d, exe %s" % (harness.HARNESS_SLOT, harness.EXE), flush=True)
    d = make_user_dir("report_flow")
    g = GameClient("report-flow", None, d)
    rc = None
    with MockRelay() as relay:
        old = os.environ.get("OXC_REPORT_URL")
        os.environ["OXC_REPORT_URL"] = relay.url
        try:
            g.spawn()
        finally:
            if old is None:
                os.environ.pop("OXC_REPORT_URL", None)
            else:
                os.environ["OXC_REPORT_URL"] = old
        booted = False
        try:
            g.connect(timeout=W_BOOT)
            which, seq = tcr.settle(g, W_SETTLE)
            booted = which == "menu"
            if not booted:
                print("CAPTURE boot: %s" % js({"settled": which, "tops": seq, "log": tcr.log_lines(d, tags=None, n=40)}),
                      flush=True)
        except Exception as e:
            print("CAPTURE boot: %s" % js({"error": short(e), "log": tcr.log_lines(d, tags=None, n=40)}), flush=True)
        if booted:
            for fn in ROWS:
                try:
                    fn(g, relay, results)
                except Exception as e:  # a row that raised outside its own Stop
                    print("FAIL %s: harness error %s" % (fn.__name__, short(e, 300)), flush=True)
                if lw(g)[0] == WINDOW:  # never leave a window over the next row
                    q(g, {"cmd": "dismiss_popup"})
        try:
            g.shutdown()
        except Exception as e:
            print("shutdown: %s" % short(e, 200), flush=True)
        rc = g.proc.poll() if g.proc else None
    new = sorted(tcr.crash_names() - crash0)
    results["no_crash"] = not new and rc == 0
    print("%s no_crash: no new crash_* file and exit code 0 (seen: new %s, rc %s)"
          % ("PASS" if results["no_crash"] else "FAIL", new, rc), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_report_flow: %d/%d cells passed (fail=%s) in %.1fs, cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, tcr.cpu_pct(c0, tcr.cpu_now())), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
