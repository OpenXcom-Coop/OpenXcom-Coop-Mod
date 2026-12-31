"""Two battles of a SHARED campaign with four players: a mission with a full craft, and the defence of a base.

Every player hires two soldiers, so that there are more soldiers than the Skyranger has places. Then it is filled with
soldiers of all four players.
  crew     the 14 places are taken by soldiers of every player, the same ones on every machine.
  landing  every player is asked whether the craft lands. Player 4 says NO: its window closes, the craft waits and the
           others are still asked. Player 3 says YES: the windows of the others close and everybody is in the battle.
  mission  every one of the 14 soldiers is in the battle on every machine, each under the command of its owner.
  return   everybody votes to leave the battle. Every player is on the globe again with one and the same world, the
           soldiers belong to whom they belonged before.
  defence  aliens attack the base: every soldier at the base is in the battle on every machine, under the command of
           its owner, and every player has some.
  lost     everybody votes to leave: the base is gone on every machine and the worlds are equal.

EVIDENCE line per row, then PASS / FAIL. The steps build on each other, so the first red row ends the test.
Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402
from shared_players import (Rows, SKYRANGER, aboard, asked, fighters, fly_to_site, hire, in_battle, load,  # noqa: E402
                            seats, skyranger, soldiers, soldiers_of, stack, until)

GAMES = 4

PLACES = 14     # of a Skyranger
BATTLE_S = 60


def owners(gc):
    return {i: owner for i, (owner, _name) in soldiers(gc).items()}


def full_crew(p):
    """Soldiers of all players in turn until the Skyranger is full: {seat: ids}."""
    left = {n: soldiers_of(p.host, n) for n in seats(p)}
    crew = {n: [] for n in left}
    while sum(map(len, crew.values())) < PLACES and any(left.values()):
        for n in left:
            if left[n] and sum(map(len, crew.values())) < PLACES:
                crew[n].append(left[n].pop(0))
    return crew


def everybody_fights(p, want):
    """Every machine has exactly these soldiers in the battle, {id: seat}, once the battle is there."""
    p.wait_all("the battle", in_battle, timeout=BATTLE_S)
    return until(lambda: all(fighters(gc) == want for gc in p.all))


def main():
    with party.Party("spbattle", players=GAMES) as p:
        p.start_campaign("shared")
        p.slow_clock()
        r = Rows()

        # crew
        hire(p, 2 if len(seats(p)) == GAMES else 4)
        craft, crew, before = skyranger(p.host), full_crew(p), owners(p.host)
        load(p, craft, crew)
        full = {i: n for n, ids in crew.items() for i in ids}
        if not r.check("crew", len(full) == PLACES and all(crew.values()) and all(aboard(gc, craft) == sorted(full) for gc in p.all)
                       and all(owners(gc) == before for gc in p.all), {"crew": crew, "soldiers in all": len(before)}):
            return r.result()

        # landing
        fly_to_site(p, craft)
        said_no, said_yes = p.seat(seats(p)[-1]), p.seat(seats(p)[-2])
        rest = [gc for gc in p.all if gc is not said_no]
        said_no.ok({"cmd": "decline_landing"})
        closed = until(lambda: not asked(said_no))
        still = not until(lambda: not all(asked(gc) for gc in rest) or in_battle(p.host), 2)
        if not r.check("landing: one NO", closed and still, {"window of the NO closed": closed,
                                                            "stacks": [stack(gc) for gc in p.all]}):
            return r.result()
        said_yes.ok({"cmd": "confirm_landing"})
        ok = until(lambda: all(in_battle(gc) and not asked(gc) for gc in p.all), BATTLE_S)
        if not r.check("landing: one YES", ok, {"stacks": [stack(gc) for gc in p.all]}):
            return r.result()

        # mission
        ok = everybody_fights(p, full)
        r.check("mission", ok, {"want": full, "in the battle": [fighters(gc) for gc in p.all]})
        p.enter_battle()
        p.assert_battles_equal("turn 1 of the mission")

        # return
        p.leave_battle()
        p.wait_globe()
        ok = until(lambda: all(owners(gc) == before for gc in p.all))
        r.check("return", ok, {"owners before": before, "after": [owners(gc) for gc in p.all]})
        p.assert_worlds_equal("after the mission")

        # defence
        home = p.host.ok({"cmd": "geo_state"})["bases"][0]
        p.host.ok({"cmd": "build_new_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "SpareBase", "liftX": 2, "liftY": 2})
        p.wait_all("the second base", lambda gc: len(gc.ok({"cmd": "geo_state"})["bases"]) == 2)
        p.host.ok({"cmd": "craft_force", "craft_id": craft, "craft_type": SKYRANGER, "status": "STR_READY",
                   "lon": home["lon"], "lat": home["lat"], "dest": "none"})
        ufo = p.host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                         "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"})
        p.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
        ok = everybody_fights(p, before)
        r.check("defence", ok and set(before.values()) == set(seats(p)),
                {"want": before, "in the battle": [fighters(gc) for gc in p.all]})
        p.enter_battle()
        p.assert_battles_equal("turn 1 of the defence")

        # lost
        p.leave_battle()
        p.wait_globe()
        ok = until(lambda: all([b["name"] for b in gc.ok({"cmd": "geo_state"})["bases"]] == ["SpareBase"] for gc in p.all), 60)
        r.check("lost", ok, {"bases": [[b["name"] for b in gc.ok({"cmd": "geo_state"})["bases"]] for gc in p.all]})
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
