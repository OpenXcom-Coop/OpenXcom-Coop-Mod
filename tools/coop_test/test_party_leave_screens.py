"""Three players on the globe: player 3 leaves while something is open that all players share.

  first_base   (separate) players 1 and 2 have placed their first base, player 3 is gone before it has placed one. It comes
               back to the globe where it places the base, the host reads its name until then, and the campaign begins for all
               with three bases.
  base_placed  (separate) player 3 has placed its first base and is gone while player 2 still places one. It comes back and
               waits, the host waits for player 2 only, nothing begins. With player 2's base the campaign begins for all.
  host_places  (separate) the same while the host still places its base: it can go on as soon as player 3 is back, and player 3
               reads that the host's base is missing, however long the host takes.
  dogfight     (shared) an interceptor fights a UFO. While player 3 is missing the distance and the mode stand still, and the
               fight goes on afterwards.
  sell_list    (shared) all three have the Sell screen open and each has changed one amount. Player 3 leaves: every amount
               stays, also that of player 3, who is no longer named as a player on this screen. Player 3 comes back, opens the
               screen and sees all three amounts.

Run:  python tools/coop_test/test_party_leave_screens.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import test_shared_selection as SEL  # noqa: E402

GAMES = 3
LAST = GAMES - 1
GLOBE, PLACE = "GeoscapeState", "BuildNewBaseState"
L_WAIT, BASES = party.WAIT_RESUME, party.WAIT_START      # the host waits for a player, for the first bases
QUIET_S, LONG_S = 2.0, 35.0       # a game asks for the world for 30 s when it hears nothing about a base
ITEMS = ("STR_RIFLE", "STR_PISTOL", "STR_GRENADE")      # player 1 changes the first, player 2 the second, player 3 the third


def bases(gc):
    return sorted((b["name"], b["ownerPlayerName"]) for b in gc.ok({"cmd": "geo_state"})["bases"])


def start(p):
    p.lobby("separate")
    p.ready()
    p.press_start()


def begins(r, row, p):
    """the host's BEGIN: everybody is on the globe with three bases"""
    p.begin()
    want = sorted((p.bases[n], p.names[n]) for n in range(GAMES))
    r.cell(row + "-three_bases", all(bases(gc) == want for gc in p.all), {p.seat_of(gc): bases(gc) for gc in p.all})
    L.seat_is_kept(r, row, p, LAST)
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def row_first_base(r, row, p):
    start(p)
    for n in range(LAST):
        p._place(n)
    there = L.wait(lambda: PLACE in L.stack(p.seat(LAST)) and L.names_in(p, L.window(p.host).get("title", "")) == [LAST], 60.0)
    r.cell(row + "-the_host_waits_for_its_base", there, {"screens": L.screens(p), "window": L.window(p.host)})
    p.drop(LAST)
    named = L.wait(lambda: L.states(p).get(LAST) == "gone"
                   and all(L.names_in(p, L.window(gc).get("title", "")) == [LAST] for gc in p.all), 30.0)
    r.cell(row + "-everybody_reads_who_is_missing", named, {p.seat_of(gc): L.window(gc) for gc in p.all})
    p.rejoin(LAST, wait=False)

    def places():
        L.close_join_windows(p)
        return PLACE in L.stack(p.seat(LAST))
    r.cell(row + "-who_comes_back_places_its_base", L.wait(places, 60.0, 0.2), L.screens(p))
    again = L.wait(lambda: L.window(p.host).get("code") == BASES, 10.0)
    r.cell(row + "-the_host_still_waits", again and L.names_in(p, L.window(p.host).get("title", "")) == [LAST], L.window(p.host))
    p._place(LAST)
    begins(r, row, p)


def returns_with_a_base(r, row, p, placing, takes_s=QUIET_S):
    """player 3 has its base and leaves. `placing` is who still places one: it can go on once player 3 is back, and takes
    its time."""
    p.drop(LAST)
    gone = L.wait(lambda: L.states(p).get(LAST) == "gone" and all(
        L.names_in(p, L.window(gc).get("title", "")) == [LAST] for gc in p.all if gc is p.host or p.seat_of(gc) != placing), 30.0)
    r.cell(row + "-who_waits_reads_who_is_missing", gone, {p.seat_of(gc): L.window(gc) for gc in p.all})
    p.rejoin(LAST, wait=False)

    def on():
        L.close_join_windows(p)
        return L.stack(p.seat(placing))[-1:] == [PLACE] and L.window(p.host).get("code") != L_WAIT
    r.cell(row + "-who_places_can_go_on", L.wait(on, 40.0, 0.2), {"screens": L.screens(p), "window": L.window(p.host)})
    L.wait(lambda: L.window(p.seat(LAST)), 20.0)
    time.sleep(takes_s)
    held = {n: L.window(p.seat(n)) for n in range(GAMES) if n != placing}
    r.cell(row + "-nothing_begins", all(held.values()), {"screens": L.screens(p), "windows": held})
    r.cell(row + "-who_waits_reads_for_whom", all(L.names_in(p, w.get("title", "")) == [placing] for w in held.values()), held)


def row_base_placed(r, row, p):
    start(p)
    p._place(0)
    p._place(LAST)
    L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [1], 30.0)
    returns_with_a_base(r, row, p, 1)
    r.cell(row + "-the_host_waits_for_player_2", L.names_in(p, L.window(p.host).get("title", "")) == [1], L.window(p.host))
    p._place(1)
    begins(r, row, p)


