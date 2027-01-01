"""The globe of a SHARED campaign with four players: every player sees the pointers of the three others, and a player with
a slow line does not fall out of step.

  pointers  every player holds the mouse over an own place of the globe. Every other machine knows that place for that
            seat, and all four places at the same time: no player's pointer takes the place of another one's.
  gone      player 3 opens the Sell screen: the others know no place of player 3 on the globe any more and keep the
            pointers of everybody else.
  slow      player 4 gets every packet 0.6 s late in each direction. All four play one day with the fastest clock, and
            players 2 and 4 buy something. The clock runs, both orders are done on every machine, all worlds are equal,
            and nobody asked for a repair.

EVIDENCE line per row, then PASS / FAIL. Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import test_geoscape_cursors as cursors  # noqa: E402  (main-guarded: move, partner, probe, same_planet)
from shared_players import Rows, on_the_way, open_list, seats, stack, until  # noqa: E402

GAMES = 4

PLACES = ((-40, -25), (35, 30), (-30, 40), (45, -20))   # from the middle of the globe, one for each seat
SLOW_LINE = {"delay_ms": 600}
DAY = 24 * 60
ITEM = "STR_PISTOL"


def point(p, seat):
    """That player's mouse goes to its place on the globe. Returns the longitude and latitude there."""
    gc = p.seat(seat)
    x, y = cursors.centre(cursors.probe(gc))
    there, tries = cursors.move(gc, (x + PLACES[seat][0], y + PLACES[seat][1]))
    assert there, f"seat {seat}: the mouse did not move: {tries}"
    own = there.get("own") or {}
    assert own.get("on") and own.get("planet"), f"seat {seat}: the mouse is not over the planet: {own}"
    return own


def known(gc, seat):
    """What gc knows about the pointer of that seat."""
    return cursors.partner(cursors.probe(gc), seat)[0]


def shown(p, own):
    """{seat that looks: [seats whose pointer it knows at the right place]}."""
    return {n: [o for o in own if o != n and cursors.same_planet(own[o])(known(p.seat(n), o))] for n in seats(p)}


def row_pointers(r, p):
    own = {n: point(p, n) for n in seats(p)}
    want = {n: [o for o in own if o != n] for n in own}
    ok = until(lambda: shown(p, own) == want)
    r.check("pointers", ok, {"places": {n: [o["lon"], o["lat"]] for n, o in own.items()}, "known": shown(p, own)})
    return own


def row_gone(r, p):
    away = 2 if p.has_seat(2) else 1
    own = {n: point(p, n) for n in seats(p)}
    open_list(p.seat(away), "sell", "SellState")
    lookers = [n for n in seats(p) if n != away]
    want = {n: [o for o in lookers if o != n] for n in lookers}

    def right():
        now = shown(p, own)
        return {n: now[n] for n in lookers} == want and not any(
            known(p.seat(n), away).get("on") and known(p.seat(n), away).get("screen") == "geoscape" for n in lookers)
    r.check("gone", until(right), {"known": shown(p, own), "of the one who left": {
        n: known(p.seat(n), away) for n in lookers}})
    p.each({"cmd": "close_screens"}, seats=[away])
    p.wait_globe()


def row_slow(r, p):
    slow = seats(p)[-1]
    buyers = sorted({1, slow})
    had = on_the_way(p.host, ITEM)
    for gc in p.all:
        gc.ok({"cmd": "shared_reset_resync_stats"})
    p.slow(slow, **SLOW_LINE)
    for n in buyers:
        p.seat(n).ok({"cmd": "buy", "item": ITEM, "count": 1})
    bought = until(lambda: all(on_the_way(gc, ITEM) == had + len(buyers) for gc in p.all), 30)
    day = p.skip_minutes(DAY, real_timeout=240)
    asked = {n: p.seat(n).ok({"cmd": "shared_resync_stats"})["requests"] for n in seats(p)}
    p.assert_worlds_equal("with a slow line")
    p.slow(slow)
    r.check("slow", bought and day["game_minutes"] >= DAY and not any(asked.values()),
            {"minutes": day["game_minutes"], "bought everywhere": bought, "repairs asked for": asked,
             "stacks": [stack(gc) for gc in p.all]})


def main():
    with party.Party("spglobe", players=GAMES, relay=range(1, GAMES)) as p:
        p.start_campaign("shared")
        p.slow_clock()
        r = Rows()
        r.run("pointers", row_pointers, p)
        r.run("gone", row_gone, p)
        r.run("slow", row_slow, p)
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
