"""test_player_report_send.py: the bug report and feature request store and upload, driven by the feedback_* test
hooks (no form). Drafts live in <user dir>/xcom1/feedback/<bug|feature>/ (draft.json plus the PNGs); a send writes
<user dir>/feedback-reports/<kind>-<time>.zip and posts one request to report_relay_mock.MockRelay (OXC_REPORT_URL),
never the real relay. Screenshots are PNG files the test writes (png_helper) and adds with feedback_add_shot_file.
Three boots:
  A  user dir player_report_send, OXC_REPORT_URL = the mock, a solo campaign on the geoscape (clock at its slowest)
  B  the same user dir again, no OXC_REPORT_URL, main menu
  C  user dir player_report_send_hqx, the HQX filter on (a 32-bit frame at the 640x400 window), no OXC_REPORT_URL
Rows and their cells:
  SEND (A) a bug draft with a description (with non-ASCII letters), a contact and two PNGs (an 8-bit palette one and
     a 24-bit RGB one), the mock answers 200:
     SEND-probe    feedback_state lists both shots with their file, bytes, width, height, depth and corner colours
     SEND-headers  one POST /report: X-Report-Kind bug, an X-Game-Version, Content-Type application/x-oxc-feedback,
                   Content-Length = the body
     SEND-parts    X-Report-Parts = meta, png, png, zip and adds up to the body
     SEND-meta     meta = {description, contact, screens} as in the draft, written as raw UTF-8 (no \\u escapes)
     SEND-pngs     the two png parts are the files' bytes, in draft order
     SEND-zip      the zip part = the newest bug zip on disk; members feedback-info.json, description.txt and
                   openxcom.log only (no screenshots/ member: the screenshots travel as the png parts);
                   feedback-info.json has report "bug"; description.txt holds the kind, the contact and the description
     SEND-ziplist  feedback-info.json's feedback object lists each screenshot by its name in the post (screen-01.png,
                   screen-02.png) with its screen and time, and description.txt lists the same names, screens and times
     SEND-deleted  draft.json and both PNGs are gone and the draft is empty
     SEND-status   status sent, the status text "Thank you for your report!"
     SEND-notice   the corner notice "Bug report sent" (a feedback notice of kind bug)
  FAIL500 (A) a new bug draft with one PNG, the mock answers 500:
     FAIL500-kept    draft.json, the PNG and the draft's fields stay
     FAIL500-reason  status failed, reason refused, http 500, the status text names the status
     FAIL500-notice  the corner notice "Your bug report could not be sent."
  BUSY429 (A) the same draft, the mock answers 429:
     BUSY429-reason  status failed, reason busy, the status text "too many reports, wait a minute"; the draft stays
  FEATURE (A) a feature draft, the mock answers 200:
     FEATURE-header    X-Report-Kind feature, meta = the feature draft
     FEATURE-separate  the feature draft is in feedback/feature/, and the bug draft and its files are untouched
  RACE (A) the mock holds its answer RACE_DELAY s; the bug draft is sent:
     RACE-refused   once the request has arrived and before the answer: status sending, and feedback_set,
                    feedback_add_shot_file, feedback_remove_shot, feedback_clear and a second feedback_send are refused;
                    the draft is unchanged
     RACE-snapshot  the request holds the text and shot from before the refused change; then status sent
  LIMITS (A) on the empty bug draft:
     LIMITS-count  10 PNGs are added; the 11th is refused as full and writes no file
     LIMITS-image  with feedback_image_limit = (draft bytes + the new PNG) - 1 the PNG is refused as too large (the
                   status text says so); at exactly that sum it is added; feedback_image_limit 0 restores 6,291,456;
                   feedback_clear empties the draft and deletes its files
  SESSION (A) the pause menu open over the geoscape, a bug draft sent: feedback-info.json's session.screen is
     GeoscapeState (SESSION-screen)
  ZIPS (A) feedback-reports holds one bug zip (the last bug request's) and one feature zip (ZIPS-newest)
  RESTART (B) a bug draft with two PNGs made in A reads back the same after the restart (RESTART-draft)
  LOAD (B) placed while the game was down:
     LOAD-sweep    in the bug folder an unlisted PNG and draft.json.tmp are deleted, the listed PNGs stay
     LOAD-corrupt  the feature folder's unparsable draft.json is renamed draft-unreadable-<time>.json with its bytes, its
                   PNG stays, and the feature draft is empty
  NOURL (B) no OXC_REPORT_URL: the bug draft's send fails with reason offline, the mock gets nothing, the draft stays,
     and the notice says it could not be sent (NOURL-failed)
  FRAME32 (C) the frame is 32-bit (feedback_state frame.bpp):
     FRAME32-desync    a desync notice (report_notice) is drawn: in the window screenshot most of the notice's rect is
                       the notice background, which is absent with the notice hidden
     FRAME32-feedback  a failed send's feedback notice is drawn the same way
  no_crash  no new crash_* file and every boot exited 0
A boot that does not reach its first screen fails every cell of its rows with ONE CAPTURE line. Polls 0.25 s, waits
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
from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT  # noqa: E402
from png_helper import png_palette, png_rgb, read_png  # noqa: E402
from report_relay_mock import MockRelay, split_feedback  # noqa: E402

POLL, W_BOOT, W_STEP, W_SEND, W_QUIET = 0.25, 60.0, 15.0, 20.0, 2.0
RACE_DELAY = 4.0
IMAGE_LIMIT = 6291456
MENU, GEO, PAUSE = "MainMenuState", "GeoscapeState", "PauseState"
SENT_TEXT = "Thank you for your report!"                                    # STR_COOP_FEEDBACK_THANKS_BUG
FAILED_TEXT = "Could not send: %s. Your report is kept, so you can try again later."  # STR_COOP_FEEDBACK_FAILED
R_OFFLINE = "no connection to the report server"                           # STR_COOP_FEEDBACK_REASON_OFFLINE
R_REFUSED = "the report server refused it (%d)"                            # STR_COOP_FEEDBACK_REASON_REFUSED
R_BUSY = "too many reports, wait a minute"                                 # STR_COOP_FEEDBACK_REASON_BUSY
TOO_LARGE = "These screenshots are too large to send together. Remove one to add another."  # STR_COOP_FEEDBACK_TOO_LARGE
N_SENT_BUG = "Bug report sent"                                             # STR_COOP_FEEDBACK_NOTICE_SENT_BUG
N_FAILED_BUG = "Your bug report could not be sent."                        # STR_COOP_FEEDBACK_NOTICE_FAILED_BUG
NOTICE_BG = (18, 22, 34)                                                   # CoopReport::drawNotice's background
SEND_DESC = "The radar shows two bases.\nSecond line: Ünïcödé text."
SEND_CONTACT = "tester#1234"
q, js, short, lw = tcr.q, tcr.js, tcr.short, tcr.lw


class Stop(Exception):
    """a step's wait timed out or a hook failed: the row ends here"""


