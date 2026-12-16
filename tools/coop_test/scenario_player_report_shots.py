"""Screenshot every screen of the bug report and feature request form for visual review (not a test).

Each shot is a window screenshot saved as <outdir>/Hnn-<name>.png, or a copy of a captured screenshot file; <outdir>/
INDEX.md gets one line per shot (what it shows, how it was staged). Every screenshot attached to a form here was
captured in screenshot mode (ADD SCREENSHOT, go to the screen, the screenshot key), not written by the script. Sends go
to report_relay_mock.MockRelay only.
Six boots:
  A  8-bit frame: the main menu (empty forms with no game loaded), then a solo campaign's geoscape: the empty forms and
     the message dialogs (no description, no screenshot key), screenshot mode over the geoscape (also with the mouse
     over the reminder), a base and the options screen, the form with 1, 3 and 10 screenshots, the preview after an
     arrow click and under the mouse (the delete strip), every hint, the CLEAR question, the full and too-large
     dialogs, a send (Preparing..., Sending..., the thanks), a failed send, a feature request's thanks, a long scrolled
     description, a clipboard paste (the Windows clipboard is set for the paste and its old text put back), the corner
     notices, and a captured file that holds a corner notice and the mouse cursor
  B  8-bit frame, a solo battle: the empty forms in the battle palette, screenshot mode
  C  the HQX filter (a 32-bit frame), a solo campaign: screenshot mode over the geoscape, a base and the options
     screen, the form with those screenshots, the desync corner notice
  D  the HQX filter, a solo battle: screenshot mode
  E  a 640x400 base resolution (geoscapeScale 2X, window 1280x800): the form
  F  a co-op battle, host and client: the client in screenshot mode while the host's chat line shows, and its capture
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
from png_helper import read_png  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402
from test_inventory_held import read_key  # noqa: E402

GEO, PAUSE, FORM, MENU, BATTLE = "GeoscapeState", "PauseState", "FeedbackState", "MainMenuState", "BattlescapeState"
BUG, FEATURE, CANCEL, GAME_OPTS = "REPORT BUG", "REQUEST FEATURE", "CANCEL", "GAME OPTIONS"
K_V, K_RETURN, WHEEL_LINES = 118, 13, 3
SETTLE, POPUP = 0.4, 0.8  # a redraw after a change; a popup window's opening animation
AWAY = tps.AWAY  # the mouse in screenshot mode: on the left of the screen, clear of the reminder and the corner notice
ON_GLOBE = (120, 120)  # the mouse on the geoscape's globe, where a capture shows it
FRAMES = 60  # window shots taken one after another after SEND, to find the one frame that shows Preparing...
T = dict(tprf.T, NEED_DESCRIPTION_BUG="Describe the bug first.", NOTICE_FAILED_BUG=tprs.N_FAILED_BUG)
DESCRIPTION = ("After loading my autosave the craft list at my base shows the Skyranger twice.\n"
               "I had sent it to a crash site and called it back just before the save.\n"
               "The second Skyranger cannot be selected or sent anywhere.\n"
               "Expected one Skyranger. It happens every time I load that save.")
CONTACT = "skyranger_pilot"
FAIL_DESCRIPTION = "The interceptor's fuel bar stays empty after refuelling."
FEATURE_DESCRIPTION = "Let me rename a craft from the base's craft list."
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
    ("H01", "form-bug-empty-menu", "Bug form, empty, over the main menu with no game loaded",
     "feedback_open at the main menu (a click on a feedback corner notice opens it there in play)"),
    ("H02", "form-feature-empty-menu", "Feature form, empty, over the main menu with no game loaded",
     "feedback_open at the main menu"),
    ("H03", "form-bug-empty-geoscape", "Bug form, empty, over the geoscape: the preview with no screenshot (0/10, an "
     "empty frame, no arrows, no number)", "the pause menu's REPORT BUG on an empty draft, the mouse over the title"),
    ("H04", "form-feature-empty-geoscape", "Feature form, empty, over the geoscape, with the feature form's "
     "description hint", "the pause menu's REQUEST FEATURE, the mouse over the title"),
    ("H05", "dialog-blank-bug", "Message dialog: SEND on the empty bug form", "SEND on the form of H03"),
    ("H06", "dialog-blank-feature", "Message dialog: SEND on the empty feature form", "SEND on the form of H04"),
    ("H07", "dialog-no-screenshot-key", "Message dialog: ADD SCREENSHOT with no screenshot key bound",
     "set_option keyScreenshot 0, ADD SCREENSHOT on the empty bug form"),
    ("H08", "mode-geoscape-8bit", "Screenshot mode over the geoscape, 8-bit frame",
     "the bug form from the pause menu with a description and a contact (feedback_set), ADD SCREENSHOT, the mouse on "
     "the left of the screen"),
    ("H09", "mode-mouse-over-reminder", "Screenshot mode over the geoscape with the mouse over the reminder: the "
     "reminder not drawn, the red frame still drawn", "as H08, the mouse moved to the middle of the reminder's "
     "rectangle (feedback_state mode.reminder)"),
    ("H10", "form-bug-1-shot", "Bug form with a description, a contact and 1 screenshot: no arrows, number 1",
     "the screenshot key in the mode of H08, the mouse over the title"),
    ("H11", "mode-base-8bit", "Screenshot mode over a base screen, 8-bit frame",
     "ADD SCREENSHOT, the geoscape's BASES button"),
    ("H12", "mode-options-8bit", "Screenshot mode over the options screen, 8-bit frame",
     "ADD SCREENSHOT, the geoscape's OPTIONS, GAME OPTIONS"),
    ("H13", "form-bug-3-shots", "Bug form with 3 screenshots (geoscape, base, options screen): both arrows, number 3, "
     "the newest shown", "the screenshot key in the modes of H11 and H12, the mouse over the title"),
    ("H14", "form-bug-shot-2-of-3", "The same form after a click on the left arrow: screenshot 2 (the base screen)",
     "a click on the left arrow, the mouse over the title"),
    ("H15", "preview-delete-strip", "The mouse over the preview: the delete strip over screenshot 2",
     "the mouse moved to the middle of the preview"),
    ("H16", "captured-base-8bit", "A captured screenshot file exactly as it is attached (the base screen of H11)",
     "a copy of the draft's PNG file"),
    ("H17", "hint-description", "Hint line for the description box (focused, the mouse over no control)",
     "the 3-screenshot bug form, the mouse over the title"),
    ("H18", "hint-contact", "Hint line for the contact box", "the mouse over the contact box"),
    ("H19", "hint-add-screenshot", "Hint line for ADD SCREENSHOT (names both keys)", "the mouse over ADD SCREENSHOT"),
    ("H20", "hint-send", "Hint line for SEND", "the mouse over SEND"),
    ("H21", "hint-clear", "Hint line for CLEAR", "the mouse over CLEAR"),
    ("H22", "clear-question", "The CLEAR question over the form", "CLEAR on the 3-screenshot bug form"),
    ("H23", "form-bug-10-shots", "The same bug form with 10 screenshots taken in screenshot mode",
     "7 more captures: graphs, Ufopaedia, intercept window, soldiers, research, stores, purchase"),
    ("H24", "dialog-full", "Message dialog: ADD SCREENSHOT with 10 screenshots", "ADD SCREENSHOT on the form of H23"),
    ("H25", "dialog-too-large", "Message dialog over the reopened form: the screenshots too large to send together",
     "a click on the preview (9 left), feedback_image_limit = their bytes + 1, ADD SCREENSHOT, the key on the geoscape"),
    ("H26", "dialog-preparing", "Send dialog: Preparing...",
     "SEND with 9 screenshots, a window shot on every frame after the click; the one with the dialog whole and a text "
     "other than Sending..."),
    ("H27", "dialog-sending", "Send dialog: Sending...", "the mock relay holds its answer 5 s"),
    ("H28", "dialog-thanks-bug", "Send dialog: the bug report's thanks", "the mock relay answers 200"),
    ("H29", "dialog-failed", "Send dialog: a failed send with its reason",
     "RETURN TO GAME, a new description by feedback_set, the bug form, SEND, the mock relay answers 500"),
    ("H30", "dialog-thanks-feature", "Send dialog: the feature request's thanks",
     "feedback_set on the feature draft, the feature form, SEND, the mock relay answers 200"),
    ("H31", "form-long-scrolled", "A long description scrolled inside the box: marks for more text above and below",
     "feedback_set of 18 lines, the form opened (caret at the end), one mouse-wheel step up over the box"),
    ("H32", "form-clipboard-paste", "Two lines pasted from the Windows clipboard into the empty description",
     "PowerShell Set-Clipboard with a two-line text (CR LF), Ctrl+V in the description"),
    ("H33", "notice-sent", "Corner notice: bug report sent", "feedback_send with no form open, the mock relay answers 200"),
    ("H34", "notice-failed", "Corner notice: bug report not sent",
     "feedback_send with no form open, the mock relay answers 500"),
    ("H35", "captured-notice-cursor", "A captured screenshot file with the desync corner notice and the mouse cursor in "
     "it", "the bug form over the geoscape, ADD SCREENSHOT, the mouse on the globe, report_notice kind world, outcome "
     "sent, repaired, the screenshot key; a copy of the draft's PNG file"),
    ("H36", "form-bug-empty-battle", "Bug form, empty, over a battle (battle palette)",
     "solo battle (seed 1), the battle pause menu's REPORT BUG, the mouse over the title"),
    ("H37", "form-feature-empty-battle", "Feature form, empty, over a battle (battle palette)",
     "the battle pause menu's REQUEST FEATURE, the mouse over the title"),
    ("H38", "mode-battle-8bit", "Screenshot mode over a battle, 8-bit frame",
     "the battle pause menu's REPORT BUG, ADD SCREENSHOT, the mouse on the left of the screen"),
    ("H39", "mode-geoscape-32bit", "Screenshot mode over the geoscape, 32-bit frame", "HQX filter; as H08"),
    ("H40", "mode-base-32bit", "Screenshot mode over a base screen, 32-bit frame", "HQX filter; as H11"),
    ("H41", "mode-options-32bit", "Screenshot mode over the options screen, 32-bit frame", "HQX filter; as H12"),
    ("H42", "form-32bit-previews", "Bug form with 3 screenshots taken from a 32-bit frame (24-bit PNGs in the preview)",
     "HQX filter; the captures of H39, H40 and H41, the mouse over the title"),
    ("H43", "notice-desync-32bit", "The desync corner notice on a 32-bit frame",
     "HQX filter, geoscape, report_notice kind world, outcome sent, repaired"),
    ("H44", "mode-battle-32bit", "Screenshot mode over a battle, 32-bit frame", "HQX filter; as H38"),
    ("H45", "form-base-640x400", "Bug form at a 640x400 base resolution with a description, a contact and one "
     "screenshot taken in screenshot mode", "geoscapeScale 2X, window 1280x800"),
    ("H46", "mode-coop-battle-chat", "Screenshot mode over the co-op client's battle while the host's chat line shows",
     "co-op skirmish battle, the client's battle pause menu, REPORT BUG, ADD SCREENSHOT; the host's chat key, hello, "
     "Enter"),
    ("H47", "captured-coop-chat", "A captured screenshot file with the mini chat line in it",
     "the client's screenshot key in the mode of H46; a copy of the client's PNG file"),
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


def reminder(g):
    return tps.mode(g).get("reminder") or {}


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


def preview_note(s):
    v = tprf.shown(s)
    return "count %s, number %s, arrows %s" % (v["count"], v["number"], v["arrows"])


def dialog_shot(gal, g, gid, text, timeout=5.0):
    """wait for the form's dialog with @a text, its button shown, then shoot it -> the probe"""
    s = tprf.wait_dialog(g, "the dialog %r" % text, lambda d: d.get("text") == text, timeout)
    time.sleep(SETTLE)
    d = tprf.dlg(s)
    gal.shot(g, gid, "%s dialog, window %s, button %r" % (d.get("type"), js(d.get("window")),
                                                           (d.get("button") or {}).get("text")))
    return s


