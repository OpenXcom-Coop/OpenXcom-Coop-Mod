"""Single-world campaigns: the host's craft and base defense upkeep takes items from the base stores, and the client's
copy of the stores follows, so the world checksum stays equal and the client never asks for a resync.

Only the host runs the clock's upkeep steps. Each step below takes items from the base stores on the host:
  rearm            a craft weapon rearming at its base takes clip items every hour (an interceptor's Stingray missiles)
  refuel           a craft whose fuel is an item takes one every half hour (an Avenger's Elerium-115)
  defense          a base defense with an ammo item rearms from the stores every hour (test mod Coop_DefenseAmmo_Test)
  separate_rearm   Separate campaign: the rearm row at the client's own base (the host runs the upkeep of every base)
Without the fix the client keeps the old count, its world checksum (chkItems, chkStores) disagrees with the host's, and
after its 3 s debounce it asks the host to stream the whole world again: the "resync requested by the replica" a player's
desync report showed right after an interceptor came home to rearm.

Every row: both world checksums equal at the start, resync stats reset on both, the row's writer staged (stores and new
crafts on BOTH machines, a craft's state on the host, which sends it to the client), the clock runs at the 5-minute step until the host's stores change, then the clock drops to the 5-second
step. Cells: stores (the client's stores equal the host's within 2 s of the host's change) and requests (the client asked
for no resync in the next 5 s, while heartbeats keep flowing). "guard:" lines stop a row whose staging did not take. The
client's own checksum mismatch log lines are printed as CAPTURE evidence. EVIDENCE then PASS / FAIL per row; ONE run;
exit 0 only if all rows pass, else 2.

Run:  python tools/coop_test/test_shared_craft_upkeep_stores.py
"""

import json
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import shared_fixture  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_DefenseAmmo_Test")
BOOT_SHARED = ("jupkeep", (49341, 49342, 47318))
BOOT_SEPARATE = ("jupkeep_sep", (49343, 49344, 47319))
HOST_BASE, CLIENT_BASE = "HostBase", "ClientBase"
INT, AV, FAC = "STR_INTERCEPTOR", "STR_AVENGER", "STR_DEFENSEAMMOTEST_DEFENSE"
MISSILES, ELERIUM = "STR_STINGRAY_MISSILES", "STR_ELERIUM_115"
CELL = (0, 3)                 # beside the radar: free and connected in the Shared fixture base (test_shared_toggles cell A)
STOCK = 20                    # extra of each upkeep item put in the stores of both machines at the start
STEP_MIN, MAX_MIN = 10, 120   # game minutes per clock step, and the most a row runs before its host change
STAGE_S = 10.0                # the client has the state a craft was put in on the host (the host sends it every 100 ms)
STORES_S, QUIET_S = 2.0, 5.0  # client stores bound after the host change; quiet window (> the 3 s resync debounce)


class GuardMiss(Exception):
    """A row's staging did not take: the row ends after its guard line."""


def pick(d, *keys): return {k: d.get(k) for k in keys}  # noqa: E704
def chk(gc): return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}  # noqa: E704
def rs(gc): return pick(gc.ok({"cmd": "shared_resync_stats"}), "mismatches", "requests", "pending", "gaveUp")  # noqa: E704
def geo_base(gc, name): return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == name)  # noqa: E704
def stores(gc, name): return dict(sorted(geo_base(gc, name)["items"].items()))  # noqa: E704
def probe(gc, name): return next(b for b in gc.ok({"cmd": "toggle_probe"})["bases"] if b["name"] == name)  # noqa: E704
def craft(gc, name, ctype, cid): return next((c for c in probe(gc, name)["crafts"] if (c["type"], c["id"]) == (ctype, cid)), {})  # noqa: E704


def wait_until(pred, timeout, interval=0.1):
    t0 = time.time()
    while not (last := pred()) and time.time() - t0 < timeout:
        time.sleep(interval)
    return bool(last), last


def mismatch_lines(gc, cursor):
    """the client's own world checksum mismatch and resync request lines written since `cursor`."""
    try:
        with open(geo._log_path(gc), "rb") as f:
            f.seek(cursor)
            text = f.read().decode("utf-8", "replace")
    except OSError:
        return []
    return [ln.strip() for ln in text.splitlines() if "world checksum mismatch" in ln or "requesting a world resync" in ln]


