"""The host right-clicks on the map while another player's soldier walks: the walk goes on to its end.

In the original game a right click stops the walk of the own soldier. It must not stop a walk that another player ordered.
  two_players          everybody at the same time. The host's soldier keeps its direction, as with every other click of the
                       host while another player's order runs
  own_walk             the same battle: the host's right click still stops the walk of its own soldier
  two_in_turn, three_in_turn   one player after the other, it is player 2's turn

With three players at the same time the click waits and the soldier turns after the walk: test_party_battle_order.py.

Run:  python tools/coop_test/test_right_click_keeps_walk.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
import test_party_battle_order as order  # noqa: E402

GAMES = 3


def right_click(p, tile):
    hit = p.host.cmd({"cmd": "map_tile_click", "x": tile[0], "y": tile[1], "z": tile[2], "button": "right"})
    assert hit.get("clicked"), f"the right click on {tile}: {hit}"


def ready(p, walker):
    """The host's soldier on its tile, selected and in view, the walker at the start of a long way"""
    uid = PB.soldiers(p.host, 0)[0]
    order.put(p, uid, order.STEPS[0][0])   # looks east
    order.put(p, walker, order.LONG[0])
    PB.select(p.host, uid)
    p.host.ok({"cmd": "inject_input", "kind": "key", "key": PB.KEY_HOME})
    p.wait_battle_idle()
    return uid, order.STEPS[0][0]


def partner_walk(p, c, what):
    walker = PB.soldiers(p.host, 1)[0]
    if PB.battle_state(p.host).get("selectedId") is None:
        PB.select(p.host, PB.soldiers(p.host, 0)[0])
    uid, start = ready(p, walker)
    PB.order_walk(p, 1, walker, order.LONG[1])
    p.host.wait_for("the long walk runs", lambda: order.busy(p) or None, timeout=10, interval=0.02)
    right_click(p, (start[0], start[1] + 2, start[2]))
    time.sleep(0.5)
    p.wait_battle_idle()
    time.sleep(1.5)
    c.want(f"{what}: the walk of player 2 ends at", [PB.pos(gc, walker) for gc in p.all], [order.LONG[1]] * len(p.all))
    c.want(f"{what}: the host's soldier looks", order.direction(p.host, uid), PB.EAST)
    p.assert_battles_equal(f"{what}: after the right click")


def own_walk(p, c):
    """The host's soldier walks the long way itself."""
    uid = PB.soldiers(p.host, 0)[1]
    order.put(p, PB.soldiers(p.host, 1)[0], order.STEPS[1][0])
    order.put(p, uid, order.LONG[0])
    p.wait_battle_idle()
    PB.order_walk(p, 0, uid, order.LONG[1])
    p.host.wait_for("the long walk runs", lambda: order.busy(p) or None, timeout=10, interval=0.02)
    time.sleep(0.15)
    x, y, z = order.STEPS[0][0]
    right_click(p, (x, y + 2, z))
    p.wait_battle_idle()
    here = PB.pos(p.host, uid)
    c.want("own walk: the soldier has stopped on its way", here not in (order.LONG[0], order.LONG[1]), True)
    p.assert_battles_equal("own walk: after the right click")


def battle(c, players, in_turn):
    what = f"{'two' if players == 2 else 'three'} players{', in turn' if in_turn else ''}"
    options = {"battleAutoEnd": False}
    if in_turn:
        options["CoopTurnMode"] = "traditional"
    with party.Party(f"rclick{players}{'t' if in_turn else 'p'}", players=players, options=options) as p:
        PB.begin(p, seats={s: 2 for s in range(1, players)})
        if in_turn:
            PB.press_end_turn(p.host)
            p.wait_all("player 2's turn", lambda gc: session.event_state(gc).get("coopActiveSeat") == 1)
        c.step(what, partner_walk, p, c, what)
        if players == 2 and not in_turn:
            c.step("own walk", own_walk, p, c)
        c.step(f"{what}: end", p.finish)


def main():
    c = PB.Checks("test_right_click_keeps_walk")
    for players, in_turn in ((2, False), (2, True), (3, True)):
        battle(c, players, in_turn)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
