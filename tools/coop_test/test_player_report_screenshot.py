"""test_player_report_screenshot.py: screenshot mode for bug reports and feature requests.
ADD SCREENSHOT on the form closes it (and the pause menu under it), a red frame and a two-line reminder (red letters
outlined in black, no background, hidden while the mouse is on it) show over the game, the screenshot key captures
everything the player sees but the frame and the reminder (the corner notice, the mouse cursor and the chat included)
at the base resolution and brings the form back with the new shot, and Shift plus the key brings it back without one.
Also the co-op screens that close a dialog the open form covers: the form and its own dialogs close, the dialog closes,
and the form (with its send dialog) opens again on top with the draft kept. And the corner notice is as wide as its
widest line plus its padding.
Six boots (one run, in the foreground, no skip path):
  G  solo, user dir player_report_shot_geo, OXC_REPORT_URL = report_relay_mock: rows CONNECT, REMIND and CONTENT at
     the main menu (it does not move, so frames read apart compare), then on the geoscape ADD, KEY, CANCEL, OPTIONS,
     PAUSEEND, NOPAUSE, FULL, F12, NOKEY, NOTICE
  B  solo battle (seed SEED), user dir player_report_shot_battle: row BATTLE
  H  the HQX filter on (a 32-bit frame), main menu, user dir player_report_shot_hqx: rows FRAME32, WIDTH2
  C  co-op skirmish battle (port COOP_PORT), host and client: row COOP
  S  co-op campaign (key HOLDERS_KEY), host and client, the partner base HostBase3: row HOLDERS
  P  PvP campaign, the host plays the aliens (key PVP_KEY), the client's OXC_REPORT_URL = report_relay_mock: rows
     SAVING, SENDLIFT
Rows and cells:
  CONNECT  the server browser (NEW BATTLE, co-op), "Connecting..." over it (coop_push_connecting), the bug form opened
     over that, a join to a port nobody listens on:
     CONNECT-closed  the failure dialog on top, under it the form, no "Connecting..." and no server browser left on the
                     stack (the failure dialog closes the browser as it does without the form)
     CONNECT-form    the reopened form holds the draft's text, the description focused with the caret at its end
  ADD      the pause menu's REPORT BUG, a click on ADD SCREENSHOT:
     ADD-popped   the stack is the geoscape alone (the form and the pause menu closed)
     ADD-mode     feedback_state mode active, kind bug
     ADD-border   the window shot's outer rows and columns are red
  KEY      a KEYDOWN of the screenshot key, a repeated KEYDOWN, then the KEYUP:
     KEY-form     the form back over the geoscape, the mode over
     KEY-shot     one shot of the frame's size and depth, screen GeoscapeState
     KEY-clean    none of the shot's corners is red (the frame and the reminder are not in it)
     KEY-noscreen no new screenNNN.png anywhere in the user dir
  CANCEL   ADD SCREENSHOT, Shift plus the key: the form back, still one shot, no screenNNN.png (CANCEL-back)
  OPTIONS  ADD SCREENSHOT, OPTIONS, GAME OPTIONS, the key: the shot's screen is the options screen and the form is over
     it (OPTIONS-screen)
  PAUSEEND ADD SCREENSHOT, OPTIONS, REPORT BUG: the mode is over and the form is on top (PAUSEEND-ended)
  NOPAUSE  the form opened over the geoscape with no pause menu, ADD SCREENSHOT: the geoscape stays (NOPAUSE-geo)
  REMIND   the frame drawn with no mode, then in the mode (screen_pixels, the mouse on the menu's background):
     REMIND-nostrip  every pixel of the reminder's rows that differs from the frame without the mode is a red letter or
                     a pixel next to one (its outline); the rows without letters match
     REMIND-hover    the mouse on the reminder: no red letter in its rows, which match the frame without the mode except
                     under the mouse; the frame round the screen still red (window shot mode-mouse-over-reminder.png)
     REMIND-back     the mouse moved away: the reminder is drawn again as before
     REMIND-place    with no chat on the screen the reminder's rect (feedback_state mode.reminder) is where it was:
                     y REMIND_Y, height REMIND_H
  CONTENT  in the mode, a desync corner notice shown, the mouse on the background, the frame read, the key; the PNG
     against the frame, leaving out the red frame and the red letters with the pixels next to them:
     CONTENT-notice  the notice's pixels match and its edge is the notice's border colour
     CONTENT-cursor  the mouse cursor's 9x13 pixels match
     CONTENT-clean   no red frame and no red letter of the reminder in the capture
  FULL     10 shots: ADD SCREENSHOT starts no mode and a dialog over the form says the report is full (FULL-refused)
  F12      the form closed and no mode: the key writes a screenNNN.png (F12-writes)
  NOKEY    no screenshot key bound (set_option): ADD SCREENSHOT starts no mode, the form stays and a dialog over it asks
     for a key (NOKEY-status)
  NOTICE   bug reports sent through the mock (200, then 500), then a desync notice; the frame's notice pixels:
     NOTICE-sent / NOTICE-failed  the one-line feedback notice's box ends 3 to 5 pixels after its letters
     NOTICE-desync                the two-line desync notice's box ends 3 to 5 pixels after its widest line
     NOTICE-even-sent / -failed / -desync  the letters have as many clear columns inside the box on the left as on
                                  the right (within 1)
  BATTLE   the battle pause menu's REPORT BUG, ADD SCREENSHOT, the key:
     BATTLE-mode  the battlescape alone under the mode
     BATTLE-shot  the form over the battlescape with one shot of the battle frame's size, screen BattlescapeState
  FRAME32  the form over the main menu, ADD SCREENSHOT, the key, with a 32-bit frame:
     FRAME32-overlay  the window shot's outer rows and columns are red in the mode
     FRAME32-shot     one 24-bit shot of the frame's size
     FRAME32-thumb    the form's preview shows the shot
  WIDTH2   a bug report send that fails (no relay): NOTICE-boots  its notice is as wide as NOTICE-failed's
  COOP     the client's battle pause menu, REPORT BUG, ADD SCREENSHOT, the key:
     COOP-client  the client's form over its battlescape with one shot
     COOP-host    the host's stack never changed while the client did it
     COOP-chat    the host wrote a chat line while the client was in the mode: the client's capture holds the mini chat
                  (its pixels match the client's drawn frame, which differs from the one before the line came)
     COOP-remind-below  with the chat line drawn (mode.chatBottom, the row under its lowest line) the reminder's first
                  letters start at least 2 rows below it (mode.reminder.rect y + 2)
     COOP-remind-clear  in the client's drawn frame (mode on, the mouse off the reminder) the chat's rows, from the
                  top down to its lowest line, match the capture (which has no reminder): the reminder covers none of
                  the chat
  HOLDERS  the client's ConfirmDestinationState on the partner base HostBase3, the bug form opened over it, the host
     dismantles HostBase3 (popup_mirror_check counts the screens that hold a target that no list holds any more):
     HOLDERS-dangle  no screen holds a deleted target
     HOLDERS-closed  the ConfirmDestinationState is gone, the form is on top over SelectDestinationState
     HOLDERS-form    the reopened form holds the draft's text, the description focused with the caret at its end
  SAVING   the client's stream held (force_stream_key_miss), a host save: the client's "Saving..." (53), the bug form
     opened over it, the stream released:
     SAVING-closed  the client has no CoopState left once the host's save is written
     SAVING-form    the client's top is the reopened form with the draft's text, description focused, caret at its end
  SENDLIFT the SAVING setup again, with the form's send dialog on top (the mock holds the send SEND_HOLD s) when the
     stream is released:
     SENDLIFT-closed  the client has no CoopState left once the host's save is written
     SENDLIFT-top     the form and its send dialog are back on top, still sending, the form holding the draft
     SENDLIFT-free    RETURN TO GAME after the thanks leaves the client's geoscape alone, the report sent, the draft empty
  no_crash  no new crash_* file and every boot exited 0; the exceptions are a single "Error in loopData" file in each of
     the SAVING and SENDLIFT rows (the held save stream's key miss is retried and logged once, as
     test_save_during_naming counts it)
A boot that does not reach its first screen fails its rows' cells with ONE CAPTURE line. ONE EVIDENCE line per row,
one PASS/FAIL line per cell. Exit 0 iff every cell passes, else 2.
Evidence: OXC_SHOT_EVIDENCE (a folder) gets mode-geoscape.png, mode-battle.png and captured.png when set.
"""
import json
import os
import shutil
import sys
import time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import repro_atom_walk as raw  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_player_report_send as tprs  # noqa: E402
import test_player_report_form as tprf  # noqa: E402
import test_removed_base_holders as rbh  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from png_helper import png_palette, read_png  # noqa: E402
from report_relay_mock import MockRelay  # noqa: E402
from test_inventory_held import read_key  # noqa: E402

