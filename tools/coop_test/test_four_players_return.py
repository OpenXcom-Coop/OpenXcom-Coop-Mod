"""Four players in a custom battle over UDP: players 2 and 4 are lost and come back in the other order. The host reads both
names, both get their seats back, only their games load the battle, and after a step of every player all four copies are
equal. Four games fill a machine with four processors, so this file runs alone.

Run:  python tools/coop_test/test_four_players_return.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import test_three_players_battle as T  # noqa: E402

GAMES = 4


def rows(r, p):
    p.start_battle(seed=1, seats={1: 2, 2: 2, 3: 2})
    L.pin_aliens(p)
    had = L.loaded(p)
    for n in (1, 3):
        p.drop(n)
        L.wait(lambda n=n: n in L.names_in(p, L.window(p.host).get("title", "")), 30.0)
    r.cell("return-the_host_reads_both", L.names_in(p, L.window(p.host).get("title", "")) == [1, 3], L.window(p.host))
    r.cell("return-goes_on", T.comes_back(p, 3, 1), L.screens(p))
    for n in (1, 3):
        L.seat_is_kept(r, "return-player_%d" % (n + 1), p, n)
    L.only_loads(r, "return", p, had, 1, 3)
    L.battle_equal(r, "return", p)
    for n in range(GAMES):
        PB.step(p, n)
    L.battle_equal(r, "return-walked", p)


def main():
    r = L.Rows("test_four_players_return")
    L.close_join_windows = T.resume
    with party.Party("four_return", players=GAMES, transport="udp", options={"battleAutoEnd": False}) as p:
        r.run("return", rows, r, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
