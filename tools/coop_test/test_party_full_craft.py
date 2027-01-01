"""Shared campaign with four players: the Skyranger flies with all its 14 places taken, by soldiers of every player.

  aboard   the players hire six more soldiers. 14 soldiers are aboard, dealt to the players in turn, on every machine
  equip    everybody is on the equip screen of the battle at the same time, and turn 1 begins when all have pressed OK
  spawn    all 14 soldiers stand on the map, each belongs to the player it belonged to at the base, the same on every machine
  orders   every player walks a soldier

Run:  python tools/coop_test/test_party_full_craft.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402

GAMES = 4
PLACES, AT_START = 14, 8
TRAVEL_MIN = 3 * 24 * 60 + 60


def hired(gc):
    return sum(len(b["soldiers"]) for b in gc.ok({"cmd": "get_soldiers"})["bases"]) == PLACES


def main():
    c = PB.Checks("test_party_full_craft")
    with party.Party("pcraft", players=GAMES, options={"battleAutoEnd": False}) as p:
        p.start_campaign("shared")
        p.slow_clock()
        seats = PB.seats_of(p)
        for n in range(PLACES - AT_START):
            p.seat(n % len(seats)).ok({"cmd": "buy", "kind": "soldier", "item": "STR_SOLDIER", "count": 1})
        p.skip_minutes(TRAVEL_MIN)
        p.wait_all("%d soldiers at the base" % PLACES, hired)
        want = {s: len(range(s, PLACES, len(seats))) for s in seats}
        crew = p.land(want, seed=1)
        c.want("soldiers aboard", {s: len(n) for s, n in crew.items()}, want)
        for s in seats:
            c.want("seat %d sees the soldiers of" % s, {t: len(PB.soldiers(p.seat(s), t)) for t in seats}, want)
        PB.pin_aliens(p)
        c.step("everybody walks", PB.everybody_steps, p)
        c.step("no desync", p.assert_no_desync, "the end")
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
