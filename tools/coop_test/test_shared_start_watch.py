"""test_shared_start_watch.py: in a new SHARED campaign the second player gets the host's world at START CAMPAIGN and
watches on its own globe while the host places the first base.

The host clicks START CAMPAIGN. The second player sees "Downloading map..." only while the host's world transfers, then
its own geoscape with that world, under the watch screen: the strip the host's site pick shows (a 256 x 28 window at the
top-left) reading "<host> is selecting a site for the new base", with a Disconnect button where the host's Cancel button
sits. The globe stays free to rotate and zoom; a click on it places nothing, and the geoscape's buttons under the strip
do nothing. The host's base radar circles follow the host's mouse on the client's globe, and the strip turns the globe's
radar lines on while it is open, as the host's site pick does. When the host clicks a site, the client gets the same
base name pop-up over its globe, its field showing what the host types, with no OK button and no way to type; it closes
when the host confirms. Disconnect still works while the pop-up is open. When the host has named the base, the finished
world replaces the early one as before: the client holds on the resume hold (68) until the host's BEGIN on its wait
dialog (62), and its globe keeps the rotation and zoom it had (the host's view is neither sent nor changed). With the
custom initial base option the host places the access lift after naming, and the strip reads "<host> is building the
base" meanwhile.

Every read is a probe on the machine asked: get_state (the screen stack), coop_dialog_info (the topmost co-op dialog),
geo_state and get_coop (the world and the session), list_widgets (a screen's controls: type, text, visibility and rect;
"state" names a covered screen), geo_cursors (the window scale, the machine's own mouse mapping and the partner cursor
snapshots), globe_point (the globe's view; a planet point's screen spot and whether it is land), site_watch (the watch
strip's text, the base name pop-up on top: its field, focus and OK; the globe's new-base circles; the radar lines
option; monthsPassed and funds, read in the same frame as the strip), shared_checksum and shared_resync_stats.

Rows, after the Shared lobby flow of test_shared_start_funds.bring_up stopped at START CAMPAIGN (this test's own lobby
port). Values in capitals are candidates; each row's precondition says what it needs.
  early     within EARLY_S of START, while the host is on BuildNewBaseState: the client's stack ends
            [GeoscapeState, CoopSiteWatchState] with no co-op dialog anywhere on it; the client's world equals the host's
            (saveID, funds, difficulty, monthsPassed -1, one base, its name "" at (0, 0)); the watch strip's window, text
            and button have the rects of the host's site-pick window, title and Cancel button; the text reads
            WATCH_TEXT; Disconnect is visible; the host receives the client's cursor on the site screen.
  inert     a real click (inject_input at the window pixel of the control's centre) on the client's INTERCEPT, then on
            its BASES (the geoscape's side panel, under the watch strip): the client's stack is unchanged after INERT_S.
  globe     the client presses its watch screen's rotate-left button for HOLD_S (inject_input down / up at the
            button's centre): the client's globe longitude changes and the host's view does not.
  hover     the host's globe centred on (SITE_LON, SITE_LAT) and its mouse moved there (inject_input motion;
            precondition: the host's own mapping is over the planet, on land, on the site screen): within FOLLOW_S the
            client's new-base circles are on at the host's longitude and latitude (within ANGLE_EPS), and the client's
            radar lines option, off in its options file, reads on while the watch screen is open. The host's mouse over
            its side panel (off the planet): the client's circles are off within FOLLOW_S.
  view      the client clicks its watch screen's zoom in button (zoom out when that changes nothing) and presses its
            rotate-left button for ROTATE_S at a time until its centre longitude is at least VIEW_APART_DEG from the
            host's (at most ROTATE_TRIES presses): the client's zoom differs from the host's, its longitude is that far
            apart, and the host's view does not move. Both views are printed.
  pick     the host's mouse back on that land point and a real click there: the host's base name pop-up opens; within
            FOLLOW_S the client's top screen holds the pop-up with the host's field text, the title, window and field
            rects of the host's, no OK button and the field without the focus. A click on the client's field and a key
            typed there change neither machine's field after INPUT_S.
  typing    the host types TYPED one key at a time (inject_input key; precondition: the host's field has the focus and
            shows): after each key the host's field reads the keys so far and within FOLLOW_S the client's field equals
            it (one backspace among them). The host's OK then shows, the client's does not.
  named     the host clicks OK: within FOLLOW_S the client's pop-up is closed. Within NAMED_S the client's world is the
            finished world (the host's base name and location, monthsPassed 0), the watch screen is gone and the client
            holds on dialog 68; there the client's centre longitude and latitude equal its own from `view` (within
            ANGLE_EPS) and its zoom is equal, and the host's view is the one it had in `view`; the client still holds
            when the host's dialog 62 shows BEGIN; after BEGIN both machines are on
            the geoscape with no co-op dialog, with equal Shared checksums and equal worlds, and the client's radar lines
            option is back off.
  repairs   from START to the end of `named`: the client saw no world checksum mismatch and asked for no resync, and the
            host served none.
  leave     a second session, brought up the same way to the watch screen: the client clicks Disconnect and reaches the
            main menu within LEAVE_S. What the host shows is printed, not asserted.
  leave naming  a fourth session, brought up the same way to the watch screen: the host picks a site
            (place_first_base without confirm) and its base name pop-up opens; once the client's pop-up is open over its
            strip, a real click on the strip's Disconnect (inject_input at the button's centre) takes the client to the
            main menu within LEAVE_S. What the host shows is printed, not asserted.
  building  a third session, the host with the custom initial base option on, brought up the same way to the watch
            screen: the host names the base (place_first_base without confirm, the name typed, a real OK click) and gets
            its access lift screen (PlaceLiftState); within FOLLOW_S the client's strip reads BUILD_TEXT and no pop-up
            is open, while the host is still on that screen. The host then places the lift and every start facility
            (test_custom_initial_base.place_custom_base) and returns to its geoscape: the client's strip, read at every
            change from then on, reads BUILD_TEXT until the finished world replaces the watch screen, within NAMED_S
            of the last facility.
  rejoin site  a fifth session, brought up the same way to the watch screen: the client leaves (disconnect_to_menu)
            and joins again from its main menu with its own name (join_tcp); the host's player-joined pop-up and its
            RESUME on its partner wait (62) are pressed when they show, as a player does. Within REJOIN_S of the join
            the client is back on [GeoscapeState, CoopSiteWatchState] with no co-op dialog, holding the host's world
            (as `early`: monthsPassed -1, one base '' at (0, 0)); the strip reads WATCH_TEXT; the host is back on its
            site pick; the host showed no co-op dialog but 62 meanwhile.
  rejoin naming  the same session: the host picks a site (place_first_base without confirm) and types PART; once the
            client's pop-up shows PART, the client leaves and joins again the same way. Within REJOIN_S of the join
            it is back on the watch screen with no co-op dialog, and within FOLLOW_S of that its base name pop-up is
            open with the host's text; the host is still on its pop-up with that text and showed no dialog but 62.
  rejoin named  the same session finishes as `named` does (the view cells left out): the finished world, dialog 68,
            BEGIN on 62, both live, equal checksums and worlds, radar lines back off; `rejoin repairs` as `repairs`.
  resume    a sixth session, brought up the same way to the watch screen: both machines leave to the main menu; the
            host loads its START CAMPAIGN autosave (AUTOSAVE) and hosts it, the client joins, the host presses RESUME
            CAMPAIGN (the lobby's button), then its player-joined pop-up and its RESUME on 62 when they show. Within
            REJOIN_S of RESUME CAMPAIGN the client is on the watch screen with no co-op dialog, holding the host's world
            (monthsPassed -1, one base '' at (0, 0)); the strip reads WATCH_TEXT; the host is on its site pick and
            showed no co-op dialog but 62.
  resume named  the same session finishes as `named` does (the view cells left out); `resume repairs` as `repairs`.
  rejoin building  a seventh session, the host with the custom initial base option on, brought up the same way to the
            watch screen: the host names the base as in `building` and gets its access lift screen, and the client's
            strip reads BUILD_TEXT; then the client leaves and joins again as in `rejoin site`. Within REJOIN_S of the
            join the client is back on the watch screen with no co-op dialog, holding the host's world (monthsPassed -1,
            the host's funds, one base named BASE_NAME); within FOLLOW_S its strip reads BUILD_TEXT; the host is still on
            PlaceLiftState and showed no co-op dialog but 62.
  rejoin building view  as `view`, while the host is on its access lift screen.
  rejoin building named  the host places the lift and every start facility while the client's strip, monthsPassed
            and funds are read at every change: the strip reads BUILD_TEXT until the finished world replaces the watch
            screen, within NAMED_S of the last facility; until then the client's monthsPassed is -1 and its funds are the
            host's from before its first month, and the next world it holds is the host's finished one (monthsPassed 0,
            the host's funds). From the finished world on as `named`: dialog 68 with the client's own view kept, BEGIN on
            62, both live, equal checksums and worlds, radar lines back off; `rejoin building repairs` as `repairs`.
Every row runs after a failure; a precondition miss ends its own row. Exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_shared_start_watch.py
"""