def dialog_ok(g, s):
    """OK on a message dialog: the form on top again"""
    tprf.click_dialog_button(g, s)
    tprf.expect(g, "the form on top again", lambda s: s.get("top") and not tprf.dlg(s).get("open"))


def return_to_game(g, s):
    """RETURN TO GAME on a send dialog: the dialog and the form closed"""
    tprf.click_dialog_button(g, s)
    wait("the dialog and the form closed", lambda: not tprf.ffs(g).get("open") and not tprf.dlg(tprf.ffs(g)).get("open"))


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


def enter_mode(g):
    tps.click_add(g)
    wait("the form closed", lambda: FORM not in tps.stack(g))
    wait("screenshot mode", lambda: tps.mode(g).get("active") is True)


def capture(gal, g, k, opener=None, gid=None, over_gid=None):
    """from the bug form on top: ADD SCREENSHOT, back to the geoscape and through opener when one is given, the mouse on
    the left of the screen, shoot gid in the mode (and over_gid with the mouse over the reminder), press the screenshot
    key, and wait for the form back with one more screenshot -> that screenshot"""
    n = len(shots(g))
    enter_mode(g)
    if opener:
        tps.escape_to(g, GEO)
        opener(g)
    tps.mouse_to(g, *AWAY)
    time.sleep(POPUP)
    if gid:
        wait("the reminder drawn", lambda: reminder(g).get("shown") is True)
        gal.shot(g, gid, "under the mode: %s, frame %s" % (tps.top(g), js(tps.fs(g).get("frame"))))
    if over_gid:
        r = reminder(g).get("rect") or {}
        tps.mouse_to(g, r["x"] + r["w"] / 2.0, r["y"] + r["h"] / 2.0)
        wait("the reminder hidden under the mouse", lambda: reminder(g).get("shown") is False)
        time.sleep(SETTLE)
        gal.shot(g, over_gid, "reminder rect %s, shown %s" % (js(r), reminder(g).get("shown")))
        tps.mouse_to(g, *AWAY)
        wait("the reminder drawn again", lambda: reminder(g).get("shown") is True)
    tps.key(g, k)
    tps.wait_form(g, "the form back after the screenshot key")
    wait("screenshot %d added" % (n + 1), lambda: len(shots(g)) == n + 1)
    return shots(g)[-1]


