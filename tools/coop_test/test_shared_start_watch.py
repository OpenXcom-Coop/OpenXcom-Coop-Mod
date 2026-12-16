"""test_shared_start_watch.py: in a new SHARED campaign the second player gets the host's world at START CAMPAIGN and
watches on its own globe while the host places the first base.

The host clicks START CAMPAIGN. The second player sees "Downloading map..." only while the host's world transfers, then
its own geoscape with that world, under the watch screen: the strip the host's site pick shows (a 256 x 28 window at the
top-left) reading "<host> is selecting a site for the new base", with a Disconnect button where the host's Cancel button
sits. The globe stays free to rotate and zoom; a click on it places nothing, and the geoscape's buttons under the strip
do nothing. When the host has named the base, the finished world replaces the early one as before: the client holds on
the resume hold (68) until the host's BEGIN on its wait dialog (62).

Every read is a probe on the machine asked: get_state (the screen stack), coop_dialog_info (the topmost co-op dialog),
geo_state and get_coop (the world and the session), list_widgets (a screen's controls: type, text, visibility and rect;
"state" names a covered screen), geo_cursors (the window scale and the partner cursor snapshots), globe_point (the
globe's view), shared_checksum and shared_resync_stats.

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
  named     the host picks a site and names the base as a player does (place_first_base without confirm, the name
            typed, a real OK click): within NAMED_S the client's world is the finished world (the host's base name and
            location, monthsPassed 0), the watch screen is gone and the client holds on dialog 68; it still holds when
            the host's dialog 62 shows BEGIN; after BEGIN both machines are on the geoscape with no co-op dialog, with
            equal Shared checksums and equal worlds.
  repairs   from START to the end of `named`: the client saw no world checksum mismatch and asked for no resync, and the
            host served none.
  leave     a second session, brought up the same way to the watch screen: the client clicks Disconnect and reaches the
            main menu within LEAVE_S. What the host shows is printed, not asserted.
Every row runs after a failure; a precondition miss ends its own row. Exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_shared_start_watch.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, cpu_load, cpu_text, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402

PORT = "48289"            # this test's own lobby port, so it can run beside test_shared_start_funds
LEAVE_PORT = "48290"      # the second session's
HOST_NAME, CLIENT_NAME = "HostPlayer", "ClientPlayer"
BASE_NAME = "HostBase"
WATCH = "CoopSiteWatchState"
WATCH_TEXT = HOST_NAME + " is selecting a site for the new base"
EARLY_S = 10.0
CURSOR_S = 2.0            # the partner cursor lane re-sends an unchanged snapshot once a second
INERT_S = 1.0
HOLD_S = 0.5
NAMED_S = 10.0
BEGIN_S = 30.0
LIVE_S = 10.0
LEAVE_S = 10.0
ANGLE_EPS = 1e-6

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


def row_named(host, client):
    """True when the session came up live (BEGIN pressed, both on the geoscape)."""
    r = host.cmd({"cmd": "place_first_base", "lon": session.HOST_LON, "lat": session.HOST_LAT,
                  "name": BASE_NAME, "confirm": False})
    if not r.get("ok"):
        r = host.cmd({"cmd": "place_first_base", "lon": session.LAND_LON, "lat": session.LAND_LAT,
                      "name": BASE_NAME, "confirm": False})
    if not cell("named precondition: the host picked a site", r.get("ok") is True, "place_first_base ok", r):
        return False
    host.wait_for("base naming", lambda: session.top_state(host) == "BaseNameState" or None)
    # the window's popup animation hides the name field, and a hidden field drops the keys
    host.wait_for("name field shown", lambda: any(
        str(w.get("type", "")).endswith("::TextEdit") and w.get("hidden") is False
        for w in host.cmd({"cmd": "list_widgets"}).get("widgets", [])) or None)
    for ch in BASE_NAME:
        host.ok({"cmd": "inject_input", "kind": "key", "key": ord(ch.lower()), "unicode": ord(ch)})
    clicked = session.click_widget_ready(host, "OK")
    if not cell("named precondition: the host clicked OK on the name", clicked.get("ok") is True, "click ok",
                clicked):
        return False
    t_ok = time.time()
    seen = {}
    last = None
    while time.time() - t_ok < NAMED_S:
        cw, st, d = world(client), stack(client), dialog(client)
        hb = (world(host).get("bases") or [{}])[0]
        key = (tuple(st[-3:]), json.dumps(d), json.dumps(cw.get("bases")), cw.get("monthsPassed"))
        if key != last:
            last = key
            print(f"EVIDENCE named {time.time() - t_ok:6.2f}s host={stack(host)[-3:]} host dialog={dialog(host)} "
                  f"client={st[-3:]} dialog={d} bases={cw.get('bases')} monthsPassed={cw.get('monthsPassed')}",
                  flush=True)
        finished = (cw.get("monthsPassed") == 0 and cw.get("bases") == [hb] and hb.get("name") == BASE_NAME)
        if finished and "finished" not in seen:
            seen["finished"] = round(time.time() - t_ok, 2)
        if finished and WATCH not in st and d is not None and d.get("code") == 68:
            seen["held"] = (round(time.time() - t_ok, 2), st[-3:], d)
            break
        time.sleep(0.05)
    cell(f"named the client's world is the finished world within {NAMED_S} s", "finished" in seen,
         f"monthsPassed 0, the host's base {BASE_NAME}", {"seen": seen, "client": world(client)["bases"],
                                                          "host": world(host)["bases"]})
    cell(f"named the watch screen is gone and the client holds on dialog 68 within {NAMED_S} s", "held" in seen,
         "no watch screen, dialog 68", {"seen": seen, "stack": stack(client)[-3:], "dialog": dialog(client)})

    # the host's BEGIN shows on its wait dialog (62 for a Shared host); the client still holds until it is pressed
    shown = {}

    def begin_shown():
        shown["dialog"] = dialog(host)
        shown["stack"] = stack(host)
        d = shown["dialog"]
        return d if shown["stack"][-1:] == ["CoopState"] and d and d.get("code") == 62 and d.get("back") else None

    try:
        host.wait_for("host BEGIN on 62", begin_shown, timeout=BEGIN_S, interval=0.05)
    except TimeoutError:
        pass
    cd = dialog(client)
    cell("named the host shows BEGIN on its wait dialog 62", bool(begin_shown()), "dialog 62 with BEGIN",
         {"dialog": shown.get("dialog"), "stack": (shown.get("stack") or [])[-3:]})
    cell("named the client still holds on dialog 68 when BEGIN shows", cd is not None and cd.get("code") == 68,
         "dialog 68", {"dialog": cd, "stack": stack(client)[-3:]})
    if not shown.get("dialog") or shown["dialog"].get("code") != 62:
        return False
    host.ok({"cmd": "coop_dialog_back"})
    t_b = time.time()
    while time.time() - t_b < LIVE_S:
        hs, cs = stack(host), stack(client)
        if hs[-1:] == ["GeoscapeState"] and cs[-1:] == ["GeoscapeState"] and not dialog(host) and not dialog(client):
            break
        time.sleep(0.05)
    live = (stack(host)[-1:] == ["GeoscapeState"] and stack(client)[-1:] == ["GeoscapeState"]
            and not dialog(host) and not dialog(client))
    cell(f"named both machines live on the geoscape within {LIVE_S} s of BEGIN", live,
         "both top GeoscapeState, no dialog", {"host": stack(host)[-2:], "client": stack(client)[-2:],
                                               "host dialog": dialog(host), "client dialog": dialog(client)})
    hc, cc = checksum(host), checksum(client)
    cell("named equal Shared checksums", hc == cc and bool(hc), hc, cc)
    hw, cw = world(host), world(client)
    cell("named equal worlds", hw == cw and hw.get("monthsPassed") == 0, hw, cw)
    return live


def row_repairs(host, client):
    hr, cr = q(host, {"cmd": "shared_resync_stats"}), q(client, {"cmd": "shared_resync_stats"})
    cell("repairs none from START to the session up", cr.get("mismatches") == 0 and cr.get("requests") == 0
         and hr.get("requests") == 0, "client mismatches 0, requests 0; host served 0",
         {"client": {k: cr.get(k) for k in ("mismatches", "requests", "pending", "gaveUp")},
          "host": {k: hr.get(k) for k in ("requests",)}})


def run_main():
    host = GameClient("host", 48289, make_user_dir("shared_watch_host"))
    client = GameClient("client", 48290, make_user_dir("shared_watch_client"))
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        t_start = lobby_to_start(host, client, PORT)
        row_early(host, client, t_start)
        row_inert(client)
        row_globe(host, client)
        row_named(host, client)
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


def main():
    t0 = time.time()
    print(f"cpu at start {cpu_text(cpu_load()['cpu'])} %", flush=True)
    run_main()
    run_leave()
    print(f"cpu at end {cpu_text(cpu_load()['cpu'])} %; wall {round(time.time() - t0, 1)} s", flush=True)
    if FAILS:
        print(f"FAILED {len(FAILS)} cells: {FAILS}", flush=True)
        sys.exit(2)
    print("ALL SHARED START WATCH CELLS PASSED", flush=True)


if __name__ == "__main__":
    main()
