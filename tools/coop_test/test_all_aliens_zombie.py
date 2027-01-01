"""A custom battle with both players on the aliens: a Chryssalid's victim becomes a zombie of the player who commands that
Chryssalid, on both machines, and no unit of the computer's X-COM side.

Player 2's Chryssalid strikes one of the computer's soldiers down with a real order. The zombie obeys player 2.
Run:  python tools/coop_test/test_all_aliens_zombie.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "sets up the sides of two players"

MISSION, RACE, SEED = "STR_TERROR_MISSION", "STR_SNAKEMAN", 1
PLAYER, HOSTILE = 0, 1
FLOOR, SPOT = (14, 24, 0), (14, 23, 0)          # open street
NORTH, SOUTH = 0, 4


def units(gc):
    return {u["id"]: u for u in session.battle_state(gc).get("units") or []}


def on_all(p, req):
    """A step of the setup on every machine. A teleport shows the host new tiles, so its event has to arrive first."""
    for gc in p.clients + [p.host]:
        gc.ok(dict(req))
    time.sleep(0.2)
    p.wait_battle_idle()


def players_turn(p):
    """The computer's X-COM side moves first. Afterwards it is the players' turn, with no window open."""
    def ready(gc):
        if session.top_state(gc) == "NextTurnState":
            gc.cmd({"cmd": "close_nextturn"})
        s = session.battle_state(gc)
        return s.get("side") == PLAYER and s.get("turn", 0) >= 2 and session.top_state(gc) == "BattlescapeState"
    p.wait_all("the players' turn", ready, timeout=60, interval=0.25)
    p.wait_battle_idle()


def main():
    bad = []
    with party.Party("allaliens_zombie", players=2) as p:
        p.start_battle(mission=MISSION, teams={1: "Alien", 0: "Alien"}, seed=SEED,
                       before_ok=lambda q: q.host.ok({"cmd": "newbattle_race", "race": RACE}))
        players_turn(p)
        now = units(p.host)
        mine = [u for u in now.values() if u["coop"] == 1 and "CHRYSSALID" in u["type"] and not u["isOut"]]
        theirs = [u for u in now.values() if u["faction"] == HOSTILE and not u["isOut"]]
        print("units:", {(u["type"], u["coop"], u["faction"]): sum((v["type"], v["coop"], v["faction"]) == (
            u["type"], u["coop"], u["faction"]) for v in now.values()) for u in now.values()}, flush=True)
        if not mine:                                    # the split gave player 2 none: the host gives one away
            gift = next(u["id"] for u in now.values() if u["coop"] == 0 and "CHRYSSALID" in u["type"])
            p.host.ok({"cmd": "battle_gift", "unit_id": gift, "owner": 1})
            p.wait_all("the gift", lambda gc: units(gc)[gift]["coop"] == 1, timeout=20)
            p.wait_battle_idle()
            mine = [units(p.host)[gift]]
        actor, victim = mine[0]["id"], theirs[0]["id"]
        for uid, tile, facing in ((actor, FLOOR, NORTH), (victim, SPOT, SOUTH)):
            on_all(p, {"cmd": "battle_teleport_unit", "unit": uid, "x": tile[0], "y": tile[1], "z": tile[2], "dir": facing})
        on_all(p, {"cmd": "battle_set_unit_state", "unit": victim, "health": 1})
        on_all(p, {"cmd": "battle_set_unit_state", "unit": actor, "tu": 100})
        weapon = next(i["id"] for i in p.host.ok({"cmd": "battle_items"})["items"] if i.get("owner") == actor)
        spot = {"x": SPOT[0], "y": SPOT[1], "z": SPOT[2]}
        order = {"cmd": "battle_intent", "kind": "melee", "actor": actor,
                 "plan": {"weapon": weapon, "target": spot, "terrainPart": 0, "targetUnit": victim, "targetPos": spot}}
        for _ in range(6):                              # a blow can miss
            p.seat(1).ok(order)
            p.wait_battle_idle()
            if set(units(p.host)) - set(now):
                break
            on_all(p, {"cmd": "battle_set_unit_state", "unit": actor, "tu": 100})
        for n, gc in enumerate(p.all):
            new = [(u["type"], u["faction"], u["coop"]) for i, u in units(gc).items() if i not in now]
            ok = new == [("STR_ZOMBIE", PLAYER, 1)]
            print(("PASS" if ok else "FAIL") + f" machine {n + 1}: the new unit is {new}, want one zombie of player 2",
                  flush=True)
            bad += [] if ok else [n]
        p.assert_battles_equal("after the blow")
    print("PASS test_all_aliens_zombie" if not bad else "FAIL test_all_aliens_zombie", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
