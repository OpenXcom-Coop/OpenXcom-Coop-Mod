"""Single-world campaigns: when a transfer arrives, the second player's machine delivers the same soldiers and the same
craft as the host, also when a transfer ordered later arrives first.

A base's transfer list is in the order the transfers were made, on both machines. Arrival order can differ from it: a hire
takes 72 hours and a new interceptor 96, a move from another base only 6 to 16. Only the host counts the hours down. It
tells the client what arrived, and the client delivers it from its own copy of the list.

One boot per campaign type (Separate, then Shared). The client hires HIRES soldiers and buys an interceptor for the
destination base. Then the host moves MOVES soldiers of the same type and an interceptor there from HostBase.
  Separate  destination ClientBase, with its own two interceptors sold first so that both new ones find a hangar.
  Shared    destination SecondBase, which the host builds with quarters and two hangars.
Before the clock runs, both machines hold the same list with the hires ahead of the moved soldiers ("guard:" lines stop a
boot whose staging did not take).

Rows per boot:
  moved     the host's clock runs until the moved soldiers and the moved interceptor have arrived. The client's destination
            base holds the same soldier ids and craft ids as the host's, and the same soldiers are still on the way.
  no_repair the client asks for no resync in the next QUIET_S seconds: its world never differed from the host's.
  bought    the clock runs on until the hires and the new interceptor have arrived: same ids on both machines again.
Without the fix the client delivers the first transfers of the same type, so the hires and the new interceptor arrive on
its side in place of the moved ones, its soldier checksum differs, and it asks the host for the whole world.

EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if all rows pass, else 2.

Run:  py -3 tools/coop_test/test_transfer_arrival_order.py
"""

import json
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import shared_fixture  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402

SILENT_SKIP = {"4 players": "needs three soldiers of the host in one base"}

BOOT_SEPARATE = ("xferorder_sep", (49373, 49374, 47343))
BOOT_SHARED = ("xferorder", (49375, 49376, 47344))
SOLDIER, INT = "STR_SOLDIER", "STR_INTERCEPTOR"
TRANSFER_CRAFT = 1
HIRES, MOVES = 3, 3
FUNDS = 50000000
QUIET_S = 6.0          # longer than the 3 s a mismatch must last before the client asks for a resync
CLIENT_S = 10.0        # the client's delivery after the host's
HOUR_SPEED = 4         # geoscape speed index: one game hour per tick
# The test makes a desync when the fix is missing. Never send: no report window pauses the clocks then.
NO_REPORT_WINDOW = {"coopAutoReport": 2}


class GuardMiss(Exception):
    """The staging did not take: the boot ends after its guard line."""


def wait_until(pred, timeout, interval=0.05):
    t0 = time.time()
    while not (last := pred()) and time.time() - t0 < timeout:
        time.sleep(interval)
    return bool(last)


def geo_base(gc, name):
    return next((b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == name), None)


def base_index(gc, name):
    return [b["name"] for b in gc.ok({"cmd": "geo_state"})["bases"]].index(name)