import json
import math
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, cpu_load, cpu_text, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402
import test_custom_initial_base as custom_base  # noqa: E402

PORT = "48289"            # this test's own lobby port, so it can run beside test_shared_start_funds
LEAVE_PORT = "48290"      # the second session's
BUILD_PORT = "48293"      # the third session's
LEAVE_NAMING_PORT = "48295"  # the fourth session's
REJOIN_PORT = "48297"     # the fifth session's
RESUME_PORT = "48303"     # the sixth session's
REJOIN_BUILD_PORT = "48305"  # the seventh session's
AUTOSAVE = "_autogeo_.asav"  # the host's save at START CAMPAIGN, before the first base is placed
HOST_NAME, CLIENT_NAME = "HostPlayer", "ClientPlayer"
BASE_NAME = "HostBase"
WATCH = "CoopSiteWatchState"
WATCH_TEXT = HOST_NAME + " is selecting a site for the new base"
BUILD_TEXT = HOST_NAME + " is building the base"
BACKSPACE = "\b"
SYM_BACKSPACE = 8
TYPED = list("HostBasx") + [BACKSPACE, "e"]  # the host's keys, one at a time; the field ends as BASE_NAME
PART = "Host"             # the host's keys before the client leaves while the host names the base
FOLLOW_S = 1.0            # the client shows the host's circles, pop-up and typing within this
INPUT_S = 1.0             # a click or key on the client's pop-up has had any effect by then
MOTION_S = 1.0            # an injected mouse motion reads back by then
BUILD_S = 120.0           # the host places the access lift and every start facility within this
SITE_LON, SITE_LAT = session.LAND_LON, session.LAND_LAT  # the host's hover and click point: land on the host's globe
EARLY_S = 10.0
CURSOR_S = 2.0            # the partner cursor lane re-sends an unchanged snapshot once a second
INERT_S = 1.0
HOLD_S = 0.5
NAMED_S = 10.0
BEGIN_S = 30.0
LIVE_S = 10.0
LEAVE_S = 10.0
REJOIN_S = 10.0           # a client that joins again (or the client of a resumed campaign) is on the watch screen by then
ANGLE_EPS = 1e-6
VIEW_APART_DEG = 30.0     # the client's centre longitude ends at least this far from the host's
ROTATE_S = 0.15           # one press of the client's rotate-left button
ROTATE_TRIES = 8
SETTLE_S = 0.3            # a click or a release on a globe button has taken effect by then

FAILS = []


