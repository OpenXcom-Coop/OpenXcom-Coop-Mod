"""Single-world campaigns: after the host rearms a craft at its base, the client's copy of that craft follows the host's:
each weapon's ammo and rearming flag, and the craft's status.

Only the host runs the clock's hourly rearm (Craft::rearm). Each hour it loads the first weapon that is rearming from the
clip items in the base stores, and turns the weapon's rearming flag off once it is full. The client's world copy never
runs that step, so it can only show what the host sends it. The client's stores already follow the rearm
(test_shared_craft_upkeep_stores).

Every row: one interceptor (a Stingray and a cannon) at the row's base, both weapons set to 5 rounds on the host (a
checkup then puts the craft in STR_REARMING), which sends that state to the client, Stingray missiles and cannon rounds in that base's stores
on both, both world checksums equal. Cells:
  first     the clock runs at the 10-minute step until the host's weapons change. The first hourly rearm fills the
            Stingray (6 rounds, rearming off). The client's weapons and status equal the host's within 2 s.
  done      the clock runs at the 30-minute step until the host's craft leaves STR_REARMING (the cannon fills two hours
            later). The client's weapons and status equal the host's within 2 s.
  dismount  the client takes the Stingray off the craft (the real CraftWeaponsState path, sent to the host). Both machines
            put the launcher and its loaded missiles back in the stores, each from its own copy of the weapon. The
            client's stores equal the host's within 2 s, and the client asks for no resync in the next 5 s.
Rows: shared (Shared campaign, HostBase) and separate (Separate campaign, the client's own base ClientBase).
"guard:" lines stop a row whose staging did not take. The client's own checksum mismatch log lines are printed as
CAPTURE evidence. EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if every row passes, else 2.

Run:  python tools/coop_test/test_shared_craft_weapon_ammo.py
"""

import json
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import shared_fixture  # noqa: E402

BOOT_SHARED = ("jcwammo", (49467, 49468, 47407))
BOOT_SEPARATE = ("jcwammo_sep", (49469, 49470, 47408))
HOST_BASE, CLIENT_BASE = "HostBase", "ClientBase"
INT = "STR_INTERCEPTOR"
WEAPONS = ("STR_STINGRAY", "STR_CANNON_UC")         # the starting interceptor's weapons, slot order
CLIPS = ("STR_STINGRAY_MISSILES", "STR_CANNON_ROUNDS_X50")
LAUNCHER = "STR_STINGRAY_LAUNCHER"
AMMO0 = 5                     # rounds in each weapon at the start: one hourly rearm fills the Stingray (6), not the cannon
STOCK = 20                    # extra of each clip item put in the stores of both machines at the start
STEP_FIRST, MAX_FIRST = 10, 120   # game minutes per clock step, and the most the first cell runs
STEP_DONE, MAX_DONE = 30, 360
STAGE_S = 10.0                # the client has the state the craft was put in on the host
SYNC_S, QUIET_S = 2.0, 5.0    # client bound after a host change; quiet window (> the 3 s resync debounce)


class GuardMiss(Exception):
    """A row's staging did not take: the row ends after its guard line."""


def pick(d, *keys): return {k: d.get(k) for k in keys}  # noqa: E704
def chk(gc): return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}  # noqa: E704
def rs(gc): return pick(gc.ok({"cmd": "shared_resync_stats"}), "mismatches", "requests", "pending", "gaveUp")  # noqa: E704
def geo_base(gc, name): return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == name)  # noqa: E704
def stores(gc, name): return dict(sorted(geo_base(gc, name)["items"].items()))  # noqa: E704
def probe(gc, name): return next(b for b in gc.ok({"cmd": "toggle_probe"})["bases"] if b["name"] == name)  # noqa: E704


def view(gc, base, cid):
    """the interceptor's status and its weapons as [type, ammo, rearming] in slot order, on one machine."""
    c = next((c for c in probe(gc, base)["crafts"] if (c["type"], c["id"]) == (INT, cid)), {})
    return {"status": c.get("status"), "weapons": [[w["type"], w["ammo"], w["rearming"]] for w in c.get("weapons", [])]}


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


def run_clock(x, step, most, changed):
    """steps the clock until changed(host view) or `most` game minutes; returns the game minutes run, or None."""
    ran = 0
    while ran < most:
        geo.skip_ingame_time(x.host, x.client, step, speed_idx=2, settle_speed=0, real_timeout=30)
        ran += step
        if changed(view(x.host, x.base, x.cid)):
            return ran
    return None


def follow(x, ev, cell, fails):
    """the client's view of the craft equals the host's within SYNC_S; records both machines' values."""
    t0 = time.time()
    same, _ = wait_until(lambda: view(x.client, x.base, x.cid) == view(x.host, x.base, x.cid), SYNC_S)
    vh, vc = view(x.host, x.base, x.cid), view(x.client, x.base, x.cid)
    ev[cell] = {"host": vh, "client": vc, "s": round(time.time() - t0, 2)}
    if not same:
        fails.append(f"{cell}: client {vc} vs host {vh} {SYNC_S:.0f} s after the host's rearm")


