"""Three players order at the same time in a custom battle: whoever has waited longest is served next.

Player 2 walks a long way. While its soldier walks, player 3 orders first, the host clicks second and player 2 orders its
second soldier last. Every order is carried out without a second click, in the order in which the players asked.

  host first     the same with the host's click before player 3's order
  pause          an order that waits is cancelled when the game is paused, and its player reads why
Copies are equal after each part.

Run:  python tools/coop_test/test_party_battle_order.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 3
# free floor: the long walk in the first lane, one short step for each of the others in the second one
LONG = (PB.LANES[0][0], (24, 24, 0))
STEPS = (((12, 26, 0), (13, 26, 0)), ((15, 26, 0), (16, 26, 0)), ((18, 26, 0), (19, 26, 0)))
PAUSED = "Order cancelled - the game was paused"


def put(p, uid, tile):
    PB.on_all(p, {"cmd": "battle_teleport_unit", "unit": uid, "x": tile[0], "y": tile[1], "z": tile[2], "dir": PB.EAST})
    PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": uid, "tu": PB.FULL_TU})


def busy(p):
    return event_state(p.host).get("busyOwnerSeat") not in (-1, None)


def served(p, long_walker, asked):
    """`asked` = the seats in the order in which they ask while the long walk runs -> the seats in the order of service."""
    who = {}
    for n, seat in enumerate(asked):
        mine = [u for u in PB.soldiers(p.host, seat) if u != long_walker]
        who[seat] = (mine[0], STEPS[n])
        put(p, mine[0], STEPS[n][0])
    put(p, long_walker, LONG[0])
    if 0 in who:
        PB.select(p.host, who[0][0])
        p.host.ok({"cmd": "inject_input", "kind": "key", "key": PB.KEY_HOME})
    p.wait_battle_idle()
    PB.order_walk(p, 1, long_walker, LONG[1])
    p.host.wait_for("the long walk runs", lambda: busy(p) or None, timeout=10, interval=0.02)
    for seat in asked:
        if seat == 0:
            d = who[0][1][1]
            p.host.cmd({"cmd": "map_tile_click", "x": d[0], "y": d[1], "z": d[2]})
        else:
            PB.order_walk(p, seat, who[seat][0], who[seat][1][1])
        time.sleep(0.15)
    done, end = [], time.time() + 25
    while len(done) < len(asked) and time.time() < end:
        for seat in asked:
            if seat not in done and PB.pos(p.host, who[seat][0]) == who[seat][1][1]:
                done.append(seat)
        time.sleep(0.02)
    p.wait_battle_idle()
    p.assert_battles_equal("everybody has been served")
    return done


def paused(p, c):
    """The last player's order waits when player 2's game goes away."""
    last = len(p.all) - 1
    uid = PB.soldiers(p.host, last)[0]
    walker = PB.soldiers(p.host, 0)[0]
    put(p, uid, STEPS[0][0])
    put(p, walker, LONG[0])
    p.wait_battle_idle()
    PB.order_walk(p, 0, walker, LONG[1])
    p.host.wait_for("the long walk runs", lambda: busy(p) or None, timeout=10, interval=0.02)
    PB.order_walk(p, last, uid, STEPS[0][1])
    p.drop(1)
    gc = p.seat(last)
    gc.wait_for(PAUSED, lambda: battle_state(gc).get("coopWaitText") == PAUSED or None, timeout=30)
    p.rejoin(1)
    time.sleep(2)
    c.want("the cancelled order is not carried out later", PB.pos(p.host, uid), STEPS[0][0])
    p.assert_battles_equal("after the pause", full=True)


def main(games=GAMES):
    c = PB.Checks(f"test_party_battle_order with {games} players")
    with party.Party(f"p{games}order", players=games) as p:
        PB.begin(p, seats={s: 2 for s in range(1, len(p.all))})
        walker = PB.soldiers(p.host, 1)[0]
        last = len(p.all) - 1
        for name, asked in (("the last player, the host, player 2", [last, 0, 1]), ("host first", [0, last, 1])):
            asked = list(dict.fromkeys(asked))
            got = c.step(name, served, p, walker, asked)
            c.want(f"{name}: served in this order", got, asked)
        if len(p.all) > 2:
            c.step("pause", paused, p, c)
        c.step("end", p.finish)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
