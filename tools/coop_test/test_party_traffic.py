"""Shared campaign with three players: a month on the globe in which everybody gives orders.

  orders   every week another player buys rifles and hires a soldier. Every world has both orders
  equal    all worlds are equal after every order and after the end of the month, nobody asked for a repair
  report   the monthly report opens for everybody
  traffic  what the host sends to a player in that month stays below LIMIT

Run:  python tools/coop_test/test_party_traffic.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402

GAMES = 3
WEEKS, WEEK_MIN = 6, 5 * 24 * 60       # a step at the highest speed is a day, so a week can become longer
LIMIT = 600000          # bytes. One player got about 200000 when this was written


def soldiers(gc):
    """At the base and on the way to it."""
    base = gc.ok({"cmd": "geo_state"})["bases"][0]
    return len(gc.ok({"cmd": "get_soldiers"})["bases"][0]["soldiers"]) + sum("soldier" in str(t).lower() for t in base["transfers"])


def main():
    c = PB.Checks("test_party_traffic")
    with party.Party("pmonth", players=GAMES, relay=range(1, GAMES)) as p:
        p.start_campaign("shared")
        p.slow_clock()
        seats = PB.seats_of(p)
        before = {s: p.sent(s)[0] for s in seats if s}
        reports = {gc.name: 0 for gc in p.all}
        for week in range(WEEKS):
            actor, people = p.seat(seats[(week + 1) % len(seats)]), soldiers(p.host)
            actor.ok({"cmd": "buy", "item": "STR_RIFLE", "count": week + 1})
            actor.ok({"cmd": "buy", "kind": "soldier", "item": "STR_SOLDIER", "count": 1})
            p.wait_all("both orders of week %d" % week, lambda gc: party.transfers(gc, "STR_RIFLE") == week + 1 and soldiers(gc) == people + 1)
            p.assert_worlds_equal("the orders of week %d" % week)
            for name, closed in p.skip_minutes(WEEK_MIN)["dismissed"].items():
                reports[name] += closed.count("MonthlyReportState")
            if any(reports.values()):
                break
        p.assert_worlds_equal("the end of the month")
        p.assert_no_desync("the end of the month")
        c.want("monthly reports", reports, {gc.name: 1 for gc in p.all})
        got = {s: p.sent(s)[0] - before[s] for s in before}
        c.want("bytes from the host to each player %s, all below %d" % (got, LIMIT), all(0 < n < LIMIT for n in got.values()), True)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