def cell(name, ok, expected, actual):
    print(f"{'PASS' if ok else 'FAIL'} {name}: expected {expected}, actual {actual}", flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def q(gc, req):
    try:
        return gc.cmd(req)
    except Exception as e:  # a machine mid-load can drop one reply; a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def stack(gc):
    try:
        return session.states_stripped(gc)
    except Exception as e:
        return [f"<get_state: {type(e).__name__}: {e}>"]


def dialog(gc):
    d = q(gc, {"cmd": "coop_dialog_info"})
    if not d.get("present"):
        return None
    return {"code": d.get("code"), "title": (d.get("title") or "").replace("\n", " "), "back": d.get("backVisible")}


def world(gc):
    g = q(gc, {"cmd": "geo_state"})
    c = q(gc, {"cmd": "get_coop"})
    return {"saveID": c.get("saveID"), "funds": g.get("funds"), "difficulty": g.get("difficulty"),
            "monthsPassed": g.get("monthsPassed"), "campaignType": g.get("campaignType"),
            "bases": [{"name": b.get("name"), "lon": b.get("lon"), "lat": b.get("lat")} for b in g.get("bases", [])]}


def checksum(gc):
    return {k: v for k, v in q(gc, {"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def widgets(gc, state=None):
    req = {"cmd": "list_widgets"}
    if state:
        req["state"] = state
    return q(gc, req)


def kind(w):
    return str(w.get("type", "")).split("::")[-1]


def rect(w):
    return [w.get("x"), w.get("y"), w.get("w"), w.get("h")] if w else None


def first(ws, k, text=None):
    for w in ws:
        if kind(w) == k and (text is None or text.lower() in str(w.get("text", "")).lower()):
            return w
    return None


def window_pixel(gc, x, y):
    """The window pixel of picture point (x, y), from the geo_cursors probe's window scale and black bands."""
    s = q(gc, {"cmd": "geo_cursors"}).get("scale") or {}
    sx, sy = s.get("x") or 1.0, s.get("y") or 1.0
    return int(s.get("left", 0) + (x + 0.5) * sx), int(s.get("top", 0) + (y + 0.5) * sy)


def centre_pixel(gc, w):
    return window_pixel(gc, w["x"] + w["w"] // 2, w["y"] + w["h"] // 2)


def view(gc):
    g = q(gc, {"cmd": "globe_point"})
    return {"cenLon": g.get("cenLon"), "cenLat": g.get("cenLat"), "zoom": g.get("zoom")}


def watching(gc):
    st = stack(gc)
    return st[-2:] == ["GeoscapeState", WATCH] and dialog(gc) is None


def site(gc):
    """The site_watch probe, with its parts always present."""
    p = q(gc, {"cmd": "site_watch"})
    for k in ("watch", "popup", "hover"):
        if not isinstance(p.get(k), dict):
            p[k] = {}
    return p


def poll(gc, pred, timeout):
    """gc's site_watch probe until pred(probe) holds or `timeout` passed. (probe, seconds, held)"""
    t0 = time.time()
    while True:
        p = site(gc)
        if pred(p):
            return p, round(time.time() - t0, 3), True
        if time.time() - t0 >= timeout:
            return p, round(time.time() - t0, 3), False
        time.sleep(0.02)


def close(a, b, eps):
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= eps


def move(gc, pt):
    """A real mouse motion to picture point pt on gc, sent again once if the cursor does not read pt. (the geo_cursors
    probe once the mouse reads pt, else None; every try)"""
    tries = []
    for _ in range(2):
        x, y = window_pixel(gc, *pt)
        r = q(gc, {"cmd": "inject_input", "kind": "motion", "x": x, "y": y})
        t0 = time.time()
        while True:
            p = q(gc, {"cmd": "geo_cursors"})
            if p.get("mouse") == list(pt):
                tries.append({"inject": r.get("ok") or r.get("error"), "waited": round(time.time() - t0, 3)})
                return p, tries
            if time.time() - t0 >= MOTION_S:
                break
            time.sleep(0.02)
        tries.append({"inject": r.get("ok") or r.get("error"), "mouse": p.get("mouse")})
    return None, tries


def field_shown(gc):
    """True when gc's top screen has a text field that shows (a pop-up's window animation hides it at first)."""
    return any(kind(w) == "TextEdit" and w.get("hidden") is False for w in widgets(gc).get("widgets", []))


def type_key(gc, key):
    if key == BACKSPACE:
        return q(gc, {"cmd": "inject_input", "kind": "key", "key": SYM_BACKSPACE})
    return q(gc, {"cmd": "inject_input", "kind": "key", "key": ord(key.lower()), "unicode": ord(key)})


def lobby_to_start(host, client, port):
    """test_shared_start_funds.bring_up's lobby flow, stopped at START CAMPAIGN. Returns the time START was pressed."""
    host.ok({"cmd": "open_new_game", "mode": "shared"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok", "difficulty": 2})  # Veteran: a value the client can only have from the host's world
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": port, "player": HOST_NAME, "campaign": True})
    host.wait_for("host TCP listener",
                  lambda: (host.cmd({"cmd": "get_coop"}).get("onConnect") == 1) or None, timeout=30, interval=0.25)
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"))
    time.sleep(2)
    client.ok({"cmd": "open_new_battle"})
    client.wait_for("client new battle", lambda: session.has_state(client, "NewBattleState"))
    client.ok({"cmd": "newbattle_coop"})
    client.wait_for("client browser", lambda: session.has_state(client, "ServerList"))
    client.ok({"cmd": "server_list_direct_connect"})
    client.wait_for("client direct connect", lambda: session.has_state(client, "DirectConnect"))
    client.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": port, "network": "tcp",
               "player": CLIENT_NAME})
    client.wait_for("client lobby", lambda: session.has_state(client, "LobbyMenu"), timeout=60)
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile"))
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("start eligible", lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    print(f"EVIDENCE before START host={stack(host)} client={stack(client)} client world={world(client)}", flush=True)
    session.start_campaign_via_button(host)
    return time.time()


def wait_watch(host, client, t_start, row):
    """The client's stacks from START until it is on the watch screen or EARLY_S passed. (watching, seconds)"""
    last = None
    while True:
        st, d = stack(client), dialog(client)
        key = (tuple(st[-3:]), json.dumps(d), tuple(stack(host)[-2:]))
        if key != last:
            last = key
            print(f"EVIDENCE {row} {time.time() - t_start:6.2f}s host={list(key[2])} client={list(key[0])} dialog={d}",
                  flush=True)
        if st[-2:] == ["GeoscapeState", WATCH] and d is None:
            return True, round(time.time() - t_start, 2)
        if time.time() - t_start >= EARLY_S:
            return False, round(time.time() - t_start, 2)
        time.sleep(0.05)


def row_early(host, client, t_start):
    ok, secs = wait_watch(host, client, t_start, "early")
    cell(f"early client stack ends [GeoscapeState, {WATCH}] with no co-op dialog within {EARLY_S} s of START", ok,
         f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]}, dialog {dialog(client)}, after {secs} s")
    cell("early host still on its site pick", stack(host)[-1:] == ["BuildNewBaseState"], "top BuildNewBaseState",
         stack(host)[-3:])
    hw, cw = world(host), world(client)
    print(f"EVIDENCE early host world={hw}\nEVIDENCE early client world={cw}", flush=True)
    cell("early client world equals the host's", hw == cw and hw.get("saveID") not in (None, 0),
         f"the host's {hw}", cw)
    cell("early world is the host's before the first base is placed", hw.get("monthsPassed") == -1
         and hw.get("difficulty") == 2 and hw.get("bases") == [{"name": "", "lon": 0, "lat": 0}],
         "monthsPassed -1, difficulty 2, one base '' at (0, 0)",
         {k: hw.get(k) for k in ("monthsPassed", "difficulty", "bases")})

    cw_ = widgets(client)
    hw_ = widgets(host)
    print(f"EVIDENCE early client top widgets={json.dumps(cw_, sort_keys=True)}", flush=True)
    print(f"EVIDENCE early host top widgets={json.dumps(hw_, sort_keys=True)}", flush=True)
    if not cell("early precondition: the client's top screen is the watch screen", str(cw_.get("state", "")).endswith(
            "::" + WATCH), WATCH, cw_.get("state")):
        return
    cws, hws = cw_.get("widgets", []), hw_.get("widgets", [])
    for k, ct, ht in (("Window", None, None), ("Text", HOST_NAME, None), ("TextButton", "Disconnect", None)):
        c, h = first(cws, k, ct), first(hws, k, ht)
        cell(f"early watch {k} at the host's site-pick {k} rect", c is not None and h is not None
             and rect(c) == rect(h), rect(h), rect(c))
    text = first(cws, "Text", HOST_NAME)
    cell("early watch text names the host", text is not None and text.get("text") == WATCH_TEXT, WATCH_TEXT,
         text.get("text") if text else None)
    button = first(cws, "TextButton", "Disconnect")
    cell("early Disconnect is visible", button is not None and button.get("visible") is True
         and button.get("hidden") is False, "visible, not hidden",
         {k: button.get(k) for k in ("text", "visible", "hidden")} if button else None)

    t0 = time.time()
    while True:
        snap = ((q(host, {"cmd": "geo_cursors"}).get("partners") or {}).get("1") or {}).get("snapshot") or {}
        if (snap.get("on") is True and snap.get("screen") == "site") or time.time() - t0 >= CURSOR_S:
            break
        time.sleep(0.05)
    cell(f"early the host receives the client's cursor on the site screen within {CURSOR_S} s",
         snap.get("on") is True and snap.get("screen") == "site", "on true, screen site", snap)


def row_inert(client):
    if not cell("inert precondition: the client is on the watch screen", watching(client),
                f"[GeoscapeState, {WATCH}], no dialog", stack(client)[-3:]):
        return
    geo = widgets(client, "GeoscapeState").get("widgets", [])
    for caption in ("INTERCEPT", "BASES"):
        w = first(geo, "TextButton", caption)
        if not cell(f"inert precondition: the geoscape's {caption} button is found", w is not None
                    and w.get("visible") is True, "a visible TextButton", rect(w)):
            continue
        before = stack(client)
        x, y = centre_pixel(client, w)
        r = q(client, {"cmd": "inject_input", "kind": "click", "x": x, "y": y})
        time.sleep(INERT_S)
        after = stack(client)
        cell(f"inert a click on {caption} changes nothing", r.get("ok") is True and after == before,
             f"click ok, stack {before}", f"click {r.get('ok') or r.get('error')} at {[x, y]}, stack {after}")


def row_globe(host, client):
    if not cell("globe precondition: the client is on the watch screen", watching(client),
                f"[GeoscapeState, {WATCH}], no dialog", stack(client)[-3:]):
        return
    ws = [w for w in widgets(client).get("widgets", []) if kind(w) == "InteractiveSurface"
          and w.get("w") == 12 and w.get("h") == 10]
    left = min(ws, key=lambda w: w.get("x", 0)) if ws else None
    if not cell("globe precondition: the watch screen's rotate-left button is found", left is not None,
                "a 12 x 10 control, the leftmost", rect(left)):
        return
    hv0, cv0 = view(host), view(client)
    x, y = centre_pixel(client, left)
    down = q(client, {"cmd": "inject_input", "kind": "down", "x": x, "y": y})
    time.sleep(HOLD_S)
    up = q(client, {"cmd": "inject_input", "kind": "up", "x": x, "y": y})
    time.sleep(0.3)
    hv1, cv1 = view(host), view(client)
    print(f"EVIDENCE globe button {rect(left)} at window {[x, y]} down={down} up={up}\n"
          f"EVIDENCE globe client {cv0} -> {cv1}\nEVIDENCE globe host {hv0} -> {hv1}", flush=True)
    turned = isinstance(cv0.get("cenLon"), (int, float)) and isinstance(cv1.get("cenLon"), (int, float)) \
        and abs(cv1["cenLon"] - cv0["cenLon"]) > ANGLE_EPS
    cell("globe the client's globe turns", turned and watching(client), "longitude changed, still watching",
         f"{cv0.get('cenLon')} -> {cv1.get('cenLon')}, stack {stack(client)[-2:]}")
    cell("globe the host's view does not move", hv1 == hv0, hv0, hv1)


def row_hover(host, client):
    """The host's land point (picture coordinates) when the host's mouse is over land on its site pick, else None."""
    if not cell("hover precondition: the client is on the watch screen and the host on its site pick",
                watching(client) and stack(host)[-1:] == ["BuildNewBaseState"],
                f"client [GeoscapeState, {WATCH}], host top BuildNewBaseState",
                {"client": stack(client)[-3:], "host": stack(host)[-3:]}):
        return None
    g = q(host, {"cmd": "globe_point", "centerLon": SITE_LON, "centerLat": SITE_LAT, "lon": SITE_LON, "lat": SITE_LAT})
    pt = (g.get("globeX", 0) + g.get("x", 0), g.get("globeY", 0) + g.get("y", 0))
    there, tries = move(host, pt)
    own = (there or {}).get("own") or {}
    land = q(host, {"cmd": "globe_point", "lon": own.get("lon"), "lat": own.get("lat")}).get("land") \
        if own.get("planet") is True else None
    print(f"EVIDENCE hover host globe_point={g} point={list(pt)} tries={tries} own={own} land={land}", flush=True)
    if not cell("hover precondition: the host's mouse is over land on its site pick", there is not None
                and own.get("on") is True and own.get("screen") == "site" and own.get("planet") is True
                and land is True, "on true, screen site, planet true, land true", {"own": own, "land": land}):
        return None

    def at_host(p):
        h = p["hover"]
        return h.get("on") is True and close(h.get("lon"), own.get("lon"), ANGLE_EPS) \
            and close(h.get("lat"), own.get("lat"), ANGLE_EPS)

    p, secs, held = poll(client, at_host, FOLLOW_S)
    print(f"EVIDENCE hover client={json.dumps(p, sort_keys=True)}\nEVIDENCE hover host={json.dumps(site(host), sort_keys=True)}",
          flush=True)
    cell(f"hover the client's new-base circles are on at the host's longitude and latitude within {FOLLOW_S} s", held,
         {"on": True, "lon": own.get("lon"), "lat": own.get("lat")}, {"hover": p["hover"], "after": secs})
    cell("hover the client's radar lines option reads on while the watch screen is open",
         p.get("radarLines") is True and p["watch"].get("open") is True, "radarLines true, watch open",
         {"radarLines": p.get("radarLines"), "watch": p["watch"].get("open")})

    gp = q(host, {"cmd": "geo_cursors"}).get("panel") or {}
    off_pt = (gp.get("x", 0) + gp.get("w", 0) // 2, gp.get("y", 0) + gp.get("h", 0) // 2)
    there, tries = move(host, off_pt)
    off = (there or {}).get("own") or {}
    if cell("hover precondition: the host's mouse is off the planet on its site pick", there is not None
            and off.get("on") is True and off.get("screen") == "site" and off.get("planet") is False,
            f"mouse at {list(off_pt)}, on true, screen site, planet false", {"own": off, "tries": tries}):
        p, secs, held = poll(client, lambda p: p["hover"].get("on") is False, FOLLOW_S)
        cell(f"hover off the planet: the client's new-base circles are off within {FOLLOW_S} s", held, "on false",
             {"hover": p["hover"], "after": secs})
    return pt


def apart_deg(a, b):
    """The angle between two longitudes in radians, in degrees from 0 to 180."""
    d = math.degrees(abs(a - b)) % 360.0
    return min(d, 360.0 - d)


def row_view(host, client, row="view", host_top="BuildNewBaseState"):
    """The client turns and zooms its globe on the watch screen to a view of its own, while the host is on `host_top`.
    (client view, host view) when both differ as the row needs, else None. `row` labels the cells."""
    where = "its site pick" if host_top == "BuildNewBaseState" else host_top
    if not cell(f"{row} precondition: the client is on the watch screen and the host on {where}",
                watching(client) and stack(host)[-1:] == [host_top],
                f"client [GeoscapeState, {WATCH}], host top {host_top}",
                {"client": stack(client)[-3:], "host": stack(host)[-3:]}):
        return None
    ws = [w for w in widgets(client).get("widgets", []) if kind(w) == "InteractiveSurface"]

    def sized(w, h):
        return [b for b in ws if b.get("w") == w and b.get("h") == h]

    lefts, zoom_in, zoom_out = sized(12, 10), sized(23, 23), sized(13, 17)
    left = min(lefts, key=lambda w: w.get("x", 0)) if lefts else None
    if not cell(f"{row} precondition: the watch screen's rotate-left, zoom in and zoom out buttons are found",
                left is not None and len(zoom_in) == 1 and len(zoom_out) == 1,
                "a 12 x 10 control (the leftmost), one 23 x 23, one 13 x 17",
                {"left": rect(left), "in": [rect(w) for w in zoom_in], "out": [rect(w) for w in zoom_out]}):
        return None
    hv0, cv0 = view(host), view(client)
    print(f"EVIDENCE {row} before: client {cv0} host {hv0}", flush=True)

    zooms = []
    for button, name in ((zoom_in[0], "in"), (zoom_out[0], "out")):
        x, y = centre_pixel(client, button)
        r = q(client, {"cmd": "inject_input", "kind": "click", "x": x, "y": y})
        time.sleep(SETTLE_S)
        z = view(client).get("zoom")
        zooms.append({"zoom": name, "click": r.get("ok") or r.get("error"), "after": z})
        if z != hv0.get("zoom"):
            break

    presses = []
    x, y = centre_pixel(client, left)
    for _ in range(ROTATE_TRIES):
        cv = view(client)
        if isinstance(cv.get("cenLon"), (int, float)) and isinstance(hv0.get("cenLon"), (int, float)) \
                and apart_deg(cv["cenLon"], hv0["cenLon"]) >= VIEW_APART_DEG:
            break
        down = q(client, {"cmd": "inject_input", "kind": "down", "x": x, "y": y})
        time.sleep(ROTATE_S)
        up = q(client, {"cmd": "inject_input", "kind": "up", "x": x, "y": y})
        time.sleep(SETTLE_S)
        presses.append({"down": down.get("ok") or down.get("error"), "up": up.get("ok") or up.get("error"),
                        "cenLon": view(client).get("cenLon")})

    cv1, hv1 = view(client), view(host)
    print(f"EVIDENCE {row} zoom clicks={zooms} rotate presses={presses}\n"
          f"EVIDENCE {row} client {cv0} -> {cv1}\nEVIDENCE {row} host {hv0} -> {hv1}", flush=True)
    zoomed = cell(f"{row} the client's zoom differs from the host's", isinstance(cv1.get("zoom"), int)
                  and cv1.get("zoom") != hv1.get("zoom"), f"not {hv1.get('zoom')}", cv1.get("zoom"))
    apart = apart_deg(cv1["cenLon"], hv1["cenLon"]) if isinstance(cv1.get("cenLon"), (int, float)) \
        and isinstance(hv1.get("cenLon"), (int, float)) else None
    turned = cell(f"{row} the client's centre longitude is at least {VIEW_APART_DEG} degrees from the host's",
                  apart is not None and apart >= VIEW_APART_DEG, f">= {VIEW_APART_DEG}",
                  {"degrees": round(apart, 2) if apart is not None else None, "client": cv1.get("cenLon"),
                   "host": hv1.get("cenLon")})
    cell(f"{row} the host's view does not move", hv1 == hv0, hv0, hv1)
    return (cv1, hv1) if zoomed and turned and watching(client) else None


def row_pick(host, client, pt):
    """True when the host's base name pop-up is open."""
    if not cell("pick precondition: the host's land point is known", pt is not None, "a point", pt):
        return False
    there, tries = move(host, pt)
    x, y = window_pixel(host, *pt)
    r = q(host, {"cmd": "inject_input", "kind": "click", "x": x, "y": y})
    t0 = time.time()
    while time.time() - t0 < NAMED_S and stack(host)[-1:] != ["BaseNameState"]:
        time.sleep(0.05)
    if not cell("pick precondition: a click on the host's land point opens its base name pop-up",
                there is not None and r.get("ok") is True and stack(host)[-1:] == ["BaseNameState"],
                "top BaseNameState", {"move": tries, "click": r.get("ok") or r.get("error"), "stack": stack(host)[-3:]}):
        return False
    hp = site(host)
    hw = widgets(host).get("widgets", [])

    def shows_host(p):
        return p["popup"].get("open") is True and p["popup"].get("field") == site(host)["popup"].get("field")

    p, secs, held = poll(client, shows_host, FOLLOW_S)
    print(f"EVIDENCE pick host={json.dumps(hp, sort_keys=True)}\nEVIDENCE pick client={json.dumps(p, sort_keys=True)}",
          flush=True)
    cell(f"pick the client's base name pop-up is open with the host's field text within {FOLLOW_S} s", held,
         {"open": True, "field": hp["popup"].get("field")},
         {"open": p["popup"].get("open"), "field": p["popup"].get("field"), "top": p.get("top"), "after": secs})
    if not p["popup"].get("open"):
        return True
    cw = widgets(client).get("widgets", [])
    for k in ("Window", "Text", "TextEdit"):
        c, h = first(cw, k), first(hw, k)
        cell(f"pick the client's pop-up {k} has the rect of the host's", c is not None and h is not None
             and rect(c) == rect(h), rect(h), rect(c))
    cell("pick the client's pop-up title is the host's", p["popup"].get("title") == hp["popup"].get("title")
         and bool(hp["popup"].get("title")), hp["popup"].get("title"), p["popup"].get("title"))
    cell("pick the client's pop-up has no OK button", p["popup"].get("okVisible") is False, "okVisible false",
         p["popup"].get("okVisible"))
    cell("pick the client's field does not have the focus", p["popup"].get("focused") is False, "focused false",
         p["popup"].get("focused"))

    before = (site(host)["popup"].get("field"), p["popup"].get("field"))
    fr = p["popup"].get("fieldRect") or {}
    cx, cy = window_pixel(client, fr.get("x", 0) + fr.get("w", 0) // 2, fr.get("y", 0) + fr.get("h", 0) // 2)
    rc = q(client, {"cmd": "inject_input", "kind": "click", "x": cx, "y": cy})
    rk = type_key(client, "q")
    time.sleep(INPUT_S)
    hp2, cp2 = site(host), site(client)
    after = (hp2["popup"].get("field"), cp2["popup"].get("field"))
    cell("pick a click and a key on the client's field change neither machine's field", rc.get("ok") is True
         and rk.get("ok") is True and after == before and cp2["popup"].get("focused") is False,
         {"host, client": before, "client focused": False},
         {"host, client": after, "client focused": cp2["popup"].get("focused"),
          "click": rc.get("ok") or rc.get("error"), "key": rk.get("ok") or rk.get("error")})
    return True


def row_typing(host, client):
    if not cell("typing precondition: the host's base name pop-up is on top", stack(host)[-1:] == ["BaseNameState"],
                "top BaseNameState", stack(host)[-3:]):
        return
    try:
        host.wait_for("name field shown", lambda: field_shown(host) or None)
    except TimeoutError:
        pass
    hp = site(host)
    if not cell("typing precondition: the host's field has the focus and shows", hp["popup"].get("focused") is True
                and field_shown(host), "focused, not hidden", {"focused": hp["popup"].get("focused"),
                                                                "shown": field_shown(host)}):
        return
    expected = hp["popup"].get("field") or ""
    keys, host_ok, client_ok = [], True, True
    for key in TYPED:
        expected = expected[:-1] if key == BACKSPACE else expected + key
        r = type_key(host, key)
        hp, hs, hheld = poll(host, lambda p: p["popup"].get("field") == expected, FOLLOW_S)
        cp, cs, cheld = poll(client, lambda p: p["popup"].get("field") == hp["popup"].get("field"), FOLLOW_S)
        host_ok = host_ok and r.get("ok") is True and hheld
        client_ok = client_ok and cheld
        keys.append({"key": "BACKSPACE" if key == BACKSPACE else key, "host": hp["popup"].get("field"),
                     "client": cp["popup"].get("field"), "clientAfter": cs})
        print(f"EVIDENCE typing {keys[-1]}", flush=True)
    cell("typing the host's field takes each key", host_ok, BASE_NAME, keys[-1]["host"] if keys else None)
    cell(f"typing after each key the client's field equals the host's within {FOLLOW_S} s", client_ok,
         "equal after every key", keys)
    hp, cp = site(host), site(client)
    cell("typing the host's OK shows and the client has none", hp["popup"].get("okVisible") is True
         and cp["popup"].get("okVisible") is False, "host true, client false",
         {"host": hp["popup"].get("okVisible"), "client": cp["popup"].get("okVisible")})


def row_named(host, client, views, row="named", view_row=True):
    """True when the session came up live (BEGIN pressed, both on the geoscape). `views` is row_view's result;
    `view_row` False leaves the view cells out (a session with no view row). `row` labels the cells."""
    if stack(host)[-1:] != ["BaseNameState"]:
        # the pop-up did not open from the click: pick the site as the harness does, so the finished world still comes
        r = host.cmd({"cmd": "place_first_base", "lon": session.HOST_LON, "lat": session.HOST_LAT,
                      "name": BASE_NAME, "confirm": False})
        if not r.get("ok"):
            r = host.cmd({"cmd": "place_first_base", "lon": session.LAND_LON, "lat": session.LAND_LAT,
                          "name": BASE_NAME, "confirm": False})
        if not cell(f"{row} precondition: the host picked a site", r.get("ok") is True, "place_first_base ok", r):
            return False
    host.wait_for("base naming", lambda: session.top_state(host) == "BaseNameState" or None)
    # the window's popup animation hides the name field, and a hidden field drops the keys
    host.wait_for("name field shown", lambda: field_shown(host) or None)
    current = site(host)["popup"].get("field") or ""
    if current != BASE_NAME:
        for key in [BACKSPACE] * len(current) + list(BASE_NAME):
            type_key(host, key)
    session.keep_waiting(host)      # for row_finished: the client can have the world a moment after the click
    clicked = session.click_widget_ready(host, "OK")
    if not cell(f"{row} precondition: the host clicked OK on the name", clicked.get("ok") is True, "click ok",
                clicked):
        return False
    t_ok = time.time()
    p, secs, held = poll(client, lambda p: p["popup"].get("open") is not True, FOLLOW_S)
    cell(f"{row} the client's pop-up closes within {FOLLOW_S} s", held, "no pop-up",
         {"popup": p["popup"], "top": p.get("top"), "after": secs})
    return row_finished(host, client, t_ok, views, row, view_row)


def row_finished(host, client, t0, views, row, view_row=True):
    """From t0 (the host's OK on the base name, or its last start facility): the finished world reaches the client,
    which holds on 68 (its own view kept when `view_row`), then the host's wait 62 ends by itself and both machines are live
    with equal worlds. The caller holds that end back with session.keep_waiting before the host's last step, so that the
    cells can read the client on 68. True when the session came up live."""
    seen = {}
    last = None
    while time.time() - t0 < NAMED_S:
        cw, st, d = world(client), stack(client), dialog(client)
        hb = (world(host).get("bases") or [{}])[0]
        key = (tuple(st[-3:]), json.dumps(d), json.dumps(cw.get("bases")), cw.get("monthsPassed"))
        if key != last:
            last = key
            print(f"EVIDENCE {row} {time.time() - t0:6.2f}s host={stack(host)[-3:]} host dialog={dialog(host)} "
                  f"client={st[-3:]} dialog={d} bases={cw.get('bases')} monthsPassed={cw.get('monthsPassed')}",
                  flush=True)
        finished = (cw.get("monthsPassed") == 0 and cw.get("bases") == [hb] and hb.get("name") == BASE_NAME)
        if finished and "finished" not in seen:
            seen["finished"] = round(time.time() - t0, 2)
        if finished and WATCH not in st and d is not None and d.get("code") == 68:
            seen["held"] = (round(time.time() - t0, 2), st[-3:], d)
            break
        time.sleep(0.05)
    cell(f"{row} the client's world is the finished world within {NAMED_S} s", "finished" in seen,
         f"monthsPassed 0, the host's base {BASE_NAME}", {"seen": seen, "client": world(client)["bases"],
                                                          "host": world(host)["bases"]})
    cell(f"{row} the watch screen is gone and the client holds on dialog 68 within {NAMED_S} s", "held" in seen,
         "no watch screen, dialog 68", {"seen": seen, "stack": stack(client)[-3:], "dialog": dialog(client)})

    # the finished world keeps the client's globe view; the host's view is neither sent nor changed
    cv2, hv2 = view(client), view(host)
    print(f"EVIDENCE {row} view on 68: client {cv2} host {hv2}", flush=True)
    if view_row and cell(f"{row} precondition: the client turned and zoomed to a view of its own in the view row",
                         views is not None and "held" in seen, "the view row's views, the client on 68",
                         {"views": views, "seen": seen}):
        cv1, hv1 = views
        kept = close(cv2.get("cenLon"), cv1.get("cenLon"), ANGLE_EPS) \
            and close(cv2.get("cenLat"), cv1.get("cenLat"), ANGLE_EPS) and cv2.get("zoom") == cv1.get("zoom")
        cell(f"{row} on dialog 68 the client's globe keeps its own centre and zoom from the view row", kept, cv1,
             {"client": cv2, "host": hv2})
        cell(f"{row} the host's view is the one it had in the view row", hv2 == hv1, hv1, hv2)

    # the host's wait dialog (62 for a Shared host) is over, without a button; the client holds until it has closed
    shown = {}

    def begin_shown():
        shown["dialog"] = dialog(host)
        shown["stack"] = stack(host)
        d = shown["dialog"]
        return d if (shown["stack"][-1:] == ["CoopState"] and d and d.get("code") == 62 and not d.get("back")
                     and session.everybody_is_back(host)) else None

    try:
        host.wait_for("the host's 62 is over", begin_shown, timeout=BEGIN_S, interval=0.05)
    except TimeoutError:
        pass
    cd = dialog(client)
    cell(f"{row} the host's wait dialog 62 is over, nothing to press", bool(begin_shown()), "dialog 62, no button",
         {"dialog": shown.get("dialog"), "stack": (shown.get("stack") or [])[-3:]})
    cell(f"{row} the client still holds on dialog 68 until the host's wait ends", cd is not None and cd.get("code") == 68,
         "dialog 68", {"dialog": cd, "stack": stack(client)[-3:]})
    if not shown.get("dialog") or shown["dialog"].get("code") != 62:
        return False
    session.press_back_when_shown(host, "everybody is there", codes=(62,))
    t_b = time.time()
    while time.time() - t_b < LIVE_S:
        hs, cs = stack(host), stack(client)
        if hs[-1:] == ["GeoscapeState"] and cs[-1:] == ["GeoscapeState"] and not dialog(host) and not dialog(client):
            break
        time.sleep(0.05)
    live = (stack(host)[-1:] == ["GeoscapeState"] and stack(client)[-1:] == ["GeoscapeState"]
            and not dialog(host) and not dialog(client))
    cell(f"{row} both machines live on the geoscape within {LIVE_S} s of that", live,
         "both top GeoscapeState, no dialog", {"host": stack(host)[-2:], "client": stack(client)[-2:],
                                               "host dialog": dialog(host), "client dialog": dialog(client)})
    hc, cc = checksum(host), checksum(client)
    cell(f"{row} equal Shared checksums", hc == cc and bool(hc), hc, cc)
    hw, cw = world(host), world(client)
    cell(f"{row} equal worlds", hw == cw and hw.get("monthsPassed") == 0, hw, cw)
    print(f"EVIDENCE {row} view after BEGIN: client {view(client)} host {view(host)}", flush=True)
    radar = site(client).get("radarLines")
    cell(f"{row} the client's radar lines option is back off with the watch screen gone", radar is False,
         "radarLines false (its options file)", radar)
    return live


def row_repairs(host, client, row="repairs"):
    hr, cr = q(host, {"cmd": "shared_resync_stats"}), q(client, {"cmd": "shared_resync_stats"})
    cell(f"{row} none from START to the session up", cr.get("mismatches") == 0 and cr.get("requests") == 0
         and hr.get("requests") == 0, "client mismatches 0, requests 0; host served 0",
         {"client": {k: cr.get(k) for k in ("mismatches", "requests", "pending", "gaveUp")},
          "host": {k: hr.get(k) for k in ("requests",)}})


def run_main():
    host = GameClient("host", 48289, make_user_dir("shared_watch_host"))
    # radar lines off in the client's options: the watch screen turns them on while it is open, as the site pick does
    client = GameClient("client", 48290, make_user_dir("shared_watch_client", options={"globeRadarLines": "false"}))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, PORT)
        row_early(host, client, t_start)
        row_inert(client)
        row_globe(host, client)
        pt = row_hover(host, client)
        views = row_view(host, client)
        if row_pick(host, client, pt):
            row_typing(host, client)
        row_named(host, client, views)
        row_repairs(host, client)
    finally:
        shutdown_clients(host, client)


def run_leave():
    host = GameClient("host", 48291, make_user_dir("shared_watch_leave_host"))
    client = GameClient("client", 48292, make_user_dir("shared_watch_leave_client"))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, LEAVE_PORT)
        ok, secs = wait_watch(host, client, t_start, "leave")
        if not cell("leave precondition: the client is on the watch screen", ok,
                    f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]} after {secs} s"):
            return
        r = q(client, {"cmd": "click_widget", "match": "Disconnect"})
        t0 = time.time()
        while time.time() - t0 < LEAVE_S and stack(client)[-1:] != ["MainMenuState"]:
            time.sleep(0.05)
        cell(f"leave Disconnect takes the client to the main menu within {LEAVE_S} s",
             r.get("ok") is True and stack(client)[-1:] == ["MainMenuState"], "click ok, top MainMenuState",
             f"click {r.get('ok') or r.get('error')}, stack {stack(client)}")
        time.sleep(1.0)
        print(f"EVIDENCE leave host after the client left: stack={stack(host)} dialog={dialog(host)}", flush=True)
    finally:
        shutdown_clients(host, client)


def run_leave_naming():
    host = GameClient("host", 48295, make_user_dir("shared_watch_leave_naming_host"))
    client = GameClient("client", 48296, make_user_dir("shared_watch_leave_naming_client"))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, LEAVE_NAMING_PORT)
        ok, secs = wait_watch(host, client, t_start, "leave naming")
        if not cell("leave naming precondition: the client is on the watch screen", ok,
                    f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]} after {secs} s"):
            return
        r = host.cmd({"cmd": "place_first_base", "lon": session.HOST_LON, "lat": session.HOST_LAT,
                      "name": BASE_NAME, "confirm": False})
        if not r.get("ok"):
            r = host.cmd({"cmd": "place_first_base", "lon": session.LAND_LON, "lat": session.LAND_LAT,
                          "name": BASE_NAME, "confirm": False})
        p, secs, held = poll(client, lambda p: p["popup"].get("open") is True, NAMED_S)
        if not cell("leave naming precondition: the host's base name pop-up is open and so is the client's",
                    r.get("ok") is True and stack(host)[-1:] == ["BaseNameState"] and held,
                    "host top BaseNameState, client pop-up open",
                    {"pick": r.get("ok") or r.get("error"), "host": stack(host)[-3:], "client": p.get("top"),
                     "after": secs}):
            return
        button = first(widgets(client, WATCH).get("widgets", []), "TextButton", "Disconnect")
        if not cell("leave naming precondition: the strip's Disconnect is visible under the pop-up", button is not None
                    and button.get("visible") is True and button.get("hidden") is False, "visible, not hidden",
                    {k: button.get(k) for k in ("text", "visible", "hidden", "x", "y", "w", "h")} if button else None):
            return
        x, y = centre_pixel(client, button)
        r = q(client, {"cmd": "inject_input", "kind": "click", "x": x, "y": y})
        t0 = time.time()
        while time.time() - t0 < LEAVE_S and stack(client)[-1:] != ["MainMenuState"]:
            time.sleep(0.05)
        cell(f"leave naming Disconnect under the base name pop-up takes the client to the main menu within {LEAVE_S} s",
             r.get("ok") is True and stack(client)[-1:] == ["MainMenuState"], "click ok, top MainMenuState",
             f"click {r.get('ok') or r.get('error')} at {[x, y]}, stack {stack(client)}")
        time.sleep(1.0)
        print(f"EVIDENCE leave naming host after the client left: stack={stack(host)} dialog={dialog(host)}",
              flush=True)
    finally:
        shutdown_clients(host, client)


def record_watch(gc, out, stop):
    """gc's watch strip text at every change, (seconds, text), until its watch screen is gone (text None), `stop` is
    set or BUILD_S passed. A probe that fails (the machine loading a world) is skipped."""
    t0 = time.time()
    last = object()
    while not stop.is_set() and time.time() - t0 < BUILD_S:
        p = site(gc)
        if p.get("ok") is True:
            text = p["watch"].get("text") if p["watch"].get("open") else None
            if text != last:
                out.append((round(time.time() - t0, 3), text))
                last = text
            if text is None:
                return
        time.sleep(0.01)


def record_world(gc, out, stop):
    """gc's watch strip text, monthsPassed and funds at every change, (seconds, text, monthsPassed, funds), until its
    watch screen is gone and its world is past month -1, `stop` is set or BUILD_S passed. All three come from one
    site_watch probe, so from one frame: the finished world closes the watch screen in the frame it replaces the world,
    and a geo_state call before it with a site_watch call after it would pair the old world with no watch screen. A
    probe that fails (the machine loading a world) is skipped."""
    t0 = time.time()
    last = None
    while not stop.is_set() and time.time() - t0 < BUILD_S:
        p = site(gc)
        if p.get("ok") is True and "monthsPassed" in p:
            text = p["watch"].get("text") if p["watch"].get("open") else None
            now = (text, p.get("monthsPassed"), p.get("funds"))
            if now != last:
                out.append((round(time.time() - t0, 3),) + now)
                last = now
            if text is None and now[1] != -1:
                return
        time.sleep(0.01)


def name_to_lift(host, row):
    """The host (custom initial base option on) picks a site, types BASE_NAME and clicks OK: True when its access lift
    screen (PlaceLiftState) is on top. `row` labels the precondition cells."""
    r = host.cmd({"cmd": "place_first_base", "lon": session.HOST_LON, "lat": session.HOST_LAT,
                  "name": BASE_NAME, "confirm": False})
    if not r.get("ok"):
        r = host.cmd({"cmd": "place_first_base", "lon": session.LAND_LON, "lat": session.LAND_LAT,
                      "name": BASE_NAME, "confirm": False})
    if not cell(f"{row} precondition: the host picked a site", r.get("ok") is True, "place_first_base ok", r):
        return False
    host.wait_for("base naming", lambda: session.top_state(host) == "BaseNameState" or None)
    host.wait_for("name field shown", lambda: field_shown(host) or None)
    for key in BASE_NAME:
        type_key(host, key)
    clicked = session.click_widget_ready(host, "OK")
    t0 = time.time()
    while time.time() - t0 < NAMED_S and stack(host)[-1:] != ["PlaceLiftState"]:
        time.sleep(0.05)
    return cell(f"{row} precondition: the host is on its access lift screen", clicked.get("ok") is True
                and stack(host)[-1:] == ["PlaceLiftState"], "OK clicked, top PlaceLiftState",
                {"click": clicked.get("ok") or clicked.get("error"), "stack": stack(host)[-3:]})


def run_building():
    host = GameClient("host", 48293, make_user_dir("shared_watch_build_host", options={"customInitialBase": "true"}))
    client = GameClient("client", 48294, make_user_dir("shared_watch_build_client"))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, BUILD_PORT)
        ok, secs = wait_watch(host, client, t_start, "building")
        if not cell("building precondition: the client is on the watch screen", ok,
                    f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]} after {secs} s"):
            return
        if not name_to_lift(host, "building"):
            return
        p, secs, held = poll(client, lambda p: p["watch"].get("text") == BUILD_TEXT
                             and p["popup"].get("open") is not True, FOLLOW_S)
        host_top = stack(host)[-1:]
        print(f"EVIDENCE building client={json.dumps(p, sort_keys=True)} host={stack(host)[-3:]}", flush=True)
        cell(f"building the client's strip reads the building line within {FOLLOW_S} s while the host places its "
             "access lift", held and host_top == ["PlaceLiftState"] and p["watch"].get("open") is True,
             {"text": BUILD_TEXT, "popup": "closed", "host": ["PlaceLiftState"]},
             {"text": p["watch"].get("text"), "popup": p["popup"].get("open"), "after": secs, "host": host_top})

        # the building line stays until the finished world replaces the watch screen
        seen, stop = [], threading.Event()
        reader = threading.Thread(target=record_watch, args=(client, seen, stop), daemon=True)
        reader.start()
        try:
            placed, error = custom_base.place_custom_base(host), None
        except AssertionError as e:
            placed, error = 0, str(e)
        t_done = time.time()
        reader.join(NAMED_S)
        stop.set()
        reader.join(2.0)
        print(f"EVIDENCE building strip texts={seen} host={stack(host)[-3:]} client={stack(client)[-3:]}", flush=True)
        if not cell("building precondition: the host placed the lift and its start facilities", placed > 0,
                    "at least one start facility", {"placed": placed, "error": error, "stack": stack(host)[-3:]}):
            return
        texts = [t for _, t in seen]
        cell(f"building the strip reads the building line until the finished world replaces it, within {NAMED_S} s "
             "of the last facility", bool(texts) and texts[-1] is None and all(t == BUILD_TEXT for t in texts[:-1]),
             f"{BUILD_TEXT} at every change, then no watch screen",
             {"texts": seen, "after": round(time.time() - t_done, 2)})
    finally:
        shutdown_clients(host, client)


