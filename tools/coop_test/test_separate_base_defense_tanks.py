"""test_separate_base_defense_tanks.py: in a base defence of a Separate campaign the owner of the base commands its tanks.

A battleship lands at one player's base. That base has two tanks, one aboard its Skyranger and one in its stores.
Rows, read on both machines:

  client   the second player's base: both tanks and all soldiers obey the second player
  host     the host's base: both tanks and all soldiers obey the host
  shared   a Shared campaign: both tanks obey the host, the soldiers their owners

Run:  python tools/coop_test/test_separate_base_defense_tanks.py [client] [host] [shared]
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_order_checks as orders  # noqa: E402

TANK, SHELLS, SKY = "STR_TANK_CANNON", "STR_HWP_CANNON_SHELLS", "STR_SKYRANGER"
ROWS = {"client": ("coop", "ClientBase", 1, (48800, 48801, 48098)), "host": ("coop", "HostBase", 0, (48802, 48803, 48099)),
        "shared": ("shared", "HostBase", 0, (48804, 48805, 48100))}
# the two first bases are in different places, so the battleship lands at the one it is sent to
session.HOST_LON, session.HOST_LAT = 0.55, -0.45
failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        failures.append(row)


def run(row):
    mode, base, seat, ports = ROWS[row]
    js = shared_fixture.bring_up(f"bdtanks_{row}", ports, campaign_mode=mode)
    try:
        w = orders.World(js, mode == "coop")
        orders.slow(w)
        for gc in w.both:
            for item, count in ((TANK, 2), (SHELLS, 100)):
                gc.ok({"cmd": "give_items", "base": base, "item": item, "count": count})
        craft = next(c for c in w.base(w.host, base)["crafts"] if c["type"] == SKY)
        for s in w.soldiers(w.host, base):  # room for the tank
            if s["craftId"] >= 0 and s["owner"] < len(w.both):
                w.order(w.both[s["owner"]], "craft_assign", base, {"craftId": craft["id"], "craftType": SKY,
                                                                  "soldierId": s["id"], "onOff": False})
        ok, why = w.order(w.both[seat], "craft_equip", base, {"craftId": craft["id"], "craftType": SKY, "item": TANK,
                                                             "count": 1, "vehicle": True})
        aboard = [len(gc.ok({"cmd": "craft_seat_shares", "base": base, "craft_id": craft["id"], "craft_type": SKY})["vehicles"])
                  for gc in w.both]
        assert ok and aboard == [1, 1], ("premise: one tank aboard", why, aboard)
        if mode == "coop":
            places = [(b["lon"], b["lat"]) for b in w.bases(w.host)]
            assert len(places) >= 2 and len(set(places)) == len(places), ("premise: the bases are apart", places)
        owners = {s["id"]: s["owner"] for s in w.soldiers(w.host, base)}
        w.host.ok({"cmd": "spawn_base_assault", "base": base, "type": "STR_BATTLESHIP"})
        for gc in w.both:
            gc.ok({"cmd": "geo_set_speed", "idx": 1})
        session.briefings_to_battlescape(w.host, w.client)
        for gc in w.both:
            battle = session.battle_state(gc)
            assert battle["missionType"] == "STR_BASE_DEFENSE", battle["missionType"]
            mine = [u for u in battle["units"] if u["faction"] == 0]
            tanks = [u["coop"] for u in mine if u["soldierId"] not in owners]
            wrong = {u["soldierId"]: u["coop"] for u in mine
                     if u["soldierId"] in owners and u["coop"] != owners[u["soldierId"]]}
            check(f"{row}, read on the {gc.name}: the two tanks obey player {seat + 1}", tanks == [seat, seat],
                  f"their seats are {tanks}")
            check(f"{row}, read on the {gc.name}: every soldier obeys its owner",
                  not wrong and len(mine) == len(tanks) + len(owners), wrong or f"{len(mine)} units, owners {owners}")
    finally:
        js.shutdown()


def main():
    t0 = time.time()
    for row in sys.argv[1:] or ROWS:
        run(row)
    print(f"test_separate_base_defense_tanks: {'PASS' if not failures else 'FAIL ' + str(failures)} "
          f"in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
