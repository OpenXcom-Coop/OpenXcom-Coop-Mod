"""Three players order at the same time in a custom battle: whoever has waited longest is served next.

Player 2 walks a long way. While its soldier walks, player 3 orders first, the host clicks second and player 2 orders its
second soldier last. Every order is carried out without a second click, in the order in which the players asked.

  host first     the same with the host's click before player 3's order
  right click    the host turns its soldier while player 2's soldier walks: the walk goes on, the soldier turns after it
  repair         the last player's copy goes wrong while its order waits behind player 2's. Player 2's is carried out,
                 the other is cancelled, its player reads why on the new copy, and its next order is carried out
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


def right_click(p, c, tired):
    """The host right-clicks while player 2's soldier walks a long way, the one that has not done so yet."""
    uid = PB.soldiers(p.host, 0)[0]
    walker = next(u for u in PB.soldiers(p.host, 1) if u != tired)
    put(p, tired, STEPS[1][0])
    start = STEPS[0][0]
    put(p, uid, start)   # looks east
    put(p, walker, LONG[0])
    PB.select(p.host, uid)
    p.host.ok({"cmd": "inject_input", "kind": "key", "key": PB.KEY_HOME})
    p.wait_battle_idle()
    PB.order_walk(p, 1, walker, LONG[1])
    p.host.wait_for("the long walk runs", lambda: busy(p) or None, timeout=10, interval=0.02)
    hit = p.host.cmd({"cmd": "map_tile_click", "x": start[0], "y": start[1] + 2, "z": start[2], "button": "right"})
    c.want("the right click is on the map", hit.get("clicked"), True)
    time.sleep(0.3)
    p.wait_battle_idle()
    time.sleep(1.5)
    p.wait_battle_idle()
    c.want("the walk of player 2 goes on to its end", PB.pos(p.host, walker), LONG[1])
    c.want("the host's soldier looks south", direction(p.host, uid), PB.EAST + 2)
    p.assert_battles_equal("after the right click")


def direction(gc, uid):
    return next(u["direction"] for u in battle_state(gc)["units"] if u["id"] == uid)


def repaired(p, c):
    """While the host's soldier walks, player 2's and the last player's orders wait. Then the last one's copy goes wrong,
    which is found when the walk ends."""
    last = len(p.all) - 1
    player, uid = p.seat(last), PB.soldiers(p.host, last)[0]
    walker, (start, end) = PB.soldiers(p.host, 0)[0], STEPS[1]
    put(p, walker, LONG[0])
    first, seconds = PB.soldiers(p.host, 1)[0], STEPS[0]
    for n, u in enumerate(PB.soldiers(p.host, 1)[1:] + PB.soldiers(p.host, last)[1:]):
        PB.on_all(p, {"cmd": "battle_teleport_unit", "unit": u, "x": 12 + n, "y": 30, "z": 0, "dir": PB.EAST})
    put(p, first, seconds[0])
    put(p, uid, start)
    p.wait_battle_idle()
    loaded = resync(player)
    PB.order_walk(p, 0, walker, LONG[1])
    p.host.wait_for("the long walk runs", lambda: busy(p) or None, timeout=10, interval=0.02)
    PB.order_walk(p, 1, first, seconds[1])
    time.sleep(0.15)
    PB.order_walk(p, last, uid, end)
    player.wait_for("the order waits", lambda: battle_state(player).get("coopPendingIntent") or None, timeout=5, interval=0.02)
    player.ok({"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "reactions", "value": 77})
    player.wait_for("a new copy", lambda: resync(player) > loaded or None, timeout=60)
    read, until = None, time.time() + 15
    while time.time() < until and read != PAUSED:
        for gc in p.all:
            PB.close_report(gc)
        read = battle_state(player).get("coopWaitText")
        time.sleep(0.05)
    c.want("the last player reads on the new copy", read, PAUSED)
    p.wait_all("everybody is on the map", PB.close_report, timeout=30)
    time.sleep(3)
    p.wait_battle_idle()
    c.want("player 2's order is carried out", PB.pos(p.host, first), seconds[1])
    c.want("the cancelled order is not carried out later", PB.pos(p.host, uid), start)
    p.assert_battles_equal("after the repair")
    PB.order_walk(p, last, uid, end)
    p.host.wait_for("its soldier arrives", lambda: PB.arrived(p, uid, end) or None, timeout=20)
    p.wait_battle_idle()
    p.assert_battles_equal("the last player has ordered again")
    try:
        p.assert_no_desync("the repair that this test made")
    except AssertionError as e:
        print("as wanted, %s" % e)


def resync(gc):
    return gc.ok({"cmd": "resync_state"})["resync"].get("loaded") or 0


def paused(p, c):
    """The last player's order waits when player 2 leaves the game."""
    last = len(p.all) - 1
    uid = PB.soldiers(p.host, last)[0]
    walker = PB.soldiers(p.host, 0)[0]
    start, end = PB.LANES[3]
    put(p, uid, start)
    put(p, walker, LONG[0])
    p.wait_battle_idle()
    PB.order_walk(p, 0, walker, (23, 24, 0))   # the tile before the one where player 2's soldier stands
    p.host.wait_for("the long walk runs", lambda: busy(p) or None, timeout=10, interval=0.02)
    PB.order_walk(p, last, uid, end)
    gc = p.seat(last)
    gc.wait_for("the order waits", lambda: battle_state(gc).get("coopPendingIntent") or None, timeout=5, interval=0.02)
    p.leave(1)
    gc.wait_for(PAUSED, lambda: battle_state(gc).get("coopWaitText") == PAUSED or None, timeout=30, interval=0.05)
    time.sleep(3)   # the long walk of the host's soldier has ended
    c.want("the cancelled order is not carried out later", PB.pos(p.host, uid), start)
    p.assert_battles_equal("after the pause")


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
            c.step("right click", right_click, p, c, walker)
            c.step("repair", repaired, p, c)
            c.step("pause", paused, p, c)
        c.step("end", p.finish)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