def leave_to_menu(gc):
    """gc leaves the session to its main menu (disconnect_to_menu). (the reply, True when on the main menu)"""
    r = q(gc, {"cmd": "disconnect_to_menu"})
    t0 = time.time()
    while time.time() - t0 < LEAVE_S and stack(gc)[-1:] != ["MainMenuState"]:
        time.sleep(0.05)
    return r, stack(gc)[-1:] == ["MainMenuState"]


def on_watch(st):
    """True when the stack holds the watch screen right over the geoscape (a pop-up may sit on top of it)."""
    return WATCH in st and st.index(WATCH) >= 1 and st[st.index(WATCH) - 1] == "GeoscapeState"


def back_on_watch(host, client, t0, row):
    """From t0 (the client's join, or RESUME CAMPAIGN): the host's player-joined pop-up and the client's (when no world
    download is open under it) are closed and the host's RESUME on its wait dialog 62 is pressed when they show, as
    players do, until the client is on the watch screen and neither has a co-op dialog, or REJOIN_S passed. Every co-op dialog the
    host shows is kept. (on the watch screen, seconds, the host's dialogs)"""
    host_dialogs, last, pressed = [], None, False
    while True:
        hs, cs = stack(host), stack(client)
        hd, cd = dialog(host), dialog(client)
        if hd and hd not in host_dialogs:
            host_dialogs.append(hd)
        key = json.dumps([hs[-4:], hd, cs[-4:], cd])
        if key != last:
            last = key
            print(f"EVIDENCE {row} {time.time() - t0:6.2f}s host={hs[-4:]} host dialog={hd} client={cs[-4:]} "
                  f"dialog={cd}", flush=True)
        if on_watch(cs) and cd is None and hd is None:      # a player who loads faster than others watches before RESUME
            return True, round(time.time() - t0, 2), host_dialogs
        if time.time() - t0 >= REJOIN_S:
            return False, round(time.time() - t0, 2), host_dialogs
        if hs[-1:] == ["Profile"]:
            q(host, {"cmd": "profile_ok", "top": True})
        elif cs[-1:] == ["Profile"] and (cd is None or cd.get("code") not in (52, 72)):
            q(client, {"cmd": "profile_ok", "top": True})
        elif not pressed and hs[-1:] == ["CoopState"] and hd and hd.get("code") == 62 and hd.get("back"):
            r = q(host, {"cmd": "coop_dialog_back"})
            pressed = True
            print(f"EVIDENCE {row} {time.time() - t0:6.2f}s the host presses RESUME on 62: {r}", flush=True)
        time.sleep(0.05)