def region_sig(path, s, rect, every=2):
    """the window shot's pixels inside the logical @a rect, every second one"""
    with open(path, "rb") as f:
        w, h, _d, px = read_png(f.read())
    x0, y0 = tprf.window_xy(s, rect["x"], rect["y"])
    x1, y1 = tprf.window_xy(s, rect["x"] + rect["w"], rect["y"] + rect["h"])
    return tuple(px(x, y) for y in range(max(0, y0), min(h, y1), every) for x in range(max(0, x0), min(w, x1), every))


def preparing_frame(frames, ref, s):
    """the window shot among @a frames that shows the send dialog whole (its button drawn as in @a ref, the Sending...
    shot) with another text -> (path, note) or (None, why)"""
    d = tprf.dlg(s)
    text_rect = (d.get("textInfo") or {}).get("rect") or d["window"]
    btn = d["button"]["rect"]
    ref_btn, ref_txt = region_sig(ref, s, btn), region_sig(ref, s, text_rect)
    seen = []
    for i, p in enumerate(frames):
        same_btn, same_txt = region_sig(p, s, btn) == ref_btn, region_sig(p, s, text_rect) == ref_txt
        seen.append("b" if same_btn and not same_txt else ("s" if same_btn else "-"))
    hits = [i for i, c in enumerate(seen) if c == "b"]
    note = "frames after the click: %s (- no whole dialog, b another text, s Sending...)" % "".join(seen)
    if not hits:
        return None, "no window shot showed it: %s" % note
    return frames[hits[-1]], "frame %d of %d; %s" % (hits[-1] + 1, len(frames), note)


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
    for gid, kind in (("H01", "bug"), ("H02", "feature")):
        tprf.open_form(g, kind)
        s = mouse_off(g, kind)
        if s.get("save") is not False or s["states"][-2:] != [MENU, FORM]:
            raise Stop("want the form over the main menu with no game: %s save %s" % (s["states"], s.get("save")))
        gal.shot(g, gid, "palette %s" % s["form"].get("paletteSource"))
        tprf.close_form(g)


