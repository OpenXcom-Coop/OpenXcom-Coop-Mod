"""In a SHARED campaign a soldier that the battle debriefing recovers from a rescued civilian belongs to a player on the
host from the moment it is made, both machines agree on whose it is (also after the client re-receives the world), and
the client can change the armor of a recovered soldier its roster lists as its own.

Without the fix the host's world keeps every recovered civilian soldier unowned (owner 999: no player's soldier list
shows it). A world the client loads later (a rejoin or a desync repair) splits unowned soldiers by id parity, so the
client lists the odd-id ones as its own while the host still has them unowned, and the host refuses the client's armor
change on one ("not your soldier").

Mod Coop_CivilianRecruit_Test (both stock civilian units recover as an STR_SOLDIER recruit). One SHARED boot (lobby
47773): test_shared_forced_storage.stage_x() (the SHARED terror battle on test_battle_end_campaign's SEED_S, the 15
hostiles killed, the host's DebriefingState), then the client's display-only debriefing adopts the host's world. The
recovered soldiers are the soldiers the host's world holds after the debriefing that it did not hold before (each in a
24 h transfer to HostBase); their count must equal the debriefing's CIVILIANS SAVED row and be at least 1.
  recovered_soldier_owned  each recovered soldier has a player's seat (0 or 1) as its owner on the host, and the
                           client's copy has the same owner. Without the fix: 999 on both.
  owner_agrees_after_load  both debriefing OKs, the clock skips 26 h (the transfers land at HostBase); the host adds
                           STR_PERSONAL_ARMOR 4 to HostBase on its own world only, the client forces a world restream
                           and adopts it (its stock equals the host's within W); each recovered soldier's owner is then
                           the same on both. Without the fix: host 999, client 0 / 1.
  client_changes_armor     a recovered soldier the client lists as its own: the client's armor screen picks
                           STR_PERSONAL_ARMOR_UC (soldier_armor, the real SoldierArmorState path). Within W the host's
                           and the client's copy wear it and the client's failCount stays. Without the fix the host
                           refuses it "not your soldier".
W = 10 s at 0.2 s polls. EVIDENCE line per row, then PASS / FAIL; a failed row prints one CAPTURE line. A boot miss
fails every row "boot". ONE run; exit 0 iff every row passes, else 2.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import shared_fixture  # noqa: E402
import test_battle_end_campaign as camp  # noqa: E402
import test_shared_forced_storage as fst  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_CivilianRecruit_Test")
TAG, PORTS = "shared_recovered_civilian_owner", (0, 0, 47773)
HB, SAVED_ROW = "HostBase", "CIVILIANS SAVED"
ITEM, ARMOR = "STR_PERSONAL_ARMOR", "STR_PERSONAL_ARMOR_UC"
SEATS = shared_fixture.SEATS
SCAN = 40          # soldier ids probed past the highest id the host held before the battle
W, POLL = 10.0, 0.2
ORDER = ["recovered_soldier_owned", "owner_agrees_after_load", "client_changes_armor"]


def short(e, n=600):
    s = f"{type(e).__name__}: {e}"
    return s if len(s) <= n else s[:n] + "..."


def q(gc, obj):
    try:
        return gc.cmd(obj)
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": short(e, 160)}


def wait_until(pred, timeout=W):
    t0 = time.time()
    while True:
        v = pred()
        if v or time.time() - t0 >= timeout:
            return v, round(time.time() - t0, 2)
        time.sleep(POLL)


def record(gc, sid):
    """(where, owner, armor) of soldier `sid` in gc's world (bases, transfers, dead), or None."""
    recs = q(gc, {"cmd": "soldier_record", "id": sid}).get("records") or []
    return (recs[0].get("where"), recs[0].get("owner"), recs[0].get("armor")) if recs else None


def base_ids(gc):
    ids = []
    for b in q(gc, {"cmd": "get_soldiers"}).get("bases") or []:
        ids += [s.get("id") for s in b.get("soldiers") or []]
    return ids