def rejoin(host, client, port, row):
    """The client leaves to its main menu and joins again with its own name; back_on_watch from the join. (on the watch
    screen, seconds, the host's dialogs), or None when the leave or the join did not go through."""
    r, menu = leave_to_menu(client)
    time.sleep(1.0)
    print(f"EVIDENCE {row} after the client left: host={stack(host)[-3:]} host dialog={dialog(host)}", flush=True)
    if not cell(f"{row} precondition: the client left to its main menu", menu, "top MainMenuState",
                {"leave": r.get("ok") or r.get("error"), "stack": stack(client)}):
        return None
    j = q(client, {"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": CLIENT_NAME})
    t0 = time.time()
    if not cell(f"{row} precondition: the client joins again", j.get("ok") is True, "join_tcp ok", j):
        return None
    return back_on_watch(host, client, t0, row)


def row_back(host, client, back, row, host_top, unplaced):
    """The cells of a client back on the watch screen: within REJOIN_S, the host's world (`unplaced`: its base still at
    (0, 0), else at the site the host picked), the strip's text, the host on `host_top`, and no host dialog but 62."""
    ok, secs, host_dialogs = back
    cell(f"{row} the client is on [GeoscapeState, {WATCH}] with no co-op dialog within {REJOIN_S} s", ok,
         f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]}, dialog {dialog(client)}, after {secs} s")
    hw, cw = world(host), world(client)
    print(f"EVIDENCE {row} host world={hw}\nEVIDENCE {row} client world={cw}", flush=True)
    cell(f"{row} the client's world equals the host's", hw == cw and hw.get("saveID") not in (None, 0),
         f"the host's {hw}", cw)
    bases = hw.get("bases") or []
    placed = len(bases) == 1 and bases[0].get("name") == "" and (
        (bases[0].get("lon"), bases[0].get("lat")) == (0, 0) if unplaced
        else close(bases[0].get("lon"), session.LAND_LON, ANGLE_EPS) and close(bases[0].get("lat"), session.LAND_LAT,
                                                                                ANGLE_EPS))
    cell(f"{row} the world is the host's before the first base is named", hw.get("monthsPassed") == -1
         and hw.get("difficulty") == 2 and placed,
         "monthsPassed -1, difficulty 2, one base with no name " + ("at (0, 0)" if unplaced else "at the picked site"),
         {k: hw.get(k) for k in ("monthsPassed", "difficulty", "bases")})
    p = site(client)
    cell(f"{row} the strip names the host", p["watch"].get("open") is True and p["watch"].get("text") == WATCH_TEXT,
         WATCH_TEXT, {"open": p["watch"].get("open"), "text": p["watch"].get("text")})
    cell(f"{row} the host is on {host_top}", stack(host)[-1:] == [host_top], f"top {host_top}", stack(host)[-3:])
    cell(f"{row} the host showed no co-op dialog but its wait dialog 62", all(d.get("code") == 62 for d in host_dialogs),
         "only 62", host_dialogs)
    return ok


