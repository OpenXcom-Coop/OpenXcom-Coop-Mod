"""test_shared_soldier_split.py: the soldiers of a Shared campaign that nobody hired are dealt among all players.

  two players     a new campaign's starting soldiers: even numbers are the host's, odd ones the second player's, the same
                  on both machines, as it has always been
  three and four  this world as a game of 3 and of 4 players whose soldiers have no owner yet: 8 soldiers are 3, 3 and 2,
                  or 2 each, the host first, at the start of a campaign and when a save is loaded
  one rule        the start, a load, an event's soldiers, a rescued civilian and a produced soldier ask one function

Run:  python tools/coop_test/test_shared_soldier_split.py
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SITES = ("src/Savegame/SavedGame.cpp", "src/Geoscape/GeoscapeEventState.cpp", "src/Battlescape/DebriefingState.cpp",
         "src/CoopMod/SharedEcon.cpp")
SILENT_SKIP = "checks the split of a game with exactly two players, and works out those of three and four itself"
failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        failures.append(row)


def owners(gc):
    return {s["id"]: s["owner"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def main():
    t0 = time.time()
    js = shared_fixture.bring_up("jsplit", (48796, 48797, 48096))
    try:
        host, client = owners(js.host), owners(js.client)
        check("two players: even numbers are the host's, odd ones the second player's",
              len(host) == 8 and host == {i: i % 2 for i in host}, host)
        check("two players: both machines have the same owners", host == client, f"host {host}, client {client}")
        for start in (True, False):
            when = "a new campaign" if start else "a loaded save"
            for players, want in ((2, [4, 4]), (3, [3, 3, 2]), (4, [2, 2, 2, 2])):
                rows = js.host.ok({"cmd": "soldier_split", "players": players, "start": start})["soldiers"]
                seats = [r["seat"] for r in rows]
                got = [seats.count(s) for s in range(players)]
                check(f"{players} players, {when}: {want}", got == want and len(seats) == 8, f"{got}, by soldier {rows}")
                if players > 2:
                    check(f"{players} players, {when}: dealt in turn, the host first",
                          seats == [i % players for i in range(8)], seats)
    finally:
        js.shutdown()
    for site in SITES:
        with open(os.path.join(ROOT, site), encoding="utf-8") as f:
            text = f.read()
        check(f"one rule: {site}", "getSeatOfUnhiredSoldier(" in text and not re.search(r"getId\(\) % 2", text),
              "a rule of its own")
    print(f"test_shared_soldier_split: {'PASS' if not failures else 'FAIL ' + str(failures)} in {time.time() - t0:.1f}s",
          flush=True)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
