"""A UFO that a test puts on the globe keeps its own alien mission, also after a save and a load.

One game. The campaign has alien missions of its own from its first day. The test commands spawn_ufo and spawn_base_assault
add one UFO each, with a mission of another kind.
  numbers   every mission has another number
  before    each of the two UFOs belongs to the mission that came with it
  after     the same in the world that is loaded from the save
A save names a UFO's mission by its number, and a load takes the first mission with that number. With a number that is given
twice the UFO would count for a strange mission. When the other UFO of that mission goes, the mission would end and be
deleted under the UFO that still flies.
At the end the game quits while the second UFO flies to attack the base. It must end without an error.

Run:  py -3 tools/coop_test/test_spawned_ufo_mission.py      Exit 0 only when every row passes, else 2.
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
from harness import GameClient, LAND_LAT, LAND_LON, make_user_dir  # noqa: E402

SPAWNED = {"STR_MEDIUM_SCOUT": "STR_ALIEN_HARVEST", "STR_BATTLESHIP": "STR_ALIEN_RETALIATION"}      # UFO: its mission
failed = []


def row(name, ok, seen):
    print(f"{'PASS' if ok else 'FAIL'} {name}: {seen}", flush=True)
    if not ok:
        failed.append(name)


def start(gc):
    gc.spawn()
    gc.connect()
    gc.ok({"cmd": "open_new_game", "mode": "solo"})
    gc.wait_for("difficulty", lambda: session.has_state(gc, "NewGameState"))
    gc.ok({"cmd": "newgame_ok"})
    gc.wait_for("base placement", lambda: session.has_state(gc, "BuildNewBaseState"), timeout=60)
    gc.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "SoloBase"})
    gc.wait_for("the globe", lambda: (geo.drain_popups(gc) or True) and geo.on_geoscape(gc) or None, timeout=30, interval=0.3)


def main():
    gc = GameClient("solo", 1, make_user_dir("spawned_ufo_mission"))
    try:
        start(gc)
        own = gc.ok({"cmd": "mission_links"})["missions"]
        assert own, "setup: the campaign has no alien mission of its own"
        gc.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": SPAWNED["STR_MEDIUM_SCOUT"], "trajectory": "P0",
               "state": "flying", "lon": -2.2, "lat": 0.5})
        gc.ok({"cmd": "spawn_base_assault", "base": "SoloBase"})
        now = gc.ok({"cmd": "mission_links", "saved": "spawned_ufo.sav"})
        loaded = now["loaded"]
        print("EVIDENCE " + json.dumps({"own": own, "now": {k: now[k] for k in ("missions", "ufos", "faults")}, "loaded": loaded}))
        numbers = [m["id"] for m in now["missions"]]
        row("numbers", len(set(numbers)) == len(numbers) and not now["faults"], f"numbers {numbers}, faults {now['faults']}")
        for name, world in (("before", now), ("after", loaded)):
            kinds = {u["type"]: u.get("missionType") for u in world["ufos"] if u["type"] in SPAWNED}
            row(name, kinds == SPAWNED, f"missions of the two UFOs {kinds}")
    finally:
        gc.shutdown()
    print("test_spawned_ufo_mission:", f"FAIL {failed}" if failed else "PASS", flush=True)
    sys.exit(2 if failed else 0)


if __name__ == "__main__":
    main()