POLL, W_BOOT, W_STEP, W_BATTLE = 0.1, 60.0, 15.0, 180.0
K_ESCAPE, SEED = 27, 1
COOP_PORT, HOLDERS_KEY, PVP_KEY, DEAD_PORT = "45371", "45372", "45373", "45374"
GEO, BATTLE, PAUSE, FORM, MENU = "GeoscapeState", "BattlescapeState", "PauseState", "FeedbackState", "MainMenuState"
BUG, CANCEL_TXT, GAME_OPTS = "REPORT BUG", "CANCEL", "GAME OPTIONS"
FULL_TEXT = "A report holds at most 10 screenshots."                         # STR_COOP_FEEDBACK_FULL
NOKEY_TEXT = "Set a Screenshot key in the controls options first."           # STR_COOP_FEEDBACK_NO_SCREENSHOT_KEY
DRAFT = "The craft list shows a craft twice.\nSecond line."
REMIND_Y, REMIND_H = 4, 19  # the reminder's rect at 320x200 with no chat, as measured with F12: x 39, y 4, w 243, h 19
CHAT_MOUSE = (160, 120)     # the client's mouse in the co-op battle: off the reminder and off the chat
AWAY, CURSOR_AT = (12, 150), (14, 120)  # the mouse on the main menu's still background, clear of the reminder and
                                        # the corner notice (the geoscape's globe shading moves as its clock runs)
SEND_HOLD = 8.0                                # the mock relay holds the send this long
q, js, short = tcr.q, tcr.js, tcr.short
Stop, must, Row, wait = tprs.Stop, tprs.must, tprs.Row, tprs.wait
EVIDENCE = os.environ.get("OXC_SHOT_EVIDENCE")


# ---- probes and input ------------------------------------------------------------------------------------------------

def fs(g):
    return q(g, {"cmd": "feedback_state", "kind": "bug"})


def mode(g):
    return fs(g).get("mode") or {}


def stack(g):
    return [s.split("::")[-1] for s in q(g, {"cmd": "get_state"}).get("states", [])]


def top(g):
    return (stack(g) or [None])[-1]


def key(g, sym, kind="key", mod=None):
    obj = {"cmd": "inject_input", "kind": kind, "key": sym}
    if mod:
        obj["mod"] = mod
    must(g, obj)
    if mod:
        must(g, {"cmd": "inject_input", "kind": "modstate", "mod": "none"})


def red(c):
    return c is not None and c[0] >= 150 and c[1] <= 90 and c[2] <= 90


def border_red(path):
    """the share of red pixels on the window shot's outer two rows and columns"""
    with open(path, "rb") as f:
        w, h, _d, px = read_png(f.read())
    pts = [(x, y) for x in range(w) for y in (0, 1, h - 2, h - 1)] + [(x, y) for y in range(h) for x in (0, 1, w - 2, w - 1)]
    hits = sum(1 for p in pts if red(px(*p)))
    return round(hits / float(len(pts)), 3)


def window_shot(g, d, name):
    p = os.path.join(d, name)
    must(g, {"cmd": "screenshot", "path": p})
    if EVIDENCE:
        os.makedirs(EVIDENCE, exist_ok=True)
        shutil.copyfile(p, os.path.join(EVIDENCE, name))
    return p


def screen_pngs(d):
    out = set()
    for root, _dirs, files in os.walk(d):
        out.update(os.path.join(root, f) for f in files if f.startswith("screen") and f.endswith(".png"))
    return out


def form_ready(g):
    s = tprf.ffs(g)
    f = s.get("form") or {}
    return s if s.get("top") and f.get("inited") and f.get("kind") == "bug" else None


def wait_form(g, what="the bug form on top", timeout=W_STEP):
    return wait(what, lambda: form_ready(g), timeout) is not None and form_ready(g)


def form_dialog(g, text, timeout=W_STEP):
    """the form's message dialog on top with its button shown and @a text -> the dialog's probe (the last one seen)"""
    seen = {}

    def ok():
        seen["d"] = tprf.ffs(g).get("dialog") or {}
        return seen["d"].get("open") and seen["d"].get("ready") and seen["d"].get("text") == text
    try:
        wait("the dialog %r" % text, ok, timeout)
    except Stop:
        pass
    return seen.get("d") or {}


def click_add(g):
    s = wait_form(g)
    time.sleep(0.25)
    tprf.click_rect(g, s, s["form"]["buttons"]["add"]["rect"])


def reopened_ok(g):
    """the form on top holds the draft's text, the description focused, the caret at its end"""
    s = form_ready(g) or {}
    dsc = (s.get("form") or {}).get("description") or {}
    return {"top": s.get("topState"), "text": dsc.get("text"), "caret": dsc.get("caret"),
            "focused": (s.get("form") or {}).get("focused"),
            "ok": bool(s) and dsc.get("text") == DRAFT and (s.get("form") or {}).get("focused") == "description"
            and dsc.get("caret") == len(DRAFT)}


def pause_click(g, caption, timeout=W_STEP):
    """click a pause-menu caption once the pause menu's buttons are shown (the menu's window pops up first)"""
    def ready():
        ws = q(g, {"cmd": "list_widgets"}).get("widgets", [])
        return any(w.get("text") == caption and w.get("visible") and not w.get("hidden") for w in ws) \
            and top(g) == PAUSE
    wait("%s ready on the pause menu" % caption, ready, timeout)
    time.sleep(0.25)
    must(g, {"cmd": "click_widget", "match": caption})


def geo_pause(g):
    must(g, {"cmd": "click_widget", "match": "OPTIONS"})
    wait("the pause menu", lambda: top(g) == PAUSE)


def escape_to(g, name, tries=6):
    for _ in range(tries):
        if top(g) == name:
            return
        before = stack(g)
        key(g, K_ESCAPE)
        try:
            wait("Escape to close %s" % before[-1:], lambda: stack(g) != before, 5)
        except Stop:
            pass
    if top(g) != name:
        raise Stop("could not get back to %s: %s" % (name, stack(g)))


def shot_key(g, d):
    return read_key(d, "keyScreenshot")


# ---- the drawn frame and the captured PNG, pixel by pixel ------------------------------------------------------------

class Frame:
    """the last drawn frame at the base resolution (an 8-bit frame: palette indices, row-major)"""
    def __init__(self, g):
        f = fs(g).get("frame") or {}
        self.w, self.h = f.get("w", 0), f.get("h", 0)
        self.px = q(g, {"cmd": "screen_pixels", "x": 0, "y": 0, "w": self.w, "h": self.h}).get("pixels") or []
        if len(self.px) != self.w * self.h or not self.px:
            raise Stop("screen_pixels: %d pixels for a %dx%d frame" % (len(self.px), self.w, self.h))

    def at(self, x, y):
        return self.px[y * self.w + x]

    def red(self):
        """the screenshot mode frame's colour: the top-left pixel while the mode is on"""
        return self.at(0, 0)

    def near(self, colour, x0, y0, x1, y1):
        """the pixels of @a colour inside the box and every pixel next to one (8 neighbours)"""
        out = set()
        for y in range(max(0, y0), min(self.h, y1)):
            for x in range(max(0, x0), min(self.w, x1)):
                if self.at(x, y) == colour:
                    out.update((x + dx, y + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1))
        return out


def band_of(fr, colour):
    """(top, bottom) rows of the reminder: the rows under the red frame down to two below its last red row"""
    rows = [y for y in range(2, min(fr.h, 60)) if any(fr.at(x, y) == colour for x in range(2, fr.w - 2))]
    return (2, rows[-1] + 3) if rows else (2, 2)


