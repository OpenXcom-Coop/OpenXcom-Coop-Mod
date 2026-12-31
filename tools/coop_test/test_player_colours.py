"""test_player_colours.py: while a co-op session is live, each player's own mouse cursor is drawn in their seat colour on
every screen. Single player and the time before a session starts keep the game's cursor colours, and the FPS counter
keeps its colour throughout. The partner's marks take the partner's seat colour: the partner's pointer and name on an
inventory screen, and the geoscape's "+" marks on the speed and toolbar buttons.

A seat colour is a palette position per screen palette. The cursor draws four outlines, so it takes the colour's four
lightest shades: a run is the position and the next three, a two-tone colour is the position twice and the next
position twice. Seat 0 (the host) is green, seat 1 (the second player) is blue:

  palette          seat 0          seat 1
  PAL_GEOSCAPE     7 two-tone      245
  PAL_BASESCAPE    48              128
  PAL_BATTLESCAPE  48              208
  PAL_GRAPHS       254 two-tone    88 two-tone
  PAL_UFOPAEDIA    66              132
  PAL_BATTLEPEDIA  48              208

Outside a session the cursor uses the game's own colour run: 252-255 on the geoscape, base, Graphs and Ufopaedia
palettes, 144-147 on the battle palettes.

Every read is the cursor_colours probe on the machine asked: whether a partner is connected (`live`), the machine's
seat, the palette the top screen set (`family`), the four outline colours the cursor has drawn (`shades`) and the FPS
counter's colour. A cell waits up to POLL_S for the expected family and shades, then prints expected and actual.

A name or "+" mark uses five shades of the colour: each glyph pixel of font value v (1 to 5) is drawn in shade v - 1, so
its drawn colours are a non-empty subset of the colour's five positions (a run: the position and the next four; two-tone:
the position and the next one). The partner's pointer and name read the inventory overlay's draw record
(event_state.equip.presence.drawn: ptrShades, the four outline colours the pointer has drawn, and namePositions, every
colour in the name's surface); the marks read the peer_marks probe (per marker: text, visibility, every colour in its
surface; and the partner's reported speed button, screen and time-packet age).

Rows:
  1 main_menu     the host at the main menu before hosting: no session, its family's own run.
  2 geoscape      the Shared bring-up (test_shared_start_funds.bring_up, its own lobby port) to both machines on the
                  geoscape: host seat 0 green, client seat 1 blue, FPS colour 252 on both.
  marks           the client selects a speed button other than the host's (geo_set_speed): the host's mark on it reads
                  "+" in the client's colour (245-249) while the client's time packets arrive (active, not busy); the
                  client's mark on the host's speed button is in the host's colour (7, 8).
  marks_graphs    the client clicks GRAPHS: the host's mark on its Graphs button is in the client's colour; the client
                  closes the Graphs and selects the host's speed again.
  mark_busy       each player in turn has a window open that belongs to none of the toolbar buttons (show_notice): the
                  other machine's mark on that player's speed button turns from "+" to "?" and stays in that player's
                  colour. With the window closed it reads "+" again.
  3 base          both open HostBase's soldier list (PAL_BASESCAPE).
  4 inventory     both open the soldier inventory from it (PAL_BATTLESCAPE). pointer: the client's mouse moves on its
                  inventory (test_base_partner_pointer.move) and the host draws the client's pointer in 208-211 with
                  the name within 208-212; then the host's mouse, read on the client: 48-51, name within 48-52.
                  pointer_hidden: the client turns its "Show Other Players' Cursors" option off (the harness option
                  setter): within POLL_S it draws neither the host's pointer nor its name while it still hears the
                  host's pointer (fresh, on); turned on again it draws the pointer at the same spot. Then both close
                  their screens with their OK.
  5 graphs_pedia  both open the Graphs (PAL_GRAPHS), a craft article (STR_SKYRANGER, PAL_UFOPAEDIA) and an item
                  article (STR_PISTOL, PAL_BATTLEPEDIA), each closed before the next.
  6 partner_left  back on the geoscape, the client leaves through disconnect_to_menu (the in-game "abandon to main
                  menu" path): the host's cursor returns to 252-255 within POLL_S while the host stays on a
                  geoscape-palette screen.
Every row runs after a failure. A precondition miss ends its own row. Exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_player_colours.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, cpu_load, cpu_text, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402
import test_base_partner_pointer as partner_pointer  # noqa: E402  (main-guarded: move, at, drawn)
import test_shared_start_funds as shared_start  # noqa: E402  (main-guarded: bring_up)

PORT = "48285"   # this test's own lobby port, so it can run beside test_shared_start_funds
HB = "HostBase"  # the base bring_up names
POLL_S = 2.0
SCREEN_S = 30.0
MARK_S = 3.0     # a partner's speed or screen reaches the other machine's marks within this
# where each machine's mouse goes on its Inventory surface: test_base_partner_pointer's PT1 / PT2, on no widget
POINTER_AT = {"client": (150, 120), "host": (60, 150)}
SPEED_IDS = ["_btn5Secs", "_btn1Min", "_btn5Mins", "_btn30Mins", "_btn1Hour", "_btn1Day"]
CLIENT_SPEED = 2  # 5 Mins; must not be the host's own speed button (else the next one)
GRAPHS_MARK = 6 + 2  # peer_marks order: six speed buttons, then Intercept, Bases, Graphs, Ufopaedia, Options, Funding
BUSY_MS = 1000   # a partner whose last time packet is older than this is busy (its speed mark turns to "?")
SHOW_OPT = "coopShowPartnerCursors"  # this machine's "Show Other Players' Cursors" option, default on
STALE_MS = 3000  # a partner pointer not heard for this long is hidden whatever the option says

# the game's cursor colour per palette outside a session (Mod.cpp: GEOSCAPE_CURSOR ... BATTLESCAPE_CURSOR)
STANDARD = {"PAL_GEOSCAPE": 252, "PAL_BASESCAPE": 252, "PAL_GRAPHS": 252, "PAL_UFOPAEDIA": 252,
            "PAL_BATTLESCAPE": 144, "PAL_BATTLEPEDIA": 144}


def run(p):
    return [p, p + 1, p + 2, p + 3]


def two_tone(p):
    return [p, p, p + 1, p + 1]


SEAT_SHADES = {
    0: {"PAL_GEOSCAPE": two_tone(7), "PAL_BASESCAPE": run(48), "PAL_BATTLESCAPE": run(48),
        "PAL_GRAPHS": two_tone(254), "PAL_UFOPAEDIA": run(66), "PAL_BATTLEPEDIA": run(48)},
    1: {"PAL_GEOSCAPE": run(245), "PAL_BASESCAPE": run(128), "PAL_BATTLESCAPE": run(208),
        "PAL_GRAPHS": two_tone(88), "PAL_UFOPAEDIA": run(132), "PAL_BATTLEPEDIA": run(208)},
}
SEAT = {"host": 0, "client": 1}
# the five positions a name or mark may use per seat (shades 0-4): a run is p..p+4, a two-tone colour p and p + 1
NAME_POSITIONS = {
    0: {"PAL_GEOSCAPE": [7, 8], "PAL_BATTLESCAPE": list(range(48, 53))},
    1: {"PAL_GEOSCAPE": list(range(245, 250)), "PAL_BATTLESCAPE": list(range(208, 213))},
}
OTHER = {"host": "client", "client": "host"}

FAILS = []


def cell(name, ok, expected, actual):
    print(f"{'PASS' if ok else 'FAIL'} {name}: expected {expected}, actual {actual}", flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def probe(gc):
    try:
        return gc.cmd({"cmd": "cursor_colours"})
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def stack(gc):
    try:
        return session.states_stripped(gc)
    except Exception as e:
        return [f"<get_state: {type(e).__name__}: {e}>"]


def wait_top(gc, name, timeout=SCREEN_S):
    t0 = time.time()
    while time.time() - t0 < timeout:
        top = (stack(gc) or [""])[-1]
        if name in top:
            return True
        time.sleep(0.05)
    return False


def poll(gc, family, shades, timeout=POLL_S):
    """cursor_colours until the family and shades are the expected ones, at most `timeout`. (probe, seconds)"""
    t0 = time.time()
    while True:
        p = probe(gc)
        if (p.get("family") == family and p.get("shades") == shades) or time.time() - t0 >= timeout:
            return p, round(time.time() - t0, 2)
        time.sleep(0.05)


def seat_cells(row, gc, family, live=True, fps=True):
    """The row's cells on one machine: the screen's family (precondition), the session flag, the seat, the shades and
    the FPS counter's colour. False when the precondition missed."""
    want = SEAT_SHADES[SEAT[gc.name]][family] if live else run(STANDARD[family])
    p, secs = poll(gc, family, want)
    print(f"EVIDENCE {row} {gc.name}: {p} after {secs}s; stack {stack(gc)}", flush=True)
    if not cell(f"{row} {gc.name} precondition: top screen palette", p.get("family") == family, family,
                p.get("family")):
        return False
    cell(f"{row} {gc.name} session live", p.get("live") is live, live, p.get("live"))
    if live:
        cell(f"{row} {gc.name} seat", p.get("localSeat") == SEAT[gc.name], SEAT[gc.name], p.get("localSeat"))
    cell(f"{row} {gc.name} cursor shades", p.get("shades") == want, want, p.get("shades"))
    if fps:
        cell(f"{row} {gc.name} FPS counter colour", p.get("fpsColor") == STANDARD[family], STANDARD[family],
             p.get("fpsColor"))
    return True


