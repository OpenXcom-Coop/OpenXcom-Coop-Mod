"""test_player_report_form.py: the bug report and feature request form (FeedbackState), opened by the feedback_open
hook as the pause menu's buttons open it. Every key, click and mouse move is a real SDL event (inject_input); the
feedback_form_state probe reads the form (texts, boxes, focus, slots, buttons, hint and status lines, read-only, the
CLEAR question) and feedback_state reads the draft. Sends go to report_relay_mock.MockRelay (OXC_REPORT_URL), never
the real relay; screenshots are small PNG files the test writes (png_helper) and adds with feedback_add_shot_file.
One boot, user dir player_report_form: row MENU at the main menu with no game loaded, then a solo campaign on the
geoscape (clock at its slowest) for the rest.
Rows and cells:
  MENU    MENU-open        the bug form opens over the main menu with no game: it is on top, the main menu under it,
                           the main menu's colours, the title, and typed text lands in the description box
          MENU-close       Escape closes it back to the main menu and the draft keeps the text
  TITLES  TITLES-bug       title REPORT A BUG, the bug labels, buttons ADD SCREENSHOT / CLEAR / CLOSE / SEND,
                           SCREENSHOTS 0/10, the game's colours
          TITLES-feature   title REQUEST A FEATURE and the feature labels, each different from the bug form's
          TITLES-layout    every control lies inside the window's frame (5..315 x 5..195) and no two overlap; the
                           description box shows at least 8 lines
  TYPE    TYPE-box         typed text with two line breaks reads back exactly in the description box, caret at the end
          TYPE-draft       the draft and draft.json on disk hold the text within 2.5 s of the last key
  CONTACT CONTACT-typed    after Tab, typed text lands in the contact box and the draft; Enter there adds nothing
          CONTACT-limit    95 characters set by the hook, 10 typed: the first 5 go in (100)
  CLOSE   CLOSE-button     a click on CLOSE closes the form; reopened, both boxes hold the same text
          CLOSE-esc-description  Escape with the description focused closes it and keeps both texts
          CLOSE-esc-contact      Escape with the contact box focused closes it and keeps both texts
  HINT    HINT-focus       with the description focused and the mouse over no control, the hint is the description's
          HINT-add         the mouse moved over ADD SCREENSHOT: its hint naming F12 and Shift+F12; focus unchanged
          HINT-back        the mouse moved off: the description's hint again
          HINT-each        over CLEAR, SEND, the contact box and a filled slot: their hints; over an empty slot and
                           over CLOSE: the focused box's hint
  BLANK   BLANK-line       SEND on the feature form with only spaces and a line break: "Describe your idea first."
          BLANK-nothing    nothing reaches the mock and the draft's status stays idle
  SHOTS   SHOTS-three      3 screenshots added by the hook: 3 filled slots, SCREENSHOTS 3/10, each thumbnail's middle
                           has its picture's main colour (a palette PNG and two RGB PNGs)
          SHOTS-remove     a click on the second slot removes that screenshot and its file; the others stay in order
  CLEAR   CLEAR-question   CLEAR asks "Clear this report? ..." with YES and NO
          CLEAR-no         NO keeps both texts, the screenshots and their files
          CLEAR-yes        YES empties both boxes and the slots, the draft, and deletes draft.json and the PNGs
  SEND    (the form opened over the pause menu over the geoscape; the mock holds its answer SEND_DELAY s)
          SEND-sending     while the mock holds: the status line "Sending..." and the form is read-only
          SEND-sent        "Sent. Thank you!"; the request carries the typed texts and both screenshots; the report's
                           screen (feedback-info.json session.screen) is GeoscapeState
          SEND-empty       the form is empty again (boxes, slots, SCREENSHOTS 0/10) and no longer read-only
          SEND-no-notice   no corner notice: the form was open when the answer came
  FAIL    FAIL-reason      the mock answers 500: the status line names the refusal
          FAIL-kept        the text stays in the box, the draft and draft.json; the form is editable; no notice
  READONLY (the mock holds its answer RO_DELAY s)
          RO-edits         while sending: typing and Backspace change nothing, Left still moves the caret, a click on
                           a slot removes nothing, CLEAR asks nothing, ADD SCREENSHOT and SEND do nothing
          RO-reopen        closed with Escape and reopened during the send: "Sending..." and read-only
          RO-done          after the answer: "Sent. Thank you!", empty, editable
  NOTICE  NOTICE-shown     the feature form closed during its send: the corner notice "Feature request sent"
          NOTICE-click     a click on the notice opens the feature form and hides the notice
  no_crash  no new crash_* file and the boot exited 0
A boot that does not reach its first screen fails every cell of its rows with ONE CAPTURE line. Polls 0.05 s, waits
bounded. ONE EVIDENCE line per row, one PASS/FAIL line per cell. One run, in the foreground, no skip path; exit 0 iff
every cell passes, else 2.
"""
import json
import os
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_player_report_send as tprs  # noqa: E402
from harness import make_user_dir  # noqa: E402
from png_helper import png_palette, png_rgb  # noqa: E402
from report_relay_mock import MockRelay, split_feedback  # noqa: E402

