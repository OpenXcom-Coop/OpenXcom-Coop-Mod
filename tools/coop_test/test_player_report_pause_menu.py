"""test_player_report_pause_menu.py: REPORT BUG and REQUEST FEATURE in the pause menu (PauseState), over the geoscape
and over a battle. Every click, key and mouse press is a real SDL event (click_widget, inject_input); list_widgets reads
the menu (each button's rect, caption, visible / hidden, and for the two report buttons the icon: its name, its 9x9 box,
its colour and its pixels read back from the button's surface, the count of label pixels in that colour, pressed);
feedback_form_state reads the form a button opens. The window screenshots are PNGs in each boot's user dir
(pause-geo-idle.png, pause-geo-pressed.png, pause-battle-idle.png, pause-battle-pressed.png).
Boots, rows and cells:
  geo     solo campaign on the geoscape, clock at its slowest (user dir player_report_pause_geo); the menu opened by a
          click on the geoscape's OPTIONS
    GEO    GEO-layout    window 216x184 at (20, 8); eight 180x16 buttons 18 pixels apart, 18 in from the window's left
                         edge, top to bottom LOAD GAME, SAVE GAME, ABANDON GAME, GAME OPTIONS, HOTSEAT (a solo campaign's
                         CO-OP button; CO-OP over a battle), REPORT BUG,
                         REQUEST FEATURE, CANCEL, all inside the 5-pixel frame; the version line and the title inside
                         the frame above the first button, one above the other
           GEO-buttons   REPORT BUG and REQUEST FEATURE visible and shown, icons "bug" and "lightbulb"
           GEO-icons     each icon box 4 pixels in from the button's left edge, vertically centred; its pixels are the
                         icon's mask (below); the label holds pixels of the icon's colour (the text colour)
           GEO-screen    the window screenshot shows each mask: one colour on its X cells, another on its . cells
           GEO-bug       a click on REPORT BUG opens the bug form over the pause menu
           GEO-feature   Escape closes it back to the pause menu; a click on REQUEST FEATURE opens the feature form
    PRESS  PRESS-held    the mouse held down on REPORT BUG: the button pressed, the mask in a new colour that the label
                         also holds (the inverted text colour), the screenshot shows the mask; no form
           PRESS-release released off the button: not pressed, the icon in its first colour again, no form opened
  battle  solo New Battle, set_seed 1, settled at turn 1 (user dir player_report_pause_battle); the menu opened by the
          battle options key
    BATTLE BATTLE-layout BATTLE-buttons BATTLE-icons BATTLE-screen  as GEO's, the window at (52, 8)
           BATTLE-press  held: pressed, mask, new colour in the label too; released off the button: no form
           BATTLE-bug    a click on REPORT BUG opens the bug form over the pause menu, in the battle's colours
           BATTLE-feature  Escape back; a click on REQUEST FEATURE opens the feature form
    HOOK   HOOK-host-menu  open_pause_coop (a PauseState built by the test server, then its CO-OP click) leaves the
                         host window over the pause menu
           HOOK-buttons  with the host window popped, that pause menu has the eight-row layout and both report
                         buttons shown with their icons
    BUSY   BUSY-shown    a soldier walking (pendingStates > 0), open_pause_coop builds the menu: GAME OPTIONS hidden
                         (the menu saw the running action) and both report buttons shown
  coop    SEPARATE ironman co-op campaign (user dirs player_report_pause_host / _client, lobby key 45370)
    COOP   IRON-host     the host's pause menu hides LOAD GAME and SAVE GAME and shows SAVE AND ABANDON GAME (an
                         ironman game) and shows both report buttons with their icons
           CLIENT-shown  the client's pause menu hides LOAD GAME and SAVE GAME and shows both report buttons
  no_crash  no new crash_* file and every boot exited 0
Masks (X = icon pixel):
  bug        ..X...X.. ...X.X... ..XXXXX.. X.X.X.X.X .XXX.XXX. X.XX.XX.X .XXX.XXX. X.XXXXX.X ...XXX...
  lightbulb  ...XXX... ..X...X.. .X..X..X. .X.X.X.X. .X..X..X. ..X.X.X.. ...XXX... ...XXX... ....X....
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
import session  # noqa: E402
import test_crash_reporter as tcr  # noqa: E402
import test_player_report_send as tprs  # noqa: E402
import test_solo_ironman_pause as tsip  # noqa: E402
import test_solo_pause_save_guard as tspg  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from png_helper import read_png  # noqa: E402
from test_inventory_held import read_key  # noqa: E402

POLL, W_BOOT, W_STEP, W_SHOWN, W_BATTLE, W_QUIET = 0.05, 60.0, 10.0, 10.0, 180.0, 0.4
K_ESCAPE = 27
GEO, BATTLE, PAUSE, FORM, HOST_MENU = "GeoscapeState", "BattlescapeState", "PauseState", "FeedbackState", "HostMenu"
BUG, FEATURE, CANCEL, OPTS = "REPORT BUG", "REQUEST FEATURE", "CANCEL", "GAME OPTIONS"
LOAD, SAVE, ABANDON, SAA = "LOAD GAME", "SAVE GAME", "ABANDON GAME", "SAVE AND ABANDON GAME"
ORDER = [LOAD, SAVE, ABANDON, OPTS, "CO-OP", BUG, FEATURE, CANCEL]
MASKS = {
    "bug": ["..X...X..", "...X.X...", "..XXXXX..", "X.X.X.X.X", ".XXX.XXX.", "X.XX.XX.X", ".XXX.XXX.", "X.XXXXX.X",
            "...XXX..."],
    "lightbulb": ["...XXX...", "..X...X..", ".X..X..X.", ".X.X.X.X.", ".X..X..X.", "..X.X.X..", "...XXX...",
                  "...XXX...", "....X...."],
}
ICON_OF = {BUG: "bug", FEATURE: "lightbulb"}
WINDOW_X = {"geo": 20, "battle": 52}
WINDOW_Y, WINDOW_W, WINDOW_H, FRAME = 8, 216, 184, 5
BUTTON_W, BUTTON_H, PITCH, BUTTON_IN, ICON_IN, ICON = 180, 16, 18, 18, 4, 9
SEED, COOP_KEY = 1, "45370"
q, js, short, bare = tcr.q, tcr.js, tcr.short, tcr.bare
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


def top(g):
    s = tcr.stack(g)
    return s[-1] if s else None


# ---- the pause menu read ---------------------------------------------------------------------------------------------

def menu(g):
    """the top state's widgets: the one Window, the captioned buttons top to bottom, the Text lines (a Text is an
    InteractiveSurface too, so buttons are the captioned interactive widgets that are not Text)"""
    r = q(g, {"cmd": "list_widgets"})
    ws = r.get("widgets") or []
    wins = [w for w in ws if bare(w.get("type")) == "Window"]
    return {"state": bare(r.get("state")), "window": wins[0] if len(wins) == 1 else None,
            "buttons": sorted([w for w in ws if w.get("interactive") and "text" in w and bare(w.get("type")) != "Text"],
                              key=lambda w: w.get("y", 0)),
            "texts": [w for w in ws if bare(w.get("type")) == "Text"]}


def button(m, caption):
    return next((b for b in m["buttons"] if b.get("text") == caption), None)


def shown(b):
    return bool(b) and b.get("visible") is True and b.get("hidden") is False


def icon_drawn(b):
    return bool(b) and b.get("iconRows") == MASKS.get(ICON_OF.get(b.get("text")))


def pause_menu(g, timeout=W_SHOWN):
    """poll until PauseState is on top with REPORT BUG, REQUEST FEATURE and CANCEL shown and both icons drawn, then the
    click settle -> (menu, seconds); (the last read, None) on a timeout"""
    t0, last = time.time(), None
    while time.time() - t0 < timeout:
        last = menu(g)
        if last["state"] == PAUSE and all(shown(button(last, c)) for c in (BUG, FEATURE, CANCEL)) \
                and all(icon_drawn(button(last, c)) for c in (BUG, FEATURE)):
            time.sleep(0.25)
            return menu(g), round(time.time() - t0, 2)
        time.sleep(POLL)
    return last, None


def brief(m):
    """the menu as one evidence value"""
    def bb(b):
        out = [b.get("text"), b.get("visible"), b.get("hidden"), [b.get(k) for k in ("x", "y", "w", "h")]]
        if "icon" in b:
            out.append({k: b.get(k) for k in ("icon", "iconRect", "iconColor", "iconLabelPixels", "pressed")})
        return out
    w = m.get("window") or {}
    return {"state": m.get("state"), "window": [w.get(k) for k in ("x", "y", "w", "h")],
            "buttons": [bb(b) for b in m.get("buttons", [])],
            "texts": [[t.get("text"), [t.get(k) for k in ("x", "y", "w", "h")]] for t in m.get("texts", [])]}


def layout(m, origin):
    """the eight-row layout -> (ok, what was seen)"""
    w, bs = m.get("window") or {}, m.get("buttons") or []
    wx, wy, ww, wh = (w.get(k) for k in ("x", "y", "w", "h"))
    caps = [b.get("text") for b in bs]
    want = [SAA if (c == ABANDON and SAA in caps) else c for c in ORDER]
    if origin == "geo":
        want = ["HOTSEAT" if c == "CO-OP" else c for c in want]  # a solo campaign's geoscape offers only hotseat
    seen = {"window": [wx, wy, ww, wh], "captions": caps,
            "rects": [[b.get(k) for k in ("x", "y", "w", "h")] for b in bs]}
    ok = (wx, wy, ww, wh) == (WINDOW_X[origin], WINDOW_Y, WINDOW_W, WINDOW_H) and caps == want
    if ok:
        ys = [b["y"] for b in bs]
        ok = (all(b.get("w") == BUTTON_W and b.get("h") == BUTTON_H and b.get("x") == wx + BUTTON_IN for b in bs)
              and all(ys[i + 1] - ys[i] == PITCH for i in range(len(ys) - 1))
              and ys[0] >= wy + FRAME and ys[-1] + BUTTON_H <= wy + wh - FRAME)
        texts = sorted(m.get("texts") or [], key=lambda t: t.get("y", 0))
        names = [t.get("text") for t in texts]
        seen["texts"] = [[t.get("text"), t.get("y"), t.get("h")] for t in texts]
        ok = ok and len(texts) == 2 and str(names[0]).startswith("OpenXcom") and names[1] == "OPTIONS" \
            and texts[0]["y"] >= wy + FRAME and texts[0]["y"] + texts[0]["h"] <= texts[1]["y"] \
            and texts[1]["y"] + texts[1]["h"] <= ys[0]
    return ok, seen


def buttons_ok(m):
    return all(shown(button(m, c)) and button(m, c).get("icon") == ICON_OF[c] for c in (BUG, FEATURE))


def icon_ok(b):
    """the icon's box, mask and colour on one report button"""
    if not b or "iconRect" not in b:
        return False
    r = b["iconRect"]
    return ((r.get("x"), r.get("y"), r.get("w"), r.get("h")) == (b["x"] + ICON_IN, b["y"] + (b["h"] - ICON) // 2,
                                                                  ICON, ICON)
            and icon_drawn(b) and (b.get("iconLabelPixels") or 0) > 0 and b.get("pressed") is False)