def open_on_both(row, host, client, req, top):
    ok = True
    for gc in (host, client):
        r = gc.cmd(dict(req))
        shown = wait_top(gc, top)
        ok = cell(f"{row} {gc.name} precondition: {req['cmd']} {req.get('base', req.get('id', ''))} opens {top}",
                  bool(r.get("ok") or r.get("opened")) and shown, f"reply ok and {top} on top",
                  f"reply {r}, stack {stack(gc)}") and ok
    return ok


def close_to_geoscape(row, host, client):
    for gc in (host, client):
        r = gc.cmd({"cmd": "close_screens"})
        cell(f"{row} {gc.name} precondition: back on the geoscape", wait_top(gc, "GeoscapeState"), "GeoscapeState",
             f"reply {r}, stack {stack(gc)}")


def within(positions, allowed):
    """A name's or mark's drawn colours: at least one, and every one a shade of the colour."""
    return bool(positions) and set(positions) <= set(allowed)


def peer_marks(gc):
    try:
        return gc.cmd({"cmd": "peer_marks"})
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def mark_of(p, i):
    marks = p.get("marks") or []
    return marks[i] if i < len(marks) else {}


def watch_mark(gc, i, allowed, speed=None, timeout=MARK_S, text="+"):
    """peer_marks on gc until marker i reads `text` in a non-empty subset of `allowed` (for a speed button `speed`, also
    while the partner reports that speed and is busy for "?", not busy for "+"), at most `timeout`. (last probe, seconds,
    every distinct [text, positions, busy] the marker showed)"""
    t0, seen = time.time(), []
    while True:
        p = peer_marks(gc)
        m = mark_of(p, i)
        busy = (p.get("peerAgeMs") or 0) > BUSY_MS
        look = [m.get("text"), m.get("positions"), busy]
        if look not in seen:
            seen.append(look)
        ok = m.get("text") == text and within(m.get("positions"), allowed)
        if speed is not None:
            ok = ok and p.get("peerSpeed") == SPEED_IDS[speed] and busy == (text == "?")
        if ok or time.time() - t0 >= timeout:
            return p, round(time.time() - t0, 2), seen
        time.sleep(0.05)


