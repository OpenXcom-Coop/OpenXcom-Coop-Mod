"""Screenshot every screen of the bug report and feature request form for visual review (not a test).

Each shot is a window screenshot saved as <outdir>/Gnn-<name>.png; <outdir>/INDEX.md gets one line per shot (what it
shows, how it was staged). Every screenshot attached to a form here was captured in screenshot mode (ADD SCREENSHOT,
go to the screen, the screenshot key), not written by the script. Sends go to report_relay_mock.MockRelay only.
Five boots:
  A  8-bit frame: the main menu (empty forms with no game loaded), then a solo campaign's geoscape: the pause menu, the
     empty forms, screenshot mode over the geoscape, a base and the options screen, a form with a description, a
     contact and 3 then 10 screenshots, every hint, the CLEAR question, every status line, a long scrolled description,
     a clipboard paste (the Windows clipboard is set for the paste and its old text put back) and the corner notices
  B  8-bit frame, a solo battle: the battle pause menu, the empty forms in the battle palette, screenshot mode
  C  the HQX filter (a 32-bit frame), a solo campaign: screenshot mode over the geoscape, a base and the options
     screen, the form with those screenshots, the desync corner notice
  D  the HQX filter, a solo battle: screenshot mode
  E  a 640x400 base resolution (geoscapeScale 2X, window 1280x800): the pause menu and the form
A shot that cannot be staged is listed in INDEX.md as not shot, with the reason, and a CAPTURE line prints the stack;
the rest still run. Exit 0 when every shot was taken, else 1.

Usage: py -3 tools/coop_test/scenario_player_report_shots.py <outdir>
"""
import os
import shutil
import subprocess
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_player_report_send as tprs  # noqa: E402
import test_player_report_form as tprf  # noqa: E402
import test_player_report_screenshot as tps  # noqa: E402
from harness import make_user_dir  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402
from test_inventory_held import read_key  # noqa: E402

GEO, PAUSE, FORM, MENU, BATTLE = "GeoscapeState", "PauseState", "FeedbackState", "MainMenuState", "BattlescapeState"
BUG, FEATURE, CANCEL, GAME_OPTS = "REPORT BUG", "REQUEST FEATURE", "CANCEL", "GAME OPTIONS"
K_V, WHEEL_LINES = 118, 3
SETTLE, POPUP = 0.4, 0.8  # a redraw after a change; a popup window's opening animation
T = dict(tprf.T, NEED_DESCRIPTION_BUG="Describe the bug first.", FULL=tps.FULL_TEXT, NOKEY=tps.NOKEY_TEXT,
         TOO_LARGE=tprs.TOO_LARGE, NOTICE_SENT_BUG=tprs.N_SENT_BUG, NOTICE_FAILED_BUG=tprs.N_FAILED_BUG)
DESCRIPTION = ("After loading my autosave the craft list at my base shows the Skyranger twice.\n"
               "I had sent it to a crash site and called it back just before the save.\n"
               "The second Skyranger cannot be selected or sent anywhere.\n"
               "Expected one Skyranger. It happens every time I load that save.")
CONTACT = "skyranger_pilot"
FAIL_DESCRIPTION = "The interceptor's fuel bar stays empty after refuelling."
NOTICE_DESCRIPTION = "Sent with the form closed."
LONG_DESCRIPTION = "\n".join([
    "Steps to reproduce:",
    "1. Start a new campaign on Veteran.",
    "2. Build a second base in Europe.",
    "3. Buy two interceptors for the second base.",
    "4. Wait for the first UFO and send one interceptor.",
    "5. Win the air fight over the ocean.",
    "6. Send the Skyranger from the first base to the crash site.",
    "7. Save the game while the Skyranger is in the air.",
    "8. Land at the crash site and finish the mission.",
    "9. Load the save from step 7.",
    "10. Open the craft list at the first base.",
    "11. The Skyranger is listed twice.",
    "12. The second one shows no crew and no weapons.",
    "13. Selecting it does nothing.",
    "14. Selling it removes both entries.",
    "15. Saving again keeps the duplicate.",
    "16. Loading an older save does not show it.",
    "What I expected: one Skyranger in the list.",
])
PASTE_TEXT = "Pasted line one: the craft list after loading.\r\nPasted line two: the same craft twice."
PASTE_IN_BOX = PASTE_TEXT.replace("\r", "")
Stop, must, wait = tprs.Stop, tprs.must, tprs.wait
STOPS = (tprs.Stop, tprf.Stop)
q, js, short = tcr.q, tcr.js, tcr.short

