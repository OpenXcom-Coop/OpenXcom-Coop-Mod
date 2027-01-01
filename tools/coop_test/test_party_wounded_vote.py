"""The question about the fatally wounded with three players, and an order that is given while it is open.

The last alien falls and one of the host's soldiers is fatally wounded: the host is asked whether the mission ends. The last
player orders a soldier to turn meanwhile.

  held    the soldier does not turn, the last player reads that the host's answer is missing, and the host holds the order
          once, not in every frame
  no      the host goes on with the battle: the soldier turns in every game, and all battles are equal

Run:  python tools/coop_test/test_party_wounded_vote.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402

GAMES = 3
WOUND = [0, 1, 0, 0, 0, 0]      # one in the torso
HELD_S = 1.5
DEAD = 6                        # STATUS_DEAD
QUESTION = "ConfirmEndMissionState"


def direction(gc, uid):
    return PB.units(gc)[uid]["direction"]


def question(p, c):
    """The host's question opens: everybody has soldiers, one of the host's is wounded, the last alien falls."""
    hurt = PB.soldiers(p.host, 0)[0]
    PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": hurt, "fatalWounds": WOUND})
    aliens = [u["id"] for u in PB.units(p.host).values() if u["faction"] == 1 and not u.get("isOut")]
    for uid in aliens[1:]:
        PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": uid, "status": DEAD})
    p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "unit": aliens[0]})
    p.host.wait_for("the host's question", lambda: session.top_state(p.host) == QUESTION or None, timeout=20, interval=0.05)


def held(p, c):
    last = PB.seats_of(p)[-1]
    gc, uid = p.seat(last), PB.soldiers(p.host, last)[0]
    c.before = direction(p.host, uid)
    c.after = (c.before + 2) % 8
    gc.ok({"cmd": "battle_intent", "kind": "turn", "actor": uid, "toDir": c.after})
    time.sleep(HELD_S)
    c.want("the soldier waits", {s: direction(p.seat(s), uid) for s in PB.seats_of(p)}, {s: c.before for s in PB.seats_of(p)})
    c.want("the last player reads", session.battle_state(gc).get("coopWaitText"),
           "Please wait for %s's action to finish" % p.names[0])
    c.want("orders held by the question", session.event_state(p.host)["fatalVote"]["heldIntents"], 1)


def goes_on(p, c):
    last = PB.seats_of(p)[-1]
    uid = PB.soldiers(p.host, last)[0]
    session.click_widget_ready(p.host, "CANCEL")
    p.wait_all("the soldier has turned", lambda gc: direction(gc, uid) == c.after, timeout=15)
    PB.settled(p)
    p.assert_battles_equal("after the NO")


def main():
    c = PB.Checks("test_party_wounded_vote")
    with party.Party("pwounded", players=GAMES, options={"battleAutoEnd": True}) as p:
        PB.begin(p, seats={s: 2 for s in range(1, len(p.all))})
        c.step("the question", question, p, c)
        c.step("an order while it is open", held, p, c)
        c.step("the battle goes on", goes_on, p, c)
        c.step("no desync", p.assert_no_desync, "the end")
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
