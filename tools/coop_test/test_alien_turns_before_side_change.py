"""An alien turns as the last thing of its side, and no event has told the other player's game yet when the sides change.

An alien that looks out of a window, or that cannot walk any more, turns without an event of its own: the next event
carries the new direction. When that is the change of sides, the joined game sets the turret of every alien to the
direction of its body, as the host does, and it has to use the new direction for it.

Twice the joined game has an older direction of one alien when END TURN is pressed.
  facing    after the change of sides both copies of the battle are equal
  repair    nobody found a difference, so no battle was sent again

Run:  python tools/coop_test/test_alien_turns_before_side_change.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402


def differences(p):
    return [gc.ok({"cmd": "resync_state"})["resync"].get("desyncs") or 0 for gc in p.all]


def older_direction(p, c, by):
    """Turns the alien on the joined game only. The other way round the host would tell it at once what the alien sees now."""
    turn = session.battle_state(p.host)["turn"]
    uid, u = next((i, u) for i, u in PB.units(p.host).items() if u["faction"] == PB.ALIEN and not u.get("isOut"))
    place = {k: u[k] for k in "xyz"}
    p.seat(1).ok(dict(place, cmd="battle_teleport_unit", unit=uid, dir=(u["direction"] + by) % 8))
    for gc in p.all:
        PB.press_end_turn(gc)

    def next_turn_or_difference():
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return any(differences(p)) or all(session.battle_state(gc).get("turn") == turn + 1 for gc in p.all) or None
    p.host.wait_for("the next turn or a difference", next_turn_or_difference, timeout=60, interval=0.1)
    if not c.want("turned by %d: differences found" % by, differences(p), [0] * len(p.all)):
        return False
    PB.next_turn(p, turn)
    facing = [[PB.units(gc)[uid][k] for k in ("direction", "directionTurret")] for gc in p.all]
    c.want("turned by %d: body and turret on every machine" % by, facing, [[u["direction"]] * 2] * len(p.all))
    p.assert_battles_equal("turned by %d" % by)
    return True


def main():
    c = PB.Checks("test_alien_turns_before_side_change")
    with party.Party("turnend", players=2, options={"battleAutoEnd": False}) as p:
        PB.begin(p, seats={1: 2})
        for by in (3, 6):
            if not c.step("turned by %d" % by, older_direction, p, c, by):
                break
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
