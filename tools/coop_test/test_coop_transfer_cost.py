"""test_coop_transfer_cost.py: the host charges a transfer the price the transfer screen shows.

The fixture mod Coop_TransferCost_Test sets the mod-wide transfer price factor (`transferCosts: {globalCostMult: 1,
globalCostDiv: 1000}`). The transfer screen shows max(1, raw * mult / div), and 0 when nothing is selected, so every
non-empty transfer between the bases below costs exactly 1. The host's transfer command must charge that, not the raw
distance price.

Both boots add one fixture base ("Far Base", 0.6 rad east of HostBase, the same on both machines) holding small
rockets, and the client sends the transfer command from it. Clocks stop on both machines before each row, funds are
read on both machines before and after, and the row waits for the client's shared_ok and the apply broadcast.

Rows:
  shared_item_charged_screen_price      SHARED, one rocket Far Base -> HostBase: world funds drop by 1 on both machines.
  shared_empty_transfer_free            SHARED, nothing selected: accepted, funds unchanged on both machines.
  separate_item_charged_screen_price    SEPARATE, one rocket from the client player's Far Base -> ClientBase: the client
                                        player's funds drop by 1 on both machines, the host player's do not move.
Guard: the raw distance price of one rocket is above 1 and below the divider, so 1 proves the factor.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
"""

import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture  # noqa: E402
from harness import LAND_LON, LAND_LAT  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_TransferCost_Test")
PORTS = (49656, 49657, 48990)
ITEM = "STR_SMALL_ROCKET"
FAR = "Far Base"
FAR_LON, FAR_LAT = LAND_LON + 0.6, LAND_LAT
COST_DIV = 1000  # globalCostDiv in the fixture mod

results = []


def check(name, ok, detail):
    results.append((name, ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else ": " + detail))


def raw_item_price(b0, b1):
    """SharedEcon's per-item distance price between two geo_state bases (before the mod factor)."""
    r = 51.2
    p = []
    for b in (b0, b1):
        p.append((r * math.cos(b["lat"]) * math.cos(b["lon"]),
                  r * math.cos(b["lat"]) * math.sin(b["lon"]),
                  r * -math.sin(b["lat"])))
    return int(math.dist(p[0], p[1]))


def geo_bases(gc):
    return gc.ok({"cmd": "geo_state"})["bases"]


def add_far_base(js, owner):
    req = {"cmd": "add_base", "name": FAR, "lon": FAR_LON, "lat": FAR_LAT, "coopbaseid": 515151}
    if owner:
        req["ownerPlayerName"] = owner
    for gc in (js.host, js.client):
        gc.ok(req)
        gc.ok({"cmd": "give_items", "item": ITEM, "count": 3, "base": FAR})


def guard_raw(gc, dst):
    bs = {b["name"]: b for b in geo_bases(gc)}
    raw = raw_item_price(bs[FAR], bs[dst])
    print(f"EVIDENCE raw price of one {ITEM} {FAR} -> {dst}: {raw}")
    if not 1 < raw < COST_DIV:
        print(f"FAIL guard: raw price {raw} is not in (1, {COST_DIV}): the row cannot prove the factor")
        sys.exit(2)
    return raw


def send_transfer(js, dst, items, read_funds):
    """Client sends the transfer command; returns (funds before, funds after, accepted)."""
    host, client = js.host, js.client
    for gc in (host, client):
        gc.ok({"cmd": "geo_set_speed", "idx": 0})
    before = {gc.name: read_funds(gc) for gc in (host, client)}
    st0 = client.ok({"cmd": "shared_stats"})
    order = [b["name"] for b in geo_bases(client)]
    payload = {"toBaseId": order.index(dst), "items": items, "soldiers": [], "crafts": [],
               "scientists": 0, "engineers": 0}
    client.ok({"cmd": "shared_cmd", "jcmd": "transfer", "baseId": order.index(FAR), "payload": payload})
    deadline = time.time() + 20
    st = st0
    while time.time() < deadline:
        st = client.ok({"cmd": "shared_stats"})
        if st["failCount"] > st0["failCount"]:
            break
        if st["okCount"] > st0["okCount"] and st["applyCount"] > st0["applyCount"]:
            break
        time.sleep(0.05)
    accepted = st["okCount"] > st0["okCount"] and st["applyCount"] > st0["applyCount"]
    after = {gc.name: read_funds(gc) for gc in (host, client)}
    print(f"EVIDENCE {FAR} -> {dst} items={items}: accepted={accepted} lastFail={st['lastFail']!r} "
          f"funds before={before} after={after}")
    return before, after, accepted


def world_funds(gc):
    return gc.ok({"cmd": "geo_state"})["funds"]


def player_funds(gc):
    return {p["name"]: p["funds"] for p in gc.ok({"cmd": "separate_profile_state"})["players"]}


def boot_shared():
    js = shared_fixture.bring_up("xfercost_shared", PORTS, mods=(MOD,))
    try:
        add_far_base(js, "")
        dst = "HostBase"
        raw = guard_raw(js.host, dst)

        before, after, accepted = send_transfer(js, dst, [{"rule": ITEM, "qty": 1}], world_funds)
        debits = {k: before[k] - after[k] for k in before}
        check("shared_item_charged_screen_price",
              accepted and all(d == 1 for d in debits.values()),
              f"accepted={accepted} debit per machine={debits} (expected 1; the raw price is {raw})")

        before, after, accepted = send_transfer(js, dst, [], world_funds)
        debits = {k: before[k] - after[k] for k in before}
        check("shared_empty_transfer_free",
              accepted and all(d == 0 for d in debits.values()),
              f"accepted={accepted} debit per machine={debits} (expected accepted, 0)")
    finally:
        js.shutdown()


def boot_separate():
    js = shared_fixture.bring_up("xfercost_separate", PORTS, mods=(MOD,), campaign_mode="coop")
    try:
        add_far_base(js, "ClientPlayer")
        dst = "ClientBase"
        raw = guard_raw(js.host, dst)

        before, after, accepted = send_transfer(js, dst, [{"rule": ITEM, "qty": 1}], player_funds)
        client_debits = {k: before[k]["ClientPlayer"] - after[k]["ClientPlayer"] for k in before}
        host_debits = {k: before[k]["HostPlayer"] - after[k]["HostPlayer"] for k in before}
        check("separate_item_charged_screen_price",
              accepted and all(d == 1 for d in client_debits.values())
              and all(d == 0 for d in host_debits.values()),
              f"accepted={accepted} client player debit per machine={client_debits} (expected 1; the raw "
              f"price is {raw}), host player debit per machine={host_debits} (expected 0)")
    finally:
        js.shutdown()


def main():
    boot_shared()
    boot_separate()
    failed = [n for n, ok in results if not ok]
    print(f"RESULT {len(results) - len(failed)}/{len(results)} passed" + (f"; failed: {failed}" if failed else ""))
    sys.exit(2 if failed else 0)


if __name__ == "__main__":
    main()