def speed_mark_cells(row, gc, idx):
    """gc's mark for its partner on speed button idx: "+" in the partner's geoscape colour while the partner is active."""
    partner = OTHER[gc.name]
    allowed = NAME_POSITIONS[SEAT[partner]]["PAL_GEOSCAPE"]
    p, secs, seen = watch_mark(gc, idx, allowed, speed=idx)
    m = mark_of(p, idx)
    print(f"EVIDENCE {row} {gc.name} after {secs}s: {p}", flush=True)
    print(f"EVIDENCE {row} {gc.name} mark on {SPEED_IDS[idx]}, every [text, positions, busy] seen: {seen}", flush=True)
    if not cell(f"{row} {gc.name} precondition: the {partner}'s speed {SPEED_IDS[idx]} arrives, active",
                p.get("peerSpeed") == SPEED_IDS[idx] and (p.get("peerAgeMs") or 0) <= BUSY_MS,
                f"peerSpeed {SPEED_IDS[idx]}, peerAgeMs <= {BUSY_MS}",
                f"peerSpeed {p.get('peerSpeed')}, peerAgeMs {p.get('peerAgeMs')}"):
        return
    cell(f"{row} {gc.name} mark on {SPEED_IDS[idx]} text", m.get("text") == "+", "+", m.get("text"))
    cell(f"{row} {gc.name} mark on {SPEED_IDS[idx]} colours", within(m.get("positions"), allowed),
         f"a non-empty subset of {allowed}", m.get("positions"))


