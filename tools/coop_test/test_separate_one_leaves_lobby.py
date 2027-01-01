"""Separate campaign: four players are in the lobby, the third one leaves for good, and the other three play.

  lobby     the fourth player moves up to the third place on every machine. The player who left is on no list.
  start     three first bases, three names in the campaign, in the order of the places. The places of a craft and the
            starting money are dealt among three. (The checks of test_separate_start_of_four.py.)
  play      everybody's orders, a battle from the craft of the player who moved up, with soldiers of all three, and the
            month's end: every wallet is as in the formula for three. (The checks of test_separate_month_of_four.py.)
  resume    the save waits for these three players and for nobody else, and everybody has the same place again.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_one_leaves_lobby.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import test_separate_month_of_four as month  # noqa: E402
import test_separate_start_of_four as start  # noqa: E402

GAMES = 4
LEAVES = 2          # somebody sits behind this player
STAY = [n for n in range(GAMES) if n != LEAVES]
MOVE_S = 20


def only_stay(values):
    return [values[n] for n in STAY]


def names_on(gc):
    return [s["name"] for s in gc.ok({"cmd": "session_seats"})["seats"] if s.get("name")]


def one_leaves(p):
    p.lobby("separate")
    p.leave(LEAVES)
    for name in ("_games", "names", "bases", "_options"):
        setattr(p, name, only_stay(getattr(p, name)))
    p.players = len(STAY)
    try:
        p.wait_all("the places close up", lambda gc: names_on(gc) == p.names, timeout=MOVE_S)
    except TimeoutError:
        pass
    got = {n: names_on(p.seat(n)) for n in range(p.players)}
    start.check("lobby: three names on every machine, without a gap", all(g == p.names for g in got.values()), got)
    seats = {n: p.seats(n).get("localSeat") for n in range(p.players)}
    start.check("lobby: the fourth player has the third place now", seats == {n: n for n in range(p.players)}, seats)


def main():
    with party.Party("sepleaves", players=GAMES, options=month.OPTIONS) as p:
        one_leaves(p)
        p.ready()
        p.press_start()
        p.place_bases("separate")
        p.begin()
        p.slow_clock()
        start.begun(p)
        start.money(p)
        month.orders(p)
        month.battle(p)
        month.month(p)
        p.assert_no_desync("the month")
        saved = month.save(p)
    with party.Party("sepleavesre", players=len(STAY), options=month.OPTIONS) as p:
        p.names, p.bases = only_stay(party.NAMES), only_stay(party.BASES)
        month.missing_and_resume(p, saved)
        p.finish()
    fails = start.FAILS + month.FAILS
    print("FAILED: %d check(s)" % len(fails) if fails else "PASS test_separate_one_leaves_lobby")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
