"""Three players in a custom battle: each player gets the battle, answers for itself and comes back to it alone.

  start_slow     player 3's game has the battle and does not say so yet. The host and player 2 equip and are ready, turn 1
                 does not begin. Player 3 answers and is ready: turn 1 begins for all.
  start_leaves   player 3's game is gone at that point. The host and player 2 keep the battle. Player 3 comes back, equips,
                 and turn 1 begins for all.
  start_refused  player 3's game misses a map file. The battle is called off for all three, and everybody reads who misses
                 which file. That ends a custom battle's game.
  landing_refused the same with a landing in a SHARED campaign, and player 3's line is so slow that player 2 has loaded the
                 battle before player 3 says no. Everybody is back on the globe with one and the same world, the craft is on
                 its way home, and the clock runs again.
  comes_back     in the middle of a turn player 3's game is gone. Player 2 stays connected, its END TURN press stands, and its
                 game loads nothing. Player 3 comes back with the same seat and soldiers and presses again, the round ends.
  two_come_back  players 2 and 3 are gone. Both come back, in the other order than they left.
  repair         player 2's copy of the battle is wrong. Only player 2 loads it again.

Every row with a battle ends with three equal copies of the battle. The host presses RESUME when its waiting window
offers that.

Run:  python tools/coop_test/test_three_players_battle.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
import test_battle_not_loadable as NL  # noqa: E402
import test_party_leave_battle as PB  # noqa: E402
import test_party_repair_leave as PR  # noqa: E402

GAMES = 3
MAP = "BattlescapeState"


class FileParty(party.Party):
    """every game has the test's mod, player 3's copy of it misses the map files"""

    def __init__(self, tag, whole, broken, **kw):
        self._mods_of = {2: (broken,)}
        self._whole = (whole,)
        super().__init__(tag, **kw)

    def _new_game(self, n):
        self.mods = self._mods_of.get(n, self._whole)
        return super()._new_game(n)


def resume(p):
    """the windows over a battle that everybody is back in"""
    for gc in p.all:
        top = session.top_state(gc)
        if top == "Profile":
            gc.cmd({"cmd": "profile_ok", "top": True})
        elif top == "CoopReportState":
            gc.cmd({"cmd": "click_widget", "match": "DON'T SEND"})
    if "RESUME" in L.window(p.host).get("buttons", []):
        p.host.cmd({"cmd": "coop_dialog_back"})


def go_ready(p, *seats):
    """these players close their briefing and say that they have equipped"""
    def done():
        resume(p)
        for n in seats:
            top = session.top_state(p.seat(n))
            if top == "BriefingState":
                p.seat(n).cmd({"cmd": "click_widget", "match": "ok"})
            elif top == "InventoryState":
                p.seat(n).cmd({"cmd": "battle_inventory", "action": "ok"})
        ready = (session.event_state(p.host).get("equip") or {}).get("ready") or []
        return all(n < len(ready) and ready[n] for n in seats) or turns(p) == {1}
    return L.wait(done, 60.0, 0.1)


def turns(p):
    return {session.battle_state(gc).get("turn") for gc in p.all}


def first_turn(p):
    def there():
        resume(p)
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return turns(p) == {1} and all(L.stack(gc)[-1:] == [MAP] for gc in p.all)
    return L.wait(there, 60.0, 0.1)


def starts(p, **kw):
    """a custom battle up to the briefings, player 3's answer is held back"""
    p.enter_battle = lambda: None
    p.start_battle(seed=1, before_ok=lambda q: q.seat(2).ok({"cmd": "hold_battle_ready", "on": True}), **kw)
    return L.wait(lambda: p.seat(2).cmd({"cmd": "hold_battle_ready"}).get("held") is True
                  and "BriefingState" in L.stack(p.seat(1)), 90.0)


def turn_1_waits(r, row, p):
    time.sleep(2.0)
    r.cell(row + "-turn_1_waits", 1 not in {session.battle_state(p.seat(n)).get("turn") for n in (0, 1)}, L.screens(p))


