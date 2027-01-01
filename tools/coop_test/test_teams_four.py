"""test_teams_four.py: custom battles of four players on two sides, and all four on the aliens.

  XXAA  two against two. Seat 3 drops out and comes back: the others wait for it, and it has its side, its units and its
        side's sight again. A new zombie belongs to the player whose Chryssalid made it.
  XAXA  the same sizes with the sides mixed: no seat number says anything about a side.
  XAAA  one X-COM player against three.
  AXXX  one alien player, the host, against three.
  AAAA  all four play the aliens, the computer runs X-COM.

The checks are those of test_teams_three, see team_battle.py.

Run:  python tools/coop_test/test_teams_four.py [XXAA ... zombie]
Exit 0 = every check of every battle passes; 1 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party
import session
import team_battle as TB

GAMES = 4
ASKER = {"XXAA": 2, "XAXA": 3, "XAAA": 3, "AXXX": 0, "AAAA": 3}


def drop_and_return(split, seat):
    def run(p):
        before = {i: (u["faction"], u["coop"]) for i, u in TB.units(p.host).items()}
        p.wait_all("no window open", lambda gc: (TB.close_turn_window(gc), session.top_state(gc) == "BattlescapeState")[1],
                   timeout=20)
        p.drop(seat)
        # the name is free again when the host has noticed it, over UDP after 15 silent seconds
        p.host.wait_for(f"the host misses seat {seat}", lambda: not p.seats()["seats"][seat]["connected"] or None, timeout=40)
        turn = TB.side_turn(p.host)
        p.rejoin(seat)
        TB.want(TB.side_turn(p.host) == turn, f"the battle went on without seat {seat}")
        TB.check_sides(p, split)
        TB.check_sight(p, split)
        after = {i: (u["faction"], u["coop"]) for i, u in TB.units(p.seat(seat)).items()}
        TB.want(after == before, f"units after the return {after}, before {before}")
        p.assert_battles_equal("after the return", full=True)
    return run


def on_all(p, **order):
    for gc in p.clients + [p.host]:
        gc.ok(order)
    time.sleep(0.2)
    p.wait_battle_idle()


def chryssalid_of(p, seat):
    """A chryssalid of this player: its own share, or a gift of the ally, who then has them all."""
    def found(owner):
        return [u["id"] for u in TB.units(p.host).values()
                if u["coop"] == owner and "CHRYSSALID" in u["type"] and not u["isOut"]]
    if not found(seat):
        giver, unit = next((s, found(s)[0]) for s in (2, 3) if found(s))
        p.seat(giver).ok({"cmd": "battle_gift", "unit_id": unit, "owner": seat})
        p.wait_all("the gift", lambda gc: TB.units(gc)[unit]["coop"] == seat, timeout=20)
        p.wait_battle_idle()
    return found(seat)[0]


def zombie_goes_to_its_maker():
    """Two alien players. A chryssalid of seat 3 kills a soldier: the zombie is seat 3's, on every machine. Without the rule
    it would go to the alien player with the fewest units or to the lowest seat, so seat 3 gets units until it has more."""
    bad = []
    with party.Party("teams4_zombie", players=4) as p:
        TB.start(p, "XXAA", mission="STR_TERROR_MISSION", race="STR_SNAKEMAN")
        TB.aliens_turn(p, "XXAA")
        p.wait_battle_idle()
        actor = chryssalid_of(p, 3)
        while len(TB.alive(p.host, 2)) >= len(TB.alive(p.host, 3)):
            unit = TB.alive(p.host, 2)[0]
            p.seat(2).ok({"cmd": "battle_gift", "unit_id": unit, "owner": 3})
            p.wait_all("the gift", lambda gc: TB.units(gc)[unit]["coop"] == 3, timeout=20)
            p.wait_battle_idle()
        now = TB.units(p.host)
        victim = TB.alive(p.host, 0)[0]
        spot = {"x": 14, "y": 23, "z": 0}               # open street, as in test_all_aliens_zombie
        on_all(p, cmd="battle_teleport_unit", unit=actor, x=14, y=24, z=0, dir=0)
        on_all(p, cmd="battle_teleport_unit", unit=victim, dir=4, **spot)
        on_all(p, cmd="battle_set_unit_state", unit=victim, health=1)
        weapon = next(i["id"] for i in p.host.ok({"cmd": "battle_items"})["items"] if i.get("owner") == actor)
        for _ in range(6):                              # a blow can miss
            on_all(p, cmd="battle_set_unit_state", unit=actor, tu=100)
            p.seat(3).ok({"cmd": "battle_intent", "kind": "melee", "actor": actor,
                          "plan": {"weapon": weapon, "target": spot, "terrainPart": 0, "targetUnit": victim, "targetPos": spot}})
            time.sleep(0.5)
            p.wait_battle_idle()
            if set(TB.units(p.host)) - set(now):
                break
        for n in range(4):
            new = [(u["type"], u["faction"], u["coop"]) for i, u in TB.units(p.seat(n)).items() if i not in now]
            if new != [("STR_ZOMBIE", 1, 3)]:
                bad.append(f"zombie: seat {n} says {new}, want one zombie of seat 3")
        p.assert_battles_equal("after the blow")
    print("PASS zombie" if not bad else f"FAIL {bad}", flush=True)
    return bad


def main():
    bad = []
    for split in [s for s in sys.argv[1:] or ASKER if s in ASKER]:
        more = drop_and_return(split, 3) if split == "XXAA" else None
        bad += TB.play(f"teams4_{split}", split, ASKER[split], more=more)
    if not sys.argv[1:] or "zombie" in sys.argv:
        bad += zombie_goes_to_its_maker()
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
