"""The host chooses the hand for reaction shots with a right click on it: the client has the choice at once, not only with
the next order of somebody.

  choose   a right click on the weapon in the right hand: both machines have the right hand for reactions
  back     the second right click takes it back on both machines
The copies are equal each time although nobody has given an order since.

Run:  python tools/coop_test/test_host_reaction_hand.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402


def chosen(gc, uid):
    return PB.units(gc)[uid]["reactPrefRight"]


def press(p, c, uid, what, want):
    p.host.ok({"cmd": "battle_ui_press", "control": "hand_reaction"})
    time.sleep(1.5)
    c.want(f"{what}: the right hand is chosen on the host and on the client", [chosen(gc, uid) for gc in p.all], [want, want])
    p.assert_battles_equal(what)


def main():
    c = PB.Checks("test_host_reaction_hand")
    with party.Party("hosthand", players=2, options={"battleAutoEnd": False}) as p:
        PB.begin(p, seats={1: 2})
        uid = PB.soldiers(p.host, 0)[0]
        PB.select(p.host, uid)
        before = chosen(p.host, uid)
        c.step("choose", press, p, c, uid, "choose", not before)
        c.step("back", press, p, c, uid, "back", before)
        c.step("end", p.finish)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