def icons_ev(m):
    return {c: {k: (button(m, c) or {}).get(k) for k in ("icon", "iconRect", "iconRows", "iconColor",
                                                          "iconLabelPixels", "pressed", "x", "y", "h")}
            for c in (BUG, FEATURE)}


def window_xy(sc, lx, ly):
    return int(lx * sc["xScale"] + sc["left"]), int(ly * sc["yScale"] + sc["top"])


def screen_icons(g, m, path, captions=(BUG, FEATURE)):
    """the window screenshot at path; per button the colours on the mask's X cells and on its . cells -> (ok, seen)"""
    if os.path.exists(path):
        os.remove(path)
    must(g, {"cmd": "screenshot", "path": path})
    data = wait_for("the screenshot file", lambda: tcr.read_bytes(path), W_STEP)
    width, height, depth, px = read_png(data)
    sc = ffs(g)["screen"]
    seen, ok = {"png": [width, height, depth], "screen": sc}, True
    for c in captions:
        b = button(m, c) or {}
        r, mask = b.get("iconRect") or {}, MASKS[ICON_OF[c]]
        xs, dots = set(), set()
        for row in range(ICON):
            for col in range(ICON):
                wx, wy = window_xy(sc, r.get("x", 0) + col + 0.5, r.get("y", 0) + row + 0.5)
                (xs if mask[row][col] == "X" else dots).add(tuple(px(wx, wy)))
        seen[c] = {"X": sorted(xs), ".": sorted(dots)}
        ok = ok and len(xs) == 1 and len(dots) == 1 and xs != dots
    return ok, seen