def roster(gc, name):
    return next(b["soldiers"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == name)


def soldier_ids(gc, name):
    return sorted(s["id"] for s in roster(gc, name))


def craft_ids(gc, name):
    return sorted((c["type"], c["id"]) for c in geo_base(gc, name)["crafts"])


def transit(gc, name):
    """Soldiers on the way to a base, by id in list order, and the number of crafts on the way."""
    r = gc.ok({"cmd": "incoming_transfers", "base": name})
    return [s["id"] for s in r["soldierRows"]], r["crafts"]


def view(gc, name):
    on_way, crafts = transit(gc, name)
    return {"soldiers": soldier_ids(gc, name), "crafts": craft_ids(gc, name),
            "soldiersOnTheWay": on_way, "craftsOnTheWay": crafts}


def resync(gc):
    r = gc.ok({"cmd": "shared_resync_stats"})
    return {k: r.get(k) for k in ("mismatches", "requests")}


def checksum(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def both(x, what, pred, timeout=30.0):
    if not wait_until(lambda: all(pred(gc) for gc in (x.host, x.client)), timeout, 0.2):
        raise GuardMiss(what)


# ---- the destination base ---------------------------------------------------------------------------------------------

def stage_separate(x):
    """ClientBase starts with full hangars: its owner sells both interceptors."""
    x.dst = "ClientBase"
    ids = [i for t, i in craft_ids(x.client, x.dst) if t == INT]
    x.client.ok({"cmd": "shared_cmd", "jcmd": "sell", "baseId": base_index(x.client, x.dst),
                 "payload": {"crafts": [{"id": i, "type": INT} for i in ids]}})
    both(x, "ClientBase still lists its interceptors", lambda gc: all(t != INT for t, _ in craft_ids(gc, x.dst)))


def stage_shared(x):
    """A second shared base with quarters and two hangars, built at once on both machines."""
    x.dst = "SecondBase"
    x.host.ok({"cmd": "build_new_base", "lon": LAND_LON, "lat": LAND_LAT, "name": x.dst, "liftX": 2, "liftY": 2})
    both(x, "SecondBase not on both machines", lambda gc: geo_base(gc, x.dst) is not None)
    for facility, fx, fy in (("STR_LIVING_QUARTERS", 3, 2), ("STR_HANGAR", 0, 2), ("STR_HANGAR", 2, 3)):
        def index(gc):
            return next((i for i, f in enumerate(geo_base(gc, x.dst)["facilities"])
                         if (f["type"], f["x"], f["y"]) == (facility, fx, fy)), None)
        x.host.ok({"cmd": "fac_build", "base": x.dst, "facility": facility, "x": fx, "y": fy})
        both(x, f"{facility} at ({fx}, {fy}) not on both machines", lambda gc: index(gc) is not None)
        for gc in (x.client, x.host):
            gc.ok({"cmd": "set_facility_build_time", "baseId": base_index(gc, x.dst), "index": index(gc), "time": 0})


# ---- the transfers ----------------------------------------------------------------------------------------------------

def order_transfers(x):
    """The client buys, then the host moves: the slow transfers are ahead of the fast ones in the list."""
    h, c, dst = x.host, x.client, x.dst
    c.ok({"cmd": "buy", "item": SOLDIER, "count": HIRES, "kind": "soldier", "base": dst})
    both(x, "hires not on the way on both machines", lambda gc: len(transit(gc, dst)[0]) == HIRES)
    x.hired = transit(h, dst)[0]
    c.ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": base_index(c, dst),
          "payload": {"items": [{"type": TRANSFER_CRAFT, "rule": INT, "qty": 1}]}})
    both(x, "the new interceptor is not on the way on both machines", lambda gc: transit(gc, dst)[1] == 1)

    # the host's own soldiers; the starting squad sits on the Skyranger, and a seated soldier cannot be moved
    squad = [(s["id"], s["craftId"]) for s in roster(h, "HostBase") if s["owner"] == 0][:MOVES]
    x.moved = [sid for sid, _ in squad]
    if len(x.moved) != MOVES:
        raise GuardMiss(f"not {MOVES} host-owned soldiers at HostBase: {roster(h, 'HostBase')}")
    for sid, cid in squad:
        if cid != -1:
            h.ok({"cmd": "craft_assign", "base": "HostBase", "craft_id": cid, "soldier_id": sid, "on": False})
    both(x, f"soldiers {x.moved} still seated", lambda gc: all(s["craftId"] == -1 for s in roster(gc, "HostBase")
                                                               if s["id"] in x.moved))
    for n, sid in enumerate(x.moved, 1):
        h.ok({"cmd": "shared_transfer", "soldier_id": sid, "fromBase": "HostBase", "toBase": dst})
        both(x, f"soldier {sid} not on the way on both machines", lambda gc: len(transit(gc, dst)[0]) == HIRES + n)
    # shared_transfer picks a craft by its id alone: take an interceptor whose id no other craft at the base has.
    at_host = craft_ids(h, "HostBase")
    x.moved_craft = next(i for t, i in at_host if t == INT and [j for _, j in at_host].count(i) == 1)
    h.ok({"cmd": "shared_transfer", "craft_id": x.moved_craft, "fromBase": "HostBase", "toBase": dst})
    both(x, "the moved interceptor is not on the way on both machines", lambda gc: transit(gc, dst)[1] == 2)

    lists = {gc.name: transit(gc, dst)[0] for gc in (h, c)}
    if not lists["host"] == lists["client"] == x.hired + x.moved:
        raise GuardMiss(f"lists {lists}, want the hires {x.hired} then the moved {x.moved} on both")
    x.hours = {gc.name: [(t["type"], t["hours"]) for t in geo_base(gc, dst)["transfers"]] for gc in (h, c)}