class Capture:
    """a captured palette PNG: its palette and pixel(x, y) -> (r, g, b)"""
    def __init__(self, path):
        with open(path, "rb") as f:
            data = f.read()
        self.w, self.h, self.depth, self.pixel = read_png(data)
        self.palette, at = [], 8
        while at < len(data):
            n = int.from_bytes(data[at:at + 4], "big")
            if data[at + 4:at + 8] == b"PLTE":
                body = data[at + 8:at + 8 + n]
                self.palette = [tuple(body[i:i + 3]) for i in range(0, len(body), 3)]
            at += 12 + n

    def nearest(self, rgb):
        """the palette entry SDL_MapRGB picks for @a rgb (the first of the smallest squared distance)"""
        best, out = None, None
        for c in self.palette:
            dist = sum((a - b) ** 2 for a, b in zip(c, rgb))
            if best is None or dist < best:
                best, out = dist, c
        return out


def newest_capture(g):
    s = fs(g)
    shots = s.get("shots") or []
    if not shots:
        raise Stop("no screenshot in the draft")
    return Capture(os.path.join(s.get("folder", ""), shots[-1].get("file", "")))


def masked_diff(live, cap, box, skip):
    """the pixels in @a box (x0, y0, x1, y1) where the capture differs from the drawn frame, leaving out @a skip and the
    2-pixel frame round the screen"""
    x0, y0, x1, y1 = box
    out = []
    for y in range(max(2, y0), min(live.h - 2, y1)):
        for x in range(max(2, x0), min(live.w - 2, x1)):
            if (x, y) not in skip and cap.palette[live.at(x, y)] != cap.pixel(x, y):
                out.append((x, y))
    return out


def frame_diff(a, b, box, skip=()):
    x0, y0, x1, y1 = box
    return [(x, y) for y in range(y0, y1) for x in range(x0, x1) if (x, y) not in skip and a.at(x, y) != b.at(x, y)]


def mouse_to(g, lx, ly):
    tprf.move_to(g, tprf.ffs(g), lx, ly)
    time.sleep(0.3)


def notice_text_columns(fr, rect):
    """(first, last) columns of the notice's letters: inside its border, the pixels that are not its background"""
    x0, y0, x1, y1 = rect["x"] + 1, rect["y"] + 1, rect["x"] + rect["w"] - 1, rect["y"] + rect["h"] - 1
    inner = [fr.at(x, y) for y in range(y0, y1) for x in range(x0, x1)]
    bg = max(set(inner), key=inner.count)
    cols = [x for x in range(x0, x1) if any(fr.at(x, y) != bg for y in range(y0, y1))]
    return (cols[0], cols[-1]) if cols else (None, None)


# ---- boot G ----------------------------------------------------------------------------------------------------------