def a_empty(gal, c):
    g = c["g"]
    tps.geo_pause(g)
    pause_ready(g)
    tps.pause_click(g, BUG)
    s = mouse_off(g)
    f = s["form"]
    if f["description"]["text"] or tprf.count_text(s) != T["COUNT"] % 0:
        raise Stop("the bug draft is not empty: %s" % js({"text": f["description"]["text"], "count": tprf.count_text(s)}))
    gal.shot(g, "H03", "stack %s, %s" % (s["states"], preview_note(s)))
    tprf.click_rect(g, s, f["buttons"]["send"]["rect"])
    dialog_ok(g, dialog_shot(gal, g, "H05", T["NEED_DESCRIPTION_BUG"]))
    tprf.key(g, tprf.K_ESCAPE, 27)
    tps.pause_click(g, FEATURE)
    s = mouse_off(g, "feature")
    gal.shot(g, "H04", "hint %r" % s["form"].get("hint"))
    tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
    dialog_ok(g, dialog_shot(gal, g, "H06", T["NEED_DESCRIPTION_FEATURE"]))
    tprf.key(g, tprf.K_ESCAPE, 27)
    tps.pause_click(g, CANCEL)
    wait("the geoscape", lambda: tps.top(g) == GEO)


def a_nokey(gal, c):
    g = c["g"]
    must(g, {"cmd": "set_option", "name": "keyScreenshot", "value": 0})
    try:
        s = tprf.open_form(g, "bug")
        tprf.move_to(g, s, *off_point(s))
        tprf.click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
        dialog_ok(g, dialog_shot(gal, g, "H07", T["NOKEY"]))
    finally:
        q(g, {"cmd": "set_option", "name": "keyScreenshot", "value": c["key"]})
    to_geo(g)


