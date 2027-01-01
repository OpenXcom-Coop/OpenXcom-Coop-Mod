"""test_shared_soldier_orders.py: in a Shared campaign the host refuses every order for another player's soldier.

The screens never offer such an order, so each one is sent past them, from the client for a soldier of the host and from
the host for a soldier of the client. The row waits for the answer and reads the soldier on both machines.

  sell, sack, transfer, seat (into the craft), unseat (out of the craft), rename, rank, nationality, layout
                       another player's soldier: refused with "Not one of your soldiers", nothing changes on either machine
  the same nine        the sender's own soldier: accepted
  the base's equipment screen
                       a player whose armour leaves too few places in the craft loses the player's own seats, never the
                       other player's

Run:  python tools/coop_test/test_shared_soldier_orders.py
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture  # noqa: E402
import test_order_checks as orders  # noqa: E402

SILENT_SKIP = "its own orders use up three of the four soldiers that each of exactly two players starts with"
BASE = "HostBase"
REFUSED = "STR_COOP_NOT_YOUR_SOLDIER"
SKY = "STR_SKYRANGER"
TANK = "STR_TANK_CANNON"
OPTION = "oxceAlternateCraftEquipmentManagement"


def soldier(gc, sid):
    """All that an order can change of a soldier: where it is, its seat, its name, rank and nationality."""
    for b in gc.ok({"cmd": "get_soldiers"})["bases"]:
        for s in b["soldiers"]:
            if s["id"] == sid:
                attr = gc.ok({"cmd": "soldier_attr_probe", "id": sid})["soldier"]
                return (b["name"], s["craft"], s["craftId"], s["name"], attr["rank"], attr["nationality"])
    return None


def requests(sid, owner, craft_id):
    """(name, command, payload, whether the soldier has to sit in the craft before it)"""
    seat = {"craftId": craft_id, "craftType": SKY, "soldierId": sid, "soldierOwner": owner}
    return (("rename", "soldier_rename", {"soldierId": sid, "name": "Someone Else"}, None),
            ("rank", "soldier_rank", {"soldierId": sid, "rank": 1}, None),
            ("nationality", "soldier_nationality", {"soldierId": sid, "nationality": 5}, None),
            ("layout", "soldier_layout", {"soldiers": [{"soldierId": sid, "soldierOwner": owner, "layout": ""}]}, None),
            ("unseat", "craft_assign", dict(seat, onOff=False), True),
            ("seat", "craft_assign", dict(seat, onOff=True), False),
            ("sell", "sell", {"soldiers": [sid]}, False),
            ("transfer", "transfer", {"to": orders.FAR, "soldiers": [sid]}, False),
            ("sack", "sack", {"soldierId": sid}, False))


def seated(w, sid, craft_id, on):
    """Puts the soldier into the craft or out of it by its owner's order."""
    for gc, seat in ((w.host, 0), (w.client, 1)):
        s = next(s for s in w.soldiers(gc, BASE) if s["id"] == sid)
        if s["owner"] == seat and (s["craftId"] >= 0) != on:
            ok, why = w.order(gc, "craft_assign", BASE, {"craftId": craft_id, "craftType": SKY, "soldierId": sid,
                                                        "soldierOwner": seat, "onOff": on})
            assert ok, ("premise: the owner seats the soldier", sid, why)
    assert orders.poll(lambda: all((soldier(gc, sid)[2] >= 0) == on for gc in w.both)), ("premise: seat", sid, on)


def others(w, sender, seat, craft_id):
    """Orders of `sender` for the soldiers of the player `seat`."""
    mine = [s["id"] for s in w.soldiers(w.host, BASE) if s["owner"] == seat]
    for i, (name, cmd, payload, aboard) in enumerate(requests(0, seat, craft_id)):
        sid = mine[i % len(mine)]
        name, cmd, payload, aboard = requests(sid, seat, craft_id)[i]
        if soldier(w.host, sid) is None:
            orders.check(f"{name}: {sender.name}, another player's soldier", False, f"soldier {sid} is gone")
            continue
        if aboard is not None:
            seated(w, sid, craft_id, aboard)
        before = [soldier(gc, sid) for gc in w.both]
        ok, why = w.order(sender, cmd, BASE, payload)
        time.sleep(0.3)
        after = [soldier(gc, sid) for gc in w.both]
        orders.check(f"{name}: {sender.name}, another player's soldier: refused, nothing changes",
                     ok is False and why == REFUSED and before == after,
                     f"accepted={ok} reason={why!r} before={before} after={after}")