def run_rejoin():
    host = GameClient("host", 48297, make_user_dir("shared_watch_rejoin_host"))
    # radar lines off in the client's options, as in the main session, for the radar cell after the finished world
    client = GameClient("client", 48298, make_user_dir("shared_watch_rejoin_client",
                                                       options={"globeRadarLines": "false"}))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, REJOIN_PORT)
        ok, secs = wait_watch(host, client, t_start, "rejoin site")
        if not cell("rejoin site precondition: the client is on the watch screen", ok,
                    f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]} after {secs} s"):
            return
        back = rejoin(host, client, REJOIN_PORT, "rejoin site")
        if back is None or not row_back(host, client, back, "rejoin site", "BuildNewBaseState", True):
            return

        # the host names the base: the client leaves and joins again while the pop-up holds PART
        r = host.cmd({"cmd": "place_first_base", "lon": session.LAND_LON, "lat": session.LAND_LAT,
                      "name": BASE_NAME, "confirm": False})
        if not cell("rejoin naming precondition: the host's base name pop-up is open", r.get("ok") is True
                    and stack(host)[-1:] == ["BaseNameState"], "place_first_base ok, top BaseNameState",
                    {"pick": r.get("ok") or r.get("error"), "stack": stack(host)[-3:]}):
            return
        try:
            host.wait_for("name field shown", lambda: field_shown(host) or None)
        except TimeoutError:
            pass
        for key in PART:
            type_key(host, key)
        p, secs, held = poll(client, lambda p: p["popup"].get("open") is True and p["popup"].get("field") == PART,
                             FOLLOW_S)
        if not cell(f"rejoin naming precondition: the host's field and the client's pop-up read {PART}", held
                    and site(host)["popup"].get("field") == PART, PART,
                    {"host": site(host)["popup"].get("field"), "client": p["popup"], "after": secs}):
            return
        back = rejoin(host, client, REJOIN_PORT, "rejoin naming")
        if back is None:
            return
        p, secs, held = poll(client, lambda p: p["popup"].get("open") is True
                             and p["popup"].get("field") == site(host)["popup"].get("field"), FOLLOW_S)
        print(f"EVIDENCE rejoin naming client={json.dumps(p, sort_keys=True)}", flush=True)
        row_back(host, client, back, "rejoin naming", "BaseNameState", False)
        cell(f"rejoin naming the client's base name pop-up is open with the host's text within {FOLLOW_S} s of the "
             "watch screen", back[0] and held, {"open": True, "field": PART},
             {"open": p["popup"].get("open"), "field": p["popup"].get("field"), "okVisible": p["popup"].get("okVisible"),
              "top": p.get("top"), "after": secs})
        cell(f"rejoin naming the host's field still reads {PART}", site(host)["popup"].get("field") == PART, PART,
             site(host)["popup"].get("field"))
        row_named(host, client, None, row="rejoin named", view_row=False)
        row_repairs(host, client, row="rejoin repairs")
    finally:
        shutdown_clients(host, client)