def row_connect(ctx, results):
    g = ctx["g"]
    r = Row("CONNECT", ["CONNECT-closed", "CONNECT-form"])
    try:
        must(g, {"cmd": "feedback_set", "kind": "bug", "description": DRAFT})
        raw.skirmish_client_at_browser(g)
        wait("the server browser on top", lambda: top(g) == "ServerList")
        must(g, {"cmd": "coop_push_connecting"})
        wait("Connecting... on top", lambda: top(g) == "CoopState")
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        wait_form(g)
        r.ev["before"] = stack(g)
        must(g, {"cmd": "join_tcp", "ip": "127.0.0.1", "port": DEAD_PORT, "player": "Tester"})
        wait("the failed join answered", lambda: stack(g) != r.ev["before"], 20)
        time.sleep(0.5)
        r.ev["after"] = st = stack(g)
        r.ev["dialog"] = q(g, {"cmd": "coop_dialog_info"})
        codes = [r.ev["dialog"].get("code")]
        r.cell("CONNECT-closed", "the failure dialog on top over the form, no Connecting... (15) and no server browser "
               "under them", st[-2:] == [FORM, "CoopState"] and st.count("CoopState") == 1 and codes[0] != 15
               and "ServerList" not in st, {"stack": st, "dialog": r.ev["dialog"]})
        must(g, {"cmd": "click_widget", "match": "OK"})  # the failure dialog has no key, only its OK button
        wait_form(g, "the form back after OK on the failure dialog")
        r.ev["form"] = ro = reopened_ok(g)
        r.cell("CONNECT-form", "the form holds the draft, description focused, caret at the end", ro["ok"], ro)
        escape_to(g, MENU)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_add(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("ADD", ["ADD-popped", "ADD-mode", "ADD-border"])
    try:
        geo_pause(g)
        pause_click(g, BUG)
        click_add(g)
        wait("the form closed", lambda: FORM not in stack(g))
        time.sleep(0.5)
        r.ev["stack"], r.ev["mode"] = stack(g), mode(g)
        r.cell("ADD-popped", "only the geoscape is left", r.ev["stack"] == [GEO], r.ev["stack"])
        r.cell("ADD-mode", "mode active, kind bug", r.ev["mode"].get("active") is True and r.ev["mode"].get("kind") == "bug",
               r.ev["mode"])
        r.ev["border"] = border_red(window_shot(g, d, "mode-geoscape.png"))
        r.cell("ADD-border", "the window's outer 2 rows and columns are >= 90 %% red", r.ev["border"] >= 0.9, r.ev["border"])
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_key(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("KEY", ["KEY-form", "KEY-shot", "KEY-clean", "KEY-noscreen"])
    try:
        before = screen_pngs(d)
        k = ctx["key"]
        key(g, k, "keydown")
        wait_form(g, "the form back after the key")
        key(g, k, "keydown")
        key(g, k, "keyup")
        time.sleep(0.6)
        s, st = fs(g), stack(g)
        shots = s.get("shots") or []
        r.ev.update({"stack": st, "mode": s.get("mode"), "frame": s.get("frame"), "shots": shots,
                     "capture": (s.get("mode") or {}).get("lastCapture")})
        r.cell("KEY-form", "the form over the geoscape, the mode over", st == [GEO, FORM]
               and (s.get("mode") or {}).get("active") is False, {"stack": st, "mode": s.get("mode")})
        f = s.get("frame") or {}
        one = shots[0] if len(shots) == 1 else {}
        r.cell("KEY-shot", "one shot of the frame's size and depth, screen GeoscapeState",
               one.get("width") == f.get("w") and one.get("height") == f.get("h") and one.get("depth") == f.get("bpp")
               and one.get("screen") == GEO, {"shots": shots, "frame": f})
        r.cell("KEY-clean", "no corner of the shot is red", one and not any(red(c) for c in one.get("corners", [])),
               one.get("corners"))
        new = sorted(screen_pngs(d) - before)
        r.cell("KEY-noscreen", "no new screenNNN.png", not new, new)
        if EVIDENCE and one:
            shutil.copyfile(os.path.join(s.get("folder", ""), one.get("file", "")), os.path.join(EVIDENCE, "captured.png"))
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_cancel(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("CANCEL", ["CANCEL-back"])
    try:
        before = screen_pngs(d)
        click_add(g)
        wait("the mode", lambda: mode(g).get("active") is True)
        key(g, ctx["key"], mod="shift")
        wait_form(g, "the form back after Shift plus the key")
        time.sleep(0.4)
        s, st = fs(g), stack(g)
        new = sorted(screen_pngs(d) - before)
        r.ev.update({"stack": st, "shots": len(s.get("shots") or []), "mode": s.get("mode"), "new": new})
        r.cell("CANCEL-back", "the form over the geoscape, still one shot, mode over, no screenNNN.png",
               st == [GEO, FORM] and r.ev["shots"] == 1 and not (s.get("mode") or {}).get("active") and not new, r.ev)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_options(ctx, results):
    g = ctx["g"]
    r = Row("OPTIONS", ["OPTIONS-screen"])
    try:
        click_add(g)
        wait("the mode", lambda: mode(g).get("active") is True)
        geo_pause(g)
        pause_click(g, GAME_OPTS)
        wait("an options screen", lambda: (top(g) or "").startswith("Options"))
        time.sleep(0.5)
        r.ev["options"] = opt = top(g)
        key(g, ctx["key"])
        wait_form(g, "the form over the options screen")
        s, st = fs(g), stack(g)
        shots = s.get("shots") or []
        r.ev.update({"stack": st, "screens": [x.get("screen") for x in shots]})
        r.cell("OPTIONS-screen", "the second shot's screen is the options screen and the form is over it",
               len(shots) == 2 and shots[1].get("screen") == opt and st[-2:] == [opt, FORM], r.ev)
        escape_to(g, GEO)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_pauseend(ctx, results):
    g = ctx["g"]
    r = Row("PAUSEEND", ["PAUSEEND-ended"])
    try:
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        click_add(g)
        wait("the mode", lambda: mode(g).get("active") is True)
        geo_pause(g)
        pause_click(g, BUG)
        wait_form(g)
        r.ev.update({"stack": stack(g), "mode": mode(g)})
        r.cell("PAUSEEND-ended", "the mode is over and the form is on top", r.ev["mode"].get("active") is False
               and r.ev["stack"][-1:] == [FORM], r.ev)
        escape_to(g, GEO)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_nopause(ctx, results):
    g = ctx["g"]
    r = Row("NOPAUSE", ["NOPAUSE-geo"])
    try:
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        click_add(g)
        wait("the form closed", lambda: FORM not in stack(g))
        time.sleep(0.4)
        r.ev.update({"stack": stack(g), "mode": mode(g)})
        r.cell("NOPAUSE-geo", "the geoscape stays, mode active", r.ev["stack"] == [GEO] and r.ev["mode"].get("active"), r.ev)
        key(g, ctx["key"], mod="shift")
        wait_form(g)
        escape_to(g, GEO)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_full(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("FULL", ["FULL-refused"])
    try:
        p = os.path.join(d, "shot-fill.png")
        with open(p, "wb") as f:
            f.write(png_palette(16, 10, [(i, i, i) for i in range(256)], lambda x, y: (x + y) % 256))
        while len(fs(g).get("shots") or []) < 10:
            must(g, {"cmd": "feedback_add_shot_file", "kind": "bug", "path": p})
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        click_add(g)
        dlg = form_dialog(g, FULL_TEXT)
        r.ev.update({"stack": stack(g), "mode": mode(g), "dialog": dlg})
        r.cell("FULL-refused", "no mode, the form under a dialog that says full", not r.ev["mode"].get("active")
               and r.ev["stack"][-2:-1] == [FORM] and dlg.get("text") == FULL_TEXT, r.ev)
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        escape_to(g, GEO)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_f12(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("F12", ["F12-writes"])
    try:
        before = screen_pngs(d)
        key(g, ctx["key"])
        try:
            wait("a new screenNNN.png", lambda: screen_pngs(d) - before, 5)
        except Stop:
            pass
        r.ev["new"] = sorted(os.path.basename(p) for p in screen_pngs(d) - before)
        r.cell("F12-writes", "one new screenNNN.png", len(r.ev["new"]) == 1, r.ev)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_nokey(ctx, results):
    g = ctx["g"]
    r = Row("NOKEY", ["NOKEY-status"])
    try:
        must(g, {"cmd": "set_option", "name": "keyScreenshot", "value": 0})
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        click_add(g)
        dlg = form_dialog(g, NOKEY_TEXT)
        r.ev.update({"stack": stack(g), "mode": mode(g), "dialog": dlg})
        r.cell("NOKEY-status", "no mode, the form under a dialog that asks for a key", not r.ev["mode"].get("active")
               and r.ev["stack"][-2:-1] == [FORM] and dlg.get("text") == NOKEY_TEXT, r.ev)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    finally:
        q(g, {"cmd": "set_option", "name": "keyScreenshot", "value": ctx["key"]})
    r.end(results)


def enter_mode(g, away):
    """the bug form over the main menu, ADD SCREENSHOT, the mouse moved to @a away -> the frame drawn in the mode"""
    must(g, {"cmd": "feedback_open", "kind": "bug"})
    click_add(g)
    wait("the mode", lambda: mode(g).get("active") is True and top(g) == MENU)
    mouse_to(g, *away)
    time.sleep(0.3)
    return Frame(g)


def row_remind(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("REMIND", ["REMIND-nostrip", "REMIND-hover", "REMIND-back", "REMIND-place"])
    try:
        q(g, {"cmd": "report_hide_notice"})
        mouse_to(g, *AWAY)
        base = Frame(g)
        m = enter_mode(g, AWAY)
        md = mode(g)
        rem = (md.get("reminder") or {}).get("rect") or {}
        r.ev["place"] = {"reminder": md.get("reminder"), "chatBottom": md.get("chatBottom"), "frame": fs(g).get("frame")}
        r.cell("REMIND-place", "no chat: the reminder's rect at y %d, height %d, as before" % (REMIND_Y, REMIND_H),
               rem.get("y") == REMIND_Y and rem.get("h") == REMIND_H and (md.get("reminder") or {}).get("shown") is True,
               r.ev["place"])
        red_i = m.red()
        top_row, bottom = band_of(m, red_i)
        box = (2, top_row, m.w - 2, bottom)
        near = m.near(red_i, *box)
        diff = frame_diff(base, m, box)
        loose = [p for p in diff if p not in near]
        text_rows = {y for (_x, y) in near}
        clean_rows = [y for y in range(top_row, bottom) if y not in text_rows]
        bad_rows = sorted({y for (_x, y) in diff if y in clean_rows})
        r.ev["band"] = {"rows": [top_row, bottom], "red": red_i, "differing": len(diff), "awayFromText": len(loose),
                        "rowsWithoutText": len(clean_rows), "rowsWithoutTextThatDiffer": bad_rows[:20],
                        "sample": loose[:8]}
        r.cell("REMIND-nostrip", "in the mode, every pixel of the reminder's rows that differs from the screen without the "
               "mode is a red letter or the pixel next to one; the rows without letters match", bottom > top_row + 4
               and near and not loose and not bad_rows, r.ev["band"])
        xs = [x for (x, _y) in near]
        ys = [y for (_x, y) in near]
        over = ((min(xs) + max(xs)) // 2, (min(ys) + max(ys)) // 2) if xs else (160, 10)
        mouse_to(g, *over)
        window_shot(g, d, "mode-mouse-over-reminder.png")
        h = Frame(g)
        reds = [(x, y) for y in range(top_row, bottom) for x in range(2, h.w - 2) if h.at(x, y) == red_i]
        cursor = {(over[0] + dx, over[1] + dy) for dx in range(9) for dy in range(13)}
        rest = frame_diff(base, h, box, cursor)
        border = [h.at(x, y) for x in range(h.w) for y in (0, 1)]
        r.ev["hover"] = {"mouse": over, "redInBand": len(reds), "differingBesideCursor": len(rest),
                         "borderRed": round(border.count(red_i) / float(len(border)), 3)}
        r.cell("REMIND-hover", "the mouse on the reminder: no red letter in its rows, the rows match the screen without "
               "the mode except under the mouse, the frame still red", not reds and not rest
               and r.ev["hover"]["borderRed"] >= 0.9, r.ev["hover"])
        mouse_to(g, *AWAY)
        b = Frame(g)
        back = frame_diff(m, b, box)
        r.ev["back"] = {"differingFromBefore": len(back)}
        r.cell("REMIND-back", "the mouse moved away: the reminder is drawn again as before", not back, r.ev["back"])
        key(g, ctx["key"], mod="shift")
        wait_form(g, "the form back after Shift plus the key")
        escape_to(g, MENU)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_content(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("CONTENT", ["CONTENT-notice", "CONTENT-cursor", "CONTENT-clean"])
    try:
        q(g, {"cmd": "report_hide_notice"})
        n_before = len(fs(g).get("shots") or [])
        enter_mode(g, CURSOR_AT)
        must(g, {"cmd": "report_notice", "kind": "battle", "outcome": "pending", "repaired": True})
        wait("the desync notice drawn", lambda: tprf.notice(g).get("visible") is True
             and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0)
        time.sleep(0.3)
        live = Frame(g)
        rect = tprf.notice(g).get("rect") or {}
        key(g, ctx["key"])
        wait_form(g, "the form back after the key")
        if len(fs(g).get("shots") or []) != n_before + 1:
            raise Stop("no new screenshot: %s" % len(fs(g).get("shots") or []))
        cap = newest_capture(g)
        red_i = live.red()
        skip = live.near(red_i, 0, 0, live.w, live.h)
        nbox = (rect["x"], rect["y"], rect["x"] + rect["w"], rect["y"] + rect["h"])
        nd = masked_diff(live, cap, nbox, skip)
        edge = cap.nearest((130, 145, 175))
        per = [(x, rect["y"]) for x in range(nbox[0], nbox[2])] + [(x, nbox[3] - 1) for x in range(nbox[0], nbox[2])]
        per += [(rect["x"], y) for y in range(nbox[1], nbox[3])] + [(nbox[2] - 1, y) for y in range(nbox[1], nbox[3])]
        per_share = round(sum(1 for p in per if cap.pixel(*p) == edge) / float(len(per)), 3)
        r.ev["notice"] = {"rect": rect, "differing": len(nd), "sample": nd[:8], "edgeShare": per_share}
        r.cell("CONTENT-notice", "the capture holds the corner notice: its pixels match the drawn frame and its edge is "
               "the notice's border colour", not nd and per_share >= 0.9, r.ev["notice"])
        cx, cy = CURSOR_AT
        cd = masked_diff(live, cap, (cx, cy, cx + 9, cy + 13), skip)
        drawn = live.at(cx, cy) == live.at(cx, cy + 12) == live.at(cx + 8, cy + 8) != live.at(cx + 8, cy)
        r.ev["cursor"] = {"at": CURSOR_AT, "differing": len(cd), "drawnInFrame": drawn,
                          "captured": [cap.pixel(cx, cy), cap.pixel(cx + 8, cy + 8), cap.pixel(cx + 8, cy)]}
        r.cell("CONTENT-cursor", "the capture holds the mouse cursor: its 9x13 pixels match the drawn frame", drawn
               and not cd, r.ev["cursor"])
        red_rgb = cap.palette[red_i]
        border = [(x, y) for x in range(cap.w) for y in (0, 1, cap.h - 2, cap.h - 1)]
        border += [(x, y) for y in range(cap.h) for x in (0, 1, cap.w - 2, cap.w - 1)]
        top_row, bottom = band_of(live, red_i)
        in_band = [(x, y) for y in range(top_row, bottom) for x in range(2, cap.w - 2) if cap.pixel(x, y) == red_rgb]
        r.ev["clean"] = {"redOnBorder": sum(1 for p in border if cap.pixel(*p) == red_rgb), "redInReminderRows": len(in_band),
                         "band": [top_row, bottom]}
        r.cell("CONTENT-clean", "the capture holds neither the red frame nor the reminder's letters",
               r.ev["clean"]["redOnBorder"] == 0 and not in_band and bottom > top_row + 4, r.ev["clean"])
        if EVIDENCE:
            shutil.copyfile(os.path.join(fs(g).get("folder", ""), (fs(g).get("shots") or [{}])[-1].get("file", "")),
                            os.path.join(EVIDENCE, "captured-with-notice-and-cursor.png"))
        q(g, {"cmd": "report_hide_notice"})
        must(g, {"cmd": "feedback_clear", "kind": "bug"})
        escape_to(g, MENU)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def notice_fit(g, d, shot_name):
    """the corner notice now drawn: its rect and the columns its letters take in the frame"""
    wait("the corner notice drawn", lambda: tprf.notice(g).get("visible") is True
         and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0)
    time.sleep(0.3)
    n = tprf.notice(g)
    rect = n.get("rect") or {}
    first, last = notice_text_columns(Frame(g), rect)
    window_shot(g, d, shot_name)
    right = None if last is None else rect["x"] + rect["w"] - 1 - last
    # clear columns between the border and the letters, on each side
    margins = None if last is None else [first - (rect["x"] + 1), rect["x"] + rect["w"] - 2 - last]
    return {"lines": n.get("lines"), "rect": rect, "letters": [first, last], "rightGap": right, "margins": margins,
            "ok": last is not None and 3 <= right <= 5,
            "even": margins is not None and abs(margins[0] - margins[1]) <= 1}


def row_notice(ctx, results):
    g, d, relay = ctx["g"], ctx["d"], ctx["relay"]
    r = Row("NOTICE", ["NOTICE-sent", "NOTICE-failed", "NOTICE-desync", "NOTICE-even-sent", "NOTICE-even-failed",
                       "NOTICE-even-desync"])
    try:
        escape_to(g, GEO)
        mouse_to(g, *AWAY)
        q(g, {"cmd": "report_hide_notice"})
        for cid, status, shot in (("NOTICE-sent", 200, "notice-bug-sent.png"),
                                  ("NOTICE-failed", 500, "notice-bug-not-sent.png")):
            relay.status = status
            must(g, {"cmd": "feedback_set", "kind": "bug", "description": "Notice width."})
            must(g, {"cmd": "feedback_send", "kind": "bug"})
            wait("the send's answer", lambda: not fs(g).get("sending"), W_STEP)
            r.ev[cid] = fit = notice_fit(g, d, shot)
            r.cell(cid, "one-line feedback notice: the box ends 3-5 pixels after its letters (its text width plus "
                   "padding)", fit["ok"] and len(fit["lines"] or []) == 1, fit)
            r.cell(cid.replace("NOTICE-", "NOTICE-even-"), "the same clear columns left and right of the letters "
                   "(within 1)", fit["even"], fit)
            q(g, {"cmd": "report_hide_notice"})
            time.sleep(0.3)
        ctx["failed_w"] = (r.ev["NOTICE-failed"].get("rect") or {}).get("w")
        must(g, {"cmd": "report_notice", "kind": "battle", "outcome": "pending", "repaired": True})
        r.ev["NOTICE-desync"] = fit = notice_fit(g, d, "notice-desync.png")
        r.cell("NOTICE-desync", "the desync notice's box ends 3-5 pixels after its widest line", fit["ok"]
               and len(fit["lines"] or []) == 2, fit)
        r.cell("NOTICE-even-desync", "the same clear columns left and right of the letters (within 1)", fit["even"], fit)
        q(g, {"cmd": "report_hide_notice"})
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    finally:
        relay.status = 200
    r.end(results)


# ---- boots B and H ---------------------------------------------------------------------------------------------------

def boot_battle(g, d):
    try:
        must(g, {"cmd": "open_new_battle"})
        wait("NewBattleState", lambda: session.has_state(g, "NewBattleState"), W_BOOT)
        must(g, {"cmd": "set_seed", "seed": SEED})
        must(g, {"cmd": "newbattle_ok"})
        wait("the battle generated", lambda: any(session.has_state(g, s) for s in
                                                 ("BriefingState", "InventoryState", BATTLE)), W_BATTLE)
        if session.has_state(g, "BriefingState"):
            must(g, {"cmd": "close_briefing"})
        wait("the equip screen", lambda: session.has_state(g, "InventoryState"), 30)
        session.dismiss_battle_start_overlays(g)
        wait("the battlescape idle", lambda: top(g) == BATTLE and session.battle_state(g).get("pendingStates") == 0, 30)
        return True
    except Exception as e:  # noqa: BLE001 - one CAPTURE line, the rows fail "boot"
        print("CAPTURE boot battle: %s" % js({"error": short(e, 300), "stack": tcr.stack(g)}), flush=True)
        return False


def battle_form(g, d):
    """the battle pause menu (its key), REPORT BUG, ADD SCREENSHOT -> the stack under the mode"""
    key(g, read_key(d, "keyBattleOptions"))
    wait("the battle pause menu", lambda: top(g) == PAUSE)
    pause_click(g, BUG)
    click_add(g)
    wait("the form closed", lambda: FORM not in stack(g))
    time.sleep(0.5)
    return stack(g)


def row_battle(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("BATTLE", ["BATTLE-mode", "BATTLE-shot"])
    try:
        r.ev["under"] = battle_form(g, d)
        r.ev["border"] = border_red(window_shot(g, d, "mode-battle.png"))
        r.cell("BATTLE-mode", "the battlescape on top under the mode, the border red", r.ev["under"][-1:] == [BATTLE]
               and mode(g).get("active") is True and r.ev["border"] >= 0.9, r.ev)
        key(g, shot_key(g, d))
        wait_form(g, "the form over the battle")
        s, st = fs(g), stack(g)
        shots, f = s.get("shots") or [], s.get("frame") or {}
        r.ev.update({"stack": st, "shots": shots, "frame": f})
        r.cell("BATTLE-shot", "the form over the battlescape, one shot of the battle frame's size, screen BattlescapeState",
               st[-2:] == [BATTLE, FORM] and len(shots) == 1 and shots[0].get("width") == f.get("w")
               and shots[0].get("height") == f.get("h") and shots[0].get("screen") == BATTLE, r.ev)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_frame32(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("FRAME32", ["FRAME32-overlay", "FRAME32-shot", "FRAME32-thumb"])
    try:
        must(g, {"cmd": "feedback_open", "kind": "bug"})
        click_add(g)
        wait("the mode", lambda: mode(g).get("active") is True)
        time.sleep(0.5)
        s = fs(g)
        r.ev["frame"] = f = s.get("frame") or {}
        r.ev["border"] = border_red(window_shot(g, d, "mode-menu-32bit.png"))
        r.cell("FRAME32-overlay", "a 32-bit frame and the border red", f.get("bpp") == 32 and r.ev["border"] >= 0.9, r.ev)
        key(g, shot_key(g, d))
        s = wait_form(g, "the form back over the main menu")
        time.sleep(0.4)
        shots = fs(g).get("shots") or []
        r.ev["shots"] = shots
        r.cell("FRAME32-shot", "one 24-bit shot of the frame's size", len(shots) == 1 and shots[0].get("depth") == 24
               and shots[0].get("width") == f.get("w") and shots[0].get("height") == f.get("h"), shots)
        pv = tprf.form(g).get("preview") or {}
        r.ev["preview"] = pv
        r.cell("FRAME32-thumb", "the preview shows shot 1", pv.get("shown") == 1 and bool(pv.get("centre")), pv)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_width2(ctx, results):
    """the same failed bug report notice on this second boot (no relay: the send fails offline)"""
    g = ctx["g"]
    r = Row("WIDTH2", ["NOTICE-boots"])
    try:
        escape_to(g, MENU)
        q(g, {"cmd": "report_hide_notice"})
        must(g, {"cmd": "feedback_set", "kind": "bug", "description": "Notice width."})
        must(g, {"cmd": "feedback_send", "kind": "bug"})
        wait("the failed send's notice drawn", lambda: tprf.notice(g).get("feedback") == "bug"
             and tprf.notice(g).get("visible") is True and (tprf.notice(g).get("rect") or {}).get("w", 0) > 0)
        n = tprf.notice(g)
        r.ev.update({"here": n.get("rect"), "lines": n.get("lines"), "geoscape boot w": ctx.get("failed_w")})
        r.cell("NOTICE-boots", "the failed bug report notice is as wide on this boot as on the geoscape boot",
               ctx.get("failed_w") is not None and (n.get("rect") or {}).get("w") == ctx.get("failed_w"), r.ev)
        q(g, {"cmd": "report_hide_notice"})
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- boot C: co-op battle --------------------------------------------------------------------------------------------

def boot_coop_battle(ctx):
    host, client = ctx["host"], ctx["client"]
    try:
        raw.bring_up_lobby(host, client, COOP_PORT)
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        for gc in (host, client):
            wait("%s battlescape" % gc.name, lambda gc=gc: top(gc) == BATTLE, 60)
        return True
    except Exception as e:  # noqa: BLE001
        print("CAPTURE boot coop: %s" % js({"error": short(e, 300), "host": tcr.stack(host), "client": tcr.stack(client)}),
              flush=True)
        return False


def row_coop(ctx, results):
    host, client = ctx["host"], ctx["client"]
    r = Row("COOP", ["COOP-client", "COOP-host", "COOP-chat", "COOP-remind-below", "COOP-remind-clear"])
    try:
        h0, seen = stack(host), set()
        r.ev["host0"] = h0
        battle_form(client, client.user_dir)
        seen.add(tuple(stack(host)))
        before = Frame(client)
        # the host writes a chat line: the client shows it in its mini chat for a few seconds
        key(host, read_key(host.user_dir, "keyChat"))
        wait("the host's chat open", lambda: q(host, {"cmd": "battle_state"}).get("chatActive") is True, 5)
        for ch in "hello":
            key(host, ord(ch))
        key(host, 13)
        key(host, K_ESCAPE)
        mouse_to(client, *CHAT_MOUSE)
        time.sleep(0.5)
        live = Frame(client)
        cm = mode(client)
        seen.add(tuple(stack(host)))
        key(client, shot_key(client, client.user_dir))
        wait_form(client, "the client's form over its battle")
        seen.add(tuple(stack(host)))
        s, st = fs(client), stack(client)
        r.ev.update({"client": st, "shots": len(s.get("shots") or []), "hostSeen": [list(x) for x in seen]})
        r.cell("COOP-client", "the client's form over its battlescape with one shot",
               st[-2:] == [BATTLE, FORM] and r.ev["shots"] == 1, r.ev)
        r.cell("COOP-host", "the host's stack never changed", seen == {tuple(h0)}, r.ev)
        cap = newest_capture(client)
        red_i = live.red()
        skip = live.near(red_i, 0, 0, live.w, live.h) | before.near(red_i, 0, 0, before.w, before.h)
        chat_box = (8, 8, 262, 34)
        drew = frame_diff(before, live, chat_box, skip)
        cd = masked_diff(live, cap, chat_box, skip)
        r.ev["chat"] = {"box": chat_box, "chatPixels": len(drew), "differing": len(cd), "sample": cd[:8]}
        r.cell("COOP-chat", "the capture holds the mini chat's line: its pixels match the drawn frame",
               len(drew) >= 10 and not cd, r.ev["chat"])
        rem = cm.get("reminder") or {}
        rr = rem.get("rect") or {}
        chat_bottom = cm.get("chatBottom") or 0
        r.ev["remind"] = {"reminder": rem, "chatBottom": chat_bottom}
        r.cell("COOP-remind-below", "the chat drawn (chatBottom > 10) and the reminder shown with its letters from 2 rows "
               "below the chat's lowest line", chat_bottom > 10 and rem.get("shown") is True and rr.get("h", 0) > 0
               and rr.get("y", 0) + 2 >= chat_bottom + 2, r.ev["remind"])
        rows_box = (8, 8, 262, chat_bottom if chat_bottom > 10 else chat_box[3])
        clear = masked_diff(live, cap, rows_box, set())
        r.ev["remindClear"] = {"box": rows_box, "differing": len(clear), "sample": clear[:8]}
        r.cell("COOP-remind-clear", "the drawn frame's chat rows match the capture (no reminder pixel on the chat)",
               rem.get("shown") is True and not clear, r.ev["remindClear"])
        if EVIDENCE:
            shutil.copyfile(os.path.join(s.get("folder", ""), (s.get("shots") or [{}])[-1].get("file", "")),
                            os.path.join(EVIDENCE, "captured-battle-with-chat.png"))
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- boot S: a partner base held by a popup under the form ----------------------------------------------------------

class HoldersBoot:
    def __init__(self):
        self.host = GameClient("shot-holders-host", None, make_user_dir("player_report_shot_holders_host"))
        self.client = GameClient("shot-holders-client", None, make_user_dir("player_report_shot_holders_client"))
        self.sc = {}


def row_holders(ctx, results):
    b, st = ctx["b"], ctx["st"]
    h, c = b.host, b.client
    r = Row("HOLDERS", ["HOLDERS-dangle", "HOLDERS-closed", "HOLDERS-form"])
    try:
        cc = rbh.census(c)
        hb3 = next((m for m in rbh.partner(cc) if m[1] == "HostBase3"), None)
        if not (hb3 and cc["stack"] == [GEO]):
            raise Stop("client %s, HostBase3 %s" % (cc["stack"], hb3))
        rbh.globe(c, centerLon=hb3[4], centerLat=hb3[5])
        rbh.zoom_to(c, rbh.ZOOM_MIN)
        rbh.must_click(c, "INTERCEPT", 10)
        rbh.wait_top(c, "InterceptState", 5)
        session.wait_widget_ready(c, "CANCEL")
        rows = q(c, {"cmd": "intercept_list"}).get("rows", [])
        idx = next((i for i, x in enumerate(rows) if x.get("type") == "STR_INTERCEPTOR" and x.get("status") == "STR_READY"), None)
        tl = [w for w in q(c, {"cmd": "list_widgets"}).get("widgets", []) if (w.get("type") or "").endswith("::TextList")]
        if idx is None or len(tl) != 1:
            raise Stop("no READY interceptor row %s" % rows)
        rbh.inject(c, b.sc["client"], tl[0]["x"] + 30, tl[0]["y"] + 8 * idx + 4)
        wait("SelectDestinationState", lambda: top(c) == "SelectDestinationState", 5)
        rbh.globe_click(c, b.sc["client"], hb3[4], hb3[5], "SelectDestinationState", pick="HostBase3")
        time.sleep(0.3)
        must(c, {"cmd": "feedback_set", "kind": "bug", "description": DRAFT})
        must(c, {"cmd": "feedback_open", "kind": "bug"})
        wait_form(c)
        p0 = r.ev["P0"] = {"stack": stack(c), "pmc": rbh.pmc(c)}
        if p0["stack"][-3:] != ["SelectDestinationState", "ConfirmDestinationState", FORM] or rbh.pmc2(p0["pmc"]) != [1, 0]:
            raise Stop("P0: client %s, PMC %s (want the form over ConfirmDestinationState, holders 1, dangling 0)"
                       % (p0["stack"], p0["pmc"]))
        dm = r.ev["dismantle"] = rbh.dismantle(h, b.sc["host"], "HostBase3")
        if "HostBase3" in dm["ownAfterOk"]:
            raise Stop("the host still has HostBase3: %s" % dm["ownAfterOk"])
        rbh.must_click(h, "GEOSCAPE", 10)
        rbh.wait_top(h, GEO, 15)
        r.ev["trace"], p1 = rbh.settle(c, rbh.DEL_SETTLE)
        r.ev["P1"] = p1
        r.cell("HOLDERS-dangle", "no screen holds a deleted target", p1["pmc"].get("dangling") == 0, p1["pmc"])
        r.cell("HOLDERS-closed", "ConfirmDestinationState gone, the form over SelectDestinationState",
               "ConfirmDestinationState" not in p1["stack"] and p1["stack"][-2:] == ["SelectDestinationState", FORM],
               p1["stack"])
        r.ev["form"] = ro = reopened_ok(c)
        r.cell("HOLDERS-form", "the form holds the draft, description focused, caret at the end", ro["ok"], ro)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- boot P: the client's "Saving..." under the form -----------------------------------------------------------------

def dialog_code(g):
    return q(g, {"cmd": "coop_dialog_info"}).get("code")


def row_saving(ctx, results):
    h, c = ctx["host"], ctx["client"]
    r = Row("SAVING", ["SAVING-closed", "SAVING-form"])
    crash0 = tcr.crash_names()
    try:
        on = q(c, {"cmd": "force_stream_key_miss", "on": True})
        if not on.get("ok"):
            raise Stop("force_stream_key_miss on: %s" % on)
        try:
            must(h, {"cmd": "save_game_ui", "type": "quick"})
            wait("the client's Saving... (53)", lambda: top(c) == "CoopState" and dialog_code(c) == 53, 20)
            must(c, {"cmd": "feedback_set", "kind": "bug", "description": DRAFT})
            must(c, {"cmd": "feedback_open", "kind": "bug"})
            wait_form(c)
            r.ev["P0"] = {"client": stack(c), "host": stack(h)}
        finally:
            r.ev["off"] = q(c, {"cmd": "force_stream_key_miss", "on": False})
        wait("the host's save written", lambda: top(h) == GEO, 30)
        time.sleep(2.0)
        r.ev["P1"] = {"client": stack(c), "host": stack(h)}
        r.cell("SAVING-closed", "no CoopState left on the client", "CoopState" not in r.ev["P1"]["client"], r.ev["P1"])
        r.ev["form"] = ro = reopened_ok(c)
        r.cell("SAVING-form", "the client's form on top with the draft, description focused, caret at the end",
               ro["ok"], ro)
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    finally:
        ctx["loop_crashes"] = loop_crashes(tcr.crash_names() - crash0)
        r.ev["loopCrashes"] = ctx["loop_crashes"]
    r.end(results)


def row_sendlift(ctx, results):
    h, c, relay = ctx["host"], ctx["client"], ctx["relay"]
    r = Row("SENDLIFT", ["SENDLIFT-closed", "SENDLIFT-top", "SENDLIFT-free"])
    crash0 = tcr.crash_names()
    try:
        escape_to(c, GEO)
        n0 = relay.count()
        relay.delay = SEND_HOLD
        on = q(c, {"cmd": "force_stream_key_miss", "on": True})
        if not on.get("ok"):
            raise Stop("force_stream_key_miss on: %s" % on)
        try:
            must(h, {"cmd": "save_game_ui", "type": "quick"})
            wait("the client's Saving... (53)", lambda: top(c) == "CoopState" and dialog_code(c) == 53, 20)
            must(c, {"cmd": "feedback_set", "kind": "bug", "description": DRAFT})
            must(c, {"cmd": "feedback_open", "kind": "bug"})
            s = wait_form(c)
            time.sleep(0.25)
            tprf.click_rect(c, s, s["form"]["buttons"]["send"]["rect"])
            wait("the send dialog sending", lambda: (tprf.ffs(c).get("dialog") or {}).get("phase") == "sending"
                 and relay.count() > n0)
            r.ev["P0"] = {"client": stack(c), "host": stack(h)}
        finally:
            r.ev["off"] = q(c, {"cmd": "force_stream_key_miss", "on": False})
        wait("the host's save written", lambda: top(h) == GEO, 30)
        time.sleep(1.5)
        st, ff = stack(c), tprf.ffs(c)
        dlg, frm = ff.get("dialog") or {}, ff.get("form") or {}
        r.ev["P1"] = {"client": st, "dialog": {k: dlg.get(k) for k in ("open", "phase", "text")},
                      "description": (frm.get("description") or {}).get("text")}
        r.cell("SENDLIFT-closed", "no CoopState left on the client", "CoopState" not in st, r.ev["P1"])
        r.cell("SENDLIFT-top", "the form and its send dialog back on top, the dialog in the send's phase (sending, or "
               "done if the send ended), the form holds the draft", st[-2:] == [FORM, "FeedbackDialogState"]
               and dlg.get("phase") in ("sending", "done")
               and r.ev["P1"]["description"] == DRAFT, r.ev["P1"])
        wait("the thanks", lambda: (tprf.ffs(c).get("dialog") or {}).get("phase") == "done", SEND_HOLD + 15)
        d2 = tprf.ffs(c)
        time.sleep(0.25)
        tprf.click_rect(c, d2, d2["dialog"]["button"]["rect"])
        wait("back on the geoscape", lambda: top(c) == GEO)
        time.sleep(0.5)
        r.ev["P2"] = {"client": stack(c), "status": fs(c).get("status"), "description": fs(c).get("description")}
        r.cell("SENDLIFT-free", "RETURN TO GAME leaves the client's geoscape alone, the report sent and the draft emptied",
               r.ev["P2"]["client"] == [GEO] and r.ev["P2"]["status"] == "sent" and r.ev["P2"]["description"] == "",
               r.ev["P2"])
    except Stop as e:
        r.end(results, "stopped: %s" % e)
        return
    finally:
        relay.delay = 0.0
        ctx["loop_crashes_lift"] = loop_crashes(tcr.crash_names() - crash0)
        r.ev["loopCrashes"] = ctx["loop_crashes_lift"]
    r.end(results)


def loop_crashes(names):
    """the crash files among @a names whose text holds "Error in loopData": the client's stream thread writes one when the
    held save stream misses its key once (a known log-once retry, not a crash)"""
    out = []
    for n in sorted(names):
        try:
            with open(os.path.join(harness.CRASH_DIR, n), "r", encoding="utf-8", errors="replace") as f:
                if "Error in loopData" in f.read():
                    out.append(n)
        except OSError:
            pass
    return out


# ---- main ------------------------------------------------------------------------------------------------------------

ROWS = {
    "G0": {"CONNECT": ["CONNECT-closed", "CONNECT-form"], "REMIND": ["REMIND-nostrip", "REMIND-hover", "REMIND-back",
                                                                                         "REMIND-place"],
           "CONTENT": ["CONTENT-notice", "CONTENT-cursor", "CONTENT-clean"]},
    "G": {"ADD": ["ADD-popped", "ADD-mode", "ADD-border"], "KEY": ["KEY-form", "KEY-shot", "KEY-clean", "KEY-noscreen"],
          "CANCEL": ["CANCEL-back"], "OPTIONS": ["OPTIONS-screen"], "PAUSEEND": ["PAUSEEND-ended"],
          "NOPAUSE": ["NOPAUSE-geo"], "FULL": ["FULL-refused"],
          "F12": ["F12-writes"], "NOKEY": ["NOKEY-status"], "NOTICE": ["NOTICE-sent", "NOTICE-failed", "NOTICE-desync",
                                                                 "NOTICE-even-sent", "NOTICE-even-failed",
                                                                 "NOTICE-even-desync"]},
    "B": {"BATTLE": ["BATTLE-mode", "BATTLE-shot"]},
    "H": {"FRAME32": ["FRAME32-overlay", "FRAME32-shot", "FRAME32-thumb"], "WIDTH2": ["NOTICE-boots"]},
    "C": {"COOP": ["COOP-client", "COOP-host", "COOP-chat", "COOP-remind-below", "COOP-remind-clear"]},
    "S": {"HOLDERS": ["HOLDERS-dangle", "HOLDERS-closed", "HOLDERS-form"]},
    "P": {"SAVING": ["SAVING-closed", "SAVING-form"], "SENDLIFT": ["SENDLIFT-closed", "SENDLIFT-top", "SENDLIFT-free"]},
}
ALL_CELLS = [c for rows in ROWS.values() for cs in rows.values() for c in cs] + ["no_crash"]


def fail_boot(boot, results, why):
    for rid, cells in ROWS[boot].items():
        Row(rid, cells).end(results, "boot: %s" % why)


def two(names, dirs):
    return {"host": GameClient(names[0], None, make_user_dir(dirs[0])),
            "client": GameClient(names[1], None, make_user_dir(dirs[1]))}


def shut_all(gcs, rcs):
    for gc in gcs:
        if gc.proc is not None:
            tprs.shut(gc, rcs)


def main():
    t0, c0, crash0, results, rcs, walls = time.time(), tcr.cpu_now(), tcr.crash_names(), {}, {}, {}
    print("[test_player_report_screenshot] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE,
                                                                       harness.cpu_load()), flush=True)
    # G: solo, main menu then the geoscape
    t = time.time()
    d = make_user_dir("player_report_shot_geo")
    widths = {}
    with MockRelay() as relay:
        g = tprs.spawn("player-report-shot-geo", d, relay.url)
        if tprs.boot_menu(g, d):
            ctx = {"g": g, "d": d, "key": shot_key(g, d), "relay": relay}
            for fn in (row_connect, row_remind, row_content):
                tprs.run_row(fn, ctx, results)
            if tprs.to_geoscape(g):
                for fn in (row_add, row_key, row_cancel, row_options, row_pauseend, row_nopause, row_full, row_f12,
                           row_nokey, row_notice):
                    tprs.run_row(fn, ctx, results)
                widths["failed_w"] = ctx.get("failed_w")
            else:
                fail_boot("G", results, "the geoscape not reached (see the CAPTURE line)")
        else:
            fail_boot("G0", results, "the main menu not reached")
            fail_boot("G", results, "the main menu not reached")
        tprs.shut(g, rcs)
    walls["geo"] = round(time.time() - t, 1)
    # B: solo battle
    t = time.time()
    d = make_user_dir("player_report_shot_battle")
    g = tprs.spawn("player-report-shot-battle", d, None)
    if tprs.boot_menu(g, d) and boot_battle(g, d):
        tprs.run_row(row_battle, {"g": g, "d": d}, results)
    else:
        fail_boot("B", results, "the battle not reached (see the CAPTURE line)")
    tprs.shut(g, rcs)
    walls["battle"] = round(time.time() - t, 1)
    # H: a 32-bit frame
    t = time.time()
    d = make_user_dir("player_report_shot_hqx", options={"useHQXFilter": True})
    g = tprs.spawn("player-report-shot-hqx", d, None)
    if tprs.boot_menu(g, d):
        ctx = {"g": g, "d": d, "failed_w": widths.get("failed_w")}
        tprs.run_row(row_frame32, ctx, results)
        tprs.run_row(row_width2, ctx, results)
    else:
        fail_boot("H", results, "the main menu not reached")
    tprs.shut(g, rcs)
    walls["hqx"] = round(time.time() - t, 1)
    # C: co-op battle
    t = time.time()
    ctx = two(("shot-coop-host", "shot-coop-client"), ("player_report_shot_coop_host", "player_report_shot_coop_client"))
    if boot_coop_battle(ctx):
        tprs.run_row(row_coop, ctx, results)
    else:
        fail_boot("C", results, "the co-op battle not reached (see the CAPTURE line)")
    shut_all((ctx["client"], ctx["host"]), rcs)
    walls["coop"] = round(time.time() - t, 1)
    # S: a popup holding a partner base, under the form
    t = time.time()
    b, st = HoldersBoot(), {}
    rbh.KEY = HOLDERS_KEY
    try:
        rbh.bring_up(b, st)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        print("CAPTURE boot holders: %s" % js({"error": short(e, 300), "host": tcr.stack(b.host),
                                                "client": tcr.stack(b.client)}), flush=True)
    if ok:
        tprs.run_row(row_holders, {"b": b, "st": st}, results)
    else:
        fail_boot("S", results, "the co-op campaign not reached (see the CAPTURE line)")
    shut_all((b.client, b.host), rcs)
    walls["holders"] = round(time.time() - t, 1)
    # P: the client's Saving... under the form
    t = time.time()
    ctx = two(("shot-pvp-host", "shot-pvp-client"), ("player_report_shot_pvp_host", "player_report_shot_pvp_client"))
    relay = MockRelay().__enter__()
    ctx["relay"] = relay
    try:
        ctx["host"].spawn()
        os.environ["OXC_REPORT_URL"] = relay.url  # the client's reports go to the mock relay
        try:
            ctx["client"].spawn()
        finally:
            os.environ.pop("OXC_REPORT_URL", None)
        for gc in (ctx["host"], ctx["client"]):
            gc.connect(timeout=W_BOOT)
        PF.start_pvp_campaign(ctx["host"], ctx["client"], PVP_KEY, alien_player="host")
        geo.slow_clock(ctx["host"], ctx["client"])
        time.sleep(2.0)
        for gc in (ctx["host"], ctx["client"]):
            geo.drain_popups(gc)
        ok = True
    except Exception as e:  # noqa: BLE001
        ok = False
        print("CAPTURE boot pvp: %s" % js({"error": short(e, 300), "host": tcr.stack(ctx["host"]),
                                            "client": tcr.stack(ctx["client"])}), flush=True)
    if ok:
        tprs.run_row(row_saving, ctx, results)
        tprs.run_row(row_sendlift, ctx, results)
    else:
        fail_boot("P", results, "the PvP campaign not reached (see the CAPTURE line)")
    shut_all((ctx["client"], ctx["host"]), rcs)
    relay.__exit__(None, None, None)
    walls["pvp"] = round(time.time() - t, 1)

    expected, loop = set(), []
    for one in (ctx.get("loop_crashes") or [], ctx.get("loop_crashes_lift") or []):
        loop += one
        if len(one) == 1:
            expected |= set(one)
    new = sorted(tcr.crash_names() - crash0 - expected)
    results["no_crash"] = not new and all(rc == 0 for rc in rcs.values()) and len(rcs) == 9
    print("%s no_crash: no new crash_* file but one loopData retry in each of the SAVING and SENDLIFT rows, and every boot exited 0 (seen: new %s, "
          "loopData in SAVING and SENDLIFT %s, exit codes %s)" % ("PASS" if results["no_crash"] else "FAIL", new, loop, rcs), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_player_report_screenshot: %d/%d cells passed (fail=%s) in %.1fs (boots %s), cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, walls, tcr.cpu_pct(c0, tcr.cpu_now())),
        flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