def wait(what, pred, timeout=W_STEP):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return round(time.time() - t0, 2)
        time.sleep(POLL)
    raise Stop("%s not within %.0f s" % (what, timeout))


def must(g, obj):
    r = q(g, obj)
    if r.get("ok") is not True:
        raise Stop("%s: %s" % (obj.get("cmd"), js(r)[:300]))
    return r


def fs(g, kind):
    return q(g, {"cmd": "feedback_state", "kind": kind})


def notice(g):
    return q(g, {"cmd": "report_state"}).get("notice") or {}


def kind_dir(d, kind):
    return os.path.join(d, "xcom1", "feedback", kind)


def files_in(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def read(p):
    return tcr.read_bytes(p)


# ---- the test's screenshots ------------------------------------------------------------------------------------

PALETTE = [(10, 20, 30), (200, 10, 10), (10, 200, 10), (10, 10, 200), (250, 250, 0)]
CORNERS_A = [list(PALETTE[1]), list(PALETTE[2]), list(PALETTE[3]), list(PALETTE[4])]
CORNERS_B = [[255, 0, 0], [0, 255, 0], [0, 0, 255], [255, 255, 255]]


def corner_index(w, h):
    def index(x, y):
        if (x, y) == (0, 0):
            return 1
        if (x, y) == (w - 1, 0):
            return 2
        if (x, y) == (0, h - 1):
            return 3
        if (x, y) == (w - 1, h - 1):
            return 4
        return 0
    return index


def corner_rgb(w, h):
    def pixel(x, y):
        corners = {(0, 0): CORNERS_B[0], (w - 1, 0): CORNERS_B[1], (0, h - 1): CORNERS_B[2], (w - 1, h - 1): CORNERS_B[3]}
        return tuple(corners.get((x, y), (40, 50, 60)))
    return pixel


def write_pngs(d):
    """two screenshots with known sizes, depths and corners, and a run of small distinct ones"""
    folder = os.path.join(d, "test-pngs")
    os.makedirs(folder, exist_ok=True)
    out = {"a": (os.path.join(folder, "a.png"), png_palette(37, 23, PALETTE, corner_index(37, 23))),
           "b": (os.path.join(folder, "b.png"), png_rgb(41, 29, corner_rgb(41, 29)))}
    for i in range(12):
        out["s%d" % i] = (os.path.join(folder, "s%d.png" % i),
                          png_rgb(8 + i, 6, lambda x, y, i=i: ((i * 20) % 256, x * 10, y * 30)))
    for p, data in out.values():
        with open(p, "wb") as f:
            f.write(data)
    return {k: v[0] for k, v in out.items()}


def add_shot(g, kind, path):
    return q(g, {"cmd": "feedback_add_shot_file", "kind": kind, "path": path})


def set_draft(g, kind, description, contact=""):
    must(g, {"cmd": "feedback_set", "kind": kind, "description": description, "contact": contact})


def send_and_wait(g, relay, kind, n_before):
    """feedback_send, then the request at the mock and the kind's status no longer sending -> (request, state)"""
    must(g, {"cmd": "feedback_send", "kind": kind})
    reqs = relay.wait(n_before + 1, timeout=W_SEND)
    if len(reqs) < n_before + 1:
        raise Stop("no request at the mock within %.0f s (state %s)" % (W_SEND, js(fs(g, kind))[:300]))
    wait("the %s send to finish" % kind, lambda: fs(g, kind).get("status") not in (None, "sending"), W_SEND)
    return reqs[n_before], fs(g, kind)


def zip_info(data):
    import io
    z = {"bytes": len(data or b"")}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            z["members"] = sorted(zf.namelist())
            z["stored"] = {i.filename: i.compress_type == zipfile.ZIP_STORED for i in zf.infolist()}
            z["data"] = {n: zf.read(n) for n in z["members"]}
            if "feedback-info.json" in z["data"]:
                z["info"] = json.loads(z["data"]["feedback-info.json"].decode("utf-8"))
    except Exception as e:
        z["error"] = short(e, 200)
    return z


def newest_zips(d, kind):
    folder = os.path.join(d, "feedback-reports")
    return [os.path.join(folder, n) for n in files_in(folder) if re.match(r"^%s-.*\.zip$" % kind, n)]


class Row:
    def __init__(self, rid, cells):
        self.rid, self.cells, self.res, self.ev, self.t0 = rid, cells, {}, {}, time.time()

    def cell(self, cid, label, ok, seen=None):
        if cid not in self.res:
            self.res[cid] = (bool(ok), label if ok else "%s (seen: %s)" % (label, js(seen)[:700]))

    def end(self, results, err=None):
        for c in self.cells:
            if c not in self.res:
                self.res[c] = (False, err or "not judged")
        self.ev["wall s"] = round(time.time() - self.t0, 1)
        print("EVIDENCE %s: %s" % (self.rid, js(self.ev)[:3000]), flush=True)
        for c in self.cells:
            ok, label = self.res[c]
            print("%s %s: %s" % ("PASS" if ok else "FAIL", c, label), flush=True)
            results[c] = ok
        fails = [c for c in self.cells if not self.res[c][0]]
        print(("PASS %s" % self.rid) if not fails else ("FAIL %s: %s" % (self.rid, " ".join(fails))), flush=True)


def run_row(fn, ctx, results):
    try:
        fn(ctx, results)
    except Exception as e:  # a row that raised outside its own Stop
        print("FAIL %s: harness error %s" % (fn.__name__, short(e, 300)), flush=True)


# ---- boot A rows ---------------------------------------------------------------------------------------------------

def row_send(ctx, results):
    g, relay, d, png = ctx["g"], ctx["relay"], ctx["d"], ctx["png"]
    r = Row("SEND", ["SEND-probe", "SEND-headers", "SEND-parts", "SEND-meta", "SEND-pngs", "SEND-zip", "SEND-ziplist",
                     "SEND-deleted", "SEND-status", "SEND-notice"])
    try:
        set_draft(g, "bug", SEND_DESC, SEND_CONTACT)
        for k in ("a", "b"):
            if add_shot(g, "bug", png[k]).get("ok") is not True:
                raise Stop("feedback_add_shot_file %s: %s" % (k, js(add_shot(g, "bug", png[k]))[:200]))
        st = fs(g, "bug")
        shots = st.get("shots") or []
        r.ev["state"] = st
        want = [{"bytes": len(read(png["a"])), "width": 37, "height": 23, "depth": 8, "corners": CORNERS_A},
                {"bytes": len(read(png["b"])), "width": 41, "height": 29, "depth": 24, "corners": CORNERS_B}]
        got = [{k: s.get(k) for k in ("bytes", "width", "height", "depth", "corners")} for s in shots]
        files = [s.get("file") for s in shots]
        on_disk = files_in(kind_dir(d, "bug"))
        r.cell("SEND-probe", "feedback_state: two shots with file, bytes, width, height, depth and corners as written; "
               "draft.json and both files in feedback/bug",
               got == want and all(f and re.match(r"^shot-\d+\.png$", f) and f in on_disk for f in files)
               and "draft.json" in on_disk and st.get("description") == SEND_DESC and st.get("contact") == SEND_CONTACT,
               {"got": got, "files": files, "on disk": on_disk})
        n0 = relay.count()
        req, after = send_and_wait(g, relay, "bug", n0)
        h, body = req.get("headers") or {}, req.get("body") or b""
        r.ev["headers"] = h
        r.cell("SEND-headers", "POST /report, kind bug, a version, application/x-oxc-feedback, Content-Length = body",
               req.get("path") == "/report" and h.get("x-report-kind") == "bug"
               and bool(re.match(r"^[0-9A-Za-z._+-]{1,40}$", h.get("x-game-version") or ""))
               and h.get("content-type") == "application/x-oxc-feedback"
               and h.get("content-length") == str(len(body)), h)
        sp = split_feedback(req)
        r.cell("SEND-parts", "X-Report-Parts meta, png, png, zip adding up to the body",
               sp is not None and len(sp["pngs"]) == 2, h.get("x-report-parts"))
        if sp is None:
            raise Stop("the body does not split by X-Report-Parts")
        meta, raw = sp["meta"] or {}, sp["meta_raw"]
        r.ev["meta"] = meta
        r.cell("SEND-meta", "meta = {description, contact, screens: [GeoscapeState x2]}, non-ASCII as raw UTF-8",
               meta == {"description": SEND_DESC, "contact": SEND_CONTACT, "screens": [GEO, GEO]}
               and "Ünïcödé".encode("utf-8") in raw and b"\\u" not in raw, meta)
        r.cell("SEND-pngs", "the png parts are a.png and b.png, in that order",
               sp["pngs"] == [read(png["a"]), read(png["b"])], [len(p) for p in sp["pngs"]])
        z = zip_info(sp["zip"])
        disk = newest_zips(d, "bug")
        info = z.get("info") or {}
        fb = info.get("feedback") or {}
        listed = fb.get("screenshots") or []
        text = (z.get("data") or {}).get("description.txt", b"").decode("utf-8", errors="replace")
        r.ev["zip"] = {"members": z.get("members"), "stored": z.get("stored"), "feedback": fb, "disk": disk,
                       "report": info.get("report"), "description.txt": text[:400], "error": z.get("error")}
        members = ["description.txt", "feedback-info.json", "openxcom.log"]
        r.cell("SEND-zip", "zip part = the bug zip on disk; members %s, no screenshots/ member; report bug; "
               "description.txt holds kind, contact and description" % members,
               z.get("members") == members and not any(m.startswith("screenshots/") for m in z.get("members") or [])
               and len(disk) == 1 and read(disk[0]) == sp["zip"] and info.get("report") == "bug"
               and SEND_DESC in text and SEND_CONTACT in text and "bug" in text.lower()
               and len((z.get("data") or {}).get("openxcom.log", b"")) > 0, r.ev["zip"])
        names = ["screen-01.png", "screen-02.png"]
        lines = [ln.split() for ln in text.splitlines() if ln.startswith("screen-")]
        r.ev["ziplist"] = {"listed": listed, "lines": lines}
        r.cell("SEND-ziplist", "feedback-info.json lists %s with screen %s and a time each; description.txt lists the "
               "same names, screens and times" % (names, GEO),
               [x.get("file") for x in listed] == names and [x.get("screen") for x in listed] == [GEO, GEO]
               and all(x.get("taken") for x in listed)
               and [ln[:2] for ln in lines] == [[n, GEO] for n in names]
               and [" ".join(ln[2:]) for ln in lines] == [x.get("taken") for x in listed], r.ev["ziplist"])
        left = files_in(kind_dir(d, "bug"))
        r.cell("SEND-deleted", "draft.json and both PNGs deleted, the draft empty",
               "draft.json" not in left and not any(f in left for f in files) and after.get("description") == ""
               and after.get("contact") == "" and after.get("shots") == [], {"left": left, "after": after})
        r.cell("SEND-status", "status sent, status text %r" % SENT_TEXT,
               after.get("status") == "sent" and after.get("statusText") == SENT_TEXT and after.get("sending") is False,
               after)
        n = notice(g)
        r.ev["notice"] = n
        r.cell("SEND-notice", "the corner notice [%r] for kind bug" % N_SENT_BUG,
               n.get("visible") is True and n.get("lines") == [N_SENT_BUG] and n.get("feedback") == "bug", n)
        ctx["last_bug_zip"] = sp["zip"]
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_fail500(ctx, results):
    g, relay, d, png = ctx["g"], ctx["relay"], ctx["d"], ctx["png"]
    r = Row("FAIL500", ["FAIL500-kept", "FAIL500-reason", "FAIL500-notice"])
    try:
        q(g, {"cmd": "report_hide_notice"})
        set_draft(g, "bug", "Second report: the craft list is empty.", "kept@example.com")
        if add_shot(g, "bug", png["a"]).get("ok") is not True:
            raise Stop("feedback_add_shot_file a")
        before = fs(g, "bug")
        relay.status = 500
        try:
            _req, after = send_and_wait(g, relay, "bug", relay.count())
        finally:
            relay.status = 200
        files = [s.get("file") for s in after.get("shots") or []]
        left = files_in(kind_dir(d, "bug"))
        r.ev = {"before": before, "after": after, "left": left}
        r.cell("FAIL500-kept", "draft.json, the PNG and the fields stay",
               "draft.json" in left and files and all(f in left for f in files)
               and {k: after.get(k) for k in ("description", "contact", "shots")}
               == {k: before.get(k) for k in ("description", "contact", "shots")}, r.ev)
        r.cell("FAIL500-reason", "status failed, reason refused, http 500, text %r" % (FAILED_TEXT % (R_REFUSED % 500)),
               after.get("status") == "failed" and after.get("reason") == "refused" and after.get("http") == 500
               and after.get("statusText") == FAILED_TEXT % (R_REFUSED % 500), after)
        n = notice(g)
        r.ev["notice"] = n
        r.cell("FAIL500-notice", "the corner notice [%r] for kind bug" % N_FAILED_BUG,
               n.get("visible") is True and n.get("lines") == [N_FAILED_BUG] and n.get("feedback") == "bug", n)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_busy429(ctx, results):
    g, relay, d = ctx["g"], ctx["relay"], ctx["d"]
    r = Row("BUSY429", ["BUSY429-reason"])
    try:
        before = fs(g, "bug")
        relay.status = 429
        try:
            _req, after = send_and_wait(g, relay, "bug", relay.count())
        finally:
            relay.status = 200
        left = files_in(kind_dir(d, "bug"))
        r.ev = {"after": after, "left": left}
        r.cell("BUSY429-reason", "status failed, reason busy, text %r; the draft stays" % (FAILED_TEXT % R_BUSY),
               after.get("status") == "failed" and after.get("reason") == "busy" and after.get("http") == 429
               and after.get("statusText") == FAILED_TEXT % R_BUSY and "draft.json" in left
               and after.get("shots") == before.get("shots") and after.get("description") == before.get("description"),
               r.ev)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_feature(ctx, results):
    g, relay, d, png = ctx["g"], ctx["relay"], ctx["d"], ctx["png"]
    r = Row("FEATURE", ["FEATURE-header", "FEATURE-separate"])
    try:
        bug_before = fs(g, "bug")
        bug_files_before = files_in(kind_dir(d, "bug"))
        set_draft(g, "feature", "Please add a night vision filter.", "")
        if add_shot(g, "feature", png["b"]).get("ok") is not True:
            raise Stop("feedback_add_shot_file b")
        mid = fs(g, "feature")
        feature_files = files_in(kind_dir(d, "feature"))
        req, after = send_and_wait(g, relay, "feature", relay.count())
        sp = split_feedback(req) or {}
        h = req.get("headers") or {}
        r.ev = {"headers": h, "meta": sp.get("meta"), "feature files": feature_files, "after": after}
        r.cell("FEATURE-header", "X-Report-Kind feature, meta = the feature draft, its PNG sent",
               h.get("x-report-kind") == "feature" and after.get("status") == "sent"
               and sp.get("meta") == {"description": "Please add a night vision filter.", "contact": "", "screens": [GEO]}
               and sp.get("pngs") == [read(png["b"])], r.ev)
        bug_after = fs(g, "bug")
        r.cell("FEATURE-separate", "the feature draft lived in feedback/feature; the bug draft and its files are "
               "untouched",
               "draft.json" in feature_files and any(f == (mid.get("shots") or [{}])[0].get("file") for f in feature_files)
               and files_in(kind_dir(d, "bug")) == bug_files_before
               and {k: bug_after.get(k) for k in ("description", "contact", "shots")}
               == {k: bug_before.get(k) for k in ("description", "contact", "shots")},
               {"bug before": bug_files_before, "bug after": files_in(kind_dir(d, "bug"))})
        ctx["last_feature_zip"] = sp.get("zip")
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_race(ctx, results):
    g, relay, d, png = ctx["g"], ctx["relay"], ctx["d"], ctx["png"]
    r = Row("RACE", ["RACE-refused", "RACE-snapshot"])
    try:
        before = fs(g, "bug")  # FAIL500's draft: one PNG
        n0 = relay.count()
        relay.delay = RACE_DELAY
        try:
            must(g, {"cmd": "feedback_send", "kind": "bug"})
            if len(relay.wait(n0 + 1, timeout=W_SEND)) < n0 + 1:
                raise Stop("no request at the mock")
            mid = fs(g, "bug")
            tries = {
                "set": q(g, {"cmd": "feedback_set", "kind": "bug", "description": "Changed during the send."}),
                "add": q(g, {"cmd": "feedback_add_shot_file", "kind": "bug", "path": png["b"]}),
                "remove": q(g, {"cmd": "feedback_remove_shot", "kind": "bug", "index": 0}),
                "clear": q(g, {"cmd": "feedback_clear", "kind": "bug"}),
                "send": q(g, {"cmd": "feedback_send", "kind": "bug"})}
            mid2 = fs(g, "bug")
            still = mid2.get("status")
        finally:
            relay.delay = 0.0
        r.ev = {"mid": mid, "tries": tries, "status after tries": still}
        r.cell("RACE-refused", "while sending: status sending and every change and a second send refused; the draft "
               "unchanged",
               mid.get("status") == "sending" and mid.get("sending") is True and still == "sending"
               and all(v.get("ok") is not True and v.get("error") for v in tries.values())
               and {k: mid2.get(k) for k in ("description", "contact", "shots")}
               == {k: before.get(k) for k in ("description", "contact", "shots")}, r.ev)
        wait("the held send to finish", lambda: fs(g, "bug").get("status") not in (None, "sending"), W_SEND)
        after = fs(g, "bug")
        reqs = relay.wait(relay.count())
        sp = split_feedback(reqs[n0]) or {}
        r.ev.update({"after": after, "requests": len(reqs) - n0, "meta": sp.get("meta")})
        r.cell("RACE-snapshot", "one request with the text and PNG from before the refused changes; then sent",
               len(reqs) - n0 == 1 and (sp.get("meta") or {}).get("description") == before.get("description")
               and sp.get("pngs") == [read(png["a"])] and after.get("status") == "sent", r.ev)
        ctx["last_bug_zip"] = sp.get("zip")
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_limits(ctx, results):
    g, d, png = ctx["g"], ctx["d"], ctx["png"]
    r = Row("LIMITS", ["LIMITS-count", "LIMITS-image"])
    try:
        if fs(g, "bug").get("shots"):
            must(g, {"cmd": "feedback_clear", "kind": "bug"})
        set_draft(g, "bug", "Limits.", "")
        adds = [add_shot(g, "bug", png["s%d" % i]) for i in range(10)]
        files10 = files_in(kind_dir(d, "bug"))
        eleventh = add_shot(g, "bug", png["s10"])
        st = fs(g, "bug")
        r.ev["count"] = {"adds ok": [a.get("ok") for a in adds], "11th": eleventh, "shots": len(st.get("shots") or []),
                         "files before": len(files10), "files after": len(files_in(kind_dir(d, "bug")))}
        r.cell("LIMITS-count", "10 PNGs added, the 11th refused as full with no new file",
               all(a.get("ok") is True for a in adds) and eleventh.get("ok") is not True
               and eleventh.get("result") == "full" and len(st.get("shots") or []) == 10
               and files_in(kind_dir(d, "bug")) == files10, r.ev["count"])
        for _ in range(9):
            must(g, {"cmd": "feedback_remove_shot", "kind": "bug", "index": 0})
        st = fs(g, "bug")
        kept = st.get("imageBytes")
        new = len(read(png["s11"]))
        lim1 = must(g, {"cmd": "feedback_image_limit", "bytes": kept + new - 1})
        over = add_shot(g, "bug", png["s11"])
        st_over = fs(g, "bug")
        lim2 = must(g, {"cmd": "feedback_image_limit", "bytes": kept + new})
        fits = add_shot(g, "bug", png["s11"])
        st_fits = fs(g, "bug")
        lim3 = must(g, {"cmd": "feedback_image_limit", "bytes": 0})
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        cleared = fs(g, "bug")
        left = files_in(kind_dir(d, "bug"))
        r.ev["image"] = {"kept bytes": kept, "new": new, "limit1": lim1, "over": over,
                         "over state": {k: st_over.get(k) for k in ("status", "statusText", "imageBytes")},
                         "fits": fits, "fits bytes": st_fits.get("imageBytes"), "limit3": lim3,
                         "cleared": {k: cleared.get(k) for k in ("description", "shots")}, "left": left}
        r.cell("LIMITS-image", "one byte over the limit refused as too large (status text %r); exactly at the limit "
               "added; limit 0 restores %d; clear empties the draft and its files" % (TOO_LARGE, IMAGE_LIMIT),
               len(st.get("shots") or []) == 1 and over.get("ok") is not True and over.get("result") == "too_large"
               and st_over.get("status") == "too_large" and st_over.get("statusText") == TOO_LARGE
               and st_over.get("imageBytes") == kept and fits.get("ok") is True and st_fits.get("imageBytes") == kept + new
               and lim3.get("imageLimit") == IMAGE_LIMIT and lim3.get("default") == IMAGE_LIMIT
               and cleared.get("description") == "" and cleared.get("shots") == []
               and not any(f.endswith(".png") or f == "draft.json" for f in left), r.ev["image"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_session(ctx, results):
    g, relay = ctx["g"], ctx["relay"]
    r = Row("SESSION", ["SESSION-screen"])
    try:
        wait("the geoscape on top", lambda: lw(g)[0] == GEO)
        must(g, {"cmd": "click_widget", "match": "options"})
        wait("the pause menu on top", lambda: lw(g)[0] == PAUSE)
        set_draft(g, "bug", "Sent from the pause menu.", "")
        top = lw(g)[0]
        req, after = send_and_wait(g, relay, "bug", relay.count())
        sp = split_feedback(req) or {}
        info = zip_info(sp.get("zip") or b"").get("info") or {}
        r.ev = {"top at send": top, "session": info.get("session"), "status": after.get("status")}
        r.cell("SESSION-screen", "with the pause menu on top, feedback-info.json session.screen = %s" % GEO,
               top == PAUSE and (info.get("session") or {}).get("screen") == GEO and after.get("status") == "sent", r.ev)
        ctx["last_bug_zip"] = sp.get("zip")
        if tcr.ready(g, "CANCEL")[0] is None:
            raise Stop("the pause menu's CANCEL not shown")
        must(g, {"cmd": "click_widget", "match": "cancel"})
        wait("the pause menu to close", lambda: lw(g)[0] == GEO)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_zips(ctx, results):
    d = ctx["d"]
    r = Row("ZIPS", ["ZIPS-newest"])
    bug, feature = newest_zips(d, "bug"), newest_zips(d, "feature")
    r.ev = {"bug": [os.path.basename(p) for p in bug], "feature": [os.path.basename(p) for p in feature],
            "all": files_in(os.path.join(d, "feedback-reports"))}
    r.cell("ZIPS-newest", "one bug zip (the last bug request's) and one feature zip (the feature request's)",
           len(bug) == 1 and len(feature) == 1 and ctx.get("last_bug_zip") and read(bug[0]) == ctx["last_bug_zip"]
           and ctx.get("last_feature_zip") and read(feature[0]) == ctx["last_feature_zip"], r.ev)
    r.end(results)


def prepare_restart(ctx):
    """the bug draft that must survive the restart; returns its feedback_state"""
    g, png = ctx["g"], ctx["png"]
    set_draft(g, "bug", "Survives a restart.\nLine two.", "restart@example.com")
    for k in ("a", "b"):
        if add_shot(g, "bug", png[k]).get("ok") is not True:
            raise Stop("feedback_add_shot_file %s" % k)
    return fs(g, "bug")


# ---- boot B rows ---------------------------------------------------------------------------------------------------

def plant_between_boots(d, png):
    bug, feature = kind_dir(d, "bug"), kind_dir(d, "feature")
    os.makedirs(bug, exist_ok=True)
    os.makedirs(feature, exist_ok=True)
    with open(os.path.join(bug, "shot-1.png"), "wb") as f:
        f.write(read(png["s0"]))
    with open(os.path.join(bug, "draft.json.tmp"), "wb") as f:
        f.write(b'{"version": 1, "description": "half written')
    with open(os.path.join(feature, "draft.json"), "wb") as f:
        f.write(b"{ this is not a draft")
    with open(os.path.join(feature, "shot-2.png"), "wb") as f:
        f.write(read(png["s1"]))


def row_restart(ctx, results):
    g, d, saved = ctx["g"], ctx["d"], ctx.get("saved") or {}
    r = Row("RESTART", ["RESTART-draft"])
    st = fs(g, "bug")
    keys = ("description", "contact", "shots")
    r.ev = {"saved": {k: saved.get(k) for k in keys}, "read back": {k: st.get(k) for k in keys}}
    r.cell("RESTART-draft", "the bug draft reads back after the restart: description, contact, shots (file, bytes, "
           "size, depth, corners)",
           bool(saved.get("shots")) and len(saved["shots"]) == 2 and {k: st.get(k) for k in keys}
           == {k: saved.get(k) for k in keys}, r.ev)
    r.end(results)


def row_load(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("LOAD", ["LOAD-sweep", "LOAD-corrupt"])
    st = fs(g, "bug")  # the bug draft was loaded by RESTART already; the sweep ran then
    bug_left = files_in(kind_dir(d, "bug"))
    listed = [s.get("file") for s in st.get("shots") or []]
    r.ev["bug"] = {"left": bug_left, "listed": listed}
    r.cell("LOAD-sweep", "the unlisted shot-1.png and draft.json.tmp deleted, draft.json and the listed PNGs kept",
           "shot-1.png" not in bug_left and "draft.json.tmp" not in bug_left and "draft.json" in bug_left
           and len(listed) == 2 and all(f in bug_left for f in listed), r.ev["bug"])
    fst = fs(g, "feature")
    feature_left = files_in(kind_dir(d, "feature"))
    renamed = [f for f in feature_left if re.match(r"^draft-unreadable-.+\.json$", f)]
    r.ev["feature"] = {"left": feature_left, "state": {k: fst.get(k) for k in ("description", "shots")}}
    r.cell("LOAD-corrupt", "the unparsable draft.json renamed draft-unreadable-<time>.json with its bytes, shot-2.png "
           "kept, the feature draft empty",
           len(renamed) == 1 and read(os.path.join(kind_dir(d, "feature"), renamed[0])) == b"{ this is not a draft"
           and "draft.json" not in feature_left and "shot-2.png" in feature_left
           and fst.get("description") == "" and fst.get("shots") == [], r.ev["feature"])
    r.end(results)


def row_nourl(ctx, results):
    g, relay, d = ctx["g"], ctx["relay"], ctx["d"]
    r = Row("NOURL", ["NOURL-failed"])
    try:
        q(g, {"cmd": "report_hide_notice"})
        n0 = relay.count()
        before = fs(g, "bug")
        must(g, {"cmd": "feedback_send", "kind": "bug"})
        wait("the send to finish", lambda: fs(g, "bug").get("status") not in (None, "sending"), W_SEND)
        after = fs(g, "bug")
        n = notice(g)
        time.sleep(W_QUIET)
        left = files_in(kind_dir(d, "bug"))
        r.ev = {"after": after, "notice": n, "requests +": relay.count() - n0, "left": left}
        r.cell("NOURL-failed", "status failed, reason offline, text %r; nothing at the mock; the draft stays; the notice "
               "[%r]" % (FAILED_TEXT % R_OFFLINE, N_FAILED_BUG),
               after.get("status") == "failed" and after.get("reason") == "offline" and after.get("http") == 0
               and after.get("statusText") == FAILED_TEXT % R_OFFLINE and relay.count() == n0
               and "draft.json" in left and after.get("shots") == before.get("shots")
               and n.get("visible") is True and n.get("lines") == [N_FAILED_BUG] and n.get("feedback") == "bug", r.ev)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- boot C row ----------------------------------------------------------------------------------------------------

def bg_share(path, rect, scale):
    """the share of the notice rect's pixels (in the window screenshot) that are the notice background"""
    try:
        with open(path, "rb") as f:
            w, h, _depth, pixel = read_png(f.read())
    except (OSError, ValueError) as e:
        return {"error": short(e, 120)}
    x0, y0 = int(rect.get("x", 0) * scale), int(rect.get("y", 0) * scale)
    x1, y1 = min(w, int((rect.get("x", 0) + rect.get("w", 0)) * scale)), min(h, int((rect.get("y", 0) + rect.get("h", 0)) * scale))
    total = hits = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            total += 1
            if all(abs(c - t) <= 6 for c, t in zip(pixel(x, y), NOTICE_BG)):
                hits += 1
    return {"share": round(hits / total, 3) if total else 0.0, "pixels": total, "shot": [w, h]}


def shot_notice(g, d, name, rect, scale):
    p = os.path.join(d, "%s.png" % name)
    must(g, {"cmd": "screenshot", "path": p})
    return bg_share(p, rect, scale)


def row_frame32(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("FRAME32", ["FRAME32-desync", "FRAME32-feedback"])
    try:
        frame = fs(g, "bug").get("frame") or {}
        r.ev["frame"] = frame
        r.ev["screen_pixels"] = len(q(g, {"cmd": "screen_pixels", "x": 0, "y": 0, "w": 4, "h": 2}).get("pixels") or [])
        scale = 640.0 / frame["w"] if frame.get("w") else 2.0
        must(g, {"cmd": "report_notice", "kind": "battle", "outcome": "sent", "repaired": True})
        try:
            wait("the desync notice drawn", lambda: (notice(g).get("rect") or {}).get("w", 0) > 0
                 and notice(g).get("visible") is True, W_STEP)
        except Stop as e:
            r.ev["wait desync"] = str(e)
        n = notice(g)
        rect = n.get("rect") or {}
        shown = shot_notice(g, d, "frame32-desync", rect, scale)
        q(g, {"cmd": "report_hide_notice"})
        time.sleep(0.5)
        hidden = shot_notice(g, d, "frame32-none", rect, scale)
        r.ev["desync"] = {"notice": n, "shown": shown, "hidden": hidden}
        r.cell("FRAME32-desync", "frame bpp 32; the desync notice's rect is >= 50 % notice background, < 5 % with it "
               "hidden", frame.get("bpp") == 32 and rect.get("w", 0) > 0 and shown.get("share", 0) >= 0.5
               and hidden.get("share", 1) < 0.05, r.ev["desync"])
        set_draft(g, "bug", "Notice on a 32-bit frame.", "")
        rect_before = notice(g).get("rect") or {}
        must(g, {"cmd": "feedback_send", "kind": "bug"})

        def feedback_drawn():
            # the game lays the notice's rect out when it draws the notice, so until the first frame after the send
            # the rect is still the desync notice's (two lines high: the one-line feedback notice's rect differs)
            n = notice(g)
            rect_now = n.get("rect") or {}
            return (n.get("feedback") == "bug" and n.get("visible") is True and rect_now.get("w", 0) > 0
                    and rect_now != rect_before)
        try:
            wait("the feedback notice drawn", feedback_drawn, W_STEP)
        except Stop as e:
            r.ev["wait feedback"] = str(e)
        n2 = notice(g)
        rect2 = n2.get("rect") or {}
        shown2 = shot_notice(g, d, "frame32-feedback", rect2, scale)
        q(g, {"cmd": "report_hide_notice"})
        r.ev["feedback"] = {"notice": n2, "rect before": rect_before, "shown": shown2}
        r.cell("FRAME32-feedback", "frame bpp 32; the failed send's feedback notice's rect is >= 50 % notice background",
               frame.get("bpp") == 32 and n2.get("feedback") == "bug" and rect2.get("w", 0) > 0
               and shown2.get("share", 0) >= 0.5, r.ev["feedback"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- boots ---------------------------------------------------------------------------------------------------------

BOOT_A_ROWS = (row_send, row_fail500, row_busy429, row_feature, row_race, row_limits, row_session, row_zips)
BOOT_B_ROWS = (row_restart, row_load, row_nourl)
BOOT_C_ROWS = (row_frame32,)
ALL_CELLS = ["SEND-probe", "SEND-headers", "SEND-parts", "SEND-meta", "SEND-pngs", "SEND-zip", "SEND-ziplist",
             "SEND-deleted",
             "SEND-status", "SEND-notice", "FAIL500-kept", "FAIL500-reason", "FAIL500-notice", "BUSY429-reason",
             "FEATURE-header", "FEATURE-separate", "RACE-refused", "RACE-snapshot", "LIMITS-count", "LIMITS-image",
             "SESSION-screen", "ZIPS-newest", "RESTART-draft", "LOAD-sweep", "LOAD-corrupt", "NOURL-failed",
             "FRAME32-desync", "FRAME32-feedback", "no_crash"]


def spawn(name, d, relay_url):
    g = GameClient(name, None, d)
    old = os.environ.pop("OXC_REPORT_URL", None)
    if relay_url:
        os.environ["OXC_REPORT_URL"] = relay_url
    try:
        g.spawn()
    finally:
        os.environ.pop("OXC_REPORT_URL", None)
        if old is not None:
            os.environ["OXC_REPORT_URL"] = old
    return g


def boot_menu(g, d):
    try:
        g.connect(timeout=W_BOOT)
        which, seq = tcr.settle(g, W_BOOT)
        if which == "menu":
            return True
        print("CAPTURE boot %s: %s" % (g.name, js({"settled": which, "tops": seq, "log": tcr.log_lines(d, tags=None, n=40)})),
              flush=True)
    except Exception as e:
        print("CAPTURE boot %s: %s" % (g.name, js({"error": short(e), "log": tcr.log_lines(d, tags=None, n=40)})), flush=True)
    return False


def to_geoscape(g):
    try:
        must(g, {"cmd": "open_new_game", "mode": "solo"})
        wait("the new game screen", lambda: lw(g)[0] == "NewGameState")
        must(g, {"cmd": "newgame_ok"})
        wait("base placement", lambda: lw(g)[0] == "BuildNewBaseState", 60)
        must(g, {"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "Base"})
        wait("the geoscape", lambda: lw(g)[0] == GEO, 60)
        q(g, {"cmd": "geo_set_speed", "idx": 0})
        return True
    except Stop as e:
        print("CAPTURE geoscape: %s" % js({"stop": str(e), "stack": tcr.stack(g)}), flush=True)
        return False


def shut(g, rcs):
    try:
        g.shutdown()
    except Exception as e:
        print("shutdown %s: %s" % (g.name, short(e, 200)), flush=True)
    rcs[g.name] = g.proc.poll() if g.proc else None


def main():
    t0, c0, crash0, results, rcs = time.time(), tcr.cpu_now(), tcr.crash_names(), {}, {}
    print("[test_player_report_send] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE, harness.cpu_load()),
          flush=True)
    d = make_user_dir("player_report_send")
    png = write_pngs(d)
    with MockRelay() as relay:
        ctx = {"relay": relay, "d": d, "png": png}
        g = spawn("player-report-send", d, relay.url)
        ctx["g"] = g
        if boot_menu(g, d) and to_geoscape(g):
            for fn in BOOT_A_ROWS:
                run_row(fn, ctx, results)
            try:
                ctx["saved"] = prepare_restart(ctx)
            except Stop as e:
                print("CAPTURE restart draft: %s" % e, flush=True)
        shut(g, rcs)
        plant_between_boots(d, png)

        g = spawn("player-report-send-b", d, None)
        ctx["g"] = g
        if boot_menu(g, d):
            for fn in BOOT_B_ROWS:
                run_row(fn, ctx, results)
        shut(g, rcs)

        dc = make_user_dir("player_report_send_hqx", options={"useHQXFilter": True})
        g = spawn("player-report-send-hqx", dc, None)
        ctx.update({"g": g, "d": dc})
        if boot_menu(g, dc):
            for fn in BOOT_C_ROWS:
                run_row(fn, ctx, results)
        shut(g, rcs)
    new = sorted(tcr.crash_names() - crash0)
    results["no_crash"] = not new and all(rc == 0 for rc in rcs.values()) and len(rcs) == 3
    print("%s no_crash: no new crash_* file and every boot exited 0 (seen: new %s, exit codes %s)"
          % ("PASS" if results["no_crash"] else "FAIL", new, rcs), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_player_report_send: %d/%d cells passed (fail=%s) in %.1fs, cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, tcr.cpu_pct(c0, tcr.cpu_now())),
        flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