def run_resume():
    host = GameClient("host", 48303, make_user_dir("shared_watch_resume_host"))
    client = GameClient("client", 48304, make_user_dir("shared_watch_resume_client",
                                                       options={"globeRadarLines": "false"}))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, RESUME_PORT)
        ok, secs = wait_watch(host, client, t_start, "resume start")
        if not cell("resume precondition: the client is on the watch screen", ok,
                    f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]} after {secs} s"):
            return
        left = [(gc.name,) + leave_to_menu(gc) for gc in (client, host)]
        saves = sorted(f for _root, _dirs, files in os.walk(host.user_dir) for f in files if f.endswith(".asav"))
        if not cell("resume precondition: both machines left to the main menu and the host has its START CAMPAIGN save",
                    all(m for _n, _r, m in left) and AUTOSAVE in saves, f"both on MainMenuState, {AUTOSAVE}",
                    {"left": [(n, m) for n, _r, m in left], "saves": saves}):
            return
        host.ok({"cmd": "load_save_menu", "file": AUTOSAVE})
        host.wait_for("host window (resume)", lambda: session.has_state(host, "HostMenu"), timeout=30)
        host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": RESUME_PORT, "player": HOST_NAME})
        host.wait_for("resume lobby", lambda: session.has_state(host, "LobbyMenu"))
        ls = q(host, {"cmd": "lobby_state"})
        if not cell("resume precondition: the host's lobby resumes the campaign", ls.get("lobbyMode") == 2,
                    "lobbyMode 2", ls):
            return
        client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": RESUME_PORT, "player": CLIENT_NAME})
        client.wait_for("client resume lobby", lambda: session.has_state(client, "LobbyMenu"), timeout=60)
        for gc in (host, client):
            gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile"))
            gc.ok({"cmd": "profile_ok"})
        session.resume_campaign_via_button(host, CLIENT_NAME)
        back = back_on_watch(host, client, time.time(), "resume")
        if not row_back(host, client, back, "resume", "BuildNewBaseState", True):
            return
        row_named(host, client, None, row="resume named", view_row=False)
        row_repairs(host, client, row="resume repairs")
    finally:
        shutdown_clients(host, client)