# id, file name, what it shows, how it was staged
SHOTS = [
    ("G01", "pause-geoscape", "Pause menu over the geoscape, idle: REPORT BUG and REQUEST FEATURE with their icons",
     "solo campaign, the geoscape's OPTIONS button"),
    ("G02", "pause-battle", "Pause menu over a battle, idle", "solo battle (seed 1), the battle options key"),
    ("G03", "form-bug-empty-geoscape", "Bug form, empty, over the geoscape",
     "the pause menu's REPORT BUG on an empty draft, the mouse over the title"),
    ("G04", "form-feature-empty-geoscape", "Feature form, empty, over the geoscape",
     "the pause menu's REQUEST FEATURE, the mouse over the title"),
    ("G05", "form-bug-empty-battle", "Bug form, empty, over a battle (battle palette)",
     "the battle pause menu's REPORT BUG, the mouse over the title"),
    ("G06", "form-feature-empty-battle", "Feature form, empty, over a battle (battle palette)",
     "the battle pause menu's REQUEST FEATURE, the mouse over the title"),
    ("G07", "form-bug-empty-menu", "Bug form, empty, over the main menu with no game loaded",
     "feedback_open at the main menu (a click on a feedback corner notice opens it there in play)"),
    ("G08", "form-feature-empty-menu", "Feature form, empty, over the main menu with no game loaded",
     "feedback_open at the main menu"),
    ("G09", "form-bug-3-shots", "Bug form with a description, a contact and 3 screenshots taken in screenshot mode "
     "(geoscape, base, options screen)", "text by feedback_set; each screenshot: ADD SCREENSHOT, go to the screen, "
     "the screenshot key; the mouse over the title"),
    ("G10", "form-bug-10-shots", "The same bug form with 10 screenshots taken in screenshot mode",
     "7 more captures: graphs, Ufopaedia, intercept window, soldiers, research, stores, purchase"),
    ("G11", "form-long-scrolled", "A long description scrolled inside the box: marks for more text above and below",
     "feedback_set of 18 lines, the form opened (caret at the end), one mouse-wheel step up over the box"),
    ("G12", "form-clipboard-paste", "Two lines pasted from the Windows clipboard into the empty description",
     "PowerShell Set-Clipboard with a two-line text (CR LF), Ctrl+V in the description"),
    ("G13", "clear-question", "The CLEAR question over the form", "CLEAR on the 3-screenshot bug form"),
    ("G14", "hint-description", "Hint line for the description box (focused, the mouse over no control)",
     "the 3-screenshot bug form, the mouse over the title"),
    ("G15", "hint-contact", "Hint line for the contact box", "the mouse over the contact box"),
    ("G16", "hint-add-screenshot", "Hint line for ADD SCREENSHOT (names both keys)", "the mouse over ADD SCREENSHOT"),
    ("G17", "hint-send", "Hint line for SEND", "the mouse over SEND"),
    ("G18", "hint-clear", "Hint line for CLEAR", "the mouse over CLEAR"),
    ("G19", "hint-thumbnail", "Hint line for a screenshot thumbnail", "the mouse over the first thumbnail"),
    ("G20", "status-describe-first", "Status line: SEND with an empty description", "SEND on the empty bug form"),
    ("G21", "status-sending", "Status line: Sending... (the form read-only)",
     "SEND with 9 screenshots; the mock relay holds its answer 5 s"),
    ("G22", "status-sent", "Status line: Sent. Thank you! (the form emptied)", "the mock relay answers 200"),
    ("G23", "status-failed", "Status line: a failed send with its reason",
     "a new description by feedback_set, SEND, the mock relay answers 500"),
    ("G24", "status-too-large", "Status line: the screenshots too large to send together",
     "a thumbnail clicked away (9 left), feedback_image_limit = their bytes + 1, a capture in screenshot mode"),
    ("G25", "status-full", "Status line: the report full", "ADD SCREENSHOT with 10 screenshots"),
    ("G26", "status-no-screenshot-key", "Status line (and hint): no screenshot key bound",
     "set_option keyScreenshot 0, ADD SCREENSHOT on the bug form, the mouse left over the button"),
    ("G27", "mode-geoscape-8bit", "Screenshot mode over the geoscape, 8-bit frame",
     "ADD SCREENSHOT on the bug form opened from the pause menu"),
    ("G28", "mode-base-8bit", "Screenshot mode over a base screen, 8-bit frame",
     "ADD SCREENSHOT, the geoscape's BASES button"),
    ("G29", "mode-battle-8bit", "Screenshot mode over a battle, 8-bit frame",
     "solo battle, the battle pause menu's REPORT BUG, ADD SCREENSHOT"),
    ("G30", "mode-options-8bit", "Screenshot mode over the options screen, 8-bit frame",
     "ADD SCREENSHOT, the geoscape's OPTIONS, GAME OPTIONS"),
    ("G31", "mode-geoscape-32bit", "Screenshot mode over the geoscape, 32-bit frame", "HQX filter; as G27"),
    ("G32", "mode-base-32bit", "Screenshot mode over a base screen, 32-bit frame", "HQX filter; as G28"),
    ("G33", "mode-battle-32bit", "Screenshot mode over a battle, 32-bit frame", "HQX filter; as G29"),
    ("G34", "mode-options-32bit", "Screenshot mode over the options screen, 32-bit frame", "HQX filter; as G30"),
    ("G35", "notice-sent", "Corner notice: bug report sent", "feedback_send with no form open, the mock relay answers 200"),
    ("G36", "notice-failed", "Corner notice: bug report not sent",
     "feedback_send with no form open, the mock relay answers 500"),
    ("G37", "notice-desync-32bit", "The desync corner notice on a 32-bit frame",
     "HQX filter, geoscape, report_notice kind world, outcome sent, repaired"),
    ("G38", "captured-base-8bit", "A captured screenshot file exactly as it is attached (the base screen of G28)",
     "a copy of the draft's PNG file"),
    ("G39", "pause-base-640x400", "Pause menu at a 640x400 base resolution", "geoscapeScale 2X, window 1280x800"),
    ("G40", "form-base-640x400", "Bug form at a 640x400 base resolution with a description, a contact and one "
     "screenshot taken in screenshot mode", "geoscapeScale 2X, window 1280x800"),
    ("G41", "form-32bit-thumbnails", "Bug form with 3 screenshots taken from a 32-bit frame (24-bit PNGs as thumbnails)",
     "HQX filter; the captures of G31, G32 and G34"),
]
SHOT = {s[0]: s for s in SHOTS}


