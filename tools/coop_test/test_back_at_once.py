"""A player whose game has crashed comes back at once, before the host could count the old connection as lost.

Over UDP nothing tells the host that a game is gone, it waits for 15 seconds of silence. Who joins under the name of a player
whose connection is silent is that player: the host lets go of the old connection and lets the player in.

  two      two players on the globe, player 2's game is killed and joins again at once: same seat, one world
  three    the same with three, in a battle: player 3's game is killed. Player 2 stays and loads nothing
  hangs    player 3's game stands still instead, and a new game joins under its name. The old one reads that it is out
  no_click two players in a battle: nobody presses anything, and both stand on the battlefield again. Over TCP too
  both     players 2 and 3 come back in the same moment, and nobody presses anything
  taken    the player is there and its connection is not silent: "already in use", and nothing changes for anybody

Run:  python tools/coop_test/test_back_at_once.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

GAMES = 3
IN_USE = "That player name is already in use."
AT_ONCE_S = 11.0        # from the crash to the way into the game, the 15 seconds of silence are not over yet


def joins(p, n, since):
    """a new game joins under that player's name: [seconds since the crash until it loads the game, what the player reads]"""
    gc = p.rejoin(n, wait=False)
    read = []

    def answered():
        w = L.window(gc)
        if w.get("code") == 63:
            read.append(w["title"])
        return read or L.loads(gc)
    L.wait(answered, 30.0, 0.05)
    return round(time.monotonic() - since, 1), read


def comes_back(r, row, p, n, take_away):
    before, had = L.screens(p), L.loaded(p)
    since = time.monotonic()
    take_away(n)
    took, read = joins(p, n, since)
    r.cell(row + "-the_host_lets_it_in_at_once", not read and took < AT_ONCE_S, {"seconds": took, "reads": read})
    if read:
        return
    L.back(r, row, p, before)
    L.seat_is_kept(r, row, p, n)
    L.only_loads(r, row, p, had, n)


def row_two(r, row):
    with party.Party("at_once_two", players=2, transport="udp") as p:
        p.start_campaign("shared")
        comes_back(r, row, p, 1, p.drop)
        L.world_equal(r, row, p)


def row_three(r, row):
    with party.Party("at_once_three", players=GAMES, transport="udp") as p:
        p.start_battle(seed=1)
        L.pin_aliens(p)
        comes_back(r, row, p, 2, p.drop)
        L.battle_equal(r, row, p)


def row_hangs(r, row):
    with party.Party("at_once_hangs", players=GAMES, transport="udp") as p:
        p.start_battle(seed=1)
        L.pin_aliens(p)
        old = []

        def hangs(n):
            p.freeze(n)
            old.append(p.seat(n))
            p._games[n] = None
        comes_back(r, row, p, 2, hangs)
        L.battle_equal(r, row, p)
        p._frozen.discard(2)
        party._suspend(old[0].proc, False)
        out = L.wait(lambda: L.window(old[0]).get("code") == 21 or session.top_state(old[0]) == "MainMenuState", 30.0)
        r.cell(row + "-the_old_game_is_out", out, [L.stack(old[0]), L.window(old[0])])
        L.battle_equal(r, row + "-still", p)


def row_no_click(r, row):
    for transport in ("udp", "tcp"):
        with party.Party("at_once_click", players=2, transport=transport) as p:
            p.start_battle(seed=1)
            L.pin_aliens(p)
            p.drop(1)
            p.rejoin(1, wait=False)
            there = L.wait(lambda: all(session.top_state(gc) == "BattlescapeState" for gc in p.all), 25.0, 0.1)
            time.sleep(1.5)     # no window comes after it
            r.cell("%s-%s" % (row, transport), there and all(session.top_state(gc) == "BattlescapeState" for gc in p.all),
                   {p.seat_of(gc): L.stack(gc) for gc in p.all})
            L.battle_equal(r, "%s-%s" % (row, transport), p)


def row_both(r, row):
    with party.Party("at_once_both", players=GAMES, transport="udp") as p:
        p.start_campaign("shared")
        for n in (1, 2):
            p.leave(n)
        L.wait(lambda: L.states(p).get(2) == "gone" and L.window(p.host).get("code") == 62, 20.0)
        p.host.ok({"cmd": "stall_main", "ms": 1500})    # the host reads both greetings in one go after it
        for n in (1, 2):
            p.rejoin(n, wait=False)
        there = L.wait(lambda: all(session.top_state(gc) == "GeoscapeState" for gc in p.all), 25.0, 0.1)
        time.sleep(1.5)     # no window comes after it
        r.cell(row, there and all(session.top_state(gc) == "GeoscapeState" for gc in p.all), {p.seat_of(gc): L.stack(gc) for gc in p.all})
        L.world_equal(r, row, p)


def row_taken(r, row):
    with party.Party("at_once_taken", players=GAMES, transport="udp") as p:
        p.start_battle(seed=1)
        L.pin_aliens(p)
        before, had, there = L.screens(p), L.loads(p.seat(1)), p.seat(2)
        took, read = joins(p, 2, time.monotonic())
        r.cell(row + "-in_use", read == [IN_USE], {"seconds": took, "reads": read})
        p._games[2] = there
        r.cell(row + "-nothing_changes", L.screens(p) == before and L.loads(p.seat(1)) == had
               and L.states(p) == {0: "playing", 1: "playing", 2: "playing"}, {"before": before, "now": L.screens(p), "states": L.states(p)})
        L.battle_equal(r, row, p)


ROWS = {"two": row_two, "three": row_three, "hangs": row_hangs, "no_click": row_no_click, "both": row_both, "taken": row_taken}


def main():
    r = L.Rows("test_back_at_once")
    crash = session._crash_log_snapshot()
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        r.run(name, ROWS[name], r, name)
    new = sorted(session._crash_log_snapshot() - crash)
    r.cell("no_crash_log", not new, new)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
