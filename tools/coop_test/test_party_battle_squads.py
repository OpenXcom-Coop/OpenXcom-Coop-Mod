"""Custom battle: a player whose soldiers do not all find a place on the craft is told so when the battle starts.

The places of the craft are dealt to the players in turn. The host and player 2 choose their soldiers while they are alone,
seven each. Then player 3 comes and chooses four. The Skyranger has 14 places, so 5, 5 and 4 soldiers go along.
  squads   every machine has these soldiers in the battle
  told     the host and player 2 read how many of their soldiers found no place, player 3 reads nothing

Run:  python tools/coop_test/test_party_battle_squads.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
from test_skirmish_client_squad import craft_crew  # noqa: E402

GAMES = 3
CONFIRM_EQUIP_CRAFT = 557       # the host's question before it locks the craft
LATE = 2
TOLD = "2 of your soldiers found no place in the craft"


def top(gc, state):
    gc.wait_for(state, lambda: session.top_state(gc) == state or None, timeout=30)


def squad(gc, back):
    """The soldiers on this player's craft as the screen offers them, then back to the screen before."""
    top(gc, "CraftInfoState")
    crew = len(craft_crew(gc)[2])
    gc.ok({"cmd": "dismiss_popup"})
    top(gc, back)
    return crew


def choose(gc):
    """EQUIP CRAFT in the lobby"""
    gc.wait_for("EQUIP CRAFT", lambda: gc.ok({"cmd": "lobby_state"})["buttonVisible"] or None)
    gc.ok({"cmd": "lobby_action"})
    crew = squad(gc, "LobbyMenu")
    time.sleep(1.5)     # the squad goes to the host twice in a second
    return crew


def comes(p):
    """The late player opens NEW BATTLE, COOP and joins."""
    gc = p._left[LATE]
    gc.ok({"cmd": "open_new_battle"})
    gc.wait_for("the battle settings", lambda: session.has_state(gc, "NewBattleState") or None)
    gc.ok({"cmd": "newbattle_coop"})
    gc.wait_for("the server list", lambda: session.has_state(gc, "ServerList") or None)
    p.rejoin(LATE, wait=False)

    def there():
        for g in p.all:
            if session.has_state(g, "Profile"):
                g.cmd({"cmd": "profile_ok", "top": True})
        return session.top_state(gc) == "LobbyMenu" or None
    p.host.wait_for("the late player in the lobby", there, timeout=40, interval=0.3)


def main():
    c = PB.Checks("test_party_battle_squads")
    with party.Party("pbsquads", players=GAMES, options={"battleAutoEnd": False}) as p:
        p.lobby("battle")
        h = p.host
        p.leave(LATE)
        p.wait_all("two players in the lobby", lambda gc: len(gc.ok({"cmd": "lobby_state"})["players"]) == 2)
        time.sleep(1)
        h.ok({"cmd": "lobby_action"})
        top(h, "NewBattleState")
        h.ok({"cmd": "newbattle_equip"})
        h.wait_for("the question about the craft",
                   lambda: h.cmd({"cmd": "coop_dialog_info"}).get("code") == CONFIRM_EQUIP_CRAFT or None)
        h.ok({"cmd": "coop_dialog_yes"})
        chosen = [squad(h, "NewBattleState"), choose(p.seat(1))]
        comes(p)
        chosen.append(choose(p.seat(LATE)))
        c.want("soldiers that the players chose", chosen, [7, 7, 4])
        for gc in p.all:
            gc.ok({"cmd": "auto_ready", "on": True})
        time.sleep(1)
        h.ok({"cmd": "newbattle_ok"})
        p.enter_battle()
        c.want("soldiers of each player in the battle, on every machine",
               [[len(PB.soldiers(gc, s)) for s in PB.seats_of(p)] for gc in p.all], [[5, 5, 4]] * GAMES)
        c.want("what each player reads", [battle_state(gc).get("coopWaitText") or "" for gc in p.all], [TOLD, TOLD, ""])
        p.finish()
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
