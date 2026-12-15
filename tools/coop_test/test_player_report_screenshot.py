"""test_player_report_screenshot.py: screenshot mode for bug reports and feature requests.
ADD SCREENSHOT on the form closes it (and the pause menu under it), a red frame and a two-line reminder show over the
game, the screenshot key captures the frame at the base resolution and brings the form back with the new shot, and
Shift plus the key brings it back without one. Also the co-op screens that close a dialog the open form covers: the
form closes, the dialog closes, and the form opens again on top with the draft kept.
Six boots (one run, in the foreground, no skip path):
  G  solo, user dir player_report_shot_geo: rows CONNECT at the main menu, then on the geoscape ADD, KEY, CANCEL,
     OPTIONS, PAUSEEND, NOPAUSE, FULL, F12, NOKEY
  B  solo battle (seed SEED), user dir player_report_shot_battle: row BATTLE
  H  the HQX filter on (a 32-bit frame), main menu, user dir player_report_shot_hqx: row FRAME32
  C  co-op skirmish battle (port COOP_PORT), host and client: row COOP
  S  co-op campaign (key HOLDERS_KEY), host and client, the partner base HostBase3: row HOLDERS
  P  PvP campaign, the host plays the aliens (key PVP_KEY): row SAVING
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
  FULL     10 shots: ADD SCREENSHOT starts no mode and a dialog over the form says the report is full (FULL-refused)
  F12      the form closed and no mode: the key writes a screenNNN.png (F12-writes)
  NOKEY    no screenshot key bound (set_option): ADD SCREENSHOT starts no mode, the form stays and a dialog over it asks
     for a key (NOKEY-status)
  BATTLE   the battle pause menu's REPORT BUG, ADD SCREENSHOT, the key:
     BATTLE-mode  the battlescape alone under the mode
     BATTLE-shot  the form over the battlescape with one shot of the battle frame's size, screen BattlescapeState
  FRAME32  the form over the main menu, ADD SCREENSHOT, the key, with a 32-bit frame:
     FRAME32-overlay  the window shot's outer rows and columns are red in the mode
     FRAME32-shot     one 24-bit shot of the frame's size
     FRAME32-thumb    the form's preview shows the shot
  COOP     the client's battle pause menu, REPORT BUG, ADD SCREENSHOT, the key:
     COOP-client  the client's form over its battlescape with one shot
     COOP-host    the host's stack never changed while the client did it
  HOLDERS  the client's ConfirmDestinationState on the partner base HostBase3, the bug form opened over it, the host
     dismantles HostBase3 (popup_mirror_check counts the screens that hold a target that no list holds any more):
     HOLDERS-dangle  no screen holds a deleted target
     HOLDERS-closed  the ConfirmDestinationState is gone, the form is on top over SelectDestinationState
     HOLDERS-form    the reopened form holds the draft's text, the description focused with the caret at its end
  SAVING   the client's stream held (force_stream_key_miss), a host save: the client's "Saving..." (53), the bug form
     opened over it, the stream released:
     SAVING-closed  the client has no CoopState left once the host's save is written
     SAVING-form    the client's top is the reopened form with the draft's text, description focused, caret at its end
  no_crash  no new crash_* file and every boot exited 0; the one exception is the SAVING row's single "Error in loopData"
     file (the held save stream's key miss is retried and logged once, as test_save_during_naming counts it)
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
from test_inventory_held import read_key  # noqa: E402

POLL, W_BOOT, W_STEP, W_BATTLE = 0.1, 60.0, 15.0, 180.0
K_ESCAPE, SEED = 27, 1
COOP_PORT, HOLDERS_KEY, PVP_KEY, DEAD_PORT = "45371", "45372", "45373", "45374"
GEO, BATTLE, PAUSE, FORM, MENU = "GeoscapeState", "BattlescapeState", "PauseState", "FeedbackState", "MainMenuState"
BUG, CANCEL_TXT, GAME_OPTS = "REPORT BUG", "CANCEL", "GAME OPTIONS"
FULL_TEXT = "A report holds at most 10 screenshots."                         # STR_COOP_FEEDBACK_FULL
NOKEY_TEXT = "Set a Screenshot key in the controls options first."           # STR_COOP_FEEDBACK_NO_SCREENSHOT_KEY
DRAFT = "The craft list shows a craft twice.\nSecond line."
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
    r = Row("COOP", ["COOP-client", "COOP-host"])
    try:
        h0, seen = stack(host), set()
        r.ev["host0"] = h0
        battle_form(client, client.user_dir)
        seen.add(tuple(stack(host)))
        key(client, shot_key(client, client.user_dir))
        wait_form(client, "the client's form over its battle")
        seen.add(tuple(stack(host)))
        s, st = fs(client), stack(client)
        r.ev.update({"client": st, "shots": len(s.get("shots") or []), "hostSeen": [list(x) for x in seen]})
        r.cell("COOP-client", "the client's form over its battlescape with one shot",
               st[-2:] == [BATTLE, FORM] and r.ev["shots"] == 1, r.ev)
        r.cell("COOP-host", "the host's stack never changed", seen == {tuple(h0)}, r.ev)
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
    "G0": {"CONNECT": ["CONNECT-closed", "CONNECT-form"]},
    "G": {"ADD": ["ADD-popped", "ADD-mode", "ADD-border"], "KEY": ["KEY-form", "KEY-shot", "KEY-clean", "KEY-noscreen"],
          "CANCEL": ["CANCEL-back"], "OPTIONS": ["OPTIONS-screen"], "PAUSEEND": ["PAUSEEND-ended"],
          "NOPAUSE": ["NOPAUSE-geo"], "FULL": ["FULL-refused"], "F12": ["F12-writes"], "NOKEY": ["NOKEY-status"]},
    "B": {"BATTLE": ["BATTLE-mode", "BATTLE-shot"]},
    "H": {"FRAME32": ["FRAME32-overlay", "FRAME32-shot", "FRAME32-thumb"]},
    "C": {"COOP": ["COOP-client", "COOP-host"]},
    "S": {"HOLDERS": ["HOLDERS-dangle", "HOLDERS-closed", "HOLDERS-form"]},
    "P": {"SAVING": ["SAVING-closed", "SAVING-form"]},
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
    g = tprs.spawn("player-report-shot-geo", d, None)
    if tprs.boot_menu(g, d):
        ctx = {"g": g, "d": d, "key": shot_key(g, d)}
        tprs.run_row(row_connect, ctx, results)
        if tprs.to_geoscape(g):
            for fn in (row_add, row_key, row_cancel, row_options, row_pauseend, row_nopause, row_full, row_f12, row_nokey):
                tprs.run_row(fn, ctx, results)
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
        tprs.run_row(row_frame32, {"g": g, "d": d}, results)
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
    try:
        for gc in (ctx["host"], ctx["client"]):
            gc.spawn()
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
    else:
        fail_boot("P", results, "the PvP campaign not reached (see the CAPTURE line)")
    shut_all((ctx["client"], ctx["host"]), rcs)
    walls["pvp"] = round(time.time() - t, 1)

    loop = ctx.get("loop_crashes") or []
    expected = set(loop) if len(loop) == 1 else set()
    new = sorted(tcr.crash_names() - crash0 - expected)
    results["no_crash"] = not new and all(rc == 0 for rc in rcs.values()) and len(rcs) == 9
    print("%s no_crash: no new crash_* file but the SAVING row's one loopData retry, and every boot exited 0 (seen: new %s, "
          "loopData in SAVING %s, exit codes %s)" % ("PASS" if results["no_crash"] else "FAIL", new, loop, rcs), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_player_report_screenshot: %d/%d cells passed (fail=%s) in %.1fs (boots %s), cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, walls, tcr.cpu_pct(c0, tcr.cpu_now())),
        flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