def row_host_places(r, row, p):
    start(p)
    for n in (1, LAST):
        p._place(n)
    L.wait(lambda: len(bases(p.host)) == GAMES, 20.0)
    returns_with_a_base(r, row, p, 0, LONG_S)
    p._place(0)
    begins(r, row, p)


def row_dogfight(r, row, p):
    base = p.host.ok({"cmd": "geo_state"})["bases"][0]
    craft = next(c for c in base["crafts"] if c["type"] == "STR_INTERCEPTOR")
    at = {"lon": base["lon"] + 0.03, "lat": base["lat"]}
    ufo = p.host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "race": "STR_SECTOID",
                     "region": "STR_NORTH_AMERICA", "trajectory": "P0", "state": "flying", "speed": 1, **at})["ufo_id"]
    # the craft arrives next to the UFO, so the game itself opens the fight
    p.host.ok({"cmd": "craft_force", "base": base["name"], "craft_id": craft["id"], "craft_type": craft["type"],
               "status": "STR_OUT", "fuel": 999999, "lowFuel": False, "dest": "ufo:%d" % ufo, **at})

    def fight():
        return next(({k: d[k] for k in ("updates", "dist", "minimized", "mode", "visible")}
                     for d in p.host.ok({"cmd": "dogfight_state"})["dogfights"] if d["ufoId"] == ufo and not d["ended"]), None)
    r.cell(row + "-runs", L.wait(lambda: (fight() or {}).get("updates", 0) > 0, 30.0, 0.02), {"fight": fight(), "screens": L.screens(p)})
    before, had = L.screens(p), L.loaded(p)
    p.drop(LAST)
    L.missing(r, row, p, before, LAST)
    L.stands_still(r, row, p, fight)
    p.rejoin(LAST, wait=False)
    L.back(r, row, p, {n: s for n, s in before.items() if n != LAST})
    after = fight()
    goes_on = after is not None and L.wait(lambda: fight() is None or fight()["updates"] > after["updates"], 10.0)
    r.cell(row + "-the_fight_goes_on", goes_on, {"after": after, "later": fight()})
    L.only_loads(r, row, p, had, LAST)
    p.host.cmd({"cmd": "dogfight_action", "action": "disengage", "ufo_id": ufo})
    L.wait(lambda: fight() is None, 30.0)


def shared_list(gc):
    """the amounts and the players of the Sell screen as this machine has them"""
    e = SEL.sel(gc, SEL.SEL_KEY) or {}
    return {"rows": {k: v for k, v in (e.get("rows") or {}).items() if v}, "viewers": sorted(e.get("viewers") or [])}


def row_sell_list(r, row, p):
    base = p.bases[0]
    for gc in reversed(p.all):
        for item in ITEMS:
            gc.ok({"cmd": "give_items", "base": base, "item": item, "count": 5})
    for gc in p.all:
        gc.ok({"cmd": "open_screen", "screen": "sell", "base": base})
        r.cell(row + "-is_open", L.wait(lambda g=gc: SEL.screen_ready(g), 10.0), L.stack(gc))
    for n, item in enumerate(ITEMS):
        SEL.set_amount(p.seat(n), n + 1, item=item)
    want = {"i:" + item: n + 1 for n, item in enumerate(ITEMS)}

    def seen():
        return {p.seat_of(gc): shared_list(gc) for gc in p.all}
    full = L.wait(lambda: all(v["rows"] == want for v in seen().values()) and seen()[0]["viewers"] == list(range(GAMES)), 10.0)
    r.cell(row + "-everybody_sees_all_amounts", full, seen())
    before, had = L.screens(p), L.loaded(p)
    p.drop(LAST)
    L.missing(r, row, p, before, LAST)
    stays = L.wait(lambda: all(v == {"rows": want, "viewers": [0, 1]} for v in seen().values()), 10.0)
    r.cell(row + "-all_amounts_stay", stays, seen())
    p.rejoin(LAST, wait=False)
    L.back(r, row, p, {n: s for n, s in before.items() if n != LAST})
    three = p.seat(LAST)
    L.wait(lambda: L.stack(three) == [GLOBE], 20.0)
    three.ok({"cmd": "open_screen", "screen": "sell", "base": base})
    again = L.wait(lambda: SEL.screen_ready(three) and all(v == {"rows": want, "viewers": list(range(GAMES))} for v in seen().values()), 15.0)
    r.cell(row + "-who_comes_back_sees_them", again, seen())
    L.only_loads(r, row, p, had, LAST)
    for gc in p.all:
        gc.cmd({"cmd": "close_screens"})


def separate(r, rows):
    for name in rows:
        def one(row=name):
            with party.Party("leave_scr_separate", players=GAMES, transport="tcp") as p:
                ROWS["separate"][row](r, row, p)
        r.run(name, one)


def shared(r, rows):
    with party.Party("leave_scr_shared", players=GAMES, transport="tcp") as p:
        p.start_campaign("shared")
        p.slow_clock()
        for name in rows:
            def one(row=name):
                ROWS["shared"][row](r, row, p)
                L.drain(p)
                L.world_equal(r, row, p)
                L.clock_runs(r, row, p)
            r.run(name, one)


ROWS = {"separate": {"first_base": row_first_base, "base_placed": row_base_placed, "host_places": row_host_places}, "shared": {"dogfight": row_dogfight, "sell_list": row_sell_list}}


def main():
    r = L.Rows("test_party_leave_screens")
    for boot, do in (("separate", separate), ("shared", shared)):
        rows = [n for n in ROWS[boot] if not sys.argv[1:] or n in sys.argv[1:]]
        if rows:
            r.run(boot, do, r, rows)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