def stage(x):
    h, c, base = x.host, x.client, x.base
    give = {gc.name: {it: pick(gc.ok({"cmd": "give_items", "base": base, "item": it, "count": STOCK}), "stored")
                      for it in CLIPS} for gc in (c, h)}
    ints = [cr for cr in probe(h, base)["crafts"] if cr["type"] == INT
            and [w["type"] for w in cr["weapons"]] == list(WEAPONS)]
    if not ints:
        raise GuardMiss(f"no interceptor armed with {WEAPONS} at {base}: {probe(h, base)['crafts']}")
    x.cid = ints[0]["id"]
    # Only the host is forced: a snapshot it made just before would put the old state back on a client forced as well.
    fo = pick(h.cmd({"cmd": "craft_force", "base": base, "craft_type": INT, "craft_id": x.cid,
                     "ammo": AMMO0, "checkup": True}), "ok", "status", "error")
    wait_until(lambda: view(c, base, x.cid) == view(h, base, x.cid), STAGE_S, 0.02)
    v0 = {gc.name: view(gc, base, x.cid) for gc in (h, c)}
    if v0["host"] != v0["client"] or v0["host"]["status"] != "STR_REARMING":
        raise GuardMiss(f"interceptor {x.cid} not REARMING with equal weapons on both: {v0}; force on the host {fo}")
    return {"give": give, "craft": x.cid, "start": v0["host"]}


def run_row(x, rid, results):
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
        cursor = geo._log_cursor(c)
        start = ev["stage"]["start"]

        ran = run_clock(x, STEP_FIRST, MAX_FIRST, lambda v: v["weapons"] != start["weapons"])
        if ran is None:
            raise GuardMiss(f"the host's weapons did not change in {MAX_FIRST} game minutes: {start}")
        ev["firstMinutes"] = ran
        follow(x, ev, "first", fails)

        ran = run_clock(x, STEP_DONE, MAX_DONE, lambda v: v["status"] != "STR_REARMING")
        if ran is None:
            raise GuardMiss(f"the host's craft still REARMING after {MAX_DONE} more game minutes: "
                            f"{view(h, base, x.cid)}")
        ev["doneMinutes"] = ran
        follow(x, ev, "done", fails)

        # dismount: each machine refunds the missiles its own copy of the Stingray holds
        for gc in (c, h):
            gc.ok({"cmd": "shared_reset_resync_stats"})
        s0 = {gc.name: stores(gc, base) for gc in (h, c)}
        dm = pick(c.cmd({"cmd": "craft_rearm", "weapon": "", "slot": 0, "base": base, "craft_id": x.cid,
                         "craft_type": INT}), "ok", "moved", "error")
        moved, _ = wait_until(lambda: stores(h, base) != s0["host"], 5.0)
        if not moved:
            raise GuardMiss(f"the host's stores did not change after the client's dismount {dm}")
        t_change = time.time()
        same, _ = wait_until(lambda: stores(c, base) == stores(h, base), SYNC_S)
        keys = (CLIPS[0], LAUNCHER)
        hs, cs = stores(h, base), stores(c, base)
        ev["dismount"] = {"cmd": dm, "before": {n: {k: s0[n].get(k, 0) for k in keys} for n in s0},
                          "host": {k: hs.get(k, 0) for k in keys}, "client": {k: cs.get(k, 0) for k in keys},
                          "s": round(time.time() - t_change, 2)}
        if not same:
            fails.append(f"dismount stores: client {ev['dismount']['client']} vs host {ev['dismount']['host']} "
                         f"{SYNC_S:.0f} s after the client took the Stingray off")
        time.sleep(QUIET_S)
        r = ev["resync"] = {gc.name: rs(gc) for gc in (h, c)}
        if r["client"]["requests"] != 0:
            fails.append(f"dismount requests: the client asked for {r['client']['requests']} resync(s) "
                         f"(mismatches {r['client']['mismatches']}) after the dismount")
        ev["chk"] = {gc.name: chk(gc) for gc in (h, c)}
        cap = mismatch_lines(c, cursor)
        if cap:
            print(f"CAPTURE {rid}: client log since staging:", flush=True)
            for ln in cap:
                print(f"  {ln}", flush=True)
    except GuardMiss as e:
        fails.append(f"guard: {e}")
    ev["wallS"] = round(time.time() - t0, 1)
    print(f"EVIDENCE {rid}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    results[rid] = not fails
    print(f"PASS {rid}" if not fails else f"FAIL {rid}: " + " | ".join(fails), flush=True)


def boot(spec, campaign_mode, base, rid, results):
    tag, ports = spec
    try:
        js = shared_fixture.bring_up(tag, ports, campaign_mode=campaign_mode)
    except Exception as e:  # noqa: BLE001
        results[rid] = False
        print(f"EVIDENCE {rid}: {json.dumps({'boot': tag, 'error': str(e)[:800]})}\nFAIL {rid}: boot", flush=True)
        return
    try:
        run_row(SimpleNamespace(host=js.host, client=js.client, tag=tag, base=base), rid, results)
    finally:
        js.shutdown()


def main():
    results = {}
    boot(BOOT_SHARED, "shared", HOST_BASE, "shared", results)
    boot(BOOT_SEPARATE, "coop", CLIENT_BASE, "separate", results)
    bad = [k for k, v in results.items() if not v]
    print(f"SUMMARY: {len(results) - len(bad)}/{len(results)} rows passed" + (f"; failed {bad}" if bad else ""), flush=True)
    sys.exit(0 if results and not bad else 2)


if __name__ == "__main__":
    main()