def stock(gc):
    b = next((b for b in q(gc, {"cmd": "geo_state"}).get("bases") or [] if b.get("name") == HB), {})
    return (b.get("items") or {}).get(ITEM, 0)


class Row:
    def __init__(self, rid, x):
        self.rid, self.x, self.fails, self.ev = rid, x, [], {}

    def cell(self, name, ok, detail=""):
        if not ok:
            self.fails.append(f"{name}: {detail}")
        return bool(ok)

    def report(self, results):
        print(f"EVIDENCE {self.rid}: {json.dumps(self.ev, sort_keys=True, default=str)}", flush=True)
        if self.fails:
            cap = {}
            for gc in (self.x.host, self.x.client):
                cap[f"{gc.name} recovered"] = {i: record(gc, i) for i in self.x.recovered}
                cap[f"{gc.name} shared_stats"] = q(gc, {"cmd": "shared_stats"})
                cap[f"{gc.name} shared_resync_stats"] = q(gc, {"cmd": "shared_resync_stats"})
            print(f"CAPTURE {self.rid}: {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
        results[self.rid] = not self.fails
        print(f"PASS {self.rid}" if not self.fails else f"FAIL {self.rid}: " + " | ".join(self.fails), flush=True)


def owners(x):
    """{id: [host owner, client owner]} of the recovered soldiers."""
    out = {}
    for i in x.recovered:
        h, c = record(x.host, i), record(x.client, i)
        out[i] = [h[1] if h else None, c[1] if c else None]
    return out


def row_recovered_soldier_owned(x, r):
    o = owners(x)
    r.ev["owners host / client"] = o
    r.ev["where host"] = {i: (record(x.host, i) or (None,))[0] for i in x.recovered}
    for i, (h, c) in o.items():
        r.cell(f"soldier {i}: the host's owner is not a player's seat", h in SEATS, f"host owner {h}")
        r.cell(f"soldier {i}: the client's owner differs from the host's", c == h, f"host {h}, client {c}")


def row_owner_agrees_after_load(x, r):
    f = camp.client_ok_clean(x.client, x.ctx, "clientOk") + camp.host_ok_drain(x.host, x.ctx, "hostOk")
    r.ev["oks"] = f
    if not r.cell("guard: both debriefing OKs reach a clean geoscape", not f, f):
        return
    sk = geo.skip_ingame_time(x.host, x.client, 26 * 60)
    geo.settle(x.host, x.client)
    landed, s0 = wait_until(lambda: all((record(gc, i) or (None,))[0] == "base"
                                        for gc in (x.host, x.client) for i in x.recovered))
    r.ev.update({"skip game_minutes": sk.get("game_minutes"), "landed s": s0})
    if not r.cell("guard: every recovered soldier stands at a base on both machines within W", landed,
                  {gc.name: {i: record(gc, i) for i in x.recovered} for gc in (x.host, x.client)}):
        return
    h0 = q(x.host, {"cmd": "shared_resync_stats"}).get("requests")
    gave = q(x.host, {"cmd": "give_items", "item": ITEM, "count": 4, "base": HB})
    sent = q(x.client, {"cmd": "force_resync"})
    adopted, s = wait_until(lambda: stock(x.client) == stock(x.host)
                            and q(x.client, {"cmd": "shared_resync_stats"}).get("pending") is False)
    o = owners(x)
    r.ev.update({"host give_items": gave, "force_resync": sent, "adopted s": s, "stock host / client":
                 [stock(x.host), stock(x.client)], "host requests": [h0, q(x.host, {"cmd": "shared_resync_stats"})
                                                                      .get("requests")], "owners host / client": o})
    if not r.cell("guard: the client adopted the host's world within W", gave.get("ok") and sent.get("sent") is True
                  and adopted, r.ev):
        return
    x.loaded = True
    for i, (h, c) in o.items():
        r.cell(f"soldier {i}: the two machines disagree on its owner after the client's load", c == h,
               f"host {h}, client {c}")


def row_client_changes_armor(x, r):
    seat = q(x.client, {"cmd": "get_coop"}).get("localSeat")
    o = owners(x)
    mine = [i for i in x.recovered if o[i][1] == seat]
    r.ev.update({"client seat": seat, "recovered the client lists as its own": mine})
    if not (r.cell("guard: the client re-loaded the world (owner_agrees_after_load)", x.loaded, x.loaded)
            and r.cell("guard: the client lists a recovered soldier as its own", mine, o)):
        return
    sid = mine[0]
    f0 = q(x.client, {"cmd": "shared_stats"}).get("failCount")
    rep = q(x.client, {"cmd": "soldier_armor", "soldier_id": sid, "armor": ARMOR, "base": HB})
    worn, s = wait_until(lambda: (record(x.host, sid) or (None, None, None))[2] == ARMOR
                         and (record(x.client, sid) or (None, None, None))[2] == ARMOR)
    st = q(x.client, {"cmd": "shared_stats"})
    ah, ac = (record(x.host, sid) or (None, None, None))[2], (record(x.client, sid) or (None, None, None))[2]
    r.ev.update({"soldier": sid, "soldier_armor": rep, "wait s": s, "armor host / client": [ah, ac],
                 "client failCount": [f0, st.get("failCount")], "client lastFail": st.get("lastFail")})
    if not r.cell("non-vacuity: the client's armor screen sent the change", rep.get("moved") is True, rep):
        return
    r.cell("the host refused or ignored the client's armor change on its own recovered soldier", worn,
           f"host {ah}, client {ac}, lastFail {st.get('lastFail')!r}")
    r.cell("the client's failCount grew", st.get("failCount") == f0, [f0, st.get("failCount")])


def setup(js):
    """The battle, the host's debriefing, the client's adoption; returns the fixture object."""
    x = type("X", (), {})()
    x.host, x.client, x.loaded = js.host, js.client, False
    before = base_ids(x.host)
    ctx = {}
    fst.stage_x(js, ctx)
    fst.client_adopted(js, ctx)
    x.ctx = ctx
    rows = (ctx.get("hostDebrief") or {}).get("rows") or []
    saved = next((rw.get("qty") for rw in rows if rw.get("item") == SAVED_ROW), None)
    top = max(before)
    x.recovered = [i for i in range(top + 1, top + 1 + SCAN) if record(x.host, i)]
    if not (saved and len(x.recovered) == saved):
        raise RuntimeError(f"fixture: {SAVED_ROW} {saved}, recovered soldiers on the host {x.recovered} "
                           f"(want as many as saved, at least 1); debriefing rows {rows}")
    return x


def main():
    t0, results, walls = time.time(), {}, {}
    js = None
    try:
        try:
            js = shared_fixture.bring_up(TAG, PORTS, mods=(MOD,))
            x = setup(js)
            print(f"[{TAG}] recovered soldiers {x.recovered}, setup {time.time() - t0:.1f}s", flush=True)
        except Exception as e:
            print(f"CAPTURE boot (boot miss): {json.dumps({'error': short(e, 1500)})}", flush=True)
            for rid in ORDER:
                results[rid] = False
                print(f"EVIDENCE {rid}: {json.dumps({'boot': 'miss'})}\nFAIL {rid}: boot", flush=True)
            return 2
        for rid, fn in (("recovered_soldier_owned", row_recovered_soldier_owned),
                        ("owner_agrees_after_load", row_owner_agrees_after_load),
                        ("client_changes_armor", row_client_changes_armor)):
            r, t1 = Row(rid, x), time.time()
            try:
                fn(x, r)
            except Exception as e:
                r.cell(f"guard: {rid} exception", False, short(e))
            walls[rid] = round(time.time() - t1, 1)
            r.report(results)
    finally:
        if js is not None:
            js.shutdown()
    failed = [rid for rid in ORDER if not results.get(rid)]
    print(f"\ntest_shared_recovered_civilian_owner: {len(ORDER) - len(failed)}/{len(ORDER)} passed (fail={failed}) "
          f"walls {json.dumps(walls)} in {time.time() - t0:.1f}s", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