def row_back_building(host, client, back, row):
    """The cells of a client back on the watch screen while the host builds the base: within REJOIN_S, the host's world
    before its first month, the building line, the host on its access lift screen, no host dialog but 62."""
    ok, secs, host_dialogs = back
    cell(f"{row} the client is on [GeoscapeState, {WATCH}] with no co-op dialog within {REJOIN_S} s", ok,
         f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]}, dialog {dialog(client)}, after {secs} s")
    hw, cw = world(host), world(client)
    print(f"EVIDENCE {row} host world={hw}\nEVIDENCE {row} client world={cw}", flush=True)
    cell(f"{row} the client's world equals the host's", hw == cw and hw.get("saveID") not in (None, 0),
         f"the host's {hw}", cw)
    bases = hw.get("bases") or []
    cell(f"{row} the world is the host's before its first month", hw.get("monthsPassed") == -1
         and hw.get("difficulty") == 2 and len(bases) == 1 and bases[0].get("name") == BASE_NAME,
         f"monthsPassed -1, difficulty 2, one base named {BASE_NAME}",
         {k: hw.get(k) for k in ("monthsPassed", "difficulty", "bases")})
    p, s, held = poll(client, lambda p: p["watch"].get("open") is True and p["watch"].get("text") == BUILD_TEXT
                      and p["popup"].get("open") is not True, FOLLOW_S)
    cell(f"{row} the strip reads the building line within {FOLLOW_S} s, no pop-up open", ok and held,
         {"text": BUILD_TEXT, "popup": "closed"},
         {"open": p["watch"].get("open"), "text": p["watch"].get("text"), "popup": p["popup"].get("open"), "after": s})
    cell(f"{row} the host is on PlaceLiftState", stack(host)[-1:] == ["PlaceLiftState"], "top PlaceLiftState",
         stack(host)[-3:])
    cell(f"{row} the host showed no co-op dialog but its wait dialog 62", all(d.get("code") == 62 for d in host_dialogs),
         "only 62", host_dialogs)


def run_rejoin_building():
    host = GameClient("host", 48305, make_user_dir("shared_watch_rejoin_build_host",
                                                   options={"customInitialBase": "true"}))
    # radar lines off in the client's options, as in the main session, for the radar cell after the finished world
    client = GameClient("client", 48306, make_user_dir("shared_watch_rejoin_build_client",
                                                       options={"globeRadarLines": "false"}))
    row = "rejoin building"
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, REJOIN_BUILD_PORT)
        ok, secs = wait_watch(host, client, t_start, row)
        if not cell(f"{row} precondition: the client is on the watch screen", ok,
                    f"[GeoscapeState, {WATCH}], no dialog", f"{stack(client)[-3:]} after {secs} s"):
            return
        if not name_to_lift(host, row):
            return
        p, secs, held = poll(client, lambda p: p["watch"].get("text") == BUILD_TEXT, FOLLOW_S)
        if not cell(f"{row} precondition: the client's strip reads the building line before it leaves", held,
                    BUILD_TEXT, {"text": p["watch"].get("text"), "after": secs}):
            return
        back = rejoin(host, client, REJOIN_BUILD_PORT, row)
        if back is None:
            return
        row_back_building(host, client, back, row)
        views = row_view(host, client, row=f"{row} view", host_top="PlaceLiftState")

        # the host builds the base while the client's strip and world are read at every change
        if not cell(f"{row} named precondition: the host is on its access lift screen",
                    stack(host)[-1:] == ["PlaceLiftState"], "top PlaceLiftState", stack(host)[-3:]):
            return
        before = world(host)
        seen, stop = [], threading.Event()
        reader = threading.Thread(target=record_world, args=(client, seen, stop), daemon=True)
        reader.start()
        session.keep_waiting(host)      # for row_finished: the client can have the world a moment after the last facility
        try:
            placed, error = custom_base.place_custom_base(host), None
        except AssertionError as e:
            placed, error = 0, str(e)
        t_done = time.time()
        reader.join(NAMED_S)
        stop.set()
        reader.join(2.0)
        after = world(host)
        print(f"EVIDENCE {row} named client strip, monthsPassed, funds={seen} host before={before.get('funds')} "
              f"after={after.get('funds')} host={stack(host)[-3:]} client={stack(client)[-3:]}", flush=True)
        if not cell(f"{row} named precondition: the host placed the lift and its start facilities", placed > 0,
                    "at least one start facility", {"placed": placed, "error": error, "stack": stack(host)[-3:]}):
            return
        texts = [t for _, t, _, _ in seen]
        cell(f"{row} named the strip reads the building line until the finished world replaces it, within {NAMED_S} s "
             "of the last facility", bool(texts) and texts[0] == BUILD_TEXT and texts[-1] is None
             and all(t == BUILD_TEXT for t in texts[:-1]), f"{BUILD_TEXT} at every change, then no watch screen",
             {"texts": texts, "after": round(time.time() - t_done, 2)})
        worlds = [(mp, funds) for _, _, mp, funds in seen]
        past = next((i for i, (mp, _f) in enumerate(worlds) if mp != -1), None)
        cell(f"{row} named until the finished world the client's monthsPassed stays -1 and its funds are the host's "
             "from before its first month, and the next world it holds is the host's finished one",
             past is not None and past > 0 and all(w == (-1, before.get("funds")) for w in worlds[:past])
             and worlds[past] == (0, after.get("funds")),
             {"until": (-1, before.get("funds")), "then": (0, after.get("funds"))}, worlds)
        row_finished(host, client, t_done, views, f"{row} named")
        row_repairs(host, client, row=f"{row} repairs")
    finally:
        shutdown_clients(host, client)


def main():
    t0 = time.time()
    print(f"cpu at start {cpu_text(cpu_load()['cpu'])} %", flush=True)
    run_main()
    run_leave()
    run_leave_naming()
    run_building()
    run_rejoin()
    run_resume()
    run_rejoin_building()
    print(f"cpu at end {cpu_text(cpu_load()['cpu'])} %; wall {round(time.time() - t0, 1)} s", flush=True)
    if FAILS:
        print(f"FAILED {len(FAILS)} cells: {FAILS}", flush=True)
        sys.exit(2)
    print("ALL SHARED START WATCH CELLS PASSED", flush=True)


if __name__ == "__main__":
    main()