POLL, W_BOOT, W_STEP, W_SEND, W_QUIET = 0.05, 60.0, 5.0, 20.0, 0.4
SEND_DELAY, RO_DELAY, NOTICE_DELAY = 1.5, 6.0, 2.5
K_BACKSPACE, K_TAB, K_RETURN, K_ESCAPE, K_LEFT = 8, 9, 13, 27, 276
MENU, GEO, PAUSE, FORM = "MainMenuState", "GeoscapeState", "PauseState", "FeedbackState"
T = {  # the form's texts (STR_COOP_FEEDBACK_*)
    "TITLE_BUG": "REPORT A BUG", "TITLE_FEATURE": "REQUEST A FEATURE",
    "DESCRIPTION_BUG": "What went wrong? (required)",
    "DESCRIPTION_FEATURE": "What would you like added or changed? (required)",
    "CONTACT_BUG": "Discord name or email, to hear when it is fixed (optional)",
    "CONTACT_FEATURE": "Discord name or email, to hear when it is added (optional)",
    "SCREENSHOTS": "SCREENSHOTS %d/10",
    "BUTTONS": ["ADD SCREENSHOT", "CLEAR", "CLOSE", "SEND"],
    "HINT_DESCRIPTION": "Say what you did, what happened and what you expected.",
    "HINT_CONTACT": "Only the developers see this.",
    "HINT_ADD_SCREENSHOT": "This window closes. Go to the screen you want to show and press F12 to attach it, or "
                           "Shift+F12 to come back without one.",
    "HINT_THUMBNAIL": "Click a screenshot to remove it.",
    "HINT_SEND": "Sends your text, screenshots, game log, mod list and settings to the developers.",
    "HINT_CLEAR": "Deletes this report's text and screenshots.",
    "NEED_DESCRIPTION_FEATURE": "Describe your idea first.",
    "SENDING": "Sending...", "SENT": "Sent. Thank you!",
    "FAILED_500": "Could not send: the report server refused it (500). Your report is kept, so you can try again later.",
    "CLEAR_QUESTION": "Clear this report? Its text and screenshots are deleted.",
    "NOTICE_SENT_FEATURE": "Feature request sent",
}
TYPE_TEXT = "The radar shows two bases.\nIt happened after a reload.\nThird line"
CONTACT_TEXT = "tester#1234"
q, js, short = tcr.q, tcr.js, tcr.short
Row, run_row = tprs.Row, tprs.run_row


class Stop(Exception):
    """a step's wait timed out or a hook failed: the row ends here"""


def wait_for(what, pred, timeout=W_STEP):
    t0 = time.time()
    while time.time() - t0 < timeout:
        got = pred()
        if got:
            return got
        time.sleep(POLL)
    raise Stop("%s not within %.0f s" % (what, timeout))


def must(g, obj):
    r = q(g, obj)
    if r.get("ok") is not True:
        raise Stop("%s: %s" % (obj.get("cmd"), js(r)[:300]))
    return r


def ffs(g):
    return q(g, {"cmd": "feedback_form_state"})


def form(g):
    return ffs(g).get("form") or {}


def fs(g, kind):
    return q(g, {"cmd": "feedback_state", "kind": kind})


def notice(g):
    return q(g, {"cmd": "report_state"}).get("notice") or {}


def kind_dir(d, kind):
    return os.path.join(d, "xcom1", "feedback", kind)


def files_in(folder):
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


