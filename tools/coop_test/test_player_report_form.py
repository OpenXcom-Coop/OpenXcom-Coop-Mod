"""test_player_report_form.py: the bug report and feature request form (FeedbackState), opened by the feedback_open
hook as the pause menu's buttons open it. Every key, click and mouse move is a real SDL event (inject_input); the
feedback_form_state probe reads the form (texts, boxes, focus, the screenshot preview and its arrows, buttons, the hint
line, read-only), the CLEAR question and the form's dialog (a send's status, or a message with OK), and feedback_state
reads the draft. Sends go to report_relay_mock.MockRelay (OXC_REPORT_URL), never the real relay; screenshots are small
PNG files the test writes (png_helper) and adds with feedback_add_shot_file.
One boot, user dir player_report_form: row MENU at the main menu with no game loaded, then a solo campaign on the
geoscape (clock at its slowest) for the rest.
Rows and cells:
  MENU    MENU-open        the bug form opens over the main menu with no game: it is on top, the main menu under it,
                           the main menu's colours, the title, and typed text lands in the description box
          MENU-close       Escape closes it back to the main menu and the draft keeps the text
  TITLES  TITLES-bug       title REPORT A BUG, the bug labels, buttons ADD SCREENSHOT / CLEAR / SAVE AND CLOSE / SEND,
                           the count 0/10, the game's colours
          TITLES-feature   title REQUEST A FEATURE and the feature labels, each different from the bug form's
          TITLES-layout    no slot row; the count, the preview and ADD SCREENSHOT in a column right of the description
                           box (count above the preview, ADD SCREENSHOT under it, an arrow on each side); CLEAR, SAVE
                           AND CLOSE and SEND in one row at the bottom; every control inside the window's frame
                           (5..315 x 5..195) and no two overlap; the shot number and the delete strip lie on the
                           preview; the description box shows at least 8 lines
          TITLES-fit       every label, the count and the hint fit their places (text width and height)
          TITLES-hints     the description's hint: the bug wording on the bug form, the feature wording on the feature
                           form
  TYPE    TYPE-box         typed text with two line breaks reads back exactly in the description box, caret at the end
          TYPE-draft       the draft and draft.json on disk hold the text within 2.5 s of the last key
  CONTACT CONTACT-typed    after Tab, typed text lands in the contact box and the draft; Enter there adds nothing
          CONTACT-limit    95 characters set by the hook, 10 typed: the first 5 go in (100)
  CLOSE   CLOSE-button     a click on SAVE AND CLOSE closes the form; reopened, both boxes hold the same text
          CLOSE-esc-description  Escape with the description focused closes it and keeps both texts
          CLOSE-esc-contact      Escape with the contact box focused closes it and keeps both texts
  HINT    HINT-focus       with the description focused and the mouse over no control, the hint is the description's
          HINT-add         the mouse moved over ADD SCREENSHOT: its hint naming F12 and Shift+F12, every line of it
                           inside the hint's place; focus unchanged
          HINT-back        the mouse moved off: the description's hint again
          HINT-each        over CLEAR, SEND and the contact box: their hints; over the preview (a shot shown) and over
                           SAVE AND CLOSE: the focused box's hint
  BLANK   BLANK-dialog     SEND on the feature form with only spaces and a line break: a dialog over the form with
                           "Describe your idea first." and one OK button
          BLANK-ok         OK closes only the dialog: the form on top with its text
          BLANK-nothing    nothing reaches the mock and the draft's status stays idle
  CAROUSEL (the bug form, screenshots added by the hook: red, green, blue)
          CAR-zero         0 shots: count 0/10, no arrows, no number, the mouse over the preview shows no strip, a click
                           on it removes nothing
          CAR-one          1 shot: count 1/10, no arrows, number 1, the red shot
          CAR-three        3 shots: count 3/10, both arrows, number 3, the newest (blue) shot
          CAR-wrap         the right arrow on 3 shows 1 (red); the left arrow on 1 shows 3 (blue)
          CAR-strip        the mouse over the preview: the strip across its middle, its full width, "Click to delete"
          CAR-delete       on number 2 (green) a click removes it and its file: count 2/10, number 2 is the blue shot
                           that took its place, red and blue kept in order
          CAR-delete-last  a click on the last shot (2, blue) removes it: count 1/10, number 1 (red), no arrows
  CLEAR   CLEAR-question   CLEAR asks "Clear this report? ..." with YES and NO
          CLEAR-no         NO keeps both texts, the screenshots and their files
          CLEAR-yes        YES empties both boxes and the preview (0/10), the draft, and deletes draft.json and the PNGs
  SEND    (the form opened over the pause menu over the geoscape; the mock holds its answer SEND_DELAY s)
          SEND-sending     a dialog over the form: "Preparing..." drawn at least once, then "Sending..." while the mock
                           holds, its one button RETURN TO GAME
          SEND-thanks      then "Thank you for your report!"; the request carries the typed texts and both screenshots;
                           the report's screen (feedback-info.json session.screen) is GeoscapeState
          SEND-no-notice   no corner notice: the form was open when the answer came
          SEND-return      RETURN TO GAME closes the dialog, the form and the pause menu: the geoscape is on top
          SEND-empty       the form opened again is empty (boxes, 0/10) and the draft is empty
  FAIL    FAIL-text        the mock answers 500: the dialog names the refusal
          FAIL-return      RETURN TO GAME closes the dialog and the form
          FAIL-kept        the form opened again holds the text, as do the draft and draft.json; no corner notice
  BACK    (the mock holds its answer BACK_DELAY s)
          BACK-gone        RETURN TO GAME while "Sending...": the dialog and the form close at once, the send goes on
          BACK-notice      the corner notice "Bug report sent" when the answer comes
          BACK-cleared     the draft is empty and draft.json gone
  REOPEN  (the mock holds its answer BACK_DELAY s)
          REOPEN-covered   the form opened again while its report is being sent: read-only, under the status dialog
                           saying "Sending..."
          REOPEN-done      the dialog then thanks; no corner notice (the form was open)
  NOTICE  NOTICE-shown     Escape on the feature form's dialog while sending closes the dialog and the form; the corner
                           notice "Feature request sent" when the answer comes
          NOTICE-click     a click on the notice opens the feature form and hides the notice
  REFUSE  REFUSE-full      10 shots, ADD SCREENSHOT: no screenshot mode, a dialog "A report holds at most 10
                           screenshots." with OK; OK closes it, the form on top
          REFUSE-nokey     no screenshot key bound (set_option): no mode, a dialog "Set a Screenshot key in the controls
                           options first."; Enter closes it
          REFUSE-large     an image limit of 1 byte (feedback_image_limit), ADD SCREENSHOT and the key: the shot is
                           refused, the form opens again with a dialog "These screenshots are too large ..." over it;
                           Escape closes the dialog, the form on top, no shot added
  UNSAVED (the feature form; a folder named draft.json.tmp in its draft folder makes every write of the draft fail)
          UNSAVED-retry    typed text, then UNSAVED_WATCH s: the log has one to three failed writes of the draft, not one
                           per frame
          UNSAVED-told     SAVE AND CLOSE closes the form and the corner notice says that the text is not saved
          UNSAVED-kept     the form opened again still holds the text
          UNSAVED-later    the folder removed: the draft is on disk within UNSAVED_LATER s, and SAVE AND CLOSE closes the
                           form with no notice
  LOOK    (the bug form with 10 screenshots, then sends through the mock: held SEND_DELAY s and 200, then 500)
          LOOK-outline       the shot number's letters have a 1-pixel outline in the palette's darkest colour: outline
                             pixels round them and no pixel next to a letter left without it
          LOOK-arrow         the right arrow is as far from the window's frame (x 315) as the left arrow is from the
                             description box
          LOOK-hint-message  the mouse on ADD SCREENSHOT (its hint shown), a click: under the "full" dialog the hint
                             line is blank; after OK it shows a hint again (ADD SCREENSHOT's, or the focused
                             description's: the game reads the mouse position again when the form is back on top,
                             and an injected click does not move it)
          LOOK-hint-question the mouse on CLEAR (its hint shown), a click: under the CLEAR question the hint line is
                             blank; after NO it shows a hint again (CLEAR's or the focused description's)
          LOOK-question      the CLEAR question is in the small font, its text inside its window, the window no wider
                             or taller than the text (or YES and NO side by side) and the button need plus the
                             margins, YES and NO under the text inside the window, the window centred on the screen
          LOOK-hint-send     under the send dialog ("Sending...", then the thanks) the hint line is blank
          LOOK-send-size     the send dialog's window is the same for "Sending...", the thanks and the failure text;
                             it is sized for every text a send can show (Preparing..., Sending..., the bug thanks, the
                             too-large text and the failure text for each reason: offline, busy, refused with a
                             3-digit code), and is as wide and as tall as the widest and the tallest of them (or the
                             button) need plus the margins; each step's text inside it, the window centred
  no_crash  no new crash_* file and the boot exited 0
A boot that does not reach its first screen fails every cell of its rows with ONE CAPTURE line. Polls 0.05 s, waits
bounded. ONE EVIDENCE line per row, one PASS/FAIL line per cell. One run, in the foreground, no skip path; exit 0 iff
every cell passes, else 2.
"""
import json
import os
import re
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_player_report_send as tprs  # noqa: E402
from harness import make_user_dir  # noqa: E402
from png_helper import png_palette, png_rgb  # noqa: E402
from report_relay_mock import MockRelay, split_feedback  # noqa: E402
from test_inventory_held import read_key  # noqa: E402