def click(g, caption):
    r = must(g, {"cmd": "click_widget", "match": caption})
    if r.get("text") != caption:
        raise Stop("click_widget %r clicked %r" % (caption, r.get("text")))


def form_on_pause(g, kind):
    """the form of kind on top, the pause menu right under it -> the probe"""
    def ok():
        s = ffs(g)
        f = s.get("form") or {}
        return s if (s.get("top") and f.get("kind") == kind and f.get("inited")
                     and (s.get("states") or [])[-2:] == [PAUSE, FORM]) else None
    try:
        return wait_for("the %s form over the pause menu" % kind, ok)
    except Stop:
        return ffs(g)


def form_seen(s):
    f = s.get("form") or {}
    return {"top": s.get("top"), "states": (s.get("states") or [])[-3:], "kind": f.get("kind"),
            "title": f.get("title"), "palette": f.get("paletteSource")}


def back_to_pause(g):
    """Escape on the form -> the pause menu ready again"""
    must(g, {"cmd": "inject_input", "kind": "key", "key": K_ESCAPE, "unicode": 27})
    wait_for("the form closed", lambda: not ffs(g).get("open"))
    m, secs = pause_menu(g)
    if secs is None:
        raise Stop("the pause menu not ready after the form closed: %s" % js(brief(m or {}))[:300])
    return m


