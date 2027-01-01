"""Three players in a mission: after the battle everybody has one world again, and a second part begins for all.

  world_after   a landing in a SHARED campaign is won. Everybody reads the same page, and back on the globe all three worlds
                are equal and the clock runs.
  second_part   a mission with two parts. The first is won, every player gets the second part with the soldiers of the first,
                and turn 1 begins for all. The three copies are equal, and a soldier of every player can walk.
  part_waits    player 3's game has the second part and does not say so yet: turn 1 does not begin. Then that game is gone. The
                two others keep the second part. Player 3 comes back to it alone, and turn 1 begins for all.

Run:  python tools/coop_test/test_three_players_mission.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
import test_three_players_battle as T  # noqa: E402

GAMES = 3
FIRST, SECOND = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"


def mission(p):
    return {p.seat_of(gc): session.battle_state(gc).get("missionType") for gc in p.all}


def last_turn(p):
    """the last alien falls and everybody ends the turn"""
    PB.win(p)
    for n in range(GAMES):
        PB.press_end_turn(p.seat(n))


def close_host_page(p, there):
    """the host closes the page between two turns, until there() is true"""
    return L.wait(lambda: p.host.cmd({"cmd": "close_nextturn"}) and there(), 90.0, 0.2)


def row_world_after(r, row):
    with party.Party("three_mission", players=GAMES, options={"battleAutoEnd": False}) as p:
        p.start_campaign("shared")
        p.slow_clock()
        p.land({0: 2, 1: 2, 2: 2}, seed=1)
        L.pin_aliens(p)
        last_turn(p)
        r.cell(row + "-the_page", close_host_page(p, lambda: all(PB.page_open(gc) for gc in p.all)), L.screens(p))
        pages = {n: [a.get(k) for k in ("title", "rating", "rows", "total")] for n, a in p.each({"cmd": "debrief_state"}).items()}
        r.cell(row + "-one_page", pages[0][0] and all(page == pages[0] for page in pages.values()), pages)

        def globe():
            for gc in p.all:
                if session.top_state(gc) not in ("GeoscapeState", "CoopState"):
                    gc.cmd({"cmd": "dismiss_popup"})
            T.resume(p)
            return all(L.stack(gc) == ["GeoscapeState"] for gc in p.all)
        r.cell(row + "-all_on_the_globe", L.wait(globe, 90.0, 0.3), L.screens(p))
        L.world_equal(r, row, p)
        L.clock_runs(r, row, p)


def first_part(r, row, p):
    """the first part is won, and the host closes its page: the second part is on its way"""
    p.start_battle(mission=FIRST, seed=1)
    L.pin_aliens(p)
    mine = {n: PB.soldiers(p.host, n) for n in range(GAMES)}
    last_turn(p)
    return mine


def second_part(r, row, p, mine):
    """everybody equips, turn 1, equal copies, and everybody's soldiers are the ones of the first part"""
    T.go_ready(p, *range(GAMES))
    r.cell(row + "-turn_1_begins", T.first_turn(p), L.screens(p))
    r.cell(row + "-everybody_is_in_it", set(mission(p).values()) == {SECOND}, mission(p))
    seen = {p.seat_of(gc): {n: PB.soldiers(gc, n) for n in range(GAMES)} for gc in p.all}
    r.cell(row + "-same_soldiers", all(v == mine for v in seen.values()), {"first": mine, "second": seen})
    L.pin_aliens(p)
    L.battle_equal(r, row, p)
    for n in range(GAMES):
        PB.step(p, n)
    L.battle_equal(r, row + "-walked", p)


def row_second_part(r, row):
    with party.Party("three_parts", players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
        mine = first_part(r, row, p)
        there = close_host_page(p, lambda: set(mission(p).values()) == {SECOND})
        r.cell(row + "-it_comes", there, {"mission": mission(p), "screens": L.screens(p)})
        second_part(r, row, p, mine)


def row_part_waits(r, row):
    with party.Party("three_parts_leave", players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
        mine = first_part(r, row, p)
        p.seat(2).ok({"cmd": "hold_battle_ready", "on": True})
        held = close_host_page(p, lambda: p.seat(2).cmd({"cmd": "hold_battle_ready"}).get("held") is True
                               and session.battle_state(p.seat(1)).get("missionType") == SECOND)
        r.cell(row + "-player_3_has_not_answered", held, {"mission": mission(p), "screens": L.screens(p)})
        T.go_ready(p, 0, 1)
        T.turn_1_waits(r, row, p)
        had = L.loaded(p)
        p.drop(2)
        waits = L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [2], 30.0)
        r.cell(row + "-the_host_reads_the_name", waits, L.window(p.host))
        r.cell(row + "-player_2_keeps_it", session.battle_state(p.seat(1)).get("missionType") == SECOND, L.screens(p))
        p.rejoin(2, wait=False)
        L.wait(lambda: T.resume(p) or T.MAP in L.stack(p.seat(2)), 60.0)
        second_part(r, row, p, mine)
        L.seat_is_kept(r, row, p, 2)
        L.only_loads(r, row, p, had, 2)


ROWS = {"world_after": row_world_after, "second_part": row_second_part, "part_waits": row_part_waits}


def main():
    r = L.Rows("test_three_players_mission")
    L.close_join_windows = T.resume
    for name in sys.argv[1:] or ROWS:
        r.run(name, ROWS[name], r, name)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