POLL, W_BOOT, W_STEP, W_SEND, W_QUIET = 0.05, 60.0, 5.0, 20.0, 0.4
SEND_DELAY, BACK_DELAY, NOTICE_DELAY = 1.5, 3.0, 2.5
UNSAVED_WATCH, UNSAVED_LATER = 7.0, 8.0  # the game tries again every 5 s
UNSAVED_LINE = "cannot write the feature draft"
UNSAVED_NOTICE = "Your text could not be saved. It is lost if you quit."  # STR_COOP_FEEDBACK_NOT_SAVED
K_BACKSPACE, K_TAB, K_RETURN, K_ESCAPE, K_LEFT, K_F12 = 8, 9, 13, 27, 276, 293
MENU, GEO, PAUSE, FORM = "MainMenuState", "GeoscapeState", "PauseState", "FeedbackState"
T = {  # the form's texts (STR_COOP_FEEDBACK_*, STR_OK)
    "TITLE_BUG": "REPORT A BUG", "TITLE_FEATURE": "REQUEST A FEATURE",
    "DESCRIPTION_BUG": "What went wrong? (required)",
    "DESCRIPTION_FEATURE": "What would you like added or changed? (required)",
    "CONTACT_BUG": "Discord username or email, to hear when it is fixed (optional)",
    "CONTACT_FEATURE": "Discord username or email, to hear when it is added (optional)",
    "COUNT": "%d/10",
    "BUTTONS": ["ADD SCREENSHOT", "CLEAR", "SAVE AND CLOSE", "SEND"],
    "HINT_DESCRIPTION": "Say what you did, what happened and what you expected.",
    "HINT_DESCRIPTION_FEATURE": "Please describe the feature that you would like to request.",
    "HINT_CONTACT": "Only the developers see this.",
    "HINT_ADD_SCREENSHOT": "This window will close temporarily. Navigate to the screen that you would like to include "
                           "and press F12 to attach a screenshot, or Shift+F12 to cancel.",
    "HINT_SEND": "Sends your text, screenshots, game log, mod list and settings to the developers.",
    "HINT_CLEAR": "Deletes this report's text and screenshots.",
    "DELETE_SHOT": "Click to delete",
    "NEED_DESCRIPTION_FEATURE": "Describe your idea first.",
    "FULL": "A report holds at most 10 screenshots.",
    "NOKEY": "Set a Screenshot key in the controls options first.",
    "TOO_LARGE": "These screenshots are too large to send together. Remove one to add another.",
    "OK": "OK", "RETURN": "RETURN TO GAME",
    "PREPARING": "Preparing...", "SENDING": "Sending...",
    "THANKS_BUG": "Thank you for your report!", "THANKS_FEATURE": "Thank you for the feedback!",
    "FAILED_500": "Could not send: the report server refused it (500). Your report is kept, so you can try again later.",
    "FAILED": "Could not send: %s. Your report is kept, so you can try again later.",
    "REASON_OFFLINE": "no connection to the report server", "REASON_BUSY": "too many reports, wait a minute",
    "REASON_REFUSED": "the report server refused it (%s)",
    "CLEAR_QUESTION": "Clear this report? Its text and screenshots are deleted.",
    "NOTICE_SENT_BUG": "Bug report sent", "NOTICE_SENT_FEATURE": "Feature request sent",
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
        try:
            return s if check(s) else None
        except (KeyError, TypeError, AttributeError):
            return None
    try:
        return wait_for(what, ok, timeout)
    except Stop:
        s = seen.get("s") or {}
        f = s.get("form") or {}
        raise Stop("%s; seen top %s, form %s, dialog %s" % (what, s.get("topState"),
                   js({k: f.get(k) for k in ("kind", "focused", "hint", "readOnly", "shotsText", "preview")})[:400],
                   js(s.get("dialog"))[:300]))


def quiet(g):
    time.sleep(W_QUIET)
    return ffs(g)


def dlg(s):
    return s.get("dialog") or {}


def wait_dialog(g, what, check=lambda d: True, timeout=W_STEP):
    """the form's dialog on top with its button shown, and check(dialog) -> the probe"""
    return expect(g, what, lambda s: dlg(s).get("open") and dlg(s).get("ready") and check(dlg(s)), timeout)


def click_dialog_button(g, s):
    time.sleep(0.25)
    click_rect(g, s, dlg(s)["button"]["rect"])


def close_forms(g):
    """Escape until no form, no CLEAR question and no dialog is open (a failed row may leave one)"""
    for _ in range(6):
        s = ffs(g)
        busy = (s.get("question") or {}).get("open") or dlg(s).get("open")
        if not s.get("open") and not busy:
            return
        if s.get("topState") != FORM and not busy:
            return
        if dlg(s).get("open") and not dlg(s).get("ready"):
            wait_dialog(g, "the dialog's button shown")
        before = s.get("states")
        key(g, K_ESCAPE, 27)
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


def preview(s):
    return (s.get("form") or {}).get("preview") or {}


def arrows(s):
    a = (s.get("form") or {}).get("arrows") or {}
    return [bool((a.get("left") or {}).get("visible")), bool((a.get("right") or {}).get("visible"))]


def count_text(s):
    return (s.get("form") or {}).get("shotsText")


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
    except Exception as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def inside(rect, outer=None):
    o = outer or {"x": 5, "y": 5, "w": 310, "h": 190}
    return (rect["x"] >= o["x"] and rect["y"] >= o["y"] and rect["x"] + rect["w"] <= o["x"] + o["w"]
            and rect["y"] + rect["h"] <= o["y"] + o["h"])


def overlap(a, b):
    return a["x"] < b["x"] + b["w"] and b["x"] < a["x"] + a["w"] and a["y"] < b["y"] + b["h"] and b["y"] < a["y"] + a["h"]


def layout_rects(f):
    """the form's controls and texts by name (the number and the strip are on the preview: kept apart)"""
    rects = {"description": f["description"]["rect"], "contact": f["contact"]["rect"],
             "preview": f["preview"]["rect"], "arrow left": f["arrows"]["left"]["rect"],
             "arrow right": f["arrows"]["right"]["rect"]}
    rects.update({"button " + k: v["rect"] for k, v in f["buttons"].items()})
    rects.update({"text " + k: v for k, v in f["textRects"].items()})
    return rects


def layout_checks(f):
    rects = layout_rects(f)
    sc = {"x": f["screenOrigin"]["x"], "y": f["screenOrigin"]["y"]}

    def local(rc):  # the rect on the 320x200 form
        return {"x": rc["x"] - sc["x"], "y": rc["y"] - sc["y"], "w": rc["w"], "h": rc["h"]}
    rl = {k: local(v) for k, v in rects.items()}
    outside = [k for k, v in rl.items() if not inside(v)]
    keys = sorted(rl)
    clashes = [[a, b] for i, a in enumerate(keys) for b in keys[i + 1:] if overlap(rl[a], rl[b])]
    d, p, cnt, add = rl["description"], rl["preview"], rl["text shotsText"], rl["button add"]
    al, ar = rl["arrow left"], rl["arrow right"]
    column = (cnt["x"] >= d["x"] + d["w"] and p["x"] >= d["x"] + d["w"] and add["x"] >= d["x"] + d["w"]
              and cnt["y"] + cnt["h"] <= p["y"] and add["y"] >= p["y"] + p["h"]
              and cnt["x"] < p["x"] + p["w"] and cnt["x"] + cnt["w"] > p["x"]
              and add["x"] < p["x"] + p["w"] and add["x"] + add["w"] > p["x"]
              and al["x"] + al["w"] <= p["x"] and al["x"] >= d["x"] + d["w"] and ar["x"] >= p["x"] + p["w"]
              and al["y"] >= p["y"] and al["y"] + al["h"] <= p["y"] + p["h"]
              and ar["y"] >= p["y"] and ar["y"] + ar["h"] <= p["y"] + p["h"])
    bottom = [rl["button clear"], rl["button close"], rl["button send"]]
    row = (len(set(b["y"] for b in bottom)) == 1 and bottom[0]["x"] < bottom[1]["x"] < bottom[2]["x"]
           and all(b["y"] >= max(v["y"] + v["h"] for k, v in rl.items() if k not in
                                 ("button clear", "button close", "button send")) for b in bottom))
    pv = f["preview"]
    on_preview = inside(local(pv["number"]["rect"]), p) and inside(local(pv["strip"]["rect"]), p)
    return {"outside": outside, "overlaps": clashes, "column": column, "bottomRow": row, "onPreview": on_preview,
            "noSlots": "slots" not in f and "filled" not in f, "visibleLines": f["description"]["visibleLines"]}


def fit_failures(f):
    """the texts whose drawn text is wider or taller than their place"""
    out = {}
    for k, t in (f.get("texts") or {}).items():
        if t.get("textWidth", 0) > t["rect"]["w"] or t.get("textHeight", 0) > t["rect"]["h"]:
            out[k] = t
    return out


def row_titles(ctx, results):
    g = ctx["g"]
    r = Row("TITLES", ["TITLES-bug", "TITLES-feature", "TITLES-layout", "TITLES-fit", "TITLES-hints"])
    try:
        sb = open_form(g, "bug")
        move_to(g, sb, 160, 16)
        sb = expect(g, "the bug form's description hint", lambda s: (s.get("form") or {}).get("hint"))
        fb = sb["form"]
        sf = open_form(g, "feature")
        move_to(g, sf, 160, 16)
        sf = expect(g, "the feature form's description hint", lambda s: (s.get("form") or {}).get("hint"))
        ff = sf["form"]
        names = ("title", "descriptionLabel", "contactLabel", "shotsText", "paletteSource")
        r.ev["bug"] = {k: fb.get(k) for k in names}
        r.ev["bug"]["buttons"] = [(fb.get("buttons") or {}).get(b, {}).get("text") for b in ("add", "clear", "close", "send")]
        r.ev["feature"] = {k: ff.get(k) for k in names}
        r.cell("TITLES-bug", "bug form: %r, %r, %r, buttons %s, %r, the game's colours"
               % (T["TITLE_BUG"], T["DESCRIPTION_BUG"], T["CONTACT_BUG"], T["BUTTONS"], T["COUNT"] % 0),
               fb.get("title") == T["TITLE_BUG"] and fb.get("descriptionLabel") == T["DESCRIPTION_BUG"]
               and fb.get("contactLabel") == T["CONTACT_BUG"] and r.ev["bug"]["buttons"] == T["BUTTONS"]
               and fb.get("shotsText") == T["COUNT"] % 0 and fb.get("paletteSource") == "game", r.ev["bug"])
        r.cell("TITLES-feature", "feature form: %r, %r, %r, each unlike the bug form's"
               % (T["TITLE_FEATURE"], T["DESCRIPTION_FEATURE"], T["CONTACT_FEATURE"]),
               ff.get("title") == T["TITLE_FEATURE"] and ff.get("descriptionLabel") == T["DESCRIPTION_FEATURE"]
               and ff.get("contactLabel") == T["CONTACT_FEATURE"]
               and all(ff.get(k) != fb.get(k) for k in ("title", "descriptionLabel", "contactLabel")), r.ev["feature"])
        try:
            lay = layout_checks(ff)
        except (KeyError, TypeError) as e:
            lay = {"error": "probe field missing: %s" % e}
        r.ev["layout"] = lay
        r.ev["rects"] = {k: v for k, v in layout_rects(ff).items()} if "error" not in lay else None
        r.cell("TITLES-layout", "no slots; count, preview, ADD SCREENSHOT in a column right of the description box, arrows "
               "at the preview's sides; CLEAR, SAVE AND CLOSE, SEND in one bottom row; all inside 5..315 x 5..195, no "
               "two overlap; number and strip on the preview; the description shows >= 8 lines",
               "error" not in lay and not lay["outside"] and not lay["overlaps"] and lay["column"] and lay["bottomRow"]
               and lay["onPreview"] and lay["noSlots"] and lay["visibleLines"] >= 8, lay)
        misfit = {"bug": fit_failures(fb), "feature": fit_failures(ff)}
        r.ev["fit"] = {"misfit": misfit, "texts": bool(fb.get("texts")) and bool(ff.get("texts"))}
        r.cell("TITLES-fit", "every label, the count and the hint fit their places on both forms",
               r.ev["fit"]["texts"] and not misfit["bug"] and not misfit["feature"], r.ev["fit"])
        r.ev["hints"] = {"bug": fb.get("hint"), "feature": ff.get("hint")}
        r.cell("TITLES-hints", "the description hint: %r on the bug form, %r on the feature form"
               % (T["HINT_DESCRIPTION"], T["HINT_DESCRIPTION_FEATURE"]),
               fb.get("hint") == T["HINT_DESCRIPTION"] and ff.get("hint") == T["HINT_DESCRIPTION_FEATURE"], r.ev["hints"])
        close_forms(g)
    except Exception as e:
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
    except Exception as e:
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
    except Exception as e:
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
        wait_for("SAVE AND CLOSE to close the form", lambda: not ffs(g).get("open"))
        top = ffs(g).get("topState")
        s = open_form(g, "bug")
        r.ev["button"] = {"top after close": top, "texts": texts(s)}
        r.cell("CLOSE-button", "a click on SAVE AND CLOSE closes the form to %s; reopened, both texts are the same" % GEO,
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
    except Exception as e:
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
        ht = ((s2["form"].get("texts") or {}).get("hint")) or {}
        r.ev["add"] = {"hint": s2["form"]["hint"], "focused": s2["form"]["focused"], "hint text": ht}
        r.cell("HINT-add", "over ADD SCREENSHOT: %r, all its lines inside the hint's place, the description still focused"
               % T["HINT_ADD_SCREENSHOT"],
               s2["form"]["hint"] == T["HINT_ADD_SCREENSHOT"] and s2["form"]["focused"] == "description"
               and bool(ht) and ht.get("textHeight", 999) <= ht["rect"]["h"] and ht.get("textWidth", 999) <= ht["rect"]["w"],
               r.ev["add"])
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
                ("preview", f["preview"]["rect"], T["HINT_DESCRIPTION"]),
                ("SAVE AND CLOSE", f["buttons"]["close"]["rect"], T["HINT_DESCRIPTION"])]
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
        r.cell("HINT-each", "CLEAR, SEND, the contact box: their hints; the preview and SAVE AND CLOSE: the focused box's",
               all(v is True for v in seen.values()), seen)
        move_to(g, s, *off)
    except Exception as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_blank(ctx, results):
    g, relay = ctx["g"], ctx["relay"]
    r = Row("BLANK", ["BLANK-dialog", "BLANK-ok", "BLANK-nothing"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
        s = open_form(g, "feature")
        type_text(g, "   \n  ")
        expect(g, "the spaces in the box", lambda s: box(s, "description").get("text") == "   \n  ")
        n0 = relay.count()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        try:
            sd = wait_dialog(g, "the dialog asking for a description",
                             lambda d: d.get("text") == T["NEED_DESCRIPTION_FEATURE"])
        except Stop:
            sd = ffs(g)
        dd = dlg(sd)
        r.ev["dialog"] = {"dialog": dd, "states": sd.get("states")}
        r.cell("BLANK-dialog", "SEND with only spaces: a dialog over the form, %r, one button %r"
               % (T["NEED_DESCRIPTION_FEATURE"], T["OK"]),
               dd.get("open") and dd.get("type") == "message" and dd.get("text") == T["NEED_DESCRIPTION_FEATURE"]
               and (dd.get("button") or {}).get("text") == T["OK"] and sd.get("open") and not sd.get("top"),
               r.ev["dialog"])
        if dd.get("open"):
            click_dialog_button(g, sd)
        try:
            s = expect(g, "the form on top again", lambda s: s.get("top") and not dlg(s).get("open"))
        except Stop:
            s = ffs(g)
        r.ev["ok"] = {"top": s.get("top"), "dialog": dlg(s).get("open"), "text": box(s, "description").get("text")}
        r.cell("BLANK-ok", "OK closes the dialog only: the form on top, its text kept",
               s.get("top") and not dlg(s).get("open") and box(s, "description").get("text") == "   \n  ", r.ev["ok"])
        time.sleep(1.0)
        st = fs(g, "feature")
        r.ev["nothing"] = {"requests +": relay.count() - n0, "status": st.get("status"), "sending": st.get("sending")}
        r.cell("BLANK-nothing", "nothing reaches the mock in 1 s; the draft's status idle, not sending",
               relay.count() == n0 and st.get("status") == "idle" and st.get("sending") is False, r.ev["nothing"])
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
    except Exception as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def dominant(rgb, channel):
    return bool(rgb) and rgb[channel] > max(rgb[(channel + 1) % 3], rgb[(channel + 2) % 3]) + 30


def shown(s):
    """the preview: [shown number, file, number text if drawn, arrows shown]"""
    p = preview(s)
    return {"shown": p.get("shown"), "file": p.get("file"), "number": (p.get("number") or {}).get("text")
            if (p.get("number") or {}).get("visible") else None, "arrows": arrows(s), "count": count_text(s),
            "centre": p.get("centre")}


def row_carousel(ctx, results):
    g, d, png = ctx["g"], ctx["d"], ctx["png"]
    r = Row("CAROUSEL", ["CAR-zero", "CAR-one", "CAR-three", "CAR-wrap", "CAR-strip", "CAR-delete", "CAR-delete-last"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        must(g, {"cmd": "feedback_set", "kind": "bug", "description": "Carousel.", "contact": CONTACT_TEXT})
        s = open_form(g, "bug")
        pr = preview(s).get("rect")
        if not pr:
            raise Stop("no preview in the probe: %s" % js(s.get("form"))[:300])
        move_over(g, s, pr)
        time.sleep(0.3)
        hov = ffs(g)
        click_rect(g, s, pr)
        after = quiet(g)
        r.ev["zero"] = {"before": shown(s), "strip on hover": (preview(hov).get("strip") or {}).get("visible"),
                        "after click": shown(after), "shots": shot_files(g, "bug"), "top": after.get("top"),
                        "dialog": dlg(after).get("open"), "question": (after.get("question") or {}).get("open")}
        r.cell("CAR-zero", "0 shots: %r, no arrows, no number; hover shows no strip; a click removes nothing"
               % (T["COUNT"] % 0),
               shown(s)["count"] == T["COUNT"] % 0 and shown(s)["arrows"] == [False, False] and shown(s)["number"] is None
               and preview(s).get("shown") == 0 and r.ev["zero"]["strip on hover"] is False
               and shown(after)["count"] == T["COUNT"] % 0 and r.ev["zero"]["shots"] == [] and after.get("top")
               and not r.ev["zero"]["dialog"] and not r.ev["zero"]["question"], r.ev["zero"])
        move_to(g, s, 160, 16)
        files = [add_shot(g, "bug", png["red"])]
        s = expect(g, "1 shot in the form", lambda s: count_text(s) == T["COUNT"] % 1)
        r.ev["one"] = shown(s)
        num = preview(s).get("number") or {}
        r.ev["one"]["number font"] = {k: num.get(k) for k in ("big", "color", "countColor")}
        r.cell("CAR-one", "1 shot: %r, no arrows, number 1 (big, the count's colour), the red shot" % (T["COUNT"] % 1),
               r.ev["one"]["arrows"] == [False, False] and r.ev["one"]["number"] == "1" and r.ev["one"]["shown"] == 1
               and r.ev["one"]["file"] == files[0] and dominant(r.ev["one"]["centre"], 0) and num.get("big") is True
               and num.get("color") == num.get("countColor"), r.ev["one"])
        files += [add_shot(g, "bug", png[k]) for k in ("green", "blue")]
        s = expect(g, "3 shots in the form", lambda s: count_text(s) == T["COUNT"] % 3)
        r.ev["three"] = shown(s)
        r.cell("CAR-three", "3 shots: %r, both arrows, number 3, the newest (blue) shot" % (T["COUNT"] % 3),
               r.ev["three"]["arrows"] == [True, True] and r.ev["three"]["number"] == "3" and r.ev["three"]["shown"] == 3
               and r.ev["three"]["file"] == files[2] and dominant(r.ev["three"]["centre"], 2), r.ev["three"])
        a = s["form"]["arrows"]
        time.sleep(0.25)
        click_rect(g, s, a["right"]["rect"])
        try:
            s1 = expect(g, "the right arrow to show 1", lambda s: preview(s).get("shown") == 1)
        except Stop:
            s1 = ffs(g)
        time.sleep(0.25)
        click_rect(g, s, a["left"]["rect"])
        try:
            s2 = expect(g, "the left arrow to show 3", lambda s: preview(s).get("shown") == 3)
        except Stop:
            s2 = ffs(g)
        r.ev["wrap"] = {"right on 3": shown(s1), "left on 1": shown(s2)}
        r.cell("CAR-wrap", "right arrow 3 -> 1 (red), left arrow 1 -> 3 (blue)",
               shown(s1)["shown"] == 1 and shown(s1)["file"] == files[0] and shown(s1)["number"] == "1"
               and dominant(shown(s1)["centre"], 0)
               and shown(s2)["shown"] == 3 and shown(s2)["file"] == files[2] and shown(s2)["number"] == "3", r.ev["wrap"])
        time.sleep(0.25)
        click_rect(g, s, a["left"]["rect"])
        s = expect(g, "the left arrow to show 2", lambda s: preview(s).get("shown") == 2)
        move_over(g, s, pr)
        try:
            s = expect(g, "the strip over the preview", lambda s: (preview(s).get("strip") or {}).get("visible") is True)
        except Stop:
            s = ffs(g)
        st = preview(s).get("strip") or {}
        sr, prr = st.get("rect") or {}, preview(s).get("rect") or {}
        mid = prr.get("y", 0) + prr.get("h", 0) / 2.0
        r.ev["strip"] = {"strip": st, "preview": prr, "shown": shown(s)}
        r.cell("CAR-strip", "the mouse over the preview: the strip across its middle, its full inner width, %r"
               % T["DELETE_SHOT"],
               st.get("visible") is True and st.get("text") == T["DELETE_SHOT"] and bool(sr)
               and sr["w"] == prr["w"] - 2 and sr["x"] == prr["x"] + 1 and sr["y"] < mid < sr["y"] + sr["h"]
               and st.get("textWidth", 999) <= sr["w"] and shown(s)["file"] == files[1], r.ev["strip"])
        time.sleep(0.25)
        click_rect(g, s, pr)
        try:
            s = expect(g, "the second shot removed", lambda s: count_text(s) == T["COUNT"] % 2)
        except Stop:
            s = ffs(g)
        left = files_in(kind_dir(d, "bug"))
        r.ev["delete"] = {"shown": shown(s), "draft": shot_files(g, "bug"), "disk": left,
                          "strip": (preview(s).get("strip") or {}).get("visible")}
        r.cell("CAR-delete", "a click on number 2 (green) removes it and its file: %r, number 2 is now blue, red and "
               "blue kept in order" % (T["COUNT"] % 2),
               shown(s)["count"] == T["COUNT"] % 2 and shown(s)["shown"] == 2 and shown(s)["number"] == "2"
               and shown(s)["file"] == files[2] and r.ev["delete"]["draft"] == [files[0], files[2]]
               and files[1] not in left and files[0] in left and files[2] in left, r.ev["delete"])
        time.sleep(0.25)
        click_rect(g, s, pr)
        try:
            s = expect(g, "the last shot removed", lambda s: count_text(s) == T["COUNT"] % 1)
        except Stop:
            s = ffs(g)
        r.ev["last"] = {"shown": shown(s), "draft": shot_files(g, "bug")}
        r.cell("CAR-delete-last", "a click on the last shot (2, blue) removes it: %r, number 1 (red), no arrows"
               % (T["COUNT"] % 1),
               shown(s)["count"] == T["COUNT"] % 1 and shown(s)["shown"] == 1 and shown(s)["number"] == "1"
               and shown(s)["file"] == files[0] and shown(s)["arrows"] == [False, False]
               and r.ev["last"]["draft"] == [files[0]], r.ev["last"])
        move_to(g, s, 160, 16)
    except Exception as e:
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
                      "form": [box(s, "description").get("text"), box(s, "contact").get("text"), count_text(s)]}
        r.cell("CLEAR-no", "NO: the texts, the screenshots and their files are all kept",
               all(same.values()) and r.ev["no"]["disk same"]
               and r.ev["no"]["form"] == [before.get("description"), before.get("contact"),
                                          T["COUNT"] % len(before.get("shots") or [])],
               r.ev["no"])
        click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
        sq = expect(g, "the CLEAR question ready", lambda s: (s.get("question") or {}).get("open")
                    and (s.get("question") or {}).get("ready"))
        time.sleep(0.25)
        click_rect(g, sq, sq["question"]["yes"]["rect"])
        try:
            s = expect(g, "the form emptied", lambda s: s.get("top") and box(s, "description").get("text") == ""
                       and box(s, "contact").get("text") == "" and count_text(s) == T["COUNT"] % 0)
        except Stop:
            s = ffs(g)
        st = fs(g, "bug")
        left = files_in(kind_dir(d, "bug"))
        r.ev["yes"] = {"form": [box(s, "description").get("text"), box(s, "contact").get("text"), count_text(s),
                                preview(s).get("shown")],
                       "draft": [st.get("description"), st.get("contact"), st.get("shots")], "disk": left}
        r.cell("CLEAR-yes", "YES: both boxes empty, the preview empty (%r), the draft empty, no draft.json or PNG left"
               % (T["COUNT"] % 0),
               r.ev["yes"]["form"] == ["", "", T["COUNT"] % 0, 0] and r.ev["yes"]["draft"] == ["", "", []]
               and not [f for f in left if f == "draft.json" or f.endswith(".png")], r.ev["yes"])
    except Exception as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_send(ctx, results):
    g, relay, png = ctx["g"], ctx["relay"], ctx["png"]
    r = Row("SEND", ["SEND-sending", "SEND-thanks", "SEND-no-notice", "SEND-return", "SEND-empty"])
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
                   and box(s, "contact").get("text") == contact and count_text(s) == T["COUNT"] % 2)
        relay.status, relay.delay = 200, SEND_DELAY
        n0 = relay.count()
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        reqs = relay.wait(n0 + 1, timeout=W_SEND)
        held = ffs(g)
        hd = dlg(held)
        r.ev["sending"] = {"stack": held.get("states"), "dialog": hd, "requests": len(reqs) - n0}
        r.cell("SEND-sending", "a dialog over the form: %r drawn at least once, then %r while the mock holds, one button %r"
               % (T["PREPARING"], T["SENDING"], T["RETURN"]),
               len(reqs) == n0 + 1 and hd.get("open") and hd.get("type") == "send" and hd.get("text") == T["SENDING"]
               and hd.get("preparingFrames", 0) >= 1 and (hd.get("button") or {}).get("text") == T["RETURN"]
               and held.get("open") and (held.get("states") or [])[-3:-1] == [PAUSE, FORM], r.ev["sending"])
        if len(reqs) < n0 + 1:
            raise Stop("no request at the mock")
        try:
            s = wait_dialog(g, "the thanks", lambda d: d.get("text") == T["THANKS_BUG"], W_SEND)
        except Stop:
            s = ffs(g)
        sp = split_feedback(reqs[n0]) or {}
        meta = sp.get("meta") or {}
        info = tprs.zip_info(sp.get("zip") or b"").get("info") or {}
        r.ev["thanks"] = {"dialog": dlg(s).get("text"), "meta": meta, "pngs": len(sp.get("pngs") or []),
                          "session": (info.get("session") or {}).get("screen")}
        r.cell("SEND-thanks", "%r; the request holds the typed texts and 2 screenshots; the report's screen is %s"
               % (T["THANKS_BUG"], GEO),
               r.ev["thanks"]["dialog"] == T["THANKS_BUG"] and meta.get("description") == desc
               and meta.get("contact") == contact and r.ev["thanks"]["pngs"] == 2 and r.ev["thanks"]["session"] == GEO,
               r.ev["thanks"])
        time.sleep(1.0)
        n = notice(g)
        r.ev["notice"] = n
        r.cell("SEND-no-notice", "no corner notice: the form was open when the answer came",
               n.get("visible") is not True, r.ev["notice"])
        relay.delay = 0
        if dlg(s).get("open"):
            click_dialog_button(g, s)
        try:
            wait_for("the dialog, the form and the pause menu closed", lambda: tcr.lw(g)[0] == GEO and not ffs(g).get("open"))
        except Stop:
            pass
        after = ffs(g)
        r.ev["return"] = {"states": after.get("states"), "open": after.get("open"), "dialog": dlg(after).get("open")}
        r.cell("SEND-return", "%r closes the dialog, the form and the pause menu: %s on top" % (T["RETURN"], GEO),
               (after.get("states") or [])[-1:] == [GEO] and PAUSE not in (after.get("states") or [])
               and not after.get("open") and not dlg(after).get("open"), r.ev["return"])
        s = open_form(g, "bug")
        st = fs(g, "bug")
        r.ev["empty"] = {"form": [box(s, "description").get("text"), box(s, "contact").get("text"), count_text(s),
                                  (s.get("form") or {}).get("readOnly")],
                         "draft": [st.get("description"), st.get("contact"), st.get("shots")]}
        r.cell("SEND-empty", "the form opened again is empty (boxes, %r) and editable; the draft empty" % (T["COUNT"] % 0),
               r.ev["empty"]["form"] == ["", "", T["COUNT"] % 0, False] and r.ev["empty"]["draft"] == ["", "", []],
               r.ev["empty"])
        close_forms(g)
    except Exception as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_fail(ctx, results):
    g, d, relay = ctx["g"], ctx["d"], ctx["relay"]
    r = Row("FAIL", ["FAIL-text", "FAIL-return", "FAIL-kept"])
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
            s = wait_dialog(g, "the failure in the dialog", lambda d: d.get("text") == T["FAILED_500"], W_SEND)
        except Stop:
            s = ffs(g)
        relay.status = 200
        r.ev["text"] = {"dialog": dlg(s), "requests +": relay.count() - n0}
        r.cell("FAIL-text", "the mock answered 500: the dialog says %r" % T["FAILED_500"],
               dlg(s).get("text") == T["FAILED_500"] and (dlg(s).get("button") or {}).get("text") == T["RETURN"]
               and relay.count() == n0 + 1, r.ev["text"])
        if dlg(s).get("open"):
            click_dialog_button(g, s)
        try:
            wait_for("the dialog and the form closed", lambda: not ffs(g).get("open") and not dlg(ffs(g)).get("open"))
        except Stop:
            pass
        after = ffs(g)
        r.ev["return"] = {"states": after.get("states"), "open": after.get("open")}
        r.cell("FAIL-return", "%r closes the dialog and the form" % T["RETURN"],
               not after.get("open") and not dlg(after).get("open") and after.get("topState") == GEO, r.ev["return"])
        time.sleep(0.3)
        n = notice(g)
        s = open_form(g, "bug")
        st = fs(g, "bug")
        r.ev["kept"] = {"box": box(s, "description").get("text"), "draft": st.get("description"),
                        "disk": (disk_draft(d, "bug") or {}).get("description"), "readOnly": s["form"].get("readOnly"),
                        "notice": n.get("visible")}
        r.cell("FAIL-kept", "opened again: the text in the box, the draft and draft.json; editable; no corner notice",
               r.ev["kept"]["box"] == "Fails to send." and st.get("description") == "Fails to send."
               and r.ev["kept"]["disk"] == "Fails to send." and r.ev["kept"]["readOnly"] is False
               and n.get("visible") is not True, r.ev["kept"])
        close_forms(g)
    except Exception as e:
        relay.status = 200
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def send_and_hold(g, relay, kind, text):
    """the form of kind with text, SEND with the mock holding its answer: the dialog says Sending... -> the probe"""
    close_forms(g)
    must(g, {"cmd": "feedback_clear", "kind": kind})
    must(g, {"cmd": "feedback_set", "kind": kind, "description": text, "contact": ""})
    q(g, {"cmd": "report_hide_notice"})
    s = open_form(g, kind)
    relay.status, relay.delay = 200, BACK_DELAY if kind == "bug" else NOTICE_DELAY
    n0 = relay.count()
    click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
    if len(relay.wait(n0 + 1, timeout=W_SEND)) < n0 + 1:
        raise Stop("no request at the mock")
    return wait_dialog(g, "Sending... in the dialog", lambda d: d.get("text") == T["SENDING"])


def row_back(ctx, results):
    g, d, relay = ctx["g"], ctx["d"], ctx["relay"]
    r = Row("BACK", ["BACK-gone", "BACK-notice", "BACK-cleared"])
    try:
        s = send_and_hold(g, relay, "bug", "Gone while sending.")
        click_dialog_button(g, s)
        try:
            wait_for("the dialog and the form closed", lambda: not ffs(g).get("open"), 2.0)
        except Stop:
            pass
        after = ffs(g)
        st = fs(g, "bug")
        r.ev["gone"] = {"states": after.get("states"), "open": after.get("open"), "dialog": dlg(after).get("open"),
                        "status": st.get("status"), "sending": st.get("sending")}
        r.cell("BACK-gone", "%r while sending: the dialog and the form close at once, the send goes on" % T["RETURN"],
               not after.get("open") and not dlg(after).get("open") and after.get("topState") == GEO
               and st.get("sending") is True, r.ev["gone"])
        wait_for("the send to end", lambda: fs(g, "bug").get("status") not in (None, "sending"), W_SEND)
        relay.delay = 0
        try:
            wait_for("the notice drawn", lambda: notice(g).get("visible") is True)
        except Stop:
            pass
        n = notice(g)
        r.ev["notice"] = n
        r.cell("BACK-notice", "the corner notice [%r] of kind bug" % T["NOTICE_SENT_BUG"],
               n.get("visible") is True and n.get("feedback") == "bug" and n.get("lines") == [T["NOTICE_SENT_BUG"]], n)
        st = fs(g, "bug")
        left = files_in(kind_dir(d, "bug"))
        r.ev["cleared"] = {"status": st.get("status"), "description": st.get("description"), "disk": left}
        r.cell("BACK-cleared", "the draft empty and draft.json gone",
               st.get("status") == "sent" and st.get("description") == "" and "draft.json" not in left, r.ev["cleared"])
        q(g, {"cmd": "report_hide_notice"})
    except Exception as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_reopen(ctx, results):
    g, relay = ctx["g"], ctx["relay"]
    r = Row("REOPEN", ["REOPEN-covered", "REOPEN-done"])
    try:
        s = send_and_hold(g, relay, "bug", "Opened again while sending.")
        click_dialog_button(g, s)
        wait_for("the dialog and the form closed", lambda: not ffs(g).get("open"))
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        try:
            s = wait_dialog(g, "the form under the send dialog", lambda d: d.get("type") == "send")
        except Stop:
            s = ffs(g)
        r.ev["covered"] = {"states": s.get("states"), "dialog": dlg(s), "readOnly": (s.get("form") or {}).get("readOnly"),
                           "sending": fs(g, "bug").get("sending")}
        r.cell("REOPEN-covered", "the form opened again while sending: read-only, under the dialog saying %r"
               % T["SENDING"],
               s.get("open") and not s.get("top") and dlg(s).get("text") == T["SENDING"]
               and (s.get("form") or {}).get("readOnly") is True and r.ev["covered"]["sending"] is True, r.ev["covered"])
        try:
            s = wait_dialog(g, "the thanks", lambda d: d.get("text") == T["THANKS_BUG"], W_SEND)
        except Stop:
            s = ffs(g)
        relay.delay = 0
        time.sleep(0.5)
        n = notice(g)
        r.ev["done"] = {"dialog": dlg(s).get("text"), "notice": n.get("visible")}
        r.cell("REOPEN-done", "the dialog then says %r; no corner notice" % T["THANKS_BUG"],
               dlg(s).get("text") == T["THANKS_BUG"] and n.get("visible") is not True, r.ev["done"])
        close_forms(g)
    except Exception as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_notice(ctx, results):
    g, relay = ctx["g"], ctx["relay"]
    r = Row("NOTICE", ["NOTICE-shown", "NOTICE-click"])
    try:
        send_and_hold(g, relay, "feature", "An idea for later.")
        key(g, K_ESCAPE, 27)
        wait_for("the dialog and the form closed", lambda: not ffs(g).get("open") and not dlg(ffs(g)).get("open"))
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
        r.cell("NOTICE-shown", "Escape closed the dialog and the form while sending; the notice [%r] of kind feature"
               % T["NOTICE_SENT_FEATURE"],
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
    except Exception as e:
        relay.delay = 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def mode(g):
    return fs(g, "bug").get("mode") or {}


def row_refuse(ctx, results):
    g, d, png = ctx["g"], ctx["d"], ctx["png"]
    r = Row("REFUSE", ["REFUSE-full", "REFUSE-nokey", "REFUSE-large"])
    try:
        shot_key = read_key(d, "keyScreenshot")
    except (OSError, AssertionError):
        shot_key = K_F12
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        while len(shot_files(g, "bug")) < 10:
            add_shot(g, "bug", png["grey"])
        s = open_form(g, "bug")
        click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
        try:
            sd = wait_dialog(g, "the full dialog", lambda d: d.get("text") == T["FULL"])
        except Stop:
            sd = ffs(g)
        dd = dlg(sd)
        r.ev["full"] = {"dialog": dd, "mode": mode(g).get("active"), "states": sd.get("states")}
        ok_full = (dd.get("type") == "message" and dd.get("text") == T["FULL"] and (dd.get("button") or {}).get("text")
                   == T["OK"] and not r.ev["full"]["mode"] and sd.get("open"))
        if dd.get("open"):
            click_dialog_button(g, sd)
        try:
            s = expect(g, "the form on top again", lambda s: s.get("top") and not dlg(s).get("open"))
        except Stop:
            s = ffs(g)
        r.ev["full"]["after OK"] = {"top": s.get("top"), "count": count_text(s)}
        r.cell("REFUSE-full", "10 shots, ADD SCREENSHOT: no mode, a dialog %r with %r; OK: the form on top"
               % (T["FULL"], T["OK"]), ok_full and s.get("top") and count_text(s) == T["COUNT"] % 10, r.ev["full"])
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        try:
            must(g, {"cmd": "set_option", "name": "keyScreenshot", "value": 0})
            s = open_form(g, "bug")
            click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
            try:
                sd = wait_dialog(g, "the no-key dialog", lambda d: d.get("text") == T["NOKEY"])
            except Stop:
                sd = ffs(g)
            dd = dlg(sd)
            r.ev["nokey"] = {"dialog": dd, "mode": mode(g).get("active")}
            ok_nokey = dd.get("type") == "message" and dd.get("text") == T["NOKEY"] and not r.ev["nokey"]["mode"]
            if dd.get("open"):
                time.sleep(0.25)
                key(g, K_RETURN, 13)
            try:
                s = expect(g, "the form on top again", lambda s: s.get("top") and not dlg(s).get("open"))
            except Stop:
                s = ffs(g)
            r.ev["nokey"]["after Enter"] = s.get("top")
            r.cell("REFUSE-nokey", "no screenshot key: no mode, a dialog %r; Enter: the form on top" % T["NOKEY"],
                   ok_nokey and s.get("top"), r.ev["nokey"])
        finally:
            q(g, {"cmd": "set_option", "name": "keyScreenshot", "value": shot_key})
        close_forms(g)
        try:
            must(g, {"cmd": "feedback_image_limit", "bytes": 1})
            s = open_form(g, "bug")
            click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
            wait_for("screenshot mode with the form closed", lambda: mode(g).get("active") and not ffs(g).get("open"))
            time.sleep(0.25)
            key(g, shot_key)
            try:
                sd = wait_dialog(g, "the too-large dialog over the form", lambda d: d.get("text") == T["TOO_LARGE"])
            except Stop:
                sd = ffs(g)
            dd = dlg(sd)
            r.ev["large"] = {"dialog": dd, "states": sd.get("states"), "lastCapture": mode(g).get("lastCapture"),
                             "mode": mode(g).get("active")}
            ok_large = (dd.get("type") == "message" and dd.get("text") == T["TOO_LARGE"] and sd.get("open")
                        and (sd.get("states") or [])[-2:-1] == [FORM] and not r.ev["large"]["mode"])
            if dd.get("open"):
                time.sleep(0.25)
                key(g, K_ESCAPE, 27)
            try:
                s = expect(g, "the form on top again", lambda s: s.get("top") and not dlg(s).get("open"))
            except Stop:
                s = ffs(g)
            r.ev["large"]["after Escape"] = {"top": s.get("top"), "shots": shot_files(g, "bug")}
            r.cell("REFUSE-large", "a capture past the image limit: the form opens again with a dialog %r; Escape: the "
                   "form on top, no shot added" % T["TOO_LARGE"],
                   ok_large and s.get("top") and shot_files(g, "bug") == [], r.ev["large"])
        finally:
            q(g, {"cmd": "feedback_image_limit", "bytes": 0})
        close_forms(g)
    except Exception as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


FRAME_RIGHT = 315       # the form window's frame starts at this column on the 320x200 screen
DIALOG_MARGIN = 12      # the form's small dialogs: the margin round their text and buttons
DIALOG_GAP = 6          # between the text and the buttons


def failed_writes(d):
    return sum(1 for ln in tcr.log_lines(d, tags=None) if UNSAVED_LINE in ln)


def row_unsaved(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("UNSAVED", ["UNSAVED-retry", "UNSAVED-told", "UNSAVED-kept", "UNSAVED-later"])
    blocker = os.path.join(kind_dir(d, "feature"), "draft.json.tmp")
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
        q(g, {"cmd": "report_hide_notice"})
        os.makedirs(blocker)
        n0 = failed_writes(d)
        s = open_form(g, "feature")
        type_text(g, "kept in memory")
        expect(g, "the typed text", lambda s: box(s, "description").get("text") == "kept in memory")
        time.sleep(UNSAVED_WATCH)
        n1 = failed_writes(d)
        r.ev["failed writes"] = n1 - n0
        r.cell("UNSAVED-retry", "1 to 3 failed writes of the draft in the log after %.0f s" % UNSAVED_WATCH,
               1 <= n1 - n0 <= 3, n1 - n0)
        s = ffs(g)
        click_rect(g, s, s["form"]["buttons"]["close"]["rect"])
        wait_for("SAVE AND CLOSE to close the form", lambda: not ffs(g).get("open"))
        t0, told = time.time(), {}
        while time.time() - t0 < 2.0:
            told = notice(g)
            if told.get("visible") and told.get("lines"):
                break
            time.sleep(POLL)
        rect = told.get("rect") or {}
        r.cell("UNSAVED-told", "the corner notice %r, whole on the 320 pixel wide screen" % UNSAVED_NOTICE,
               bool(told.get("visible")) and told.get("lines") == [UNSAVED_NOTICE]
               and 0 < rect.get("w", 0) <= 320 - 2 * rect.get("x", 0), told)
        s = open_form(g, "feature")
        r.cell("UNSAVED-kept", "the form opened again holds the text", box(s, "description").get("text") == "kept in memory",
               box(s, "description"))
        q(g, {"cmd": "report_hide_notice"})
        os.rmdir(blocker)
        saved = None
        t0 = time.time()
        while time.time() - t0 < UNSAVED_LATER and not saved:
            saved = disk_draft(d, "feature")
            time.sleep(POLL)
        after = round(time.time() - t0, 1)
        s = ffs(g)
        click_rect(g, s, s["form"]["buttons"]["close"]["rect"])
        wait_for("SAVE AND CLOSE to close the form", lambda: not ffs(g).get("open"))
        time.sleep(W_QUIET)
        quiet_now = notice(g)
        r.cell("UNSAVED-later", "draft.json holds the text within %.0f s; closed with no notice" % UNSAVED_LATER,
               (saved or {}).get("description") == "kept in memory" and not quiet_now.get("visible"),
               {"draft": saved, "after s": after, "notice": quiet_now})
        must(g, {"cmd": "feedback_clear", "kind": "feature"})
    except Exception as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    finally:
        if os.path.isdir(blocker):
            os.rmdir(blocker)
    r.end(results)


def local_rect(s, rc):
    """a rect of the probe (screen coordinates) on the 320x200 form"""
    o = (s.get("form") or {}).get("screenOrigin") or {"x": 0, "y": 0}
    return {"x": rc["x"] - o["x"], "y": rc["y"] - o["y"], "w": rc["w"], "h": rc["h"]}


def centred(rc):
    """is a local rect centred on the 320x200 screen (to the pixel)?"""
    return abs(2 * rc["x"] + rc["w"] - 320) <= 1 and abs(2 * rc["y"] + rc["h"] - 200) <= 1


def text_in(info, window):
    """the text's place inside the window and the drawn text inside its place"""
    rc = info.get("rect") or {}
    return (bool(rc) and inside(rc, window) and 0 < info.get("textWidth", 0) <= rc["w"]
            and 0 < info.get("textHeight", 0) <= rc["h"])


def send_box(s):
    """the send dialog's window, text and button on the 320x200 form"""
    d = dlg(s)
    w, info = d.get("window") or {}, d.get("textInfo") or {}
    btn = (d.get("button") or {}).get("rect") or {}
    out = {"text": d.get("text"), "window": local_rect(s, w) if w else None,
           "textRect": local_rect(s, info["rect"]) if info.get("rect") else None,
           "textWidth": info.get("textWidth"), "textHeight": info.get("textHeight"),
           "button": local_rect(s, btn) if btn else None, "sizeTexts": d.get("sizeTexts")}
    win, tr_, b = out["window"], out["textRect"], out["button"]
    out["inside"] = bool(win and tr_ and b) and text_in(dict(info, rect=tr_), win) and inside(b, win)
    out["centred"] = bool(win) and centred(win)
    return out


def send_texts_ok(texts):
    """the texts a bug report's send dialog is sized for: Preparing..., Sending..., the bug thanks, the too-large text
    and the failure text for each reason (refused with some 3-digit code), each once"""
    want = sorted([T["PREPARING"], T["SENDING"], T["THANKS_BUG"], T["TOO_LARGE"], T["FAILED"] % T["REASON_OFFLINE"],
                   T["FAILED"] % T["REASON_BUSY"]])
    refused = re.compile(re.escape(T["FAILED"] % (T["REASON_REFUSED"] % "999")).replace("999", r"\d{3}") + r"\Z")
    rest = sorted(t for t in texts if not refused.match(t))
    return rest == want and len(texts) - len(rest) == 1


def send_need(box):
    """the window the send dialog needs for its widest and tallest text (each measured at the window's text width) and
    its button, plus the margins -> {"w", "h"} or None"""
    sized, b = box.get("sizeTexts") or [], box.get("button")
    if not sized or not b:
        return None
    return {"w": max(max(t["w"] for t in sized) + 1, b["w"]) + 2 * DIALOG_MARGIN,
            "h": max(t["h"] for t in sized) + DIALOG_GAP + b["h"] + 2 * DIALOG_MARGIN}


def row_look(ctx, results):
    g, relay, png = ctx["g"], ctx["relay"], ctx["png"]
    r = Row("LOOK", ["LOOK-outline", "LOOK-arrow", "LOOK-hint-message", "LOOK-hint-question", "LOOK-question",
                     "LOOK-hint-send", "LOOK-send-size"])
    try:
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        q(g, {"cmd": "report_hide_notice"})
        while len(shot_files(g, "bug")) < 10:
            add_shot(g, "bug", png["grey"])
        s = open_form(g, "bug")
        s = expect(g, "10 shots, number 10 shown", lambda s: preview(s).get("shown") == 10 and all(arrows(s)))
        ol = (preview(s).get("number") or {}).get("outline") or {}
        r.ev["outline"] = ol
        r.cell("LOOK-outline", "the shot number outlined 1 pixel in the darkest colour: outline pixels round its letters, "
               "none of its letters' neighbours left bare",
               ol.get("color") is not None and ol.get("color") == ol.get("darkest") and ol.get("pixels", 0) > 0
               and ol.get("letters", 0) > 0 and ol.get("bare") == 0, ol)
        f = s["form"]
        dsc, al, ar = local_rect(s, f["description"]["rect"]), local_rect(s, f["arrows"]["left"]["rect"]), \
            local_rect(s, f["arrows"]["right"]["rect"])
        gaps = {"leftArrowFromBox": al["x"] - (dsc["x"] + dsc["w"]), "rightArrowFromFrame": FRAME_RIGHT - (ar["x"] + ar["w"]),
                "left": al, "right": ar, "description": dsc}
        r.ev["arrows"] = gaps
        r.cell("LOOK-arrow", "the right arrow as far from the frame as the left arrow from the description box",
               gaps["rightArrowFromFrame"] == gaps["leftArrowFromBox"] and gaps["rightArrowFromFrame"] > 0, gaps)

        # the "full" message over the form, opened with the mouse on ADD SCREENSHOT
        move_over(g, s, f["buttons"]["add"]["rect"])
        s = expect(g, "ADD SCREENSHOT's hint", lambda s: (s.get("form") or {}).get("hint", "").startswith("This window"))
        add_hint = s["form"]["hint"]
        time.sleep(0.25)
        click_rect(g, s, f["buttons"]["add"]["rect"])
        sd = wait_dialog(g, "the full dialog", lambda d: d.get("text") == T["FULL"])
        time.sleep(0.3)
        sd = ffs(g)
        under = (sd.get("form") or {}).get("hint")
        click_dialog_button(g, sd)
        s = expect(g, "the form on top again", lambda s: s.get("top") and not dlg(s).get("open"))
        time.sleep(0.3)
        back = (ffs(g).get("form") or {}).get("hint")
        r.ev["message"] = {"before": add_hint, "under": under, "after": back}
        r.cell("LOOK-hint-message", "the hint line blank under the full dialog, a hint again after OK (ADD SCREENSHOT's "
               "or the description's)", under == "" and back in (add_hint, T["HINT_DESCRIPTION"]), r.ev["message"])

        # the CLEAR question, opened with the mouse on CLEAR
        s = ffs(g)
        move_over(g, s, s["form"]["buttons"]["clear"]["rect"])
        s = expect(g, "CLEAR's hint", lambda s: (s.get("form") or {}).get("hint") == T["HINT_CLEAR"])
        time.sleep(0.25)
        click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
        sq = expect(g, "the CLEAR question ready", lambda s: (s.get("question") or {}).get("open")
                    and (s.get("question") or {}).get("ready"))
        time.sleep(0.3)
        sq = ffs(g)
        qn = sq["question"]
        under = (sq.get("form") or {}).get("hint")
        win = local_rect(sq, qn["window"]) if qn.get("window") else None
        info = qn.get("textInfo") or {}
        tr_ = local_rect(sq, info["rect"]) if info.get("rect") else None
        yes, no = local_rect(sq, qn["yes"]["rect"]), local_rect(sq, qn["no"]["rect"])
        look = {"big": qn.get("big"), "window": win, "textRect": tr_, "textWidth": info.get("textWidth"),
                "textHeight": info.get("textHeight"), "lines": info.get("lines"), "yes": yes, "no": no}
        if win and tr_:
            need_w = max(info.get("textWidth", 0) + 1, yes["w"] + no["w"] + DIALOG_MARGIN)
            look["fits"] = (text_in(dict(info, rect=tr_), win) and inside(yes, win) and inside(no, win)
                            and yes["y"] >= tr_["y"] + tr_["h"] and no["y"] == yes["y"] and yes["x"] + yes["w"] <= no["x"]
                            and win["w"] <= need_w + 2 * DIALOG_MARGIN + 1
                            and win["h"] <= info.get("textHeight", 0) + DIALOG_GAP + yes["h"] + 2 * DIALOG_MARGIN + 1)
            look["centred"] = centred(win)
        r.ev["question"] = look
        r.cell("LOOK-question", "the CLEAR question in the small font, its window fitted to the text and YES / NO, "
               "centred", qn.get("big") is False and look.get("fits") is True and look.get("centred") is True, look)
        click_rect(g, sq, qn["no"]["rect"])
        s = expect(g, "the form back", lambda s: s.get("top") and not (s.get("question") or {}).get("open"))
        time.sleep(0.3)
        back = (ffs(g).get("form") or {}).get("hint")
        r.ev["questionHint"] = {"under": under, "after": back}
        r.cell("LOOK-hint-question", "the hint line blank under the CLEAR question, a hint again after NO (CLEAR's or "
               "the description's)", under == "" and back in (T["HINT_CLEAR"], T["HINT_DESCRIPTION"]),
               r.ev["questionHint"])

        # a send held by the mock, then thanks
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        s = open_form(g, "bug")
        type_text(g, "Look of the send dialog.")
        s = expect(g, "the text in the box", lambda s: box(s, "description").get("text") == "Look of the send dialog.")
        move_over(g, s, s["form"]["buttons"]["send"]["rect"])
        s = expect(g, "SEND's hint", lambda s: (s.get("form") or {}).get("hint") == T["HINT_SEND"])
        relay.status, relay.delay = 200, SEND_DELAY
        n0 = relay.count()
        time.sleep(0.25)
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        relay.wait(n0 + 1, timeout=W_SEND)
        held = wait_dialog(g, "Sending...", lambda d: d.get("text") == T["SENDING"])
        sizes = {"sending": send_box(held)}
        hints = {"sending": (held.get("form") or {}).get("hint")}
        done = wait_dialog(g, "the thanks", lambda d: d.get("text") == T["THANKS_BUG"], W_SEND)
        time.sleep(0.3)
        done = ffs(g)
        sizes["thanks"] = send_box(done)
        hints["thanks"] = (done.get("form") or {}).get("hint")
        relay.delay = 0
        click_dialog_button(g, done)
        wait_for("the dialog and the form closed", lambda: not ffs(g).get("open") and not dlg(ffs(g)).get("open"))
        r.ev["sendHint"] = hints
        r.cell("LOOK-hint-send", "the hint line blank under the send dialog (Sending..., the thanks)",
               hints["sending"] == "" and hints["thanks"] == "", hints)

        # a send the mock refuses
        s = open_form(g, "bug")
        type_text(g, "Refused.")
        s = expect(g, "the text in the box", lambda s: box(s, "description").get("text") == "Refused.")
        relay.status = 500
        click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        fail = wait_dialog(g, "the failure", lambda d: d.get("text") == T["FAILED_500"], W_SEND)
        time.sleep(0.3)
        fail = ffs(g)
        relay.status = 200
        sizes["failed"] = send_box(fail)
        click_dialog_button(g, fail)
        wait_for("the dialog and the form closed", lambda: not ffs(g).get("open") and not dlg(ffs(g)).get("open"))
        r.ev["sizes"] = {k: {kk: vv for kk, vv in v.items() if kk != "sizeTexts"} for k, v in sizes.items()}
        r.ev["sizeTexts"] = sizes["failed"].get("sizeTexts")
        wins = {k: v.get("window") for k, v in sizes.items()}
        need = send_need(sizes["failed"])
        # the steps shown here measured as the window measured them
        shown = {k: next(((t["w"], t["h"]) for t in v.get("sizeTexts") or [] if t.get("text") == v.get("text")), None)
                 for k, v in sizes.items() if k != "failed"}
        look = {"windows": wins, "need": need, "shownMeasured": shown,
                "texts": {k: send_texts_ok([t.get("text") for t in v.get("sizeTexts") or []]) for k, v in sizes.items()}}
        r.ev["sendSize"] = look
        r.cell("LOOK-send-size", "one window for Sending..., the thanks and the failure text, sized for every text a send "
               "can show (as wide and tall as the widest and tallest need, plus the margins); every step's text inside "
               "it, centred",
               None not in wins.values() and wins["sending"] == wins["thanks"] == wins["failed"]
               and all(look["texts"].values()) and need is not None
               and (wins["failed"]["w"], wins["failed"]["h"]) == (need["w"], need["h"])
               and all(shown[k] == (sizes[k]["textWidth"], sizes[k]["textHeight"]) for k in shown)
               and all(v["inside"] and v["centred"] for v in sizes.values()), look)
        close_forms(g)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
    except Exception as e:
        relay.status, relay.delay = 200, 0
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


MENU_ROWS = (row_menu,)
GEO_ROWS = (row_titles, row_type, row_contact, row_close, row_hint, row_blank, row_carousel, row_clear, row_send,
            row_fail, row_back, row_reopen, row_notice, row_refuse, row_unsaved, row_look)
ALL_CELLS = ["MENU-open", "MENU-close", "TITLES-bug", "TITLES-feature", "TITLES-layout", "TITLES-fit", "TITLES-hints",
             "TYPE-box", "TYPE-draft", "CONTACT-typed", "CONTACT-limit", "CLOSE-button", "CLOSE-esc-description",
             "CLOSE-esc-contact", "HINT-focus", "HINT-add", "HINT-back", "HINT-each", "BLANK-dialog", "BLANK-ok",
             "BLANK-nothing", "CAR-zero", "CAR-one", "CAR-three", "CAR-wrap", "CAR-strip", "CAR-delete",
             "CAR-delete-last", "CLEAR-question", "CLEAR-no", "CLEAR-yes", "SEND-sending", "SEND-thanks",
             "SEND-no-notice", "SEND-return", "SEND-empty", "FAIL-text", "FAIL-return", "FAIL-kept", "BACK-gone",
             "BACK-notice", "BACK-cleared", "REOPEN-covered", "REOPEN-done", "NOTICE-shown", "NOTICE-click",
             "REFUSE-full", "REFUSE-nokey", "REFUSE-large", "UNSAVED-retry", "UNSAVED-told", "UNSAVED-kept",
             "UNSAVED-later", "LOOK-outline", "LOOK-arrow", "LOOK-hint-message",
             "LOOK-hint-question", "LOOK-question", "LOOK-hint-send", "LOOK-send-size", "no_crash"]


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