def three_captures(gal, c, ids, one_gid=None, over_gid=None):
    """the bug form from the pause menu with the description and contact, then a capture of the geoscape, a base and
    the options screen, each shot in the mode under ids[0..2] (one_gid: the form after the first) -> the three
    screenshots"""
    g, k = c["g"], c["key"]
    to_geo(g)
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": DESCRIPTION, "contact": CONTACT})
    tps.geo_pause(g)
    tps.pause_click(g, BUG)
    out = [capture(gal, g, k, None, ids[0], over_gid)]
    if one_gid:
        s = mouse_off(g)
        gal.shot(g, one_gid, preview_note(s))
    out.append(capture(gal, g, k, open_click("BASES"), ids[1]))
    out.append(capture(gal, g, k, open_options, ids[2]))
    return out


def a_three(gal, c):
    g = c["g"]
    got = three_captures(gal, c, ("H08", "H11", "H12"), "H10", "H09")
    s = mouse_off(g)
    f = s["form"]
    if f["description"]["text"] != DESCRIPTION or f["contact"]["text"] != CONTACT or len(shots(g)) != 3:
        raise Stop("the form: %s" % js({"count": tprf.count_text(s), "text": f["description"]["text"][:40]}))
    gal.shot(g, "H13", "screens %s, %s" % ([x.get("screen") for x in got], preview_note(s)))
    time.sleep(0.25)
    tprf.click_rect(g, s, f["arrows"]["left"]["rect"])
    s = tprf.expect(g, "the left arrow to show 2", lambda s: tprf.preview(s).get("shown") == 2)
    time.sleep(SETTLE)
    gal.shot(g, "H14", preview_note(s))
    tprf.move_over(g, s, tprf.preview(s)["rect"])
    s = tprf.expect(g, "the strip over the preview", lambda s: (tprf.preview(s).get("strip") or {}).get("visible") is True)
    time.sleep(SETTLE)
    strip = tprf.preview(s).get("strip") or {}
    gal.shot(g, "H15", "strip %s %r, shown %s" % (js(strip.get("rect")), strip.get("text"), tprf.preview(s).get("shown")))
    tprf.move_to(g, s, *off_point(s))
    st = q(g, {"cmd": "feedback_state", "kind": "bug"})
    base = st["shots"][1]
    gal.copy("H16", os.path.join(st["folder"], base["file"]), "%dx%d, depth %s, %d bytes, screen %s"
             % (base["width"], base["height"], base["depth"], base["bytes"], base["screen"]))


def a_hints(gal, c):
    g = c["g"]
    s = form_of(g, "bug") or tprf.open_form(g, "bug")
    f = s["form"]
    off = off_point(s)
    for gid, target, want in (("H17", None, T["HINT_DESCRIPTION"]), ("H18", f["contact"]["rect"], T["HINT_CONTACT"]),
                              ("H19", f["buttons"]["add"]["rect"], T["HINT_ADD_SCREENSHOT"]),
                              ("H20", f["buttons"]["send"]["rect"], T["HINT_SEND"]),
                              ("H21", f["buttons"]["clear"]["rect"], T["HINT_CLEAR"])):
        tprf.move_to(g, s, *off)
        time.sleep(0.1)
        if target:
            tprf.move_over(g, s, target)
        expect_hint = tprf.expect(g, "the hint %r" % want, lambda s, want=want: (s.get("form") or {}).get("hint") == want,
                                  3.0)
        time.sleep(SETTLE)
        ht = ((expect_hint["form"].get("texts") or {}).get("hint")) or {}
        gal.shot(g, gid, "hint lines %s" % ht.get("lines"))
    tprf.move_to(g, s, *off)