def run_row(x, rid, stage, unstage, results):
    """One upkeep writer at base x.base: stage it on both machines, run the clock until the host's stores there change,
    then read the client."""
    h, c, base = x.host, x.client, x.base
    ev, fails = {"base": base}, []
    t0 = time.time()
    try:
        geo.slow_clock(h, c)
        ok, _ = wait_until(lambda: chk(h) == chk(c), 30.0, 0.25)
        if not ok:
            raise GuardMiss(f"checksums differ before the row: host {chk(h)} client {chk(c)}")
        for gc in (c, h):
            gc.ok({"cmd": "shared_reset_resync_stats"})
        ev["stage"] = stage(x)
        s0 = {gc.name: stores(gc, base) for gc in (h, c)}
        if s0["host"] != s0["client"]:
            raise GuardMiss(f"stores differ after staging: {s0}")
        cursor = geo._log_cursor(c)
        ran, changed = 0, None
        while ran < MAX_MIN:
            geo.skip_ingame_time(h, c, STEP_MIN, speed_idx=2, settle_speed=0, real_timeout=30)
            ran += STEP_MIN
            now = stores(h, base)
            if now != s0["host"]:
                changed = now
                break
        ev["gameMinutesRun"] = ran
        if changed is None:
            raise GuardMiss(f"the host's stores did not change in {MAX_MIN} game minutes: {s0['host']}")
        delta = {k: changed.get(k, 0) - s0["host"].get(k, 0) for k in set(changed) | set(s0["host"])
                 if changed.get(k, 0) != s0["host"].get(k, 0)}
        ev["hostDelta"] = delta
        t_change = time.time()
        same, _ = wait_until(lambda: stores(c, base) == stores(h, base), STORES_S, 0.1)
        hs, cs = stores(h, base), stores(c, base)
        ev["stores"] = {"host": {k: hs.get(k, 0) for k in delta}, "client": {k: cs.get(k, 0) for k in delta},
                        "s": round(time.time() - t_change, 2)}
        if not same:
            fails.append(f"stores: client {ev['stores']['client']} vs host {ev['stores']['host']} "
                         f"{STORES_S:.0f} s after the host's upkeep took {delta}")
        time.sleep(QUIET_S)
        r = ev["resync"] = {gc.name: rs(gc) for gc in (h, c)}
        if r["client"]["requests"] != 0:
            fails.append(f"requests: the client asked for {r['client']['requests']} resync(s) "
                         f"(mismatches {r['client']['mismatches']}) after the host's upkeep")
        ev["chk"] = {gc.name: chk(gc) for gc in (h, c)}
        cap = mismatch_lines(c, cursor)
        if cap:
            print(f"CAPTURE {rid}: client log since staging:", flush=True)
            for ln in cap:
                print(f"  {ln}", flush=True)
    except GuardMiss as e:
        fails.append(f"guard: {e}")
    finally:
        try:
            ev["unstage"] = unstage(x)
            # a resync the row caused (no fix) must not leave the next row cooling down
            for gc in (c, h):
                gc.ok({"cmd": "shared_reset_resync_stats"})
        except Exception as e:  # noqa: BLE001
            fails.append(f"unstage: {type(e).__name__}: {e}")
    ev["wallS"] = round(time.time() - t0, 1)
    print(f"EVIDENCE {rid}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    results[rid] = not fails
    print(f"PASS {rid}" if not fails else f"FAIL {rid}: " + " | ".join(fails), flush=True)


def give_stock(x, items):
    """each upkeep item in stock at x.base on both machines (client first), so every writer has something to take."""
    give = {gc.name: {it: pick(gc.ok({"cmd": "give_items", "base": x.base, "item": it, "count": STOCK}), "stored")
                      for it in items} for gc in (x.client, x.host)}
    print(f"SETUP {x.tag}: give_items at {x.base} {json.dumps(give, sort_keys=True)}", flush=True)


def stage_craft(x, ctype, cid, want, **fields):
    """Puts a craft at x.base in the state its row starts from and returns each machine's view of it. Only the host is
    forced: its position snapshot carries the state to the client. Forcing the client too would race the snapshot the host
    made just before, which puts the old state back on the client until the next one, up to 100 ms later."""
    fo = pick(x.host.cmd({"cmd": "craft_force", "base": x.base, "craft_type": ctype, "craft_id": cid, "checkup": True,
                          **fields}), "ok", "status", "error")
    read = lambda: {gc.name: craft(gc, x.base, ctype, cid) for gc in (x.host, x.client)}  # noqa: E731
    ok, _ = wait_until(lambda: all(v.get("status") == want for v in read().values()), STAGE_S, 0.02)
    st = read()
    if not ok:
        raise GuardMiss(f"{ctype} {cid} not {want} on both within {STAGE_S:.0f} s: "
                        f"{ {n: v.get('status') for n, v in st.items()} }; force on the host {fo}")
    return st


# ---- rearm: an interceptor's weapons empty, at its base -------------------------------------------------------------

def stage_rearm(x):
    ints = [cr for cr in probe(x.host, x.base)["crafts"] if cr["type"] == INT]
    if not ints:
        raise GuardMiss(f"no interceptor at {x.base}: {probe(x.host, x.base)['crafts']}")
    x.cid = ints[0]["id"]
    st = stage_craft(x, INT, x.cid, "STR_REARMING", ammo=0)
    return {"craft": x.cid, "weapons": st["host"]["weapons"]}


def unstage_rearm(x):
    if getattr(x, "cid", None) is None:
        return None
    return {gc.name: pick(gc.cmd({"cmd": "craft_force", "base": x.base, "craft_type": INT, "craft_id": x.cid,
                                  "ammo": 9999, "checkup": True}), "ok", "status") for gc in (x.client, x.host)}


# ---- refuel: an Avenger low on fuel, which refuels from Elerium-115 ---------------------------------------------------

def stage_refuel(x):
    sc = {gc.name: gc.cmd({"cmd": "spawn_craft", "base": x.base, "type": AV, "weapon": "STR_STINGRAY"})
          for gc in (x.host, x.client)}
    if not (sc["host"].get("craft_id") is not None and sc["host"].get("craft_id") == sc["client"].get("craft_id")):
        raise GuardMiss(f"Avenger ids differ: {sc}")
    x.aid = sc["host"]["craft_id"]
    x.fuel_max = next(cr["fuel"] for cr in geo_base(x.host, x.base)["crafts"] if (cr["type"], cr["id"]) == (AV, x.aid))
    stage_craft(x, AV, x.aid, "STR_REFUELLING", fuel=5)
    return {"craft": x.aid, "fuelMax": x.fuel_max}


def unstage_refuel(x):
    if getattr(x, "aid", None) is None:
        return None
    # exactly fuelMax: more would hand the overflow back to the stores as Elerium
    return {gc.name: pick(gc.cmd({"cmd": "craft_force", "base": x.base, "craft_type": AV, "craft_id": x.aid,
                                  "fuel": x.fuel_max, "checkup": True}), "ok", "status") for gc in (x.client, x.host)}


# ---- defense: a base defense facility with an ammo item, built empty ---------------------------------------------------

def fac_index(gc, name):
    return next((i for i, f in enumerate(probe(gc, name)["facilities"]) if f["type"] == FAC and (f["x"], f["y"]) == CELL),
                None)


def stage_defense(x):
    h, c, base = x.host, x.client, x.base
    fb = pick(h.cmd({"cmd": "fac_build", "facility": FAC, "x": CELL[0], "y": CELL[1]}), "ok", "error")
    ok, _ = wait_until(lambda: fac_index(h, base) is not None and fac_index(c, base) is not None, 15.0, 0.1)
    ix = {gc.name: fac_index(gc, base) for gc in (h, c)}
    if not ok or ix["host"] != ix["client"]:
        raise GuardMiss(f"defense not listed at the same index on both: fac_build {fb}, indices {ix}")
    bi = [b["name"] for b in h.ok({"cmd": "geo_state"})["bases"]].index(base)
    bt = {gc.name: pick(gc.cmd({"cmd": "set_facility_build_time", "baseId": bi, "index": ix["host"], "time": 0}),
                        "ok", "buildTime") for gc in (c, h)}
    built = lambda: all(probe(gc, base)["facilities"][ix["host"]]["buildTime"] == 0 for gc in (h, c))  # noqa: E731
    if not wait_until(built, 3.0, 0.1)[0]:
        raise GuardMiss(f"defense not built on both: {bt}")
    return {"fac_build": fb, "index": ix["host"], "buildTime0": bt}


def unstage_defense(x):
    return None  # the last Shared row: the defense stays


def boot(spec, campaign_mode, mods, base, items, rows, results):
    tag, ports = spec
    try:
        js = shared_fixture.bring_up(tag, ports, mods=mods, campaign_mode=campaign_mode)
    except Exception as e:  # noqa: BLE001
        for rid, _s, _u in rows:
            results[rid] = False
            print(f"EVIDENCE {rid}: {json.dumps({'boot': tag, 'error': str(e)[:800]})}\nFAIL {rid}: boot", flush=True)
        return
    try:
        x = SimpleNamespace(host=js.host, client=js.client, tag=tag, base=base)
        give_stock(x, items)
        for rid, stage, unstage in rows:
            run_row(x, rid, stage, unstage, results)
    finally:
        js.shutdown()


def main():
    results = {}
    boot(BOOT_SHARED, "shared", (MOD,), HOST_BASE, (MISSILES, ELERIUM),
         [("rearm", stage_rearm, unstage_rearm), ("refuel", stage_refuel, unstage_refuel),
          ("defense", stage_defense, unstage_defense)], results)
    boot(BOOT_SEPARATE, "coop", (), CLIENT_BASE, (MISSILES,),
         [("separate_rearm", stage_rearm, unstage_rearm)], results)
    bad = [k for k, v in results.items() if not v]
    print(f"SUMMARY: {len(results) - len(bad)}/{len(results)} rows passed" + (f"; failed {bad}" if bad else ""), flush=True)
    sys.exit(0 if results and not bad else 2)


if __name__ == "__main__":
    main()
