"""Four players in one Shared campaign: every question waits for the fourth answer (rows and helpers: test_party_votes.py).

  clock    the fourth player's slow speed counts, and a screen of that player stops the clock.
  final    the final mission: three YES do not start it, the fourth player's NO ends the question.
  landing  three NO: the craft waits for the fourth player, whose YES lands it. All four are in the battle.
  abort    three YES do not end the battle, the fourth one does.

Exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_party_votes_four.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
import test_party_votes as votes  # noqa: E402
from test_party_votes import answer, asked, expect, in_battle, stays, tops, vote  # noqa: E402

GAMES = 4
votes.GAMES = GAMES
ALL = tuple(range(GAMES))


def clock(p):
    votes.set_speeds(p, (2, 2, 2, 1))
    seen = votes.steps(p)
    expect(p, seen == [votes.SPEEDS[1]], "player 4 has the slowest button and the clock moves by %s steps" % seen)
    session.click_widget_ready(p.seat(3), "GRAPHS")
    time.sleep(0.5)
    seen = votes.steps(p)
    p.seat(3).ok({"cmd": "close_screens"})
    expect(p, not seen, "a screen of player 4 is open and the clock moves by %s steps" % seen)
    p.wait_globe()
    p.slow_clock()


def final(p):
    votes.ask_final(p, 1, ALL)
    answer(p.host, "YES")
    answer(p.seat(2), "YES")
    stays(p, lambda: not in_battle(p.host) and vote(p.seat(3)), "three YES of four started the final mission")
    answer(p.seat(3), "NO")
    votes.failed(p, ALL)
    for gc in p.all:
        gc.cmd({"cmd": "close_screens"})
    p.wait_globe()


def landing(p):
    votes.fly(p, 0, ALL)
    for n in (0, 1, 2):
        p.seat(n).ok({"cmd": "decline_landing"})
    stays(p, lambda: votes.ASK in tops(p.seat(3)) and not votes.flies_home(p), "after three NO player 4 is not asked any more")
    p.seat(3).ok({"cmd": "confirm_landing"})
    p.wait_all("everybody is in the battle", in_battle, timeout=90)
    p.enter_battle()
    p.assert_battles_equal("after the landing")


def abort(p):
    votes.press_abort(p, 3)
    asked(p, "abandon_mission", ALL, 3)
    answer(p.host, "YES")
    answer(p.seat(1), "YES")
    stays(p, lambda: votes.fights_on(p) and vote(p.seat(2)), "three YES of four ended the battle")
    answer(p.seat(2), "YES")
    p.host.wait_for("the battle has ended", lambda: not votes.fights_on(p) or None, timeout=60)


def main():
    t0 = time.time()
    with party.Party("fourvotes", players=GAMES, transport="tcp") as p:
        p.start_campaign("shared")
        p.slow_clock()
        votes.crew(p)
        votes.run(p, (clock, final, landing, abort), {"abort": "landing"})
    bad = [name for name, ok in votes.results.items() if not ok]
    print("test_party_votes_four: %d of %d rows passed %s in %.1f s" % (
        len(votes.results) - len(bad), len(votes.results), bad or "", time.time() - t0))
    return 2 if bad or not votes.results else 0


if __name__ == "__main__":
    sys.exit(main())
