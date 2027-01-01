"""Three players, two of them leave. The host reads both names, and the game goes on when both are back, in every order.

On the globe of a SHARED campaign and in a custom battle, the same rows in both:

  first_back_first   player 2 leaves, then player 3. Player 2 comes back first: from then on only player 3 is named, also
                     on player 2's screen, and nothing goes on. With player 3 the game goes on.
  last_back_first    the same, player 3 comes back first.
  one_goes           player 2 is away. While player 2 comes back, player 3 leaves: player 2 finishes its return and waits
                     for player 3.
  gone_while_loading player 2 is away. It comes back and is gone again before it has loaded. The second try works, and
                     player 3 has kept its screen all the time.

Every row ends with equal copies, everybody in the old seat, and only the players who came back have loaded anything.

Run:  python tools/coop_test/test_party_two_leave.py [globe|battle] [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402

GAMES = 3


def both_leave(r, row, p, before):
    p.drop(1)
    L.missing(r, row + "-one", p, before, 1)
    p.drop(2)
    L.missing(r, row + "-two", p, before, 1, 2)


def back_in_order(r, row, p, order):
    before, had = L.screens(p), L.loaded(p)
    both_leave(r, row, p, before)
    first, second = order
    p.rejoin(first, wait=False)
    L.back(r, row + "-first", p, before, second)
    p.rejoin(second, wait=False)
    L.back(r, row + "-second", p, before)
    L.only_loads(r, row, p, had, 1, 2)


def row_first_back_first(r, row, p):
    back_in_order(r, row, p, (1, 2))


def row_last_back_first(r, row, p):
    back_in_order(r, row, p, (2, 1))


def row_one_goes(r, row, p):
    before, had = L.screens(p), L.loaded(p)
    p.drop(1)
    L.missing(r, row + "-one", p, before, 1)
    p.rejoin(1, wait=False)
    p.drop(2)
    L.back(r, row + "-first", p, before, 2)
    p.rejoin(2, wait=False)
    L.back(r, row + "-second", p, before)
    L.only_loads(r, row, p, had, 1, 2)


def row_gone_while_loading(r, row, p):
    before, had = L.screens(p), L.loaded(p)
    p.drop(1)
    L.missing(r, row + "-one", p, before, 1)
    p.rejoin(1, wait=False)
    p.host.wait_for("player 2 is loading", lambda: L.states(p).get(1) in ("joining", "loading") or None, timeout=30, interval=0.01)
    p.drop(1)
    L.wait(lambda: L.stack(p.host)[-1:] == ["Profile"], 2.0)    # the host reads that the player has joined
    if L.stack(p.host)[-1:] == ["Profile"]:
        p.host.cmd({"cmd": "profile_ok", "top": True})
    # the window still names the player from the first time. Until the host knows that this game is gone too, the name is in use
    r.cell(row + "-again-noticed", L.wait(lambda: L.states(p).get(1) == "gone", 30.0), L.states(p))
    L.missing(r, row + "-again", p, before, 1)
    p.rejoin(1, wait=False)
    L.back(r, row, p, before)
    L.only_loads(r, row, p, had, 1)


ROWS = {"first_back_first": row_first_back_first, "last_back_first": row_last_back_first, "one_goes": row_one_goes,
        "gone_while_loading": row_gone_while_loading}


def main():
    words = sys.argv[1:]
    rows = [n for n in ROWS if n in words] or list(ROWS)
    r = L.Rows("test_party_two_leave")
    for place in [w for w in ("globe", "battle") if w in words] or ["globe", "battle"]:
        with party.Party("two_leave_" + place, players=GAMES, transport="tcp") as p:
            if place == "globe":
                p.start_campaign("shared")
                p.slow_clock()
            else:
                p.start_battle(seed=1)
                L.pin_aliens(p)
            for name in rows:
                def one(row=place + ":" + name, do=ROWS[name], place=place):
                    do(r, row, p)
                    for n in (1, 2):
                        L.seat_is_kept(r, row, p, n)
                    (L.world_equal if place == "globe" else L.battle_equal)(r, row, p)
                r.run(place + ":" + name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
