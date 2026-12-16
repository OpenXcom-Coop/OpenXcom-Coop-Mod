"""test_player_colours.py: while a co-op session is live, each player's own mouse cursor is drawn in their seat colour on
every screen. Single player and the time before a session starts keep the game's cursor colours, and the FPS counter
keeps its colour throughout.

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

Rows:
  1 main_menu     the host at the main menu before hosting: no session, its family's own run.
  2 geoscape      the Shared bring-up (test_shared_start_funds.bring_up, its own lobby port) to both machines on the
                  geoscape: host seat 0 green, client seat 1 blue, FPS colour 252 on both.
  3 base          both open HostBase's soldier list (PAL_BASESCAPE).
  4 inventory     both open the soldier inventory from it (PAL_BATTLESCAPE), then close both screens with their OK.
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
import test_shared_start_funds as shared_start  # noqa: E402  (main-guarded: bring_up)

PORT = "48285"   # this test's own lobby port, so it can run beside test_shared_start_funds
HB = "HostBase"  # the base bring_up names
POLL_S = 2.0
SCREEN_S = 30.0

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