def row_start_slow(r, row):
    with party.Party("three_start", players=GAMES, transport="tcp") as p:
        r.cell(row + "-player_3_has_not_answered", starts(p), L.screens(p))
        r.cell(row + "-the_others_are_ready", go_ready(p, 0, 1), session.event_state(p.host).get("equip"))
        turn_1_waits(r, row, p)
        p.seat(2).ok({"cmd": "hold_battle_ready", "on": False})
        go_ready(p, 2)
        r.cell(row + "-turn_1_begins", first_turn(p), L.screens(p))
        L.battle_equal(r, row, p)


def row_start_leaves(r, row):
    with party.Party("three_start_leaves", players=GAMES, transport="tcp") as p:
        r.cell(row + "-player_3_has_not_answered", starts(p), L.screens(p))
        had = L.loaded(p)
        go_ready(p, 0, 1)
        p.drop(2)
        waits = L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [2], 30.0)
        r.cell(row + "-the_host_reads_the_name", waits, L.window(p.host))
        r.cell(row + "-player_2_keeps_it", session.battle_state(p.seat(1)).get("inBattle") and p.seat(1).cmd(
            {"cmd": "get_coop"}).get("localSeat") == 1, L.screens(p))
        turn_1_waits(r, row, p)
        p.rejoin(2, wait=False)
        L.wait(lambda: resume(p) or MAP in L.stack(p.seat(2)), 60.0)
        go_ready(p, 0, 1, 2)
        r.cell(row + "-turn_1_begins", first_turn(p), L.screens(p))
        L.seat_is_kept(r, row, p, 2)
        L.only_loads(r, row, p, had, 2)
        L.battle_equal(r, row, p)


def row_start_refused(r, row):
    root = tempfile.mkdtemp(prefix="three_players_")
    try:
        whole, broken = NL.make_mod(root, "craft", True), NL.make_mod(root, "craft", False)
        with FileParty("three_refused", whole, broken, players=GAMES, transport="tcp") as p:
            p.enter_battle = lambda: None
            p.start_battle(seed=1)
            read = L.wait(lambda: NL.reads(p.host, p.names[2], NL.MISSING) and NL.reads(p.seat(1), p.names[2], NL.MISSING)
                          and NL.reads(p.seat(2), NL.MISSING), 60.0)
            r.cell(row + "-everybody_reads_it", read, {p.seat_of(gc): L.window(gc) for gc in p.all})
            left = {p.seat_of(gc): bool(session.battle_state(gc).get("inBattle")) for gc in p.all}
            r.cell(row + "-nobody_is_in_a_battle", not any(left.values()), {"battle": left, "screens": L.screens(p)})
    finally:
        shutil.rmtree(root, ignore_errors=True)


def row_landing_refused(r, row):
    root = tempfile.mkdtemp(prefix="three_players_")
    try:
        whole, broken = NL.make_mod(root, "craft", True), NL.make_mod(root, "craft", False)
        with FileParty("three_landing", whole, broken, players=GAMES, transport="udp", relay=(2,)) as p:
            p.start_campaign("shared")
            p.slow_clock()

            class Landed(Exception):
                pass
            wait_all = p.wait_all

            def until_landed(what, *args, **kw):
                if what == "the site is on every globe":
                    wait_all(what, *args, **kw)
                    p.slow(2, delay_ms=1500)
                    return
                if what == "everybody is in the battle":
                    raise Landed()
                wait_all(what, *args, **kw)
            p.wait_all = until_landed
            try:
                p.land({0: 2, 1: 2, 2: 2})
            except Landed:
                pass
            p.wait_all = wait_all
            loaded = L.wait(lambda: session.battle_state(p.seat(1)).get("inBattle"), 30.0, 0.02)
            r.cell(row + "-player_2_had_it", loaded, L.screens(p))
            read = L.wait(lambda: NL.reads(p.host, p.names[2], NL.MISSING) and NL.reads(p.seat(1), p.names[2], NL.MISSING)
                          and NL.reads(p.seat(2), NL.MISSING), 60.0)
            r.cell(row + "-everybody_reads_it", read, {p.seat_of(gc): L.window(gc) for gc in p.all})
            p.slow(2)

            def globe():
                for gc in p.all:
                    if session.top_state(gc) == "CoopState":
                        gc.cmd({"cmd": "coop_dialog_back"})
                return all(L.stack(gc) == ["GeoscapeState"] for gc in p.all)
            r.cell(row + "-all_on_the_globe", L.wait(globe, 60.0, 0.3), L.screens(p))
            L.world_equal(r, row, p)
            L.clock_runs(r, row, p)
    finally:
        shutil.rmtree(root, ignore_errors=True)


