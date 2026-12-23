"""Battle events that are lost, too many at once, or hold impossible values, on the second player's machine
(issues #361 and #359).

test_desync_resync's boot (its map seed, units H and H2 of the host, G of the second player). Each row ends with a live
battle on both machines; a row that leaves the battle dead gives the next row a fresh boot. Rows:
  many_events   (#361) the second player's game stands still for STALL_MS (`stall_main`) while the host sends EVENTS
        battle events, more than the 1,023 messages the receive queue used to hold. Afterwards every event is applied:
        no desync, equal hashes. Without the fix the queue throws messages away and the battle freezes at a SEQ GAP.
  lost_event    (#361) one battle event is lost (`battle_ev_drop_next`) in the host's kneel. The second player reports
        it (bucket LOST_BUCKET), the host sends the battle again, both play on with equal hashes. Without the fix the
        second player's battle stands still for good and nobody is told.
  bad_unit      (#359) an event whose `delta` gives G the facing 200, turret facing -3, status 99, movement type 9 and
        seat 7. Each is refused (one log line each), one desync is reported (bucket BAD_BUCKET) and repaired. Without the
        fix they are stored.
  bad_turn      (#359) a `turn` event to facing 99 with turret facing 99: as bad_unit, two values.
  bad_walk      (#359) a `walk_step` event in direction 50: as bad_unit, one value.
  big_explosion (#359) an `explosion` event of power HUGE_POWER: the picture has at most MAX_SPRITES sprites and there is
        no desync (the event changes nothing). Without the fix it has HUGE_POWER / 5 of them. HUGE_POWER stays far below
        the largest number, with which a game without the fix takes more memory than the PC has.
The host's events come from `inject_ev`: a real host never sends such values.

One EVIDENCE line and one PASS / FAIL line per row. One foreground run is the result; exit 0 only when every row passes,
else 2. Arguments: row names to run alone.
Run:  python tools/coop_test/test_battle_event_faults.py [row ...]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_desync_resync as R  # noqa: E402

R.KEY, R.TAG = "49119", "battle_event_faults"
G, H = R.G, R.H
STALL_MS, EVENTS, CATCH_UP_S = 3000, 1500, 20
LOST_BUCKET, BAD_BUCKET, REFUSED = "missingEvent", "badValue", "[coop-apply] refused "
HUGE_POWER, MAX_SPRITES = 2000000, 200


def runs(gc):
    return gc.proc is not None and gc.proc.poll() is None


def unit(gc, uid):
    return R.units(gc).get(uid) or {}


def repaired_row(x, provoke, bucket, refusals):
    """provoke() on the host, then: `refusals` refused values, ONE desync with `bucket`, REPAIRED, equal hashes"""
    h, c = x.host, x.client
    rh0, rc0, nc, t = R.rs(h), R.rs(c), len(R.log(c)), time.time()
    ev = {"provoke": provoke()}
    time.sleep(0.5)
    ev["client runs"] = runs(c)
    ok, rep = R.repaired(x, rh0, rc0, 1, t)
    rc = R.rs(c)
    ev.update(refused=R.since(c, nc, REFUSED), gap=R.since(c, nc, "SEQ GAP"), desyncs=R.delta(rc0, rc, "desyncs"),
              last=rc.get("last"), repaired=ok, repair=rep if not ok else {"wall s": rep.get("repair wall s")})
    hok, hev = R.hash_ok(h, c, "after the repair") if ok else (False, "not reached")
    ev["hash"] = hev
    return (ok and hok and ev["desyncs"] == 1 and (ev["last"] or {}).get("bucket") == bucket
            and len(ev["refused"]) == refusals), ev


def row_many_events(x):
    h, c = x.host, x.client
    rc0, nc = R.rs(c), len(R.log(c))
    s0 = R.es(h).get("lastSeqEmitted")
    c.ok({"cmd": "stall_main", "ms": STALL_MS})
    h.ok({"cmd": "inject_ev", "kind": "spot", "count": EVENTS})
    want, t = s0 + EVENTS, time.time()
    while time.time() - t < CATCH_UP_S and (R.es(c).get("lastSeqApplied") or 0) < want:
        time.sleep(0.25)
    ev = {"host sent": R.es(h).get("lastSeqEmitted") - s0, "client applied": R.es(c).get("lastSeqApplied") - s0,
          "s": round(time.time() - t, 2), "gap": R.since(c, nc, "SEQ GAP"), "desyncs": R.delta(rc0, R.rs(c), "desyncs")}
    hok, ev["hash"] = R.hash_ok(h, c, "after the events") if ev["client applied"] >= EVENTS else (False, "not reached")
    return hok and ev["client applied"] == EVENTS and not ev["gap"] and ev["desyncs"] == 0, ev


def row_lost_event(x):
    def provoke():
        x.client.ok({"cmd": "battle_ev_drop_next", "count": 1})
        s0, k = R.kneel(x, H)
        return {"s0": s0, "kneeled": k["kneeled"], "notes": k["notes"]}
    return repaired_row(x, provoke, LOST_BUCKET, 0)


def row_bad_unit(x):
    bad = {"id": G, "dir": 200, "turretDir": -3, "status": 99, "moveType": 9, "seat": 7}
    return repaired_row(x, lambda: x.host.ok({"cmd": "inject_ev", "kind": "spot", "delta": {"units": [bad]}}).get("ok"),
                        BAD_BUCKET, 5)


def row_bad_turn(x):
    p = {"unit": G, "fromDir": unit(x.host, G).get("dir") or 0, "toDir": 99, "turretFrom": 0, "turretTo": 99,
         "turretOnly": False}
    return repaired_row(x, lambda: x.host.ok({"cmd": "inject_ev", "kind": "turn", "payload": p}).get("ok"), BAD_BUCKET, 2)


def row_bad_walk(x):
    at = dict(zip("xyz", R.pos(unit(x.host, G))))
    p = {"unit": G, "from": at, "to": at, "dir": 50}
    return repaired_row(x, lambda: x.host.ok({"cmd": "inject_ev", "kind": "walk_step", "payload": p}).get("ok"),
                        BAD_BUCKET, 1)


def row_big_explosion(x):
    h, c = x.host, x.client
    rc0, at, t = R.rs(c), R.pos(unit(h, G)), time.time()
    voxel = {"x": at[0] * 16 + 8, "y": at[1] * 16 + 8, "z": at[2] * 24 + 12}
    s = h.ok({"cmd": "inject_ev", "kind": "explosion", "payload": {"centreVoxel": voxel, "power": HUGE_POWER}}).get("seq")
    rec = None
    while rec is None and time.time() - t < 15:
        time.sleep(0.25)
        ring = (c.cmd({"cmd": "event_state"}).get("combatGhost") or {}).get("ring") or []
        rec = next((r for r in ring if r.get("kind") == "explosion"), None)
    ev = {"seq": s, "answer s": round(time.time() - t, 2), "client runs": runs(c),
          "record": rec and {k: rec.get(k) for k in ("seq", "sprites", "spread", "unresolved", "noMap", "cut")},
          "desyncs": R.delta(rc0, R.rs(c), "desyncs")}
    hok, ev["hash"] = R.hash_ok(h, c, "after the explosion")
    return bool(rec) and 0 < rec.get("sprites", 0) <= MAX_SPRITES and runs(c) and hok and ev["desyncs"] == 0, ev


ROWS = (("many_events", row_many_events), ("lost_event", row_lost_event), ("bad_unit", row_bad_unit),
        ("bad_turn", row_bad_turn), ("bad_walk", row_bad_walk), ("big_explosion", row_big_explosion))


def drop(x):
    for gc in (x.client, x.host):
        try:
            if gc is not None:
                gc.kill()
        except Exception as e:
            print(f"kill {gc.name}: {str(e)[:200]}", flush=True)


def main():
    t0, bad, x = time.time(), [], None
    rows = [r for r in ROWS if len(sys.argv) < 2 or r[0] in sys.argv[1:]]
    for name, row in rows:
        t = time.time()
        if x is None:
            x = R.boot()
        try:
            assert not x.err, f"SETUP: {x.err}"
            ok, ev = row(x)
        except Exception as e:
            ok, ev = False, {"error": f"{type(e).__name__}: {str(e)[:500]}", "client runs": x.client and runs(x.client)}
        print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
        print(f"{'PASS' if ok else 'FAIL'} {name} ({time.time() - t:.1f} s)", flush=True)
        if not ok:
            bad.append(name)
            drop(x)
            x = None
    if x is not None:
        drop(x)
    print(f"\nbattle_event_faults: {len(rows) - len(bad)}/{len(rows)} rows passed (fail={bad}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if rows and not bad else 2


if __name__ == "__main__":
    sys.exit(main())