def disk_draft(d, kind):
    try:
        with open(os.path.join(kind_dir(d, kind), "draft.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def key(g, sym, uni=0):
    must(g, {"cmd": "inject_input", "kind": "key", "key": sym, "unicode": uni})


def type_text(g, s):
    """one key per character: a line break is Enter, a capital the letter's key"""
    for ch in s:
        if ch == "\n":
            key(g, K_RETURN, 13)
        else:
            o = ord(ch)
            key(g, ord(ch.lower()) if o < 128 else 0, o)


def window_xy(s, lx, ly):
    sc = s["screen"]
    return int(lx * sc["xScale"] + sc["left"]), int(ly * sc["yScale"] + sc["top"])


def click_rect(g, s, rect):
    x, y = window_xy(s, rect["x"] + rect["w"] / 2.0, rect["y"] + rect["h"] / 2.0)
    must(g, {"cmd": "inject_input", "kind": "click", "x": x, "y": y})


def move_to(g, s, lx, ly):
    x, y = window_xy(s, lx, ly)
    must(g, {"cmd": "inject_input", "kind": "motion", "x": x, "y": y})


def move_over(g, s, rect):
    move_to(g, s, rect["x"] + rect["w"] / 2.0, rect["y"] + rect["h"] / 2.0)


def expect(g, what, check, timeout=W_STEP):
    """poll the probe until check(state) holds -> the state; Stop with the last state seen otherwise"""
    seen = {}

    def ok():
        s = ffs(g)
        seen["s"] = s
        return s if check(s) else None
    try:
        return wait_for(what, ok, timeout)
    except Stop:
        f = (seen.get("s") or {}).get("form") or {}
        raise Stop("%s; seen top %s, form %s" % (what, (seen.get("s") or {}).get("topState"),
                   js({k: f.get(k) for k in ("kind", "focused", "status", "hint", "readOnly", "shotsText")})[:400]))


def quiet(g):
    time.sleep(W_QUIET)
    return ffs(g)


def close_forms(g):
    """Escape until no form and no CLEAR question is open (a failed row may leave one)"""
    for _ in range(4):
        s = ffs(g)
        if not s.get("open") and not (s.get("question") or {}).get("open"):
            return
        if s.get("topState") not in (FORM, "FeedbackClearState") and not (s.get("question") or {}).get("open"):
            return
        key(g, K_ESCAPE, 27)
        before = s.get("states")
        wait_for("Escape to close a screen", lambda: ffs(g).get("states") != before)


def open_form(g, kind):
    """a fresh form of kind on top, set up (init ran) with the description focused -> the probe"""
    close_forms(g)
    must(g, {"cmd": "feedback_open", "kind": kind})
    s = expect(g, "the %s form on top" % kind, lambda s: s.get("top") and (s.get("form") or {}).get("kind") == kind
               and (s.get("form") or {}).get("inited") and (s.get("form") or {}).get("focused") == "description")
    time.sleep(0.25)
    return s


def close_form(g):
    key(g, K_ESCAPE, 27)
    wait_for("the form closed", lambda: not ffs(g).get("open"))


# ---- the test's screenshots ------------------------------------------------------------------------------------

def write_pngs(d):
    folder = os.path.join(d, "test-pngs")
    os.makedirs(folder, exist_ok=True)
    out = {
        "red": png_palette(64, 40, [(0, 0, 0), (230, 20, 20)], lambda x, y: 1),
        "green": png_rgb(64, 40, lambda x, y: (20, 220, 20)),
        "blue": png_rgb(64, 40, lambda x, y: (20, 20, 230)),
        "grey": png_rgb(48, 30, lambda x, y: (120, 120, 120)),
    }
    paths = {}
    for k, data in out.items():
        paths[k] = os.path.join(folder, "%s.png" % k)
        with open(paths[k], "wb") as f:
            f.write(data)
    return paths


def add_shot(g, kind, path):
    r = q(g, {"cmd": "feedback_add_shot_file", "kind": kind, "path": path})
    if r.get("ok") is not True:
        raise Stop("feedback_add_shot_file %s: %s" % (os.path.basename(path), js(r)[:200]))
    return r.get("file")


def shot_files(g, kind):
    return [s.get("file") for s in fs(g, kind).get("shots") or []]


def box(s, name):
    return (s.get("form") or {}).get(name) or {}


# ---- rows ----------------------------------------------------------------------------------------------------------

def row_menu(ctx, results):
    g = ctx["g"]
    r = Row("MENU", ["MENU-open", "MENU-close"])
    try:
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        s = open_form(g, "bug")
        type_text(g, "Menu note")
        s = expect(g, "the typed text in the box", lambda s: box(s, "description").get("text") == "Menu note")
        f = s["form"]
        r.ev["open"] = {"states": s.get("states"), "save": s.get("save"), "palette": f.get("paletteSource"),
                        "title": f.get("title"), "text": box(s, "description").get("text")}
        r.cell("MENU-open", "the form on top over %s, no game loaded, the main menu's colours, title %r, typed text "
               "in the box" % (MENU, T["TITLE_BUG"]),
               s.get("top") and (s.get("states") or [])[-2:] == [MENU, FORM] and s.get("save") is False
               and f.get("paletteSource") == "menu" and f.get("title") == T["TITLE_BUG"], r.ev["open"])
        close_form(g)
        top = ffs(g).get("topState")
        st = fs(g, "bug")
        r.ev["close"] = {"top": top, "draft": st.get("description")}
        r.cell("MENU-close", "Escape closes the form back to %s; the draft keeps the text" % MENU,
               top == MENU and st.get("description") == "Menu note", r.ev["close"])
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def inside(rect):
    return rect["x"] >= 5 and rect["y"] >= 5 and rect["x"] + rect["w"] <= 315 and rect["y"] + rect["h"] <= 195


def overlap(a, b):
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def row_titles(ctx, results):
    g = ctx["g"]
    r = Row("TITLES", ["TITLES-bug", "TITLES-feature", "TITLES-layout"])
    try:
        sb = open_form(g, "bug")
        fb = sb["form"]
        sf = open_form(g, "feature")
        ff = sf["form"]
        names = ("title", "descriptionLabel", "contactLabel", "shotsText", "paletteSource")
        r.ev["bug"] = {k: fb.get(k) for k in names}
        r.ev["bug"]["buttons"] = [fb["buttons"][b]["text"] for b in ("add", "clear", "close", "send")]
        r.ev["feature"] = {k: ff.get(k) for k in names}
        r.cell("TITLES-bug", "bug form: %r, %r, %r, buttons %s, %r, the game's colours"
               % (T["TITLE_BUG"], T["DESCRIPTION_BUG"], T["CONTACT_BUG"], T["BUTTONS"], T["SCREENSHOTS"] % 0),
               fb.get("title") == T["TITLE_BUG"] and fb.get("descriptionLabel") == T["DESCRIPTION_BUG"]
               and fb.get("contactLabel") == T["CONTACT_BUG"] and r.ev["bug"]["buttons"] == T["BUTTONS"]
               and fb.get("shotsText") == T["SCREENSHOTS"] % 0 and fb.get("paletteSource") == "game", r.ev["bug"])
        r.cell("TITLES-feature", "feature form: %r, %r, %r, each unlike the bug form's"
               % (T["TITLE_FEATURE"], T["DESCRIPTION_FEATURE"], T["CONTACT_FEATURE"]),
               ff.get("title") == T["TITLE_FEATURE"] and ff.get("descriptionLabel") == T["DESCRIPTION_FEATURE"]
               and ff.get("contactLabel") == T["CONTACT_FEATURE"]
               and all(ff.get(k) != fb.get(k) for k in ("title", "descriptionLabel", "contactLabel")), r.ev["feature"])
        rects = {"description": ff["description"]["rect"], "contact": ff["contact"]["rect"]}
        rects.update({"button " + k: v["rect"] for k, v in ff["buttons"].items()})
        rects.update({"slot %d" % s["index"]: s["rect"] for s in ff["slots"]})
        rects.update({"text " + k: v for k, v in ff["textRects"].items()})
        outside = [k for k, v in rects.items() if not inside(v)]
        keys = sorted(rects)
        clashes = [[a, b] for i, a in enumerate(keys) for b in keys[i + 1:] if overlap(rects[a], rects[b])]
        r.ev["layout"] = {"rects": rects, "outside": outside, "overlaps": clashes,
                          "visibleLines": ff["description"]["visibleLines"]}
        r.cell("TITLES-layout", "every control inside 5..315 x 5..195, no two overlap, the description shows >= 8 lines",
               not outside and not clashes and ff["description"]["visibleLines"] >= 8,
               {k: r.ev["layout"][k] for k in ("outside", "overlaps", "visibleLines")})
        close_forms(g)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_type(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("TYPE", ["TYPE-box", "TYPE-draft"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        open_form(g, "bug")
        type_text(g, TYPE_TEXT)
        t_last = time.time()
        s = expect(g, "the typed text in the description box", lambda s: box(s, "description").get("text") == TYPE_TEXT)
        b = box(s, "description")
        r.ev["box"] = {k: b.get(k) for k in ("text", "caret", "lineCount", "focused")}
        r.cell("TYPE-box", "the description box reads back the typed text with its line breaks, caret at the end",
               b.get("text") == TYPE_TEXT and b.get("caret") == len(TYPE_TEXT) and b.get("focused") is True, r.ev["box"])
        try:
            wait_for("draft.json with the text", lambda: (disk_draft(d, "bug") or {}).get("description") == TYPE_TEXT, 4.0)
        except Stop:
            pass
        on_disk = round(time.time() - t_last, 2)
        st = fs(g, "bug")
        r.ev["draft"] = {"draft": st.get("description"), "disk": (disk_draft(d, "bug") or {}).get("description"),
                         "s after the last key": on_disk}
        r.cell("TYPE-draft", "the draft and draft.json hold the text within 2.5 s of the last key",
               st.get("description") == TYPE_TEXT and r.ev["draft"]["disk"] == TYPE_TEXT and on_disk <= 2.5, r.ev["draft"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_contact(ctx, results):
    g = ctx["g"]
    r = Row("CONTACT", ["CONTACT-typed", "CONTACT-limit"])
    try:
        open_form(g, "bug")
        desc = box(ffs(g), "description").get("text")
        key(g, K_TAB, 9)
        expect(g, "the contact box focused", lambda s: (s.get("form") or {}).get("focused") == "contact")
        type_text(g, CONTACT_TEXT)
        expect(g, "the typed contact", lambda s: box(s, "contact").get("text") == CONTACT_TEXT)
        key(g, K_RETURN, 13)
        s = quiet(g)
        try:
            wait_for("the contact in the draft", lambda: fs(g, "bug").get("contact") == CONTACT_TEXT, 3.0)
        except Stop:
            pass
        st = fs(g, "bug")
        r.ev["typed"] = {"contact": box(s, "contact").get("text"), "draft": st.get("contact"),
                         "description": box(s, "description").get("text") == desc}
        r.cell("CONTACT-typed", "Tab, then the typed text in the contact box and the draft; Enter there adds nothing",
               box(s, "contact").get("text") == CONTACT_TEXT and st.get("contact") == CONTACT_TEXT
               and box(s, "description").get("text") == desc, r.ev["typed"])
        must(g, {"cmd": "feedback_set", "kind": "bug", "contact": "c" * 95})
        expect(g, "the contact set by the hook", lambda s: box(s, "contact").get("text") == "c" * 95)
        type_text(g, "0123456789")
        want = "c" * 95 + "01234"
        s = expect(g, "the contact at its limit", lambda s: box(s, "contact").get("length") == 100)
        s = quiet(g)
        try:
            wait_for("the cut contact in the draft", lambda: fs(g, "bug").get("contact") == want, 3.0)
        except Stop:
            pass
        r.ev["limit"] = {"length": box(s, "contact").get("length"), "text ok": box(s, "contact").get("text") == want,
                         "draft ok": fs(g, "bug").get("contact") == want}
        r.cell("CONTACT-limit", "95 set + 10 typed: 100 code points, the first 5 typed went in, the draft the same",
               r.ev["limit"]["length"] == 100 and r.ev["limit"]["text ok"] and r.ev["limit"]["draft ok"], r.ev["limit"])
        must(g, {"cmd": "feedback_set", "kind": "bug", "contact": CONTACT_TEXT})
        expect(g, "the contact restored", lambda s: box(s, "contact").get("text") == CONTACT_TEXT)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_close(ctx, results):
    g = ctx["g"]
    r = Row("CLOSE", ["CLOSE-button", "CLOSE-esc-description", "CLOSE-esc-contact"])
    try:
        s = open_form(g, "bug")
        known = [box(s, "description").get("text"), box(s, "contact").get("text")]
        r.ev["known"] = known

        def texts(s):
            return [box(s, "description").get("text"), box(s, "contact").get("text")]

        click_rect(g, s, s["form"]["buttons"]["close"]["rect"])
        wait_for("CLOSE to close the form", lambda: not ffs(g).get("open"))
        top = ffs(g).get("topState")
        s = open_form(g, "bug")
        r.ev["button"] = {"top after close": top, "texts": texts(s)}
        r.cell("CLOSE-button", "a click on CLOSE closes the form to %s; reopened, both texts are the same" % GEO,
               top == GEO and texts(s) == known and known[0] and known[1], r.ev["button"])
        key(g, K_ESCAPE, 27)
        wait_for("Escape to close the form", lambda: not ffs(g).get("open"))
        top = ffs(g).get("topState")
        s = open_form(g, "bug")
        r.ev["esc description"] = {"top after close": top, "texts": texts(s)}
        r.cell("CLOSE-esc-description", "Escape with the description focused closes the form; the texts stay",
               top == GEO and texts(s) == known, r.ev["esc description"])
        key(g, K_TAB, 9)
        expect(g, "the contact box focused", lambda s: (s.get("form") or {}).get("focused") == "contact")
        key(g, K_ESCAPE, 27)
        wait_for("Escape to close the form", lambda: not ffs(g).get("open"))
        top = ffs(g).get("topState")
        s = open_form(g, "bug")
        r.ev["esc contact"] = {"top after close": top, "texts": texts(s)}
        r.cell("CLOSE-esc-contact", "Escape with the contact box focused closes the form; the texts stay",
               top == GEO and texts(s) == known, r.ev["esc contact"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_hint(ctx, results):
    g, png = ctx["g"], ctx["png"]
    r = Row("HINT", ["HINT-focus", "HINT-add", "HINT-back", "HINT-each"])
    try:
        close_forms(g)
        if not shot_files(g, "bug"):
            add_shot(g, "bug", png["grey"])
        s = open_form(g, "bug")
        f = s["form"]
        off = (160, 16)  # the title: no control with a hint
        move_to(g, s, *off)
        s1 = expect(g, "the description's hint", lambda s: (s.get("form") or {}).get("hint") == T["HINT_DESCRIPTION"])
        r.ev["focus"] = {"hint": s1["form"]["hint"], "focused": s1["form"]["focused"]}
        r.cell("HINT-focus", "description focused, mouse over the title: hint %r" % T["HINT_DESCRIPTION"],
               s1["form"]["focused"] == "description", r.ev["focus"])
        move_over(g, s, f["buttons"]["add"]["rect"])
        try:
            s2 = expect(g, "ADD SCREENSHOT's hint", lambda s: (s.get("form") or {}).get("hint") == T["HINT_ADD_SCREENSHOT"])
        except Stop:
            s2 = ffs(g)
        r.ev["add"] = {"hint": s2["form"]["hint"], "focused": s2["form"]["focused"]}
        r.cell("HINT-add", "over ADD SCREENSHOT: %r, the description still focused" % T["HINT_ADD_SCREENSHOT"],
               s2["form"]["hint"] == T["HINT_ADD_SCREENSHOT"] and s2["form"]["focused"] == "description", r.ev["add"])
        move_to(g, s, *off)
        try:
            s3 = expect(g, "the description's hint again", lambda s: (s.get("form") or {}).get("hint") == T["HINT_DESCRIPTION"])
        except Stop:
            s3 = ffs(g)
        r.ev["back"] = s3["form"]["hint"]
        r.cell("HINT-back", "the mouse off the button: %r again" % T["HINT_DESCRIPTION"],
               s3["form"]["hint"] == T["HINT_DESCRIPTION"], r.ev["back"])
        each = [("CLEAR", f["buttons"]["clear"]["rect"], T["HINT_CLEAR"]),
                ("SEND", f["buttons"]["send"]["rect"], T["HINT_SEND"]),
                ("contact box", f["contact"]["rect"], T["HINT_CONTACT"]),
                ("filled slot", f["slots"][0]["rect"], T["HINT_THUMBNAIL"]),
                ("empty slot", f["slots"][9]["rect"], T["HINT_DESCRIPTION"]),
                ("CLOSE", f["buttons"]["close"]["rect"], T["HINT_DESCRIPTION"])]
        seen = {}
        for name, rect, want in each:
            move_to(g, s, *off)
            time.sleep(0.1)
            move_over(g, s, rect)
            try:
                expect(g, "%s's hint" % name, lambda s, want=want: (s.get("form") or {}).get("hint") == want, 2.0)
                seen[name] = True
            except Stop:
                seen[name] = (ffs(g).get("form") or {}).get("hint")
        r.ev["each"] = seen
        r.cell("HINT-each", "CLEAR, SEND, the contact box, a filled slot: their hints; an empty slot and CLOSE: the "
               "focused box's", all(v is True for v in seen.values()), seen)
        move_to(g, s, *off)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_blank(ctx, results):
    g, relay = ctx["g"], ctx["relay"]
    r = Row("BLANK", ["BLANK-line", "BLANK-nothing"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
        s = open_form(g, "feature")
        type_text(g, "   \n  ")
        expect(g, "the spaces in the box", lambda s: box(s, "description").get("text") == "   \n  ")
        n0 = relay.count()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        try:
            s = expect(g, "the status line asking for a description",
                       lambda s: (s.get("form") or {}).get("status") == T["NEED_DESCRIPTION_FEATURE"])
        except Stop:
            s = ffs(g)
        r.ev["line"] = s["form"].get("status")
        r.cell("BLANK-line", "SEND with only spaces: status line %r" % T["NEED_DESCRIPTION_FEATURE"],
               s["form"].get("status") == T["NEED_DESCRIPTION_FEATURE"], r.ev["line"])
        time.sleep(1.0)
        st = fs(g, "feature")
        r.ev["nothing"] = {"requests +": relay.count() - n0, "status": st.get("status"), "sending": st.get("sending")}
        r.cell("BLANK-nothing", "nothing reaches the mock in 1 s; the draft's status idle, not sending",
               relay.count() == n0 and st.get("status") == "idle" and st.get("sending") is False, r.ev["nothing"])
        close_form(g)
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def dominant(rgb, channel):
    return bool(rgb) and rgb[channel] > max(rgb[(channel + 1) % 3], rgb[(channel + 2) % 3]) + 30


def row_shots(ctx, results):
    g, d, png = ctx["g"], ctx["d"], ctx["png"]
    r = Row("SHOTS", ["SHOTS-three", "SHOTS-remove"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        must(g, {"cmd": "feedback_set", "kind": "bug", "description": "Three screenshots.", "contact": CONTACT_TEXT})
        s = open_form(g, "bug")
        files = [add_shot(g, "bug", png[k]) for k in ("red", "green", "blue")]
        s = expect(g, "3 filled slots", lambda s: (s.get("form") or {}).get("filled") == 3
                   and (s.get("form") or {}).get("shotsText") == T["SCREENSHOTS"] % 3)
        slots = s["form"]["slots"]
        centres = [sl.get("centre") for sl in slots[:3]]
        r.ev["three"] = {"filled": [sl["filled"] for sl in slots], "files": [sl["file"] for sl in slots[:3]],
                         "added": files, "shotsText": s["form"]["shotsText"], "centres": centres}
        r.cell("SHOTS-three", "slots 1-3 filled in order, 4-10 empty, %r, thumbnails red, green, blue in the middle"
               % (T["SCREENSHOTS"] % 3),
               [sl["filled"] for sl in slots] == [True] * 3 + [False] * 7 and r.ev["three"]["files"] == files
               and dominant(centres[0], 0) and dominant(centres[1], 1) and dominant(centres[2], 2), r.ev["three"])
        click_rect(g, s, slots[1]["rect"])
        want = [files[0], files[2]]
        try:
            s = expect(g, "the second screenshot removed", lambda s: (s.get("form") or {}).get("filled") == 2)
        except Stop:
            s = ffs(g)
        left = files_in(kind_dir(d, "bug"))
        r.ev["remove"] = {"draft": shot_files(g, "bug"), "form": [sl["file"] for sl in s["form"]["slots"][:3]],
                          "shotsText": s["form"]["shotsText"], "files on disk": left}
        r.cell("SHOTS-remove", "a click on slot 2 removes that screenshot and its file; the first and third stay, in order",
               r.ev["remove"]["draft"] == want and r.ev["remove"]["form"] == want + [""]
               and s["form"]["shotsText"] == T["SCREENSHOTS"] % 2 and files[1] not in left
               and files[0] in left and files[2] in left, r.ev["remove"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_clear(ctx, results):
    g, d, png = ctx["g"], ctx["d"], ctx["png"]
    r = Row("CLEAR", ["CLEAR-question", "CLEAR-no", "CLEAR-yes"])
    try:
        close_forms(g)
        if not fs(g, "bug").get("description"):
            must(g, {"cmd": "feedback_set", "kind": "bug", "description": "Clear me.", "contact": CONTACT_TEXT})
        if not shot_files(g, "bug"):
            add_shot(g, "bug", png["grey"])
        before = fs(g, "bug")
        disk_before = files_in(kind_dir(d, "bug"))
        s = open_form(g, "bug")
        click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
        sq = expect(g, "the CLEAR question ready", lambda s: (s.get("question") or {}).get("open")
                    and (s.get("question") or {}).get("ready"))
        qn = sq["question"]
        r.ev["question"] = {"text": qn.get("text"), "yes": qn["yes"]["text"], "no": qn["no"]["text"]}
        r.cell("CLEAR-question", "CLEAR asks %r with YES and NO" % T["CLEAR_QUESTION"],
               qn.get("text") == T["CLEAR_QUESTION"] and qn["yes"]["text"] == "YES" and qn["no"]["text"] == "NO",
               r.ev["question"])
        time.sleep(0.25)
        click_rect(g, sq, qn["no"]["rect"])
        s = expect(g, "the form back on top", lambda s: s.get("top") and not (s.get("question") or {}).get("open"))
        s = quiet(g)
        after = fs(g, "bug")
        same = {k: after.get(k) == before.get(k) for k in ("description", "contact", "shots")}
        r.ev["no"] = {"same": same, "disk same": files_in(kind_dir(d, "bug")) == disk_before,
                      "form": [box(s, "description").get("text"), box(s, "contact").get("text"), s["form"]["filled"]]}
        r.cell("CLEAR-no", "NO: the texts, the screenshots and their files are all kept",
               all(same.values()) and r.ev["no"]["disk same"]
               and r.ev["no"]["form"] == [before.get("description"), before.get("contact"), len(before.get("shots") or [])],
               r.ev["no"])
        click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
        sq = expect(g, "the CLEAR question ready", lambda s: (s.get("question") or {}).get("open")
                    and (s.get("question") or {}).get("ready"))
        time.sleep(0.25)
        click_rect(g, sq, sq["question"]["yes"]["rect"])
        try:
            s = expect(g, "the form emptied", lambda s: s.get("top") and box(s, "description").get("text") == ""
                       and box(s, "contact").get("text") == "" and (s.get("form") or {}).get("filled") == 0)
        except Stop:
            s = ffs(g)
        st = fs(g, "bug")
        left = files_in(kind_dir(d, "bug"))
        r.ev["yes"] = {"form": [box(s, "description").get("text"), box(s, "contact").get("text"),
                                (s.get("form") or {}).get("filled"), (s.get("form") or {}).get("shotsText")],
                       "draft": [st.get("description"), st.get("contact"), st.get("shots")], "disk": left}
        r.cell("CLEAR-yes", "YES: both boxes and the slots empty, SCREENSHOTS 0/10, the draft empty, no draft.json or PNG left",
               r.ev["yes"]["form"] == ["", "", 0, T["SCREENSHOTS"] % 0] and r.ev["yes"]["draft"] == ["", "", []]
               and not [f for f in left if f == "draft.json" or f.endswith(".png")], r.ev["yes"])
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_send(ctx, results):
    g, relay, png = ctx["g"], ctx["relay"], ctx["png"]
    r = Row("SEND", ["SEND-sending", "SEND-sent", "SEND-empty", "SEND-no-notice"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        q(g, {"cmd": "report_hide_notice"})
        wait_for("the geoscape on top", lambda: tcr.lw(g)[0] == GEO)
        must(g, {"cmd": "click_widget", "match": "options"})
        wait_for("the pause menu on top", lambda: tcr.lw(g)[0] == PAUSE)
        if tcr.ready(g, "CANCEL")[0] is None:  # its buttons show once the window has popped up
            raise Stop("the pause menu's CANCEL not shown")
        s = open_form(g, "bug")
        desc, contact = "Sent from the form.\nOver the pause menu.", "sender#42"
        type_text(g, desc)
        key(g, K_TAB, 9)
        type_text(g, contact)
        files = [add_shot(g, "bug", png[k]) for k in ("red", "blue")]
        s = expect(g, "the texts and 2 screenshots in the form", lambda s: box(s, "description").get("text") == desc
                   and box(s, "contact").get("text") == contact and (s.get("form") or {}).get("filled") == 2)
        relay.status, relay.delay = 200, SEND_DELAY
        n0 = relay.count()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        reqs = relay.wait(n0 + 1, timeout=W_SEND)
        held = ffs(g)
        r.ev["sending"] = {"stack": held.get("states"), "status": (held.get("form") or {}).get("status"),
                           "readOnly": (held.get("form") or {}).get("readOnly"), "requests": len(reqs) - n0}
        r.cell("SEND-sending", "while the mock holds the answer: %r and read-only" % T["SENDING"],
               len(reqs) == n0 + 1 and r.ev["sending"]["status"] == T["SENDING"] and r.ev["sending"]["readOnly"] is True,
               r.ev["sending"])
        if len(reqs) < n0 + 1:
            raise Stop("no request at the mock")
        try:
            s = expect(g, "the status line %r" % T["SENT"], lambda s: (s.get("form") or {}).get("status") == T["SENT"], W_SEND)
        except Stop:
            s = ffs(g)
        sp = split_feedback(reqs[n0]) or {}
        meta = sp.get("meta") or {}
        info = tprs.zip_info(sp.get("zip") or b"").get("info") or {}
        r.ev["sent"] = {"status": (s.get("form") or {}).get("status"), "meta": meta, "pngs": len(sp.get("pngs") or []),
                        "session": (info.get("session") or {}).get("screen")}
        r.cell("SEND-sent", "%r; the request holds the typed texts and 2 screenshots; the report's screen is %s"
               % (T["SENT"], GEO),
               r.ev["sent"]["status"] == T["SENT"] and meta.get("description") == desc and meta.get("contact") == contact
               and r.ev["sent"]["pngs"] == 2 and r.ev["sent"]["session"] == GEO, r.ev["sent"])
        f = s.get("form") or {}
        st = fs(g, "bug")
        r.ev["empty"] = {"form": [box(s, "description").get("text"), box(s, "contact").get("text"), f.get("filled"),
                                  f.get("shotsText"), f.get("readOnly")],
                         "draft": [st.get("description"), st.get("contact"), st.get("shots")]}
        r.cell("SEND-empty", "the form empty (boxes, slots, %r) and editable; the draft empty" % (T["SCREENSHOTS"] % 0),
               r.ev["empty"]["form"] == ["", "", 0, T["SCREENSHOTS"] % 0, False] and r.ev["empty"]["draft"] == ["", "", []],
               r.ev["empty"])
        time.sleep(1.0)
        n = notice(g)
        r.ev["notice"] = n
        r.cell("SEND-no-notice", "no corner notice: the form was open when the answer came",
               n.get("visible") is not True, r.ev["notice"])
        relay.delay = 0
        close_form(g)
        if tcr.lw(g)[0] == PAUSE and tcr.ready(g, "CANCEL")[0] is not None:
            must(g, {"cmd": "click_widget", "match": "cancel"})
            wait_for("the pause menu to close", lambda: tcr.lw(g)[0] == GEO)
    except Stop as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_fail(ctx, results):
    g, d, relay = ctx["g"], ctx["d"], ctx["relay"]
    r = Row("FAIL", ["FAIL-reason", "FAIL-kept"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        q(g, {"cmd": "report_hide_notice"})
        s = open_form(g, "bug")
        type_text(g, "Fails to send.")
        expect(g, "the text in the box", lambda s: box(s, "description").get("text") == "Fails to send.")
        relay.status, relay.delay = 500, 0
        n0 = relay.count()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        try:
            s = expect(g, "the failure on the status line", lambda s: (s.get("form") or {}).get("status") == T["FAILED_500"],
                       W_SEND)
        except Stop:
            s = ffs(g)
        relay.status = 200
        r.ev["reason"] = {"status": (s.get("form") or {}).get("status"), "requests +": relay.count() - n0}
        r.cell("FAIL-reason", "the mock answered 500: status line %r" % T["FAILED_500"],
               r.ev["reason"]["status"] == T["FAILED_500"] and relay.count() == n0 + 1, r.ev["reason"])
        time.sleep(0.5)
        st = fs(g, "bug")
        n = notice(g)
        r.ev["kept"] = {"box": box(s, "description").get("text"), "draft": st.get("description"),
                        "disk": (disk_draft(d, "bug") or {}).get("description"), "readOnly": s["form"].get("readOnly"),
                        "notice": n.get("visible")}
        r.cell("FAIL-kept", "the text stays in the box, the draft and draft.json; editable; no corner notice",
               r.ev["kept"]["box"] == "Fails to send." and st.get("description") == "Fails to send."
               and r.ev["kept"]["disk"] == "Fails to send." and r.ev["kept"]["readOnly"] is False
               and n.get("visible") is not True, r.ev["kept"])
    except Stop as e:
        relay.status = 200
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_readonly(ctx, results):
    g, relay, png = ctx["g"], ctx["relay"], ctx["png"]
    r = Row("READONLY", ["RO-edits", "RO-reopen", "RO-done"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        must(g, {"cmd": "feedback_set", "kind": "bug", "description": "Read only while sending.", "contact": ""})
        add_shot(g, "bug", png["grey"])
        q(g, {"cmd": "report_hide_notice"})
        s = open_form(g, "bug")
        s = expect(g, "the text and the screenshot in the form", lambda s: box(s, "description").get("text")
                   == "Read only while sending." and (s.get("form") or {}).get("filled") == 1)
        text, caret = box(s, "description")["text"], box(s, "description")["caret"]
        relay.status, relay.delay = 200, RO_DELAY
        n0 = relay.count()
        t_send = time.time()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        if len(relay.wait(n0 + 1, timeout=W_SEND)) < n0 + 1:
            raise Stop("no request at the mock")
        s = expect(g, "the form read-only", lambda s: (s.get("form") or {}).get("readOnly") is True)
        type_text(g, "x")
        key(g, K_BACKSPACE, 8)
        key(g, K_LEFT, 0)
        a = quiet(g)
        click_rect(g, s, s["form"]["slots"][0]["rect"])
        b = quiet(g)
        click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
        c = quiet(g)
        click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        e = quiet(g)
        r.ev["edits"] = {"text same": box(a, "description").get("text") == text, "caret": [caret, box(a, "description").get("caret")],
                         "filled after slot click": (b.get("form") or {}).get("filled"),
                         "question after CLEAR": (c.get("question") or {}).get("open"),
                         "status after ADD and SEND": (e.get("form") or {}).get("status"),
                         "requests +": relay.count() - n0, "s since SEND": round(time.time() - t_send, 1)}
        r.cell("RO-edits", "while sending: typing and Backspace change nothing, Left moves the caret, a slot click "
               "removes nothing, CLEAR asks nothing, ADD SCREENSHOT and SEND do nothing",
               r.ev["edits"]["text same"] and box(a, "description").get("caret") == caret - 1
               and r.ev["edits"]["filled after slot click"] == 1 and r.ev["edits"]["question after CLEAR"] is False
               and r.ev["edits"]["status after ADD and SEND"] == T["SENDING"] and relay.count() == n0 + 1, r.ev["edits"])
        key(g, K_ESCAPE, 27)
        wait_for("the form closed", lambda: not ffs(g).get("open"))
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        s = expect(g, "the reopened form", lambda s: s.get("top") and (s.get("form") or {}).get("inited"))
        r.ev["reopen"] = {"status": s["form"].get("status"), "readOnly": s["form"].get("readOnly"),
                          "s since SEND": round(time.time() - t_send, 1)}
        r.cell("RO-reopen", "reopened during the send: %r and read-only" % T["SENDING"],
               r.ev["reopen"]["status"] == T["SENDING"] and r.ev["reopen"]["readOnly"] is True, r.ev["reopen"])
        try:
            s = expect(g, "the send to end", lambda s: (s.get("form") or {}).get("status") == T["SENT"], W_SEND)
        except Stop:
            s = ffs(g)
        f = s.get("form") or {}
        r.ev["done"] = {"status": f.get("status"), "readOnly": f.get("readOnly"),
                        "form": [box(s, "description").get("text"), f.get("filled")]}
        r.cell("RO-done", "after the answer: %r, the form empty and editable" % T["SENT"],
               f.get("status") == T["SENT"] and f.get("readOnly") is False and r.ev["done"]["form"] == ["", 0], r.ev["done"])
        relay.delay = 0
    except Stop as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_notice(ctx, results):
    g, relay = ctx["g"], ctx["relay"]
    r = Row("NOTICE", ["NOTICE-shown", "NOTICE-click"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
        q(g, {"cmd": "report_hide_notice"})
        s = open_form(g, "feature")
        type_text(g, "An idea for later.")
        expect(g, "the text in the box", lambda s: box(s, "description").get("text") == "An idea for later.")
        relay.status, relay.delay = 200, NOTICE_DELAY
        n0 = relay.count()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        if len(relay.wait(n0 + 1, timeout=W_SEND)) < n0 + 1:
            raise Stop("no request at the mock")
        key(g, K_ESCAPE, 27)
        wait_for("the form closed", lambda: not ffs(g).get("open"))
        closed_while = fs(g, "feature").get("status")
        wait_for("the feature send to end", lambda: fs(g, "feature").get("status") not in (None, "sending"), W_SEND)
        relay.delay = 0
        try:
            wait_for("the notice drawn", lambda: notice(g).get("visible") is True
                     and (notice(g).get("rect") or {}).get("w", 0) > 0)
        except Stop:
            pass
        n = notice(g)
        r.ev["shown"] = {"status when closed": closed_while, "status": fs(g, "feature").get("status"), "notice": n}
        r.cell("NOTICE-shown", "the form closed while sending; the notice [%r] of kind feature" % T["NOTICE_SENT_FEATURE"],
               closed_while == "sending" and n.get("visible") is True and n.get("feedback") == "feature"
               and n.get("lines") == [T["NOTICE_SENT_FEATURE"]], r.ev["shown"])
        rect = n.get("rect") or {}
        if not rect.get("w"):
            raise Stop("no notice rect")
        click_rect(g, ffs(g), rect)
        try:
            s = expect(g, "the feature form opened by the notice", lambda s: s.get("top")
                       and (s.get("form") or {}).get("kind") == "feature")
        except Stop:
            s = ffs(g)
        n2 = notice(g)
        r.ev["click"] = {"stack": s.get("states"), "kind": (s.get("form") or {}).get("kind"), "notice": n2.get("visible")}
        r.cell("NOTICE-click", "a click on the notice opens the feature form and hides the notice",
               s.get("top") and r.ev["click"]["kind"] == "feature" and n2.get("visible") is not True, r.ev["click"])
        close_forms(g)
    except Stop as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


MENU_ROWS = (row_menu,)
GEO_ROWS = (row_titles, row_type, row_contact, row_close, row_hint, row_blank, row_shots, row_clear, row_send,
            row_fail, row_readonly, row_notice)
ALL_CELLS = ["MENU-open", "MENU-close", "TITLES-bug", "TITLES-feature", "TITLES-layout", "TYPE-box", "TYPE-draft",
             "CONTACT-typed", "CONTACT-limit", "CLOSE-button", "CLOSE-esc-description", "CLOSE-esc-contact",
             "HINT-focus", "HINT-add", "HINT-back", "HINT-each", "BLANK-line", "BLANK-nothing", "SHOTS-three",
             "SHOTS-remove", "CLEAR-question", "CLEAR-no", "CLEAR-yes", "SEND-sending", "SEND-sent", "SEND-empty",
             "SEND-no-notice", "FAIL-reason", "FAIL-kept", "RO-edits", "RO-reopen", "RO-done", "NOTICE-shown",
             "NOTICE-click", "no_crash"]


def main():
    t0, c0, crash0, results, rcs = time.time(), tcr.cpu_now(), tcr.crash_names(), {}, {}
    print("[test_player_report_form] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE, harness.cpu_load()),
          flush=True)
    d = make_user_dir("player_report_form")
    png = write_pngs(d)
    with MockRelay() as relay:
        g = tprs.spawn("player-report-form", d, relay.url)
        ctx = {"g": g, "relay": relay, "d": d, "png": png}
        if tprs.boot_menu(g, d):
            for fn in MENU_ROWS:
                run_row(fn, ctx, results)
            if tprs.to_geoscape(g):
                for fn in GEO_ROWS:
                    run_row(fn, ctx, results)
        tprs.shut(g, rcs)
    new = sorted(tcr.crash_names() - crash0)
    results["no_crash"] = not new and all(rc == 0 for rc in rcs.values()) and len(rcs) == 1
    print("%s no_crash: no new crash_* file and the boot exited 0 (seen: new %s, exit codes %s)"
          % ("PASS" if results["no_crash"] else "FAIL", new, rcs), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_player_report_form: %d/%d cells passed (fail=%s) in %.1fs, cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, tcr.cpu_pct(c0, tcr.cpu_now())),
        flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