def comes_back(p, *seats):
    for n in seats:
        p.rejoin(n, wait=False)
    return L.wait(lambda: resume(p) or all(L.stack(gc)[-1:] == [MAP] for gc in p.all), 90.0, 0.2)


def row_comes_back(r, row, p):
    had, turn = L.loaded(p), session.battle_state(p.host).get("turn")
    mine = {n: PB.soldiers(p.host, n) for n in range(GAMES)}
    for n in (1, 2):
        PB.press(p.seat(n))
    r.cell(row + "-pressed", L.wait(lambda: PB.pressed(p.host) == [1, 2], 10.0), PB.pressed(p.host))
    p.drop(2)
    waits = L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [2], 30.0)
    r.cell(row + "-the_host_reads_the_name", waits, L.window(p.host))
    r.cell(row + "-player_2_stays", p.seat(1).cmd({"cmd": "get_coop"}).get("localSeat") == 1 and MAP in L.stack(p.seat(1)),
           L.screens(p))
    r.cell(row + "-goes_on", comes_back(p, 2), L.screens(p))
    L.seat_is_kept(r, row, p, 2)
    L.only_loads(r, row, p, had, 2)
    seen = {p.seat_of(gc): {n: PB.soldiers(gc, n) for n in range(GAMES)} for gc in p.all}
    r.cell(row + "-same_soldiers", all(v == mine for v in seen.values()), seen)
    L.battle_equal(r, row, p)
    r.cell(row + "-player_2s_press_stands", L.wait(lambda: all(PB.pressed(gc) == [1] for gc in p.all), 10.0),
           {p.seat_of(gc): PB.pressed(gc) for gc in p.all})
    for n in (2, 0):
        PB.press(p.seat(n))
    r.cell(row + "-the_round_ends", PB.next_turn(p, turn), L.screens(p))
    L.battle_equal(r, row + "-next_turn", p)


def row_two_come_back(r, row, p):
    had = L.loaded(p)
    for n in (1, 2):
        p.drop(n)
        L.wait(lambda n=n: n in L.names_in(p, L.window(p.host).get("title", "")), 30.0)
    r.cell(row + "-the_host_reads_both", L.names_in(p, L.window(p.host).get("title", "")) == [1, 2], L.window(p.host))
    r.cell(row + "-goes_on", comes_back(p, 2, 1), L.screens(p))
    for n in (1, 2):
        L.seat_is_kept(r, row, p, n)
    L.only_loads(r, row, p, had, 1, 2)
    L.battle_equal(r, row, p)


def row_repair(r, row, p):
    had = L.loaded(p)
    PR.wrong_copy(p, 1)
    L.wait(lambda: L.loads(p.seat(1)) > had[1], 30.0)
    r.cell(row + "-goes_on", comes_back(p), L.screens(p))
    L.only_loads(r, row, p, had, 1)
    L.battle_equal(r, row, p)


STARTS = {"start_slow": row_start_slow, "start_leaves": row_start_leaves, "start_refused": row_start_refused,
          "landing_refused": row_landing_refused}
RUNNING = {"comes_back": row_comes_back, "two_come_back": row_two_come_back, "repair": row_repair}


def main():
    r = L.Rows("test_three_players_battle")
    wanted = sys.argv[1:] or [*STARTS, *RUNNING]
    for name in STARTS:
        if name in wanted:
            r.run(name, STARTS[name], r, name)
    running = [name for name in RUNNING if name in wanted]
    if running:
        L.close_join_windows = resume
        with party.Party("three_battle", players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
            p.start_battle(seed=1)
            L.pin_aliens(p)
            for name in running:
                r.run(name, RUNNING[name], r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