class Gallery:
    def __init__(self, outdir):
        self.outdir = outdir
        self.done = {}  # id -> (file name or None, note)

    def path(self, gid):
        return os.path.join(self.outdir, "%s-%s.png" % (gid, SHOT[gid][1]))

    def shot(self, g, gid, note=""):
        p = self.path(gid)
        must(g, {"cmd": "screenshot", "path": p})
        if not os.path.isfile(p):
            raise Stop("no file written at %s" % p)
        self.done[gid] = (os.path.basename(p), note)
        print("SHOT %s %s %s" % (gid, os.path.basename(p), note), flush=True)

    def copy(self, gid, src, note=""):
        shutil.copyfile(src, self.path(gid))
        self.done[gid] = (os.path.basename(self.path(gid)), note)
        print("SHOT %s %s (copy of %s) %s" % (gid, os.path.basename(self.path(gid)), src, note), flush=True)

    def miss(self, gids, why):
        for gid in gids:
            if gid not in self.done:
                self.done[gid] = (None, why)
                print("NOT SHOT %s: %s" % (gid, why), flush=True)

    def index(self, header):
        lines = ["# Bug report and feature request screens", ""] + header + [""]
        for gid, name, what, how in SHOTS:
            f, note = self.done.get(gid, (None, "not reached"))
            if f:
                lines.append("%s - %s - %s%s" % (gid, what, how, (" (%s)" % note) if note else ""))
            else:
                lines.append("%s - %s - NOT SHOT: %s" % (gid, what, note))
        with open(os.path.join(self.outdir, "INDEX.md"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")


def step(gal, gids, fn, g):
    """run one staging step; a step that stops marks its shots not taken and prints the stack it stopped on"""
    try:
        fn()
    except STOPS as e:
        print("CAPTURE %s: %s" % ("/".join(gids), js({"stop": short(e, 400), "stack": tcr.stack(g)})), flush=True)
        gal.miss(gids, "staging stopped: %s" % short(e, 300))
    except Exception as e:  # noqa: BLE001 - the gallery goes on with the next step
        print("CAPTURE %s: %s" % ("/".join(gids), js({"error": short(e, 400), "stack": tcr.stack(g)})), flush=True)
        gal.miss(gids, "error: %s" % short(e, 300))


# ---- probes and input ------------------------------------------------------------------------------------------------

def shots(g, kind="bug"):
    return q(g, {"cmd": "feedback_state", "kind": kind}).get("shots") or []


def off_point(s):
    """a point on the form's title, over no control (logical, the form's own offset included)"""
    r = (s.get("form") or {}).get("description", {}).get("rect") or {"x": 8, "y": 34}
    return r["x"] + 152, r["y"] - 18


def form_of(g, kind):
    s = tprf.ffs(g)
    f = s.get("form") or {}
    return s if s.get("top") and f.get("inited") and f.get("kind") == kind else None


def wait_kind_form(g, kind, what=None):
    wait(what or "the %s form on top" % kind, lambda: form_of(g, kind))
    return form_of(g, kind)


def mouse_off(g, kind="bug"):
    s = wait_kind_form(g, kind)
    tprf.move_to(g, s, *off_point(s))
    time.sleep(SETTLE)
    return tprf.ffs(g)


def expect_form(g, what, check, timeout=5.0):
    return tprf.expect(g, what, lambda s: bool(s.get("form")) and check(s["form"]), timeout)


def pause_ready(g):
    def ready():
        ws = q(g, {"cmd": "list_widgets"}).get("widgets", [])
        return tps.top(g) == PAUSE and any(w.get("text") == BUG and w.get("visible") and not w.get("hidden") for w in ws)
    wait("the pause menu with REPORT BUG shown", ready)
    time.sleep(SETTLE)


def to_geo(g):
    tprf.close_forms(g)
    tps.escape_to(g, GEO)


def open_click(caption):
    def f(g):
        must(g, {"cmd": "click_widget", "match": caption})
        wait("a screen from %s" % caption, lambda: tps.top(g) not in (GEO, None))
    return f


def open_hook(screen):
    def f(g):
        must(g, {"cmd": "open_screen", "screen": screen})
        wait("the %s screen" % screen, lambda: tps.top(g) not in (GEO, None))
    return f


def open_options(g):
    tps.geo_pause(g)
    tps.pause_click(g, GAME_OPTS)
    wait("an options screen", lambda: (tps.top(g) or "").startswith("Options"))


def capture(gal, g, k, opener=None, gid=None):
    """from the bug form on top: ADD SCREENSHOT, back to the geoscape and through opener when one is given, shoot gid in
    the mode, press the screenshot key, and wait for the form back with one more screenshot -> that screenshot"""
    n = len(shots(g))
    tps.click_add(g)
    wait("the form closed", lambda: FORM not in tps.stack(g))
    wait("screenshot mode", lambda: tps.mode(g).get("active") is True)
    if opener:
        tps.escape_to(g, GEO)
        opener(g)
    time.sleep(POPUP)
    if gid:
        gal.shot(g, gid, "under the mode: %s" % tps.top(g))
    tps.key(g, k)
    tps.wait_form(g, "the form back after the screenshot key")
    wait("screenshot %d added" % (n + 1), lambda: len(shots(g)) == n + 1)
    return shots(g)[-1]


class Clipboard:
    """the Windows clipboard holds `text` inside the with block; its old text is put back after (kept only in the
    PowerShell process's memory)"""
    SCRIPT = ("$old = Get-Clipboard -Raw; Set-Clipboard -Value $env:OXC_GALLERY_CLIP; [Console]::Out.WriteLine('set'); "
              "[Console]::Out.Flush(); [void][Console]::In.ReadLine(); if ($old -ne $null) { Set-Clipboard -Value $old }")

    def __init__(self, text):
        self.text = text

    def __enter__(self):
        env = dict(os.environ, OXC_GALLERY_CLIP=self.text)
        self.p = subprocess.Popen(["powershell", "-NoProfile", "-NonInteractive", "-Command", self.SCRIPT],
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env, text=True)
        line = self.p.stdout.readline().strip()
        if line != "set":
            raise Stop("the clipboard was not set (PowerShell said %r)" % line)
        return self

    def __exit__(self, *exc):
        try:
            self.p.stdin.write("\n")
            self.p.stdin.flush()
            self.p.wait(timeout=20)
        except Exception as e:  # noqa: BLE001
            print("clipboard restore: %s" % short(e, 200), flush=True)
            self.p.kill()


# ---- boot A: 8-bit, main menu then the geoscape ----------------------------------------------------------------------

def a_menu(gal, c):
    g = c["g"]
    for gid, kind in (("G07", "bug"), ("G08", "feature")):
        tprf.open_form(g, kind)
        s = mouse_off(g, kind)
        if s.get("save") is not False or s["states"][-2:] != [MENU, FORM]:
            raise Stop("want the form over the main menu with no game: %s save %s" % (s["states"], s.get("save")))
        gal.shot(g, gid, "palette %s" % s["form"].get("paletteSource"))
        tprf.close_form(g)


def a_pause(gal, c):
    g = c["g"]
    tps.geo_pause(g)
    pause_ready(g)
    gal.shot(g, "G01")
    tps.pause_click(g, BUG)
    s = mouse_off(g)
    if s["form"]["description"]["text"] or s["form"]["filled"]:
        raise Stop("the bug draft is not empty: %s" % js(s["form"]["description"])[:200])
    gal.shot(g, "G03", "stack %s" % s["states"])
    tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
    expect_form(g, "the describe-it-first line", lambda f: f.get("status") == T["NEED_DESCRIPTION_BUG"])
    time.sleep(SETTLE)
    gal.shot(g, "G20")
    tprf.key(g, tprf.K_ESCAPE, 27)
    tps.pause_click(g, FEATURE)
    wait_kind_form(g, "feature")
    mouse_off(g, "feature")
    gal.shot(g, "G04")
    tprf.key(g, tprf.K_ESCAPE, 27)
    tps.pause_click(g, CANCEL)
    wait("the geoscape", lambda: tps.top(g) == GEO)


def a_nokey(gal, c):
    g = c["g"]
    must(g, {"cmd": "set_option", "name": "keyScreenshot", "value": 0})
    try:
        tprf.open_form(g, "bug")
        tps.click_add(g)
        expect_form(g, "the no-key line", lambda f: f.get("status") == T["NOKEY"])
        time.sleep(SETTLE)
        gal.shot(g, "G26")
    finally:
        q(g, {"cmd": "set_option", "name": "keyScreenshot", "value": c["key"]})
    to_geo(g)


def three_captures(gal, c, ids):
    """the bug form from the pause menu with the description and contact, then a capture of the geoscape, a base and
    the options screen, each shot in the mode under ids[0..2] -> the three screenshots"""
    g, k = c["g"], c["key"]
    to_geo(g)
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": DESCRIPTION, "contact": CONTACT})
    tps.geo_pause(g)
    tps.pause_click(g, BUG)
    out = [capture(gal, g, k, None, ids[0])]
    out.append(capture(gal, g, k, open_click("BASES"), ids[1]))
    out.append(capture(gal, g, k, open_options, ids[2]))
    return out


def a_three(gal, c):
    g = c["g"]
    got = three_captures(gal, c, ("G27", "G28", "G30"))
    s = mouse_off(g)
    f = s["form"]
    if f["description"]["text"] != DESCRIPTION or f["contact"]["text"] != CONTACT or f["filled"] != 3:
        raise Stop("the form: %s" % js({k: f.get(k) for k in ("filled", "shotsText")})[:200])
    gal.shot(g, "G09", "screens %s" % [x.get("screen") for x in got])
    st = q(g, {"cmd": "feedback_state", "kind": "bug"})
    base = st["shots"][1]
    gal.copy("G38", os.path.join(st["folder"], base["file"]), "%dx%d, depth %s, %d bytes, screen %s"
             % (base["width"], base["height"], base["depth"], base["bytes"], base["screen"]))


def a_hints(gal, c):
    g = c["g"]
    s = form_of(g, "bug") or tprf.open_form(g, "bug")
    f = s["form"]
    if not f["filled"]:
        raise Stop("no thumbnail on the form")
    off = off_point(s)
    for gid, target, want in (("G14", None, T["HINT_DESCRIPTION"]), ("G15", f["contact"]["rect"], T["HINT_CONTACT"]),
                              ("G16", f["buttons"]["add"]["rect"], T["HINT_ADD_SCREENSHOT"]),
                              ("G17", f["buttons"]["send"]["rect"], T["HINT_SEND"]),
                              ("G18", f["buttons"]["clear"]["rect"], T["HINT_CLEAR"]),
                              ("G19", f["slots"][0]["rect"], T["HINT_THUMBNAIL"])):
        tprf.move_to(g, s, *off)
        time.sleep(0.1)
        if target:
            tprf.move_over(g, s, target)
        expect_form(g, "the hint %r" % want, lambda f, want=want: f.get("hint") == want, 3.0)
        time.sleep(SETTLE)
        gal.shot(g, gid)
    tprf.move_to(g, s, *off)


def a_clear(gal, c):
    g = c["g"]
    s = form_of(g, "bug") or tprf.open_form(g, "bug")
    tprf.click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
    sq = tprf.expect(g, "the CLEAR question ready", lambda s: (s.get("question") or {}).get("open")
                     and (s.get("question") or {}).get("ready"))
    time.sleep(SETTLE)
    gal.shot(g, "G13")
    tprf.click_rect(g, sq, sq["question"]["no"]["rect"])
    tprf.expect(g, "the form back", lambda s: s.get("top") and not (s.get("question") or {}).get("open"))


def a_ten(gal, c):
    g, k = c["g"], c["key"]
    wait_kind_form(g, "bug")
    for opener in (open_click("GRAPHS"), open_click("UFOP"), open_click("INTERCEPT"), open_hook("soldiers"),
                   open_hook("research"), open_hook("stores"), open_hook("purchase")):
        if len(shots(g)) >= 10:
            break
        capture(gal, g, k, opener)
    s = mouse_off(g)
    if s["form"]["filled"] != 10:
        raise Stop("%d thumbnails" % s["form"]["filled"])
    gal.shot(g, "G10", "screens %s" % [x.get("screen") for x in shots(g)])
    tprf.click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
    expect_form(g, "the full line", lambda f: f.get("status") == T["FULL"])
    time.sleep(SETTLE)
    gal.shot(g, "G25")


def a_too_large(gal, c):
    g, k = c["g"], c["key"]
    s = wait_kind_form(g, "bug")
    tprf.click_rect(g, s, s["form"]["slots"][9]["rect"])
    expect_form(g, "9 thumbnails", lambda f: f.get("filled") == 9)
    st = q(g, {"cmd": "feedback_state", "kind": "bug"})
    must(g, {"cmd": "feedback_image_limit", "bytes": st["imageBytes"] + 1})
    try:
        tps.click_add(g)
        wait("screenshot mode", lambda: tps.mode(g).get("active") is True)
        tps.escape_to(g, GEO)
        time.sleep(SETTLE)
        tps.key(g, k)
        tps.wait_form(g, "the form back after the screenshot key")
        expect_form(g, "the too-large line", lambda f: f.get("status") == T["TOO_LARGE"])
        s = mouse_off(g)
        gal.shot(g, "G24", "thumbnails %d" % s["form"]["filled"])
    finally:
        q(g, {"cmd": "feedback_image_limit", "bytes": 0})


def a_send(gal, c):
    g, relay = c["g"], c["relay"]
    s = wait_kind_form(g, "bug")
    relay.status, relay.delay = 200, 5.0
    try:
        n0 = relay.count()
        tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        if len(relay.wait(n0 + 1, timeout=20)) < n0 + 1:
            raise Stop("no request at the mock relay")
        expect_form(g, "Sending... and read-only", lambda f: f.get("status") == T["SENDING"] and f.get("readOnly"))
        time.sleep(SETTLE)
        gal.shot(g, "G21")
        expect_form(g, "the sent line", lambda f: f.get("status") == T["SENT"], 20.0)
        time.sleep(SETTLE)
        gal.shot(g, "G22")
    finally:
        relay.delay = 0


def a_failed(gal, c):
    g, relay = c["g"], c["relay"]
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": FAIL_DESCRIPTION, "contact": CONTACT})
    s = expect_form(g, "the new description in the box", lambda f: f["description"]["text"] == FAIL_DESCRIPTION)
    relay.status = 500
    try:
        tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        expect_form(g, "the failed line", lambda f: f.get("status") == T["FAILED_500"], 20.0)
        time.sleep(SETTLE)
        gal.shot(g, "G23")
    finally:
        relay.status = 200


def a_long(gal, c):
    g = c["g"]
    tprf.close_forms(g)
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": LONG_DESCRIPTION, "contact": CONTACT})
    s = tprf.open_form(g, "bug")
    b = s["form"]["description"]
    if not (b["lineCount"] > b["visibleLines"] and b["firstLine"] > WHEEL_LINES):
        raise Stop("the box is not scrolled to its end: %s" % js(b)[:300])
    r = b["rect"]
    x, y = tprf.window_xy(s, r["x"] + r["w"] / 2.0, r["y"] + r["h"] / 2.0)
    must(g, {"cmd": "inject_input", "kind": "click", "x": x, "y": y, "button": "wheelup"})
    s = expect_form(g, "one wheel step up", lambda f: f["description"]["firstLine"] == b["firstLine"] - WHEEL_LINES)
    b2 = s["form"]["description"]
    s = mouse_off(g)
    gal.shot(g, "G11", "lines %d, view %d-%d" % (b2["lineCount"], b2["firstLine"] + 1, b2["firstLine"] + b2["visibleLines"]))


def a_paste(gal, c):
    g = c["g"]
    tprf.close_forms(g)
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": "", "contact": ""})
    tprf.open_form(g, "bug")
    with Clipboard(PASTE_TEXT):
        tps.key(g, K_V, mod="ctrl")
        expect_form(g, "the pasted text in the box", lambda f: f["description"]["text"] == PASTE_IN_BOX)
    mouse_off(g)
    gal.shot(g, "G12")


def a_notices(gal, c):
    g, relay = c["g"], c["relay"]
    to_geo(g)
    for gid, status, line in (("G35", 200, T["NOTICE_SENT_BUG"]), ("G36", 500, T["NOTICE_FAILED_BUG"])):
        q(g, {"cmd": "report_hide_notice"})
        must(g, {"cmd": "feedback_set", "kind": "bug", "description": NOTICE_DESCRIPTION, "contact": ""})
        relay.status = status
        try:
            must(g, {"cmd": "feedback_send", "kind": "bug"})
            wait("the notice %r" % line, lambda: tprf.notice(g).get("visible") is True
                 and tprf.notice(g).get("lines") == [line] and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0, 20)
        finally:
            relay.status = 200
        time.sleep(SETTLE)
        gal.shot(g, gid, "rect %s" % js(tprf.notice(g).get("rect")))
    q(g, {"cmd": "report_hide_notice"})


A_MENU = [(("G07", "G08"), a_menu)]
A_GEO = [(("G01", "G03", "G20", "G04"), a_pause), (("G26",), a_nokey),
         (("G27", "G28", "G30", "G09", "G38"), a_three), (("G14", "G15", "G16", "G17", "G18", "G19"), a_hints),
         (("G13",), a_clear), (("G10", "G25"), a_ten), (("G24",), a_too_large), (("G21", "G22"), a_send),
         (("G23",), a_failed), (("G11",), a_long), (("G12",), a_paste), (("G35", "G36"), a_notices)]


def ids_of(steps):
    return [i for ids, _fn in steps for i in ids]


def solo(gal, rcs, name, ids, options=None, relay=None):
    """boot one solo instance to the main menu -> (g, d), or None with every id in ids marked not shot"""
    d = make_user_dir(name, options=options)
    g = tprs.spawn(name.replace("_", "-"), d, relay.url if relay else None)
    if tprs.boot_menu(g, d):
        return g, d
    tprs.shut(g, rcs)
    gal.miss(ids, "the main menu not reached (see the CAPTURE line)")
    return None


def run_steps(gal, g, c, steps):
    for ids, fn in steps:
        step(gal, ids, lambda fn=fn: fn(gal, c), g)


def boot_a(gal, rcs, relay):
    b = solo(gal, rcs, "player_report_gallery_geo", ids_of(A_MENU + A_GEO), relay=relay)
    if not b:
        return
    g, d = b
    try:
        c = {"g": g, "d": d, "relay": relay, "key": read_key(d, "keyScreenshot")}
        run_steps(gal, g, c, A_MENU)
        tprf.close_forms(g)
        if tprs.to_geoscape(g):
            run_steps(gal, g, c, A_GEO)
        else:
            gal.miss(ids_of(A_GEO), "the geoscape not reached (see the CAPTURE line)")
    finally:
        tprs.shut(g, rcs)


# ---- boots B and D: a solo battle ------------------------------------------------------------------------------------

def battle_steps(gal, g, d, ids):
    """ids: the pause menu, the empty bug form, the empty feature form, the mode (None skips a shot)"""
    def run():
        tps.key(g, read_key(d, "keyBattleOptions"))
        wait("the battle pause menu", lambda: tps.top(g) == PAUSE)
        pause_ready(g)
        if ids[0]:
            gal.shot(g, ids[0])
        if ids[1]:
            tps.pause_click(g, BUG)
            s = mouse_off(g)
            gal.shot(g, ids[1], "palette %s" % s["form"].get("paletteSource"))
            tprf.key(g, tprf.K_ESCAPE, 27)
        if ids[2]:
            tps.pause_click(g, FEATURE)
            wait_kind_form(g, "feature")
            s = mouse_off(g, "feature")
            gal.shot(g, ids[2], "palette %s" % s["form"].get("paletteSource"))
            tprf.key(g, tprf.K_ESCAPE, 27)
        tps.pause_click(g, BUG)
        tps.click_add(g)
        wait("the form closed", lambda: FORM not in tps.stack(g))
        wait("screenshot mode over the battle", lambda: tps.mode(g).get("active") is True and tps.top(g) == BATTLE)
        time.sleep(POPUP)
        gal.shot(g, ids[3], "frame %s" % js(q(g, {"cmd": "feedback_state", "kind": "bug"}).get("frame")))
    step(gal, [i for i in ids if i], run, g)


def boot_battle(gal, rcs, name, ids, options=None):
    b = solo(gal, rcs, name, [i for i in ids if i], options=options)
    if not b:
        return
    g, d = b
    try:
        if tps.boot_battle(g, d):
            battle_steps(gal, g, d, ids)
        else:
            gal.miss([i for i in ids if i], "the battle not reached (see the CAPTURE line)")
    finally:
        tprs.shut(g, rcs)


# ---- boot C: 32-bit geoscape -----------------------------------------------------------------------------------------

def c_three(gal, c):
    g = c["g"]
    frame = q(g, {"cmd": "feedback_state", "kind": "bug"}).get("frame") or {}
    if frame.get("bpp") != 32:
        raise Stop("the frame is not 32-bit: %s" % frame)
    got = three_captures(gal, c, ("G31", "G32", "G34"))
    mouse_off(g)
    gal.shot(g, "G41", "depths %s" % [x.get("depth") for x in got])


def c_desync(gal, c):
    g = c["g"]
    to_geo(g)
    must(g, {"cmd": "report_notice", "kind": "world", "outcome": "sent", "repaired": True})
    wait("the desync notice drawn", lambda: tprf.notice(g).get("visible") is True
         and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0)
    time.sleep(SETTLE)
    gal.shot(g, "G37", "lines %s" % tprf.notice(g).get("lines"))
    q(g, {"cmd": "report_hide_notice"})


C_GEO = [(("G31", "G32", "G34", "G41"), c_three), (("G37",), c_desync)]


def boot_c(gal, rcs):
    b = solo(gal, rcs, "player_report_gallery_hqx", ids_of(C_GEO), options={"useHQXFilter": True})
    if not b:
        return
    g, d = b
    try:
        c = {"g": g, "d": d, "key": read_key(d, "keyScreenshot")}
        if tprs.to_geoscape(g):
            run_steps(gal, g, c, C_GEO)
        else:
            gal.miss(ids_of(C_GEO), "the geoscape not reached (see the CAPTURE line)")
    finally:
        tprs.shut(g, rcs)


# ---- boot E: a 640x400 base ------------------------------------------------------------------------------------------

def e_large(gal, c):
    g = c["g"]
    s = tprf.ffs(g)
    frame = q(g, {"cmd": "feedback_state", "kind": "bug"}).get("frame") or {}
    if frame.get("w") != 640 or frame.get("h") != 400:
        raise Stop("the base is not 640x400: frame %s, screen %s" % (frame, s.get("screen")))
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": DESCRIPTION, "contact": CONTACT})
    tps.geo_pause(g)
    pause_ready(g)
    gal.shot(g, "G39", "frame %s, scale %s" % (js(frame), s.get("screen", {}).get("xScale")))
    tps.pause_click(g, BUG)
    got = capture(gal, g, c["key"])
    mouse_off(g)
    gal.shot(g, "G40", "screenshot %dx%d" % (got["width"], got["height"]))


def boot_e(gal, rcs):
    ids = ["G39", "G40"]
    b = solo(gal, rcs, "player_report_gallery_large", ids,
             options={"displayWidth": 1280, "displayHeight": 800, "geoscapeScale": 2})
    if not b:
        return
    g, d = b
    try:
        c = {"g": g, "d": d, "key": read_key(d, "keyScreenshot")}
        if tprs.to_geoscape(g):
            step(gal, ids, lambda: e_large(gal, c), g)
        else:
            gal.miss(ids, "the geoscape not reached (see the CAPTURE line)")
    finally:
        tprs.shut(g, rcs)


# ---- main ------------------------------------------------------------------------------------------------------------

def main(outdir):
    os.makedirs(outdir, exist_ok=True)
    t0, crash0, rcs, gal = time.time(), tcr.crash_names(), {}, Gallery(outdir)
    print("[scenario_player_report_shots] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE,
                                                                      harness.cpu_load()), flush=True)
    with MockRelay() as relay:
        boot_a(gal, rcs, relay)
    boot_battle(gal, rcs, "player_report_gallery_battle", ("G02", "G05", "G06", "G29"))
    boot_c(gal, rcs)
    boot_battle(gal, rcs, "player_report_gallery_battle_hqx", (None, None, None, "G33"), options={"useHQXFilter": True})
    boot_e(gal, rcs)
    new = sorted(tcr.crash_names() - crash0)
    try:
        sha = subprocess.run(["git", "-C", os.path.dirname(os.path.abspath(__file__)), "rev-parse", "--short", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
    except OSError:
        sha = "?"
    gal.index(["Taken %s at commit %s with %s. Window 640x400 (base 320x200) unless a line says otherwise." % (
        time.strftime("%Y-%m-%d %H:%M"), sha, harness.EXE),
        "Boot exit codes %s; new crash files %s." % (rcs, new or "none")])
    missing = [gid for gid, *_ in SHOTS if not gal.done.get(gid, (None,))[0]]
    print("\nscenario_player_report_shots: %d/%d shots (not shot: %s), new crash files %s, exit codes %s, %.0f s"
          % (len(SHOTS) - len(missing), len(SHOTS), missing, new, rcs, time.time() - t0), flush=True)
    return 1 if missing or new else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
