"""Separate campaign: another player's bases and craft are drawn on the globe in that player's colour.

The player colours are the ones of the mouse cursors: the host green, then blue, red and yellow in the order of the
campaign's player list. A player's own bases and craft keep the game's markers. In a Shared campaign everything belongs to
everybody, so all markers stay as they are.

One Separate campaign with two games. Both list two more players (campaign_roster), and each of the four players gets a
base with a craft at a place of its own (the two first bases of the campaign lie on one spot), so the globe shows the
bases and craft of four owners. The markers are three by three screen pixels and blink between a
lighter and a darker shade. Every check reads the drawn pixels of one marker on one machine's screen until it has seen
both shades:

  <machine> <owner>'s base   the own base is the game's hollow square (palette 9 and 10), another player's base a filled
                             square in the colour of its owner, with a darker middle
  <machine> <owner>'s craft  the own craft is the game's diamond (11 and 12), another player's the same shape in the
                             colour of its owner
  shared                     the second player's screen in a Shared campaign: the base and its craft have the game's
                             markers

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_globe_owner_colours.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture as fixture  # noqa: E402
import shared_fixture  # noqa: E402

PORTS = (49960, 49961, 48152)
SHARED_PORTS = (49962, 49963, 48153)
PLAYERS = ["HostPlayer", "ClientPlayer", "Player3", "Player4"]
# one added base per player: its place, and how far from its base each player's craft is held (radians)
BASES = ["Globe1", "Globe2", "Globe3", "Globe4"]
PLACES = [(1.60, -0.30), (2.40, -0.55), (4.80, -0.55), (5.60, 0.20)]
CRAFT_OFF = 0.20
CRAFT = "STR_SKYRANGER"
# a player's colour on the geoscape palette, lightest first (CoopPlayerColours)
COLOURS = [(7, 7, 8, 8, 8), (245, 246, 247, 248, 249), (13, 13, 14, 14, 14), (252, 253, 254, 255, 255)]
SEE_S = 3.0               # a marker changes its shade ten times a second
VIEW_S = 0.25             # the screen shows the globe's new view

FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def looks(gc, lon, lat):
    """The different looks of the marker at a place on gc's globe: each one the nine palette positions of its pixels."""
    p = gc.ok({"cmd": "globe_point", "centerLon": lon, "centerLat": lat, "lon": lon, "lat": lat})
    time.sleep(VIEW_S)
    seen, end = [], time.time() + SEE_S
    while time.time() < end and len(seen) < 2:
        r = gc.ok({"cmd": "screen_pixels", "x": p["globeX"] + p["x"] - 1, "y": p["globeY"] + p["y"] - 1, "w": 3, "h": 3})
        if r["pixels"] not in seen:
            seen.append(r["pixels"])
        time.sleep(0.02)
    return sorted(seen)


def shape(px, kind):
    """The colours a marker's own pixels have: (all but the middle, the middle) for a base, (the four points,) for a craft."""
    if kind == "base":
        return {px[i] for i in (0, 1, 2, 3, 5, 6, 7, 8)}, px[4]
    return {px[i] for i in (1, 3, 5, 7)}, None


def expected(kind, viewer, owner):
    """The two shades of the marker's outline, and of its middle where it has one (a base of another player)."""
    if owner == viewer:
        return ([9, 10] if kind == "base" else [11, 12]), None
    c = COLOURS[owner]
    return sorted((c[0], c[2])), (c[4] if kind == "base" else None)


def check_marker(name, gc, kind, viewer, owner, lon, lat):
    seen = looks(gc, lon, lat)
    want, middle = expected(kind, viewer, owner)
    outline = sorted(next(iter(shape(px, kind)[0])) for px in seen if len(shape(px, kind)[0]) == 1)
    middles = {shape(px, kind)[1] for px in seen}
    ok = outline == want and (middle is None or middles == {middle})
    check(name, ok, f"outline {want} middle {middle} expected, drawn looks {seen}")


def hold_craft(machines, base):
    """The base's first Skyranger held in flight beside its base, on every machine. Its place."""
    craft = next((c for c in base["crafts"] if c["type"] == CRAFT), None)
    if craft is None:
        ids = {gc.ok({"cmd": "spawn_craft", "type": CRAFT, "base": base["name"]})["craft_id"] for gc in machines}
        assert len(ids) == 1, f"setup: the new craft of {base['name']} has different numbers: {ids}"
        craft = {"id": ids.pop()}
    lon, lat = base["lon"] + CRAFT_OFF, base["lat"]
    for gc in machines:
        gc.ok({"cmd": "place_craft", "base": base["name"], "craft_id": craft["id"], "craft_type": CRAFT,
               "lon": lon, "lat": lat})
    return lon, lat


def separate():
    js = fixture.bring_up("sepglobe", PORTS)
    host, client = js.host, js.client
    try:
        fixture.assert_fresh_named_world(host, client)
        geo.slow_clock(host, client)
        for gc in (host, client):
            assert gc.ok({"cmd": "campaign_roster"})["names"] == PLAYERS[:2], f"setup: {gc.name}'s player list"
            assert gc.ok({"cmd": "campaign_roster", "names": PLAYERS})["names"] == PLAYERS
            for seat, (name, (lon, lat)) in enumerate(zip(BASES, PLACES)):
                gc.ok({"cmd": "add_base", "name": name, "lon": lon, "lat": lat, "coopbaseid": 424243 + seat,
                       "ownerPlayerName": PLAYERS[seat]})
        places = {}
        for base in fixture.geo(host)["bases"]:
            if base["name"] in BASES:
                places[base["name"]] = (base["lon"], base["lat"]), hold_craft((host, client), base)
        for viewer, gc in enumerate((host, client)):
            for owner, base in enumerate(BASES):
                for kind, at in zip(("base", "craft"), places[base]):
                    check_marker(f"{PLAYERS[viewer]} sees {PLAYERS[owner]}'s {kind}", gc, kind, viewer, owner, *at)
    finally:
        js.shutdown()


def shared():
    js = shared_fixture.bring_up("shglobe", SHARED_PORTS)
    try:
        geo.slow_clock(js.host, js.client)
        base = fixture.geo(js.host)["bases"][0]
        at = hold_craft((js.host, js.client), base)
        check_marker("shared: the base", js.client, "base", 1, 1, base["lon"], base["lat"])
        check_marker("shared: the craft", js.client, "craft", 1, 1, *at)
    finally:
        js.shutdown()


def main():
    separate()
    shared()
    if FAILS:
        print(f"{len(FAILS)} check(s) failed: {FAILS}")
        sys.exit(1)
    print("PASS separate_globe_owner_colours")


if __name__ == "__main__":
    main()