def close_menu(g, under):
    """CANCEL on a ready pause menu -> `under` on top"""
    if top(g) == FORM:
        back_to_pause(g)
    if top(g) == PAUSE:
        if pause_menu(g)[1] is not None:
            click(g, CANCEL)
        wait_for("%s on top after CANCEL" % under, lambda: top(g) == under)


def forms_cells(r, g, prefix, palette=None):
    """REPORT BUG then REQUEST FEATURE from a ready pause menu: each opens its form over the menu"""
    click(g, BUG)
    s = form_on_pause(g, "bug")
    r.ev["bug"] = form_seen(s)
    r.cell(prefix + "-bug", "a click on %s opens the bug form over %s%s" % (BUG, PAUSE, (", colours %s" % palette)
                                                                           if palette else ""),
           s.get("top") and r.ev["bug"]["kind"] == "bug" and r.ev["bug"]["states"][-2:] == [PAUSE, FORM]
           and (palette is None or r.ev["bug"]["palette"] == palette), r.ev["bug"])
    back_to_pause(g)
    click(g, FEATURE)
    s = form_on_pause(g, "feature")
    r.ev["feature"] = form_seen(s)
    r.cell(prefix + "-feature", "Escape back to %s; a click on %s opens the feature form over it" % (PAUSE, FEATURE),
           s.get("top") and r.ev["feature"]["kind"] == "feature" and r.ev["feature"]["states"][-2:] == [PAUSE, FORM],
           r.ev["feature"])
    back_to_pause(g)


def press_check(g, m, idle_path, path):
    """mouse held down on REPORT BUG, then released over the title -> (held ok, held seen, released ok, released seen).
    The held screenshot is retaken until its mask colour differs from the idle one (a frame drawn before the press
    would still show the idle colour)."""
    b0 = button(m, BUG)
    sc = ffs(g)["screen"]
    title = next((t for t in m["texts"] if t.get("text") == "OPTIONS"), None)
    if not title:
        raise Stop("no OPTIONS title on the pause menu")
    idle_ok, idle = screen_icons(g, m, idle_path, (BUG,))
    x, y = window_xy(sc, b0["x"] + b0["w"] / 2.0, b0["y"] + b0["h"] / 2.0)
    must(g, {"cmd": "inject_input", "kind": "down", "x": x, "y": y})
    try:
        mh = wait_for("REPORT BUG drawn pressed", lambda: (lambda mm: mm if (button(mm, BUG) or {}).get("pressed")
                                                           is True else None)(menu(g)))
    except Stop:
        mh = menu(g)
    bh = button(mh, BUG) or {}
    t0, scr_ok, scr = time.time(), False, {}
    while time.time() - t0 < 2.0:
        scr_ok, scr = screen_icons(g, mh, path, (BUG,))
        scr_ok = scr_ok and idle_ok and scr[BUG]["X"] != idle[BUG]["X"]
        if scr_ok:
            break
        time.sleep(POLL)
    held = {"pressed": bh.get("pressed"), "rows": bh.get("iconRows"), "color": [b0.get("iconColor"), bh.get("iconColor")],
            "labelPixels": bh.get("iconLabelPixels"), "top": top(g), "screen": scr, "idleScreen": idle}
    held_ok = (bh.get("pressed") is True and icon_drawn(bh) and bh.get("iconColor") != b0.get("iconColor")
               and (bh.get("iconLabelPixels") or 0) > 0 and scr_ok and held["top"] == PAUSE)
    ux, uy = window_xy(sc, title["x"] + title["w"] / 2.0, title["y"] + title["h"] / 2.0)
    must(g, {"cmd": "inject_input", "kind": "up", "x": ux, "y": uy})
    try:
        wait_for("REPORT BUG released", lambda: (button(menu(g), BUG) or {}).get("pressed") is False)
    except Stop:
        pass
    time.sleep(W_QUIET)
    mr = menu(g)
    br = button(mr, BUG) or {}
    rel = {"pressed": br.get("pressed"), "color": br.get("iconColor"), "rows": br.get("iconRows"),
           "stack": tcr.stack(g)[-2:], "formOpen": ffs(g).get("open")}
    rel_ok = (br.get("pressed") is False and br.get("iconColor") == b0.get("iconColor") and icon_drawn(br)
              and rel["stack"][-1:] == [PAUSE] and rel["formOpen"] is False)
    return held_ok, held, rel_ok, rel