def a_clear(gal, c):
    g = c["g"]
    s = form_of(g, "bug") or tprf.open_form(g, "bug")
    tprf.click_rect(g, s, s["form"]["buttons"]["clear"]["rect"])
    sq = tprf.expect(g, "the CLEAR question ready", lambda s: (s.get("question") or {}).get("open")
                     and (s.get("question") or {}).get("ready"))
    time.sleep(SETTLE)
    gal.shot(g, "H22")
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
    if len(shots(g)) != 10:
        raise Stop("%d screenshots" % len(shots(g)))
    gal.shot(g, "H23", "screens %s, %s" % ([x.get("screen") for x in shots(g)], preview_note(s)))
    tprf.click_rect(g, s, s["form"]["buttons"]["add"]["rect"])
    dialog_ok(g, dialog_shot(gal, g, "H24", T["FULL"]))


def a_too_large(gal, c):
    g, k = c["g"], c["key"]
    s = mouse_off(g)
    pr = tprf.preview(s)["rect"]
    tprf.move_over(g, s, pr)
    tprf.expect(g, "the strip over the preview", lambda s: (tprf.preview(s).get("strip") or {}).get("visible") is True)
    time.sleep(0.25)
    tprf.click_rect(g, s, pr)
    tprf.expect(g, "9 screenshots", lambda s: tprf.count_text(s) == T["COUNT"] % 9)
    tprf.move_to(g, s, *off_point(s))
    st = q(g, {"cmd": "feedback_state", "kind": "bug"})
    must(g, {"cmd": "feedback_image_limit", "bytes": st["imageBytes"] + 1})
    try:
        enter_mode(g)
        tps.escape_to(g, GEO)
        tps.mouse_to(g, *AWAY)
        time.sleep(SETTLE)
        tps.key(g, k)
        sd = tprf.wait_dialog(g, "the too-large dialog", lambda d: d.get("text") == T["TOO_LARGE"], 10.0)
        tprf.move_to(g, sd, *off_point(sd))
        time.sleep(SETTLE)
        dialog_ok(g, dialog_shot(gal, g, "H25", T["TOO_LARGE"]))
    finally:
        q(g, {"cmd": "feedback_image_limit", "bytes": 0})


def a_send(gal, c):
    g, relay = c["g"], c["relay"]
    s = mouse_off(g)
    n_shots = len(shots(g))
    tmp = os.path.join(gal.outdir, "_frames")
    os.makedirs(tmp, exist_ok=True)
    relay.status, relay.delay = 200, 5.0
    try:
        n0 = relay.count()
        tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        frames = []
        for i in range(FRAMES):
            frames.append(os.path.join(tmp, "f%02d.png" % i))
            must(g, {"cmd": "screenshot", "path": frames[-1]})
        sd = tprf.wait_dialog(g, "Sending... in the dialog", lambda d: d.get("text") == T["SENDING"], 10.0)
        if len(relay.wait(n0 + 1, timeout=20)) < n0 + 1:
            raise Stop("no request at the mock relay")
        time.sleep(SETTLE)
        gal.shot(g, "H27", "%d screenshots, window %s" % (n_shots, js(tprf.dlg(sd).get("window"))))
        prep, note = preparing_frame(frames, gal.path("H27"), sd)
        if prep:
            gal.copy("H26", prep, note)
        else:
            gal.miss(["H26"], note)
        sd = tprf.wait_dialog(g, "the thanks", lambda d: d.get("text") == T["THANKS_BUG"], 20.0)
        time.sleep(SETTLE)
        gal.shot(g, "H28")
        return_to_game(g, sd)
    finally:
        relay.delay = 0
        shutil.rmtree(tmp, ignore_errors=True)


def a_failed(gal, c):
    g, relay = c["g"], c["relay"]
    tprf.close_forms(g)
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": FAIL_DESCRIPTION, "contact": CONTACT})
    tprf.open_form(g, "bug")
    s = mouse_off(g)
    relay.status = 500
    try:
        tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
        return_to_game(g, dialog_shot(gal, g, "H29", T["FAILED_500"], 20.0))
    finally:
        relay.status = 200