def row_marks(host, client):
    """The client on a speed button other than the host's: each machine's mark for the other. Returns the host's speed
    index (None when unread)."""
    hp = peer_marks(host)
    hidx = hp.get("speedIndex")
    print(f"EVIDENCE marks host before: {hp}", flush=True)
    if not cell("marks host precondition: on the geoscape with a speed selected", hp.get("ok") is True and hidx in range(6),
                "peer_marks ok, speedIndex 0-5", hp):
        return None
    cidx = CLIENT_SPEED if CLIENT_SPEED != hidx else CLIENT_SPEED + 1
    r = client.cmd({"cmd": "geo_set_speed", "idx": cidx})
    if not cell(f"marks client precondition: selects {SPEED_IDS[cidx]}", r.get("ok") is True, "geo_set_speed ok", r):
        return hidx
    speed_mark_cells("marks", host, cidx)
    speed_mark_cells("marks", client, hidx)
    return hidx


def row_marks_graphs(host, client, hidx):
    """The client clicks GRAPHS: the host's mark on its Graphs button. Then the client is back on the geoscape at the
    host's speed."""
    r = session.click_widget_ready(client, "GRAPHS")
    shown = wait_top(client, "GraphsState")
    if cell("marks_graphs client precondition: GRAPHS opens the Graphs", bool(r.get("ok")) and shown,
            "click ok and GraphsState on top", f"reply {r}, stack {stack(client)}"):
        allowed = NAME_POSITIONS[SEAT["client"]]["PAL_GEOSCAPE"]
        p, secs, seen = watch_mark(host, GRAPHS_MARK, allowed)
        m = mark_of(p, GRAPHS_MARK)
        print(f"EVIDENCE marks_graphs host after {secs}s: {p}", flush=True)
        print(f"EVIDENCE marks_graphs host mark on GRAPHS, every [text, positions, busy] seen: {seen}", flush=True)
        if cell("marks_graphs host precondition: the client's screen is the Graphs", p.get("peerScreen") == 2, 2,
                p.get("peerScreen")):
            cell("marks_graphs host mark on GRAPHS text", m.get("text") == "+", "+", m.get("text"))
            cell("marks_graphs host mark on GRAPHS colours", within(m.get("positions"), allowed),
                 f"a non-empty subset of {allowed}", m.get("positions"))
    r = client.cmd({"cmd": "close_screens"})
    cell("marks_graphs client precondition: back on the geoscape", wait_top(client, "GeoscapeState"), "GeoscapeState",
         f"reply {r}, stack {stack(client)}")
    if hidx in range(6):
        r = client.cmd({"cmd": "geo_set_speed", "idx": hidx})
        cell(f"marks_graphs client precondition: selects the host's {SPEED_IDS[hidx]} again", r.get("ok") is True,
             "geo_set_speed ok", r)