def own(w, sender, seat, craft_id):
    mine = [s["id"] for s in w.soldiers(w.host, BASE) if s["owner"] == seat]
    for i, (name, _cmd, _payload, _aboard) in enumerate(requests(0, seat, craft_id)):
        sid = next(s for s in mine if soldier(w.host, s) and soldier(w.host, s)[0] == BASE)
        name, cmd, payload, aboard = requests(sid, seat, craft_id)[i]
        if aboard is not None:
            seated(w, sid, craft_id, aboard)
        ok, why = w.order(sender, cmd, BASE, payload)
        orders.check(f"{name}: {sender.name}, own soldier: accepted", ok is True, f"accepted={ok} reason={why!r}")


def crew(gc, craft_id):
    return sorted((s["owner"], s["id"]) for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]
                  if s["craftId"] == craft_id)


def crowded(w, sender, seat, craft_id):
    """A craft with 6 places beside its tanks and 8 soldiers aboard. The base's equipment screen takes everybody off and
    puts back whom the craft has places for."""
    for gc in w.both:
        gc.ok({"cmd": "craft_crew_raw", "base": BASE, "craft_id": craft_id, "craft_type": SKY, "count": 8})
    before = crew(w.host, craft_id)
    assert len(before) == 8 and before == crew(w.client, craft_id), ("premise: 8 aboard", before)
    others = [e for e in before if e[0] != seat]
    sender.ok({"cmd": "open_soldiers", "base": BASE})
    assert orders.poll(lambda: sender.cmd({"cmd": "soldiers_inventory"}).get("opened")), "premise: the screen opens"
    time.sleep(1.0)
    sender.ok({"cmd": "battle_inventory", "action": "ok"})
    time.sleep(0.5)
    sender.ok({"cmd": "soldiers_ok"})
    orders.poll(lambda: len(crew(w.host, craft_id)) == 6 and crew(w.host, craft_id) == crew(w.client, craft_id), 10)
    after = [crew(gc, craft_id) for gc in w.both]
    orders.check(f"equipment screen: {sender.name}'s OK takes two of its own soldiers off the full craft",
                 all(len(a) == 6 and [e for e in a if e[0] != seat] == others for a in after),
                 f"before {before}, after (host, client) {after}")


def load_tanks(w, craft_id):
    for gc in w.both:
        gc.ok({"cmd": "set_option", "name": OPTION, "value": True})
        for item, count in ((TANK, 2), ("STR_HWP_CANNON_SHELLS", 100)):
            gc.ok({"cmd": "give_items", "base": BASE, "item": item, "count": count})
    ok, why = w.order(w.host, "craft_equip", BASE, {"craftId": craft_id, "craftType": SKY, "item": TANK, "count": 2,
                                                    "vehicle": True})
    assert ok, ("premise: two tanks aboard", why)


def main():
    t0 = time.time()
    js = shared_fixture.bring_up("sorders", (48798, 48799, 48097))
    try:
        w = orders.World(js, False)
        orders.slow(w)
        orders.add_far(w, "")
        craft_id = next(c["id"] for c in w.base(w.host, BASE)["crafts"] if c["type"] == SKY)
        for gc in w.both:  # an empty craft for the tanks, then as many soldiers as there are, two too many
            gc.ok({"cmd": "craft_crew_raw", "base": BASE, "craft_id": craft_id, "craft_type": SKY, "count": 0})
        load_tanks(w, craft_id)
        crowded(w, w.client, 1, craft_id)
        crowded(w, w.host, 0, craft_id)
        for gc in w.both:  # an empty craft again: the rows seat the soldiers they need
            gc.ok({"cmd": "set_option", "name": OPTION, "value": False})
            gc.ok({"cmd": "craft_crew_raw", "base": BASE, "craft_id": craft_id, "craft_type": SKY, "count": 0})
        others(w, w.client, 0, craft_id)
        others(w, w.host, 1, craft_id)
        own(w, w.client, 1, craft_id)
        own(w, w.host, 0, craft_id)
        shared_fixture.assert_world_equal(js.host, js.client, "sorders")
    finally:
        js.shutdown()
    failed = [n for n, ok in orders.results if not ok]
    print(f"test_shared_soldier_orders: {'PASS' if not failed else 'FAIL ' + str(failed)} "
          f"({len(orders.results) - len(failed)}/{len(orders.results)}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