def a_feature(gal, c):
    g, relay = c["g"], c["relay"]
    tprf.close_forms(g)
    must(g, {"cmd": "feedback_set", "kind": "feature", "description": FEATURE_DESCRIPTION, "contact": ""})
    tprf.open_form(g, "feature")
    s = mouse_off(g, "feature")
    relay.status, relay.delay = 200, 0
    tprf.click_rect(g, s, s["form"]["buttons"]["send"]["rect"])
    return_to_game(g, dialog_shot(gal, g, "H30", T["THANKS_FEATURE"], 20.0))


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
    s = tprf.expect(g, "one wheel step up",
                    lambda s: s["form"]["description"]["firstLine"] == b["firstLine"] - WHEEL_LINES)
    b2 = s["form"]["description"]
    mouse_off(g)
    gal.shot(g, "H31", "lines %d, view %d-%d" % (b2["lineCount"], b2["firstLine"] + 1, b2["firstLine"] + b2["visibleLines"]))


def a_paste(gal, c):
    g = c["g"]
    tprf.close_forms(g)
    must(g, {"cmd": "feedback_set", "kind": "bug", "description": "", "contact": ""})
    tprf.open_form(g, "bug")
    with Clipboard(PASTE_TEXT):
        tps.key(g, K_V, mod="ctrl")
        tprf.expect(g, "the pasted text in the box", lambda s: s["form"]["description"]["text"] == PASTE_IN_BOX)
    mouse_off(g)
    gal.shot(g, "H32")


def a_notices(gal, c):
    g, relay = c["g"], c["relay"]
    to_geo(g)
    for gid, status, line in (("H33", 200, T["NOTICE_SENT_BUG"]), ("H34", 500, T["NOTICE_FAILED_BUG"])):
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


def a_captured(gal, c):
    g, k = c["g"], c["key"]
    to_geo(g)
    q(g, {"cmd": "report_hide_notice"})
    n = len(shots(g))
    tprf.open_form(g, "bug")
    enter_mode(g)
    tps.mouse_to(g, *ON_GLOBE)
    must(g, {"cmd": "report_notice", "kind": "world", "outcome": "sent", "repaired": True})
    wait("the desync notice drawn", lambda: tprf.notice(g).get("visible") is True
         and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0)
    time.sleep(SETTLE)
    rect = tprf.notice(g).get("rect")
    tps.key(g, k)
    tps.wait_form(g, "the form back after the screenshot key")
    wait("screenshot %d added" % (n + 1), lambda: len(shots(g)) == n + 1)
    st = q(g, {"cmd": "feedback_state", "kind": "bug"})
    last = st["shots"][-1]
    gal.copy("H35", os.path.join(st["folder"], last["file"]), "%dx%d, depth %s, screen %s, notice rect %s, mouse at %s"
             % (last["width"], last["height"], last["depth"], last["screen"], js(rect), list(ON_GLOBE)))
    q(g, {"cmd": "report_hide_notice"})
    tprf.close_forms(g)


A_MENU = [(("H01", "H02"), a_menu)]
A_GEO = [(("H03", "H05", "H04", "H06"), a_empty), (("H07",), a_nokey),
         (("H08", "H09", "H10", "H11", "H12", "H13", "H14", "H15", "H16"), a_three),
         (("H17", "H18", "H19", "H20", "H21"), a_hints), (("H22",), a_clear), (("H23", "H24"), a_ten),
         (("H25",), a_too_large), (("H26", "H27", "H28"), a_send), (("H29",), a_failed), (("H30",), a_feature),
         (("H31",), a_long), (("H32",), a_paste), (("H33", "H34"), a_notices), (("H35",), a_captured)]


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
    """ids: the empty bug form, the empty feature form, the mode (None skips a shot)"""
    def run():
        tps.key(g, read_key(d, "keyBattleOptions"))
        wait("the battle pause menu", lambda: tps.top(g) == PAUSE)
        pause_ready(g)
        if ids[0]:
            tps.pause_click(g, BUG)
            s = mouse_off(g)
            gal.shot(g, ids[0], "palette %s" % s["form"].get("paletteSource"))
            tprf.key(g, tprf.K_ESCAPE, 27)
        if ids[1]:
            tps.pause_click(g, FEATURE)
            s = mouse_off(g, "feature")
            gal.shot(g, ids[1], "palette %s" % s["form"].get("paletteSource"))
            tprf.key(g, tprf.K_ESCAPE, 27)
        tps.pause_click(g, BUG)
        enter_mode(g)
        wait("screenshot mode over the battle", lambda: tps.top(g) == BATTLE)
        tps.mouse_to(g, *AWAY)
        time.sleep(POPUP)
        wait("the reminder drawn", lambda: reminder(g).get("shown") is True)
        gal.shot(g, ids[2], "frame %s" % js(tps.fs(g).get("frame")))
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
    got = three_captures(gal, c, ("H39", "H40", "H41"))
    s = mouse_off(g)
    gal.shot(g, "H42", "depths %s, %s" % ([x.get("depth") for x in got], preview_note(s)))