def row_mark_busy(player, obs, idx):
    """player, on speed button idx, opens a window that belongs to none of the toolbar buttons: obs's mark for it."""
    row = f"mark_busy {player.name}"
    allowed = NAME_POSITIONS[SEAT[player.name]]["PAL_GEOSCAPE"]
    r = player.cmd({"cmd": "show_notice", "message": "busy"})
    if not cell(f"{row} precondition: a notice opens", wait_top(player, "GiftNoticeState"), "GiftNoticeState on top",
                f"reply {r}, stack {stack(player)}"):
        return
    p, secs, seen = watch_mark(obs, idx, allowed, speed=idx, text="?")
    m = mark_of(p, idx)
    print(f"EVIDENCE {row} {obs.name} after {secs}s, every [text, positions, busy] seen: {seen}", flush=True)
    if cell(f"{row} {obs.name} precondition: {player.name} is on no known screen and its time packets stopped",
            p.get("peerScreen") == -1 and (p.get("peerAgeMs") or 0) > BUSY_MS, f"peerScreen -1, peerAgeMs > {BUSY_MS}",
            f"peerScreen {p.get('peerScreen')}, peerAgeMs {p.get('peerAgeMs')}"):
        cell(f"{row} {obs.name} mark on {SPEED_IDS[idx]} text", m.get("text") == "?", "?", m.get("text"))
        cell(f"{row} {obs.name} mark on {SPEED_IDS[idx]} colours", within(m.get("positions"), allowed),
             f"a non-empty subset of {allowed}", m.get("positions"))
    r = player.cmd({"cmd": "close_screens"})
    if cell(f"{row} precondition: back on the geoscape", wait_top(player, "GeoscapeState"), "GeoscapeState",
            f"reply {r}, stack {stack(player)}"):
        p, secs, seen = watch_mark(obs, idx, allowed, speed=idx)
        m = mark_of(p, idx)
        cell(f"{row} {obs.name} mark after the window", m.get("text") == "+" and within(m.get("positions"), allowed),
             f"+ in a non-empty subset of {allowed}", f"{m.get('text')} {m.get('positions')}")


def row_pointer(mover, obs):
    """mover's mouse moves on its inventory: obs draws mover's pointer in mover's battle-palette shades 0-3 and its
    name within shades 0-4."""
    row = f"pointer {mover.name}"
    seat = SEAT[mover.name]
    want = SEAT_SHADES[seat]["PAL_BATTLESCAPE"]
    allowed = NAME_POSITIONS[seat]["PAL_BATTLESCAPE"]
    pt = POINTER_AT[mover.name]
    ev = {}
    if not cell(f"{row} precondition: {mover.name}'s mouse at {list(pt)} on its inventory",
                partner_pointer.move(mover, pt, ev), "cursor_pos there", ev):
        return
    at = partner_pointer.at(obs, pt)
    t0 = time.time()
    while True:
        d = partner_pointer.drawn(obs)
        there = d.get("ptr") is True and [d.get("x"), d.get("y")] == at
        if (there and d.get("ptrShades") == want and within(d.get("namePositions"), allowed)) \
                or time.time() - t0 >= POLL_S:
            break
        time.sleep(0.05)
    print(f"EVIDENCE {row} {obs.name} after {round(time.time() - t0, 2)}s: {d}", flush=True)
    if not cell(f"{row} {obs.name} precondition: draws the {mover.name}'s pointer at {at}", there, f"ptr true at {at}",
                f"ptr {d.get('ptr')} at {[d.get('x'), d.get('y')]}"):
        return
    cell(f"{row} {obs.name} pointer shades", d.get("ptrShades") == want, want, d.get("ptrShades"))
    cell(f"{row} {obs.name} name colours", within(d.get("namePositions"), allowed),
         f"name {d.get('name')!r} in a non-empty subset of {allowed}", d.get("namePositions"))