def run_clock(x, arrived, seconds):
    """Both clocks at one hour per tick until arrived() holds, closing every window. Then the slowest step."""
    end = time.time() + seconds
    while not (done := arrived()) and time.time() < end:
        for gc in (x.host, x.client):
            geo.drain_popups(gc)
            if geo.on_geoscape(gc):
                gc.cmd({"cmd": "geo_set_speed", "idx": HOUR_SPEED})
        time.sleep(0.1)
    for gc in (x.host, x.client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    return done


def arrival(x, soldiers, crafts, seconds):
    """Run until the host has delivered `soldiers` and an interceptor count of `crafts`, then read both machines as soon
    as the client has delivered as many (a repair would hide what it delivered)."""
    h, c, dst = x.host, x.client, x.dst

    def count(gc):
        return len(soldier_ids(gc, dst)), len([1 for t, _ in craft_ids(gc, dst) if t == INT])
    want = lambda: set(soldiers) <= set(soldier_ids(h, dst)) and count(h)[1] >= crafts  # noqa: E731
    if not run_clock(x, want, seconds):
        raise GuardMiss(f"the host did not deliver {soldiers} and {crafts} interceptor(s) in {seconds} s: {view(h, dst)}")
    wait_until(lambda: count(c) == count(h), CLIENT_S)
    return {"client": view(c, dst), "host": view(h, dst)}


# ---- one campaign ------------------------------------------------------------------------------------------------------

def boot(spec, mode, stage, results):
    tag, ports = spec
    name = "separate" if mode == "coop" else "shared"
    rows = [f"{name}_{r}" for r in ("moved", "no_repair", "bought")]

    def verdict(rid, ok, evidence, why):
        results[rid] = ok
        print(f"EVIDENCE {rid}: {json.dumps(evidence, sort_keys=True)}", flush=True)
        print(f"PASS {rid}" if ok else f"FAIL {rid}: {why}", flush=True)

    js = None
    try:
        js = shared_fixture.bring_up(tag, ports, campaign_mode=mode, host_options=NO_REPORT_WINDOW,
                                     client_options=NO_REPORT_WINDOW)
        x = SimpleNamespace(host=js.host, client=js.client)
        geo.slow_clock(x.host, x.client)
        for gc in (x.client, x.host):
            if mode == "coop":
                for player in ("HostPlayer", "ClientPlayer"):
                    gc.ok({"cmd": "set_funds", "player": player, "value": FUNDS})
            else:
                gc.ok({"cmd": "set_funds", "value": FUNDS})
        stage(x)
        order_transfers(x)
        both(x, "checksums differ before the clock runs", lambda gc: checksum(x.host) == checksum(x.client))
        for gc in (x.client, x.host):
            gc.ok({"cmd": "shared_reset_resync_stats"})
        print(f"SETUP {name}: destination {x.dst}, hired {x.hired}, moved {x.moved}, moved interceptor {x.moved_craft}, "
              f"(type, hours) in list order {json.dumps(x.hours)}", flush=True)

        v = arrival(x, x.moved, 1, 60)
        if set(x.hired) & set(v["host"]["soldiers"]):
            raise GuardMiss(f"the hires arrived with the moved soldiers on the host: {v['host']}")
        verdict(rows[0], v["host"] == v["client"], v, "the client delivered other transfers than the host")

        # an open arrival window stops the host's heartbeat, and with it the checksum the client compares
        for gc in (x.host, x.client):
            geo.drain_popups(gc)
        geo.wait_both_ready(x.host, x.client, timeout=20, interval=0.1)
        time.sleep(QUIET_S)
        r = {gc.name: resync(gc) for gc in (x.host, x.client)}
        verdict(rows[1], r["client"]["requests"] == 0, r,
                f"the client asked for {r['client']['requests']} resync(s) after the arrival")

        v = arrival(x, x.hired, 2, 90)
        verdict(rows[2], v["host"] == v["client"] and not v["host"]["soldiersOnTheWay"], v,
                "the client's base differs from the host's after the last arrival")
        if mode == "coop":
            separate_campaign_fixture.assert_same_world(x.host, x.client, "final Separate world")
        else:
            js.finish()
    except Exception as e:  # noqa: BLE001
        print(f"FAIL {name}: {type(e).__name__}: {str(e)[:1500]}", flush=True)
        results[f"{name}_boot"] = False
        for rid in rows:
            results.setdefault(rid, False)
    finally:
        if js is not None:
            js.shutdown()


def main():
    results = {}
    boot(BOOT_SEPARATE, "coop", stage_separate, results)
    boot(BOOT_SHARED, "shared", stage_shared, results)
    bad = [k for k, v in results.items() if not v]
    print(f"SUMMARY: {len(results) - len(bad)}/{len(results)} rows passed" + (f"; failed {bad}" if bad else ""), flush=True)
    sys.exit(0 if results and not bad else 2)


if __name__ == "__main__":
    main()
