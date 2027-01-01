"""Three players on the globe: player 3 leaves while something is open that all players share.

  first_base   (separate) players 1 and 2 have placed their first base, player 3 is gone before it has placed one. It comes
               back to the globe where it places the base, the host reads its name until then, and the campaign begins for all
               with three bases.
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

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import test_shared_selection as SEL  # noqa: E402

GAMES = 3
LAST = GAMES - 1
GLOBE, PLACE, SELL = "GeoscapeState", "BuildNewBaseState", "SellState"
ITEMS = ("STR_RIFLE", "STR_PISTOL", "STR_GRENADE")      # player 1 changes the first, player 2 the second, player 3 the third


def bases(gc):
    return sorted((b["name"], b["ownerPlayerName"]) for b in gc.ok({"cmd": "geo_state"})["bases"])


def row_first_base(r, row, p):
    p.lobby("separate")
    p.ready()
    p.press_start()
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
    r.cell(row + "-the_host_still_waits", L.names_in(p, L.window(p.host).get("title", "")) == [LAST], L.window(p.host))
    p._place(LAST)
    p.begin()
    want = sorted((p.bases[n], p.names[n]) for n in range(GAMES))
    r.cell(row + "-three_bases", all(bases(gc) == want for gc in p.all), {p.seat_of(gc): bases(gc) for gc in p.all})
    L.seat_is_kept(r, row, p, LAST)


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
    with party.Party("leave_scr_separate", players=GAMES, transport="tcp") as p:
        for name in rows:
            r.run(name, ROWS["separate"][name], r, name, p)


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


ROWS = {"separate": {"first_base": row_first_base}, "shared": {"dogfight": row_dogfight, "sell_list": row_sell_list}}


def main():
    r = L.Rows("test_party_leave_screens")
    for boot, do in (("separate", separate), ("shared", shared)):
        rows = [n for n in ROWS[boot] if not sys.argv[1:] or n in sys.argv[1:]]
        if rows:
            r.run(boot, do, r, rows)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