def show_option(gc, value):
    """Sets gc's SHOW_OPT through the harness option setter. The reply."""
    try:
        return gc.cmd({"cmd": "set_option", "name": SHOW_OPT, "value": value})
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def watch_drawn(gc, pred, timeout=POLL_S):
    """gc's partner overlay draw record until pred holds, at most `timeout`. (record, seconds)"""
    t0 = time.time()
    while True:
        d = partner_pointer.drawn(gc)
        if pred(d) or time.time() - t0 >= timeout:
            return d, round(time.time() - t0, 2)
        time.sleep(0.05)


def row_pointer_hidden(mover, obs):
    """obs turns its option off: it draws neither mover's pointer nor its name while it still hears mover's pointer;
    turned on again, it draws the pointer at the same spot."""
    row = f"pointer_hidden {mover.name}"
    at = partner_pointer.at(obs, POINTER_AT[mover.name])
    shown = lambda d: d.get("ptr") is True and [d.get("x"), d.get("y")] == at  # noqa: E731
    d, secs = watch_drawn(obs, shown)
    if not cell(f"{row} {obs.name} precondition: draws the {mover.name}'s pointer at {at}", shown(d),
                f"ptr true at {at}", f"ptr {d.get('ptr')} at {[d.get('x'), d.get('y')]}"):
        return
    r = show_option(obs, False)
    print(f"EVIDENCE {row} {obs.name} set_option {SHOW_OPT} false: {r}", flush=True)
    cell(f"{row} {obs.name} turns its option off through the option setter",
         r.get("ok") is True and r.get("value") is False, "ok, value false", r)
    d, secs = watch_drawn(obs, lambda d: d.get("ptr") is False and d.get("nameShown") is False)
    peer = (partner_pointer.equip(obs).get("presence") or {}).get("peer") or {}
    print(f"EVIDENCE {row} {obs.name} after {secs}s: drawn {d}; peer {peer}", flush=True)
    cell(f"{row} {obs.name} draws neither the {mover.name}'s pointer nor its name with its option off",
         d.get("ptr") is False and d.get("nameShown") is False, "ptr false, nameShown false",
         [d.get("ptr"), d.get("nameShown")])
    cell(f"{row} {obs.name} still hears the {mover.name}'s pointer", peer.get("seat") == SEAT[mover.name]
         and peer.get("on") is True and isinstance(peer.get("ageMs"), int) and 0 <= peer["ageMs"] < STALE_MS,
         f"seat {SEAT[mover.name]}, on, age under {STALE_MS} ms", [peer.get("seat"), peer.get("on"), peer.get("ageMs")])
    r = show_option(obs, True)
    d, secs = watch_drawn(obs, shown)
    print(f"EVIDENCE {row} {obs.name} option on {r}; after {secs}s: drawn {d}", flush=True)
    cell(f"{row} {obs.name} draws the {mover.name}'s pointer again with its option on", shown(d), f"ptr true at {at}",
         f"ptr {d.get('ptr')} at {[d.get('x'), d.get('y')]}")


def row_main_menu(host):
    shown = wait_top(host, "MainMenuState")
    if not cell("main_menu host precondition: main menu", shown, "MainMenuState on top", stack(host)):
        return
    p = probe(host)
    fam = p.get("family")
    print(f"EVIDENCE main_menu host: {p}", flush=True)
    if not cell("main_menu host precondition: a standard palette", fam in STANDARD, list(STANDARD), fam):
        return
    seat_cells("main_menu", host, fam, live=False, fps=False)


def row_geoscape(host, client):
    for gc in (host, client):
        seat_cells("geoscape", gc, "PAL_GEOSCAPE")


