"""A Shared campaign with three players in a public room, all on bad lines (bad_line.py). Player 3 is on the relay.

  start    while the world is sent, one player's line is cut until it is lost. It comes back through the host's new room,
           the host presses RESUME, and the campaign begins
  days     orders of all players and six days while every few seconds somebody is cut off for 5 seconds
  two      two players are lost on the globe a few seconds apart and come back together
  host     the host's own line is down for 20 seconds: every guest reads it, all come back at once
  landing  a landing, and the player on the relay is lost in the battle and comes back, then the battle ends

After each row all worlds are equal (in the landing the battles too), and nobody is reported as out of step.

Run:  python tools/coop_test/test_party_rooms_bad_line_campaign.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bad_line  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402

GAMES = 3
LOST = "Server connection lost"


def orders_and_a_day(p):
    for n in range(p.players):
        p.seat(n).ok({"cmd": "buy", "item": "STR_RIFLE", "count": n + 1})
    p.skip_minutes(24 * 60)


def row_start(p, c):
    p.lobby("shared")
    p.ready()
    p.press_start()
    p.place_bases("shared")
    p.wait_on_its_way(1, 15000)
    c.want("the lost player reads", p.lose(1), LOST)
    p.back_before_start(1, ("GeoscapeState",))
    p.wait_globe()
    p.slow_clock()


def row_days(p, c):
    with p.dropouts(5) as cut:
        for _ in range(6):
            orders_and_a_day(p)
            p.assert_worlds_equal("a day")
    c.want("somebody was cut off", bool(cut), True)
    c.want("everybody is connected", p.all_connected(), True)


def row_two(p, c):
    p.line(1).cut = True
    time.sleep(4)
    p.line(2).cut = True
    p.missed([1, 2])
    p.line(1).cut = p.line(2).cut = False
    c.want("the lost players read", [p.home(1), p.home(2)], [LOST, LOST])
    p.back(2, 1)
    p.slow_clock()
    orders_and_a_day(p)


def row_host(p, c):
    c.want("the guests read", p.host_out(), [LOST] * (p.players - 1))
    p.back(*range(1, p.players))
    p.slow_clock()
    orders_and_a_day(p)


def row_landing(p, c):
    p.land({s: 2 for s in range(p.players)}, seed=1)
    p.assert_battles_equal("landed")
    PB.everybody_steps(p)
    c.want("the lost player reads", p.lose(2), LOST)
    p.back(2)
    p.assert_battles_equal("back in the battle")
    p.leave_battle()
    p.wait_globe()


def main():
    c = PB.Checks("test_party_rooms_bad_line_campaign")
    with bad_line.party_on("badlinec", players=party.players_of(GAMES), relay=(2,)) as p:
        for row in (row_start, row_days, row_two, row_host, row_landing):
            t0, wrong = time.time(), len(c.wrong)

            def run():
                row(p, c)
                p.assert_worlds_equal(row.__name__[4:])
                p.assert_no_desync(row.__name__[4:])
            c.step(row.__name__[4:], run)
            print("%s %s (%.1f s)" % ("PASS" if len(c.wrong) == wrong else "FAIL", row.__name__[4:], time.time() - t0), flush=True)
            if len(c.wrong) != wrong:       # the later rows build on this one
                print(p.describe(), flush=True)
                break
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