def c_desync(gal, c):
    g = c["g"]
    to_geo(g)
    must(g, {"cmd": "report_notice", "kind": "world", "outcome": "sent", "repaired": True})
    wait("the desync notice drawn", lambda: tprf.notice(g).get("visible") is True
         and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0)
    time.sleep(SETTLE)
    gal.shot(g, "H43", "lines %s, rect %s" % (tprf.notice(g).get("lines"), js(tprf.notice(g).get("rect"))))
    q(g, {"cmd": "report_hide_notice"})


C_GEO = [(("H39", "H40", "H41", "H42"), c_three), (("H43",), c_desync)]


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
    tps.pause_click(g, BUG)
    got = capture(gal, g, c["key"])
    s = mouse_off(g)
    gal.shot(g, "H45", "frame %s, scale %s, screenshot %dx%d, %s" % (js(frame), s.get("screen", {}).get("xScale"),
                                                                     got["width"], got["height"], preview_note(s)))


def boot_e(gal, rcs):
    ids = ["H45"]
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


# ---- boot F: a co-op battle with the host's chat line ----------------------------------------------------------------

def f_chat(gal, host, client):
    n = len(shots(client))
    tps.battle_form(client, client.user_dir)
    wait("screenshot mode over the client's battle", lambda: tps.mode(client).get("active") is True
         and tps.top(client) == BATTLE)
    tps.mouse_to(client, *AWAY)
    tps.key(host, read_key(host.user_dir, "keyChat"))
    wait("the host's chat open", lambda: q(host, {"cmd": "battle_state"}).get("chatActive") is True, 5)
    for ch in "hello":
        tps.key(host, ord(ch))
    tps.key(host, K_RETURN)
    tps.key(host, tps.K_ESCAPE)
    time.sleep(0.8)
    gal.shot(client, "H46", "client stack %s" % tps.stack(client))
    tps.key(client, read_key(client.user_dir, "keyScreenshot"))
    tps.wait_form(client, "the client's form over its battle")
    wait("the client's screenshot added", lambda: len(shots(client)) == n + 1)
    st = q(client, {"cmd": "feedback_state", "kind": "bug"})
    last = st["shots"][-1]
    gal.copy("H47", os.path.join(st["folder"], last["file"]), "%dx%d, depth %s, screen %s"
             % (last["width"], last["height"], last["depth"], last["screen"]))


def boot_f(gal, rcs):
    ids = ["H46", "H47"]
    ctx = tps.two(("player-report-gallery-coop-host", "player-report-gallery-coop-client"),
                  ("player_report_gallery_coop_host", "player_report_gallery_coop_client"))
    try:
        if tps.boot_coop_battle(ctx):
            step(gal, ids, lambda: f_chat(gal, ctx["host"], ctx["client"]), ctx["client"])
        else:
            gal.miss(ids, "the co-op battle not reached (see the CAPTURE line)")
    finally:
        tps.shut_all((ctx["client"], ctx["host"]), rcs)


# ---- main ------------------------------------------------------------------------------------------------------------

def main(outdir):
    os.makedirs(outdir, exist_ok=True)
    t0, crash0, rcs, gal = time.time(), tcr.crash_names(), {}, Gallery(outdir)
    print("[scenario_player_report_shots] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE,
                                                                      harness.cpu_load()), flush=True)
    with MockRelay() as relay:
        boot_a(gal, rcs, relay)
    boot_battle(gal, rcs, "player_report_gallery_battle", ("H36", "H37", "H38"))
    boot_c(gal, rcs)
    boot_battle(gal, rcs, "player_report_gallery_battle_hqx", (None, None, "H44"), options={"useHQXFilter": True})
    boot_e(gal, rcs)
    boot_f(gal, rcs)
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