def row_base_and_inventory(host, client):
    if open_on_both("base", host, client, {"cmd": "open_soldiers", "base": HB}, "SoldiersState"):
        for gc in (host, client):
            seat_cells("base", gc, "PAL_BASESCAPE")
        if open_on_both("inventory", host, client, {"cmd": "soldiers_inventory"}, "InventoryState"):
            for gc in (host, client):
                seat_cells("inventory", gc, "PAL_BATTLESCAPE")
            row_pointer(client, host)
            row_pointer(host, client)
            row_pointer_hidden(host, client)
        for gc in (host, client):
            if "InventoryState" in stack(gc):
                r = gc.cmd({"cmd": "battle_inventory", "action": "ok"})
                cell(f"inventory {gc.name} precondition: inventory OK", wait_top(gc, "SoldiersState"),
                     "SoldiersState on top", f"reply {r}, stack {stack(gc)}")
            if "SoldiersState" in stack(gc):
                r = gc.cmd({"cmd": "soldiers_ok"})
                cell(f"inventory {gc.name} precondition: soldier list OK", wait_top(gc, "GeoscapeState"),
                     "GeoscapeState on top", f"reply {r}, stack {stack(gc)}")
    close_to_geoscape("inventory", host, client)


def row_graphs_pedia(host, client):
    for req, top, family in (({"cmd": "open_graphs"}, "GraphsState", "PAL_GRAPHS"),
                             ({"cmd": "open_article", "id": "STR_SKYRANGER"}, "ArticleStateCraft", "PAL_UFOPAEDIA"),
                             ({"cmd": "open_article", "id": "STR_PISTOL"}, "ArticleStateItem", "PAL_BATTLEPEDIA")):
        row = f"graphs_pedia {top}"
        if open_on_both(row, host, client, req, top):
            for gc in (host, client):
                seat_cells(row, gc, family)
        close_to_geoscape(row, host, client)


def row_partner_left(host, client):
    p = probe(host)
    before = stack(host)
    print(f"EVIDENCE partner_left host before: {p}; stack {before}", flush=True)
    if not cell("partner_left host precondition: seat colour on the geoscape",
                p.get("family") == "PAL_GEOSCAPE" and p.get("shades") == SEAT_SHADES[0]["PAL_GEOSCAPE"],
                f"PAL_GEOSCAPE {SEAT_SHADES[0]['PAL_GEOSCAPE']}", f"{p.get('family')} {p.get('shades')}"):
        return
    r = client.cmd({"cmd": "disconnect_to_menu"})
    print(f"EVIDENCE partner_left client disconnect_to_menu: {r}", flush=True)
    seat_cells("partner_left", host, "PAL_GEOSCAPE", live=False, fps=False)
    print(f"EVIDENCE partner_left host stack before {before} after {stack(host)}", flush=True)


def main():
    host_dir = make_user_dir("player_colours_host")
    client_dir = make_user_dir("player_colours_client")
    host = GameClient("host", 48285, host_dir)
    client = GameClient("client", 48286, client_dir)
    t0 = time.time()
    print(f"cpu at start {cpu_text(cpu_load()['cpu'])} %", flush=True)
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        row_main_menu(host)
        shared_start.PORT = PORT
        shared_start.bring_up(host, client)
        row_geoscape(host, client)
        hidx = row_marks(host, client)
        row_marks_graphs(host, client, hidx)
        if hidx in range(6):
            row_mark_busy(client, host, hidx)
            row_mark_busy(host, client, hidx)
        row_base_and_inventory(host, client)
        row_graphs_pedia(host, client)
        row_partner_left(host, client)
    finally:
        shutdown_clients(host, client)
    print(f"cpu at end {cpu_text(cpu_load()['cpu'])} %; wall {round(time.time() - t0, 1)} s", flush=True)
    if FAILS:
        print(f"FAILED {len(FAILS)} cells: {FAILS}", flush=True)
        sys.exit(2)
    print("ALL PLAYER COLOUR CELLS PASSED", flush=True)


if __name__ == "__main__":
    main()
