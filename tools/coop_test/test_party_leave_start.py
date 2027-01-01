"""Three players, one is gone while the game starts. Nobody plays before everybody is there, the others keep what they have,
and the player who comes back gets it from the beginning.

  world    a new SHARED campaign: player 3's game is gone while the world is on its way to it. Player 2 has its world and
           does not load it a second time. Player 3 comes back and the campaign begins for all.
  battle   a custom battle: player 3 has the battle and does not say so yet, then its game is gone. The host and player 2
           keep the battle and their briefing, turn 1 does not begin. Player 3 comes back to the equip screen, without the
           briefing, and turn 1 begins for all.
  both     the same, and then player 2, who has the battle, is gone too. The host keeps the battle and its briefing and reads
           both names. Player 2 comes back first, then player 3, and turn 1 begins for all.

Run:  python tools/coop_test/test_party_leave_start.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

GAMES = 3


def named(p, gone):
    return L.wait(lambda: all(L.names_in(p, L.window(gc).get("title", "")) == [gone] for gc in p.all), 40.0)


def row_world(r, row, p):
    last = p.players - 1
    p.lobby("shared")
    p.ready()
    p.seat(last).ok({"cmd": "hold_world_load", "on": True})
    p.press_start()
    p.place_bases("shared")
    others = [n for n in range(1, last)]
    r.cell(row + "-the_others_have_it", L.wait(lambda: all("GeoscapeState" in L.stack(p.seat(n)) for n in others), 60.0), L.screens(p))
    p.drop(last)
    r.cell(row + "-everybody_reads_who_is_missing", named(p, last), {p.seat_of(gc): L.window(gc) for gc in p.all})
    # a start sends two worlds, the finished one follows when the first base is there
    L.wait(lambda: all(L.states(p).get(n) == "playing" for n in others), 30.0)
    had = L.loaded(p)
    p.rejoin(last, wait=False)

    def globe():
        L.close_join_windows(p)
        return all(L.stack(gc) == ["GeoscapeState"] for gc in p.all)
    r.cell(row + "-begins_for_all", L.wait(globe, 90.0, 0.2), L.screens(p))
    L.seat_is_kept(r, row, p, last)
    L.only_loads(r, row, p, had, last)
    L.world_equal(r, row, p)


def row_battle(r, row, p):
    last = p.players - 1
    p.enter_battle = lambda: None       # start_battle ends with the host's OK, the way into the battle is this row's
    p.start_battle(seed=1, before_ok=lambda q: q.seat(last).ok({"cmd": "hold_battle_ready", "on": True}))
    waits = L.wait(lambda: p.seat(last).cmd({"cmd": "hold_battle_ready"}).get("held") is True
                   and all(L.stack(p.seat(n))[-1:] == ["BriefingState"] for n in range(last)), 90.0)
    r.cell(row + "-everybody_has_the_battle", waits, L.screens(p))
    had = L.loaded(p)
    p.drop(last)
    r.cell(row + "-everybody_reads_who_is_missing", named(p, last), {p.seat_of(gc): L.window(gc) for gc in p.all})
    r.cell(row + "-the_battle_is_kept", all(session.battle_state(gc).get("inBattle") for gc in p.all), L.screens(p))
    p.rejoin(last, wait=False)

    def where_they_were():
        L.close_join_windows(p)
        return all(L.stack(p.seat(n))[-1:] == ["BriefingState"] for n in range(last)) and L.stack(p.seat(last))[-1:] == ["InventoryState"]
    r.cell(row + "-goes_on_by_itself", L.wait(where_they_were, 90.0, 0.2), L.screens(p))
    p.host.ok({"cmd": "click_widget", "match": "ok"})
    for n in range(1, last):
        session.dismiss_client_briefing(p.seat(n))
    session.equip_both_ready(p.host, p.clients)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    r.cell(row + "-turn_1_begins_for_all", all(L.stack(gc)[-1:] == ["BattlescapeState"] for gc in p.all)
           and {session.battle_state(gc).get("turn") for gc in p.all} == {1}, L.screens(p))
    L.seat_is_kept(r, row, p, last)
    L.only_loads(r, row, p, had, last)
    L.battle_equal(r, row, p)


def row_both(r, row, p):
    p.enter_battle = lambda: None
    gone = list(range(1, p.players))
    last = gone[-1]
    p.start_battle(seed=1, before_ok=lambda q: q.seat(last).ok({"cmd": "hold_battle_ready", "on": True}))
    waits = L.wait(lambda: p.seat(last).cmd({"cmd": "hold_battle_ready"}).get("held") is True
                   and all(L.stack(p.seat(n))[-1:] == ["BriefingState"] for n in range(last)), 90.0)
    r.cell(row + "-everybody_has_the_battle", waits, L.screens(p))
    for n in reversed(gone):
        p.drop(n)
        away = [m for m in gone if m >= n]
        r.cell("%s-player_%d_goes" % (row, n + 1), L.wait(lambda: all(
            L.names_in(p, L.window(gc).get("title", "")) == away for gc in p.all), 40.0), {p.seat_of(gc): L.window(gc) for gc in p.all})
    r.cell(row + "-the_host_keeps_the_battle", session.battle_state(p.host).get("inBattle") is True and "BriefingState" in L.stack(p.host),
           L.screens(p))
    for n in gone:
        p.rejoin(n, wait=False)
        left = [m for m in gone if m > n]

        def there():
            L.close_join_windows(p)
            if left:
                return all(L.names_in(p, L.window(gc).get("title", "")) == left for gc in p.all)
            return L.stack(p.host)[-1:] == ["BriefingState"] and all(L.stack(p.seat(m))[-1:] == ["InventoryState"] for m in gone)
        r.cell("%s-player_%d_is_back" % (row, n + 1), L.wait(there, 90.0, 0.2), {m: [x, L.window(p.seat(m))] for m, x in L.screens(p).items()})
    p.host.ok({"cmd": "click_widget", "match": "ok"})
    session.equip_both_ready(p.host, p.clients)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    r.cell(row + "-turn_1_begins_for_all", all(L.stack(gc)[-1:] == ["BattlescapeState"] for gc in p.all)
           and {session.battle_state(gc).get("turn") for gc in p.all} == {1}, L.screens(p))
    for n in gone:
        L.seat_is_kept(r, "%s-player_%d" % (row, n + 1), p, n)
    L.battle_equal(r, row, p)


ROWS = {"world": row_world, "battle": row_battle, "both": row_both}


def main():
    r = L.Rows("test_party_leave_start")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        with party.Party("leave_start_" + name, players=GAMES, transport="tcp") as p:
            r.run(name, ROWS[name], r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