# ---- geo boot --------------------------------------------------------------------------------------------------------

def open_geo_menu(g):
    if top(g) != PAUSE:
        wait_for("the geoscape on top", lambda: top(g) == GEO)
        click(g, "OPTIONS")
    m, secs = pause_menu(g)
    if secs is None:
        raise Stop("the pause menu with both report buttons not ready within %.0f s: %s" % (W_SHOWN, js(brief(m or {}))[:600]))
    return m, secs


def row_geo(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("GEO", ["GEO-layout", "GEO-buttons", "GEO-icons", "GEO-screen", "GEO-bug", "GEO-feature"])
    try:
        m, r.ev["readyS"] = open_geo_menu(g)
        r.ev["menu"] = brief(m)
        ok, seen = layout(m, "geo")
        r.cell("GEO-layout", "window %dx%d at (%d, %d); eight %dx%d buttons %d apart in order %s inside the frame; "
               "version line and title above them" % (WINDOW_W, WINDOW_H, WINDOW_X["geo"], WINDOW_Y, BUTTON_W, BUTTON_H,
                                                       PITCH, ["HOTSEAT" if c == "CO-OP" else c for c in ORDER]), ok, seen)
        r.cell("GEO-buttons", "%s and %s visible and shown, icons bug and lightbulb" % (BUG, FEATURE), buttons_ok(m),
               icons_ev(m))
        r.cell("GEO-icons", "each icon box 4 in from the left, centred; pixels = its mask; the label holds its colour",
               all(icon_ok(button(m, c)) for c in (BUG, FEATURE)), icons_ev(m))
        ok, seen = screen_icons(g, m, os.path.join(d, "pause-geo-idle.png"))
        r.cell("GEO-screen", "the window screenshot shows both masks (one colour on X, another on .)", ok, seen)
        forms_cells(r, g, "GEO")
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_press(ctx, results):
    g, d = ctx["g"], ctx["d"]
    r = Row("PRESS", ["PRESS-held", "PRESS-release"])
    try:
        if top(g) == FORM:
            back_to_pause(g)
        m, _ = open_geo_menu(g)
        held_ok, r.ev["held"], rel_ok, r.ev["released"] = press_check(g, m, os.path.join(d, "pause-geo-idle.png"),
                                                                      os.path.join(d, "pause-geo-pressed.png"))
        r.cell("PRESS-held", "mouse held on %s: pressed, its mask in a new colour the label also holds, on screen, no "
               "form" % BUG, held_ok, r.ev["held"])
        r.cell("PRESS-release", "released over the title: not pressed, first colour again, no form opened", rel_ok,
               r.ev["released"])
        close_menu(g, GEO)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- battle boot -----------------------------------------------------------------------------------------------------

def battle_idle(g):
    b = session.battle_state(g)
    return top(g) == BATTLE and b.get("pendingStates") == 0 and b.get("side") == 0


def boot_battle(g, ev):
    try:
        must(g, {"cmd": "open_new_battle"})
        wait_for("NewBattleState", lambda: session.has_state(g, "NewBattleState"), W_BOOT)
        must(g, {"cmd": "set_seed", "seed": SEED})
        must(g, {"cmd": "newbattle_ok"})
        wait_for("the battle generated", lambda: any(session.has_state(g, s) for s in
                                                    ("BriefingState", "InventoryState", BATTLE)), W_BATTLE)
        if session.has_state(g, "BriefingState"):
            must(g, {"cmd": "close_briefing"})
        wait_for("the equip screen", lambda: session.has_state(g, "InventoryState"), 30)
        session.dismiss_battle_start_overlays(g)
        wait_for("the battlescape idle at side 0", lambda: battle_idle(g), 30)
        ev["key"] = read_key(g.user_dir, "keyBattleOptions")
        return True
    except Exception as e:  # noqa: BLE001 - any miss on the way in: one CAPTURE line, the rows fail "boot"
        print("CAPTURE boot battle: %s" % js({"error": short(e, 300), "stack": tcr.stack(g),
                                              "log": tcr.log_lines(g.user_dir, tags=None, n=30)}), flush=True)
        return False


def open_battle_menu(g, key):
    if top(g) != PAUSE:
        wait_for("the battlescape idle", lambda: battle_idle(g))
        must(g, {"cmd": "inject_input", "kind": "key", "key": key})
    m, secs = pause_menu(g)
    if secs is None:
        raise Stop("the battle pause menu with both report buttons not ready within %.0f s: %s"
                   % (W_SHOWN, js(brief(m or {}))[:600]))
    return m, secs


def row_battle(ctx, results):
    g, d, key = ctx["g"], ctx["d"], ctx["ev"]["key"]
    r = Row("BATTLE", ["BATTLE-layout", "BATTLE-buttons", "BATTLE-icons", "BATTLE-screen", "BATTLE-press",
                       "BATTLE-bug", "BATTLE-feature"])
    try:
        m, r.ev["readyS"] = open_battle_menu(g, key)
        r.ev["menu"] = brief(m)
        ok, seen = layout(m, "battle")
        r.cell("BATTLE-layout", "window %dx%d at (%d, %d); the eight rows as on the geoscape"
               % (WINDOW_W, WINDOW_H, WINDOW_X["battle"], WINDOW_Y), ok, seen)
        r.cell("BATTLE-buttons", "%s and %s visible and shown, icons bug and lightbulb" % (BUG, FEATURE), buttons_ok(m),
               icons_ev(m))
        r.cell("BATTLE-icons", "each icon box 4 in from the left, centred; pixels = its mask; the label holds its colour",
               all(icon_ok(button(m, c)) for c in (BUG, FEATURE)), icons_ev(m))
        ok, seen = screen_icons(g, m, os.path.join(d, "pause-battle-idle.png"))
        r.cell("BATTLE-screen", "the window screenshot shows both masks (one colour on X, another on .)", ok, seen)
        held_ok, r.ev["held"], rel_ok, r.ev["released"] = press_check(g, m, os.path.join(d, "pause-battle-idle.png"),
                                                                      os.path.join(d, "pause-battle-pressed.png"))
        r.cell("BATTLE-press", "held on %s: pressed, mask in a new colour the label also holds, on screen; released over "
               "the title: first colour, no form" % BUG, held_ok and rel_ok, {"held": r.ev["held"],
                                                                          "released": r.ev["released"]})
        forms_cells(r, g, "BATTLE", "battle")
        close_menu(g, BATTLE)
    except Stop as e:
        r.ev["stop"] = str(e)
        r.ev["pops"] = tspg.pop_to(g, BATTLE)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def hook_menu(g):
    """open_pause_coop: the stack it leaves; then the host window popped -> (stack, menu, seconds)"""
    must(g, {"cmd": "open_pause_coop"})
    opened = tcr.stack(g)
    if opened[-1:] == [HOST_MENU]:
        must(g, {"cmd": "pop_state"})
    m, secs = pause_menu(g)
    return opened, m, secs


def row_hook(ctx, results):
    g = ctx["g"]
    r = Row("HOOK", ["HOOK-host-menu", "HOOK-buttons"])
    try:
        r.ev["startPops"] = tspg.pop_to(g, BATTLE)
        wait_for("the battlescape idle", lambda: battle_idle(g))
        opened, m, r.ev["readyS"] = hook_menu(g)
        r.ev["opened"], r.ev["menu"] = opened[-3:], brief(m or {})
        r.cell("HOOK-host-menu", "open_pause_coop leaves %s over %s" % (HOST_MENU, PAUSE),
               opened[-2:] == [PAUSE, HOST_MENU], r.ev["opened"])
        ok, seen = layout(m or {}, "battle")
        r.cell("HOOK-buttons", "that pause menu: the eight-row layout, both report buttons shown with their icons",
               r.ev["readyS"] is not None and ok and buttons_ok(m) and all(icon_ok(button(m, c)) for c in (BUG, FEATURE)),
               {"layout": seen, "icons": icons_ev(m or {"buttons": []})})
        tspg.pop_to(g, BATTLE)
    except Stop as e:
        r.ev["stop"] = str(e)
        tspg.pop_to(g, BATTLE)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def row_busy(ctx, results):
    g = ctx["g"]
    r = Row("BUSY", ["BUSY-shown"])
    try:
        r.ev["startPops"] = tspg.pop_to(g, BATTLE)
        wait_for("the battlescape idle", lambda: battle_idle(g))
        r.ev["walk"] = tspg.order_walk(g)
        if r.ev["walk"].get("unit") is None:
            raise Stop("no walk order accepted: %s" % js(r.ev["walk"])[:300])
        wait_for("the walk running (pendingStates > 0)", lambda: (session.battle_state(g).get("pendingStates") or 0) > 0, 5)
        opened, m, r.ev["readyS"] = hook_menu(g)
        b = session.battle_state(g)
        r.ev.update({"opened": opened[-3:], "pendingAfterRead": b.get("pendingStates"), "menu": brief(m or {})})
        opts = button(m or {"buttons": []}, OPTS) or {}
        if opts.get("visible") is not False:
            raise Stop("precondition: %s visible %s (want False: the menu was built while the walk ran)"
                       % (OPTS, opts.get("visible")))
        r.cell("BUSY-shown", "a menu built during a walk (%s hidden) shows %s and %s" % (OPTS, BUG, FEATURE),
               r.ev["readyS"] is not None and buttons_ok(m), {"buttons": icons_ev(m), "opened": r.ev["opened"]})
        tspg.pop_to(g, BATTLE)
    except Stop as e:
        r.ev["stop"] = str(e)
        tspg.pop_to(g, BATTLE)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


# ---- co-op boot ------------------------------------------------------------------------------------------------------

def coop_read(gc):
    """OPTIONS on the geoscape -> the ready pause menu (read) -> CANCEL"""
    wait_for("%s on the geoscape" % gc.name, lambda: top(gc) == GEO, 20)
    click(gc, "OPTIONS")
    m, secs = pause_menu(gc)
    if secs is not None:
        click(gc, CANCEL)
        wait_for("%s back on the geoscape" % gc.name, lambda: top(gc) == GEO)
    return m, secs


def vis(m, caption):
    b = button(m, caption)
    return b.get("visible") if b else None


def row_coop(ctx, results):
    host, client = ctx["host"], ctx["client"]
    r = Row("COOP", ["IRON-host", "CLIENT-shown"])
    try:
        mh, r.ev["hostReadyS"] = coop_read(host)
        r.ev["host"] = brief(mh or {})
        iron = vis(mh, LOAD) is False and vis(mh, SAVE) is False and vis(mh, SAA) is True
        r.cell("IRON-host", "host's ironman menu (%s, %s hidden, %s shown) shows both report buttons with icons"
               % (LOAD, SAVE, SAA), iron and r.ev["hostReadyS"] is not None and buttons_ok(mh)
               and all(icon_ok(button(mh, c)) for c in (BUG, FEATURE)),
               {"ironman": [vis(mh, LOAD), vis(mh, SAVE), vis(mh, SAA)], "icons": icons_ev(mh or {"buttons": []})})
        mc, r.ev["clientReadyS"] = coop_read(client)
        r.ev["client"] = brief(mc or {})
        r.cell("CLIENT-shown", "client's menu (%s, %s hidden) shows both report buttons" % (LOAD, SAVE),
               vis(mc, LOAD) is False and vis(mc, SAVE) is False and r.ev["clientReadyS"] is not None
               and buttons_ok(mc), {"loadSave": [vis(mc, LOAD), vis(mc, SAVE)], "icons": icons_ev(mc or {"buttons": []})})
    except Stop as e:
        r.ev["stop"] = str(e)
        r.end(results, "stopped: %s" % e)
        return
    r.end(results)


def boot_coop(ctx):
    host, client = ctx["host"], ctx["client"]
    ev = ctx["ev"]
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect(timeout=W_BOOT)
        tsip.KEY = COOP_KEY
        bases = tsip.start(host, client, "coop", True, ev)
        ev["lists"] = tsip.drive(host, client, ev, bases, "PauseIron", tsip.QUIET_COOP)
        return True
    except Exception as e:  # noqa: BLE001 - the start or its drive missed: one CAPTURE line, the rows fail "boot"
        cap = {"error": short(e, 300)}
        for gc in (host, client):
            cap[gc.name] = {"stack": tcr.stack(gc), "log": tcr.log_lines(gc.user_dir, tags=None, n=20)}
        print("CAPTURE boot coop: %s" % js(cap), flush=True)
        return False


# ---- main ------------------------------------------------------------------------------------------------------------

GEO_ROWS = {"GEO": ["GEO-layout", "GEO-buttons", "GEO-icons", "GEO-screen", "GEO-bug", "GEO-feature"],
            "PRESS": ["PRESS-held", "PRESS-release"]}
BATTLE_ROWS = {"BATTLE": ["BATTLE-layout", "BATTLE-buttons", "BATTLE-icons", "BATTLE-screen", "BATTLE-press",
                          "BATTLE-bug", "BATTLE-feature"],
               "HOOK": ["HOOK-host-menu", "HOOK-buttons"], "BUSY": ["BUSY-shown"]}
COOP_ROWS = {"COOP": ["IRON-host", "CLIENT-shown"]}
ALL_CELLS = [c for rows in (GEO_ROWS, BATTLE_ROWS, COOP_ROWS) for cs in rows.values() for c in cs] + ["no_crash"]


def fail_boot(rows, results, why):
    for rid, cells in rows.items():
        Row(rid, cells).end(results, "boot: %s" % why)


def main():
    t0, c0, crash0, results, rcs, walls = time.time(), tcr.cpu_now(), tcr.crash_names(), {}, {}, {}
    print("[test_player_report_pause_menu] slot %d, exe %s, cpu %s" % (harness.HARNESS_SLOT, harness.EXE,
                                                                      harness.cpu_load()), flush=True)
    # geo boot
    t = time.time()
    d = make_user_dir("player_report_pause_geo")
    g = tprs.spawn("player-report-pause-geo", d, None)
    if tprs.boot_menu(g, d) and tprs.to_geoscape(g):
        ctx = {"g": g, "d": d}
        for fn in (row_geo, row_press):
            run_row(fn, ctx, results)
    else:
        fail_boot(GEO_ROWS, results, "the geoscape not reached (see the CAPTURE line)")
    tprs.shut(g, rcs)
    walls["geo"] = round(time.time() - t, 1)
    # battle boot
    t = time.time()
    d = make_user_dir("player_report_pause_battle")
    g = tprs.spawn("player-report-pause-battle", d, None)
    ev = {}
    if tprs.boot_menu(g, d) and boot_battle(g, ev):
        ctx = {"g": g, "d": d, "ev": ev}
        for fn in (row_battle, row_hook, row_busy):
            run_row(fn, ctx, results)
    else:
        fail_boot(BATTLE_ROWS, results, "the battle not reached (see the CAPTURE line)")
    tprs.shut(g, rcs)
    walls["battle"] = round(time.time() - t, 1)
    # co-op boot
    t = time.time()
    ctx = {"host": GameClient("player-report-pause-host", None, make_user_dir("player_report_pause_host")),
           "client": GameClient("player-report-pause-client", None, make_user_dir("player_report_pause_client")),
           "ev": {}}
    if boot_coop(ctx):
        run_row(row_coop, ctx, results)
    else:
        fail_boot(COOP_ROWS, results, "the co-op campaign not reached (see the CAPTURE line)")
    for gc in (ctx["client"], ctx["host"]):
        if gc.proc is not None:
            tprs.shut(gc, rcs)
    walls["coop"] = round(time.time() - t, 1)
    new = sorted(tcr.crash_names() - crash0)
    results["no_crash"] = not new and all(rc == 0 for rc in rcs.values()) and len(rcs) == 4
    print("%s no_crash: no new crash_* file and every boot exited 0 (seen: new %s, exit codes %s)"
          % ("PASS" if results["no_crash"] else "FAIL", new, rcs), flush=True)
    for c in ALL_CELLS:
        results.setdefault(c, False)
    failed = [c for c in ALL_CELLS if not results[c]]
    print("\ntest_player_report_pause_menu: %d/%d cells passed (fail=%s) in %.1fs (boots %s), cpu %s %%" % (
        len(ALL_CELLS) - len(failed), len(ALL_CELLS), failed, time.time() - t0, walls, tcr.cpu_pct(c0, tcr.cpu_now())),
        flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
