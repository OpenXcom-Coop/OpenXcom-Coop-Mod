"""In a SEPARATE campaign a soldier that the battle debriefing recovers from a rescued civilian belongs, on the host,
to the player whose base it is sent to, from the moment it is made. Both machines agree on whose it is (also after the
client re-binds its own copy), and that player can change its armor.

Without the fix the host's world keeps every recovered civilian soldier unowned (owner 999: no player's soldier list
shows it). The client binds unowned soldiers at a base to the base owner's seat on its own copy only, at a world load
and at every command result the host sends it, so after the next command the client lists the soldiers as its own while
the host still has them unowned, and the host refuses the client's armor change on one ("not your soldier").

Mod Coop_CivilianRecruit_Test (both stock civilian units recover as an STR_SOLDIER recruit). One SEPARATE boot (lobby
47774): the client's Skyranger flies from ClientBase to a fresh terror site (separate_campaign_fixture.fly_to_new_site),
the client confirms the landing, both machines reach the battle (the battle belongs to ClientPlayer), autoEnd on, the
host's kill_unit_real {faction: 1} kills the hostiles, the host's DebriefingState (its NextTurnState closed), then the
client's display-only debriefing adopts the host's world. The recovered soldiers are the soldiers the host's world
holds after the debriefing that it did not hold before (each in a 24 h transfer to ClientBase); their count must equal
the debriefing's CIVILIANS SAVED row and be at least 1. SEAT = the client's localSeat (ClientBase's owner).
  recovered_soldier_owned    each recovered soldier's owner is SEAT on the host, and the client's copy has the same
                             owner. Without the fix: 999 on both.
  owner_agrees_after_command both debriefing OKs, the clock skips 26 h (the transfers land at ClientBase); the client
                             puts one STR_RIFLE on its Skyranger (craft_equip, a command the host answers) and the
                             client's craft shows it within W; each recovered soldier's owner is then SEAT on both.
                             Without the fix: host 999, client SEAT.
  client_changes_armor       STR_PERSONAL_ARMOR 4 to ClientBase on both (client first); the client's armor screen picks
                             STR_PERSONAL_ARMOR_UC for a recovered soldier (soldier_armor, the real SoldierArmorState
                             path). Within W the host's and the client's copy wear it and the client's failCount stays.
                             Without the fix the host refuses it "not your soldier".
W = 10 s at 0.2 s polls. EVIDENCE line per row, then PASS / FAIL; a failed row prints one CAPTURE line. A boot miss
fails every row "boot". ONE run; exit 0 iff every row passes, else 2.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import separate_campaign_fixture as fixture  # noqa: E402
import test_battle_end_campaign as camp  # noqa: E402
import test_separate_battle_owner as sbo  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_CivilianRecruit_Test")
TAG, PORTS = "separate_recovered_civilian_owner", (0, 0, 47774)
CB, CLIENT_PLAYER, SAVED_ROW = "ClientBase", "ClientPlayer", "CIVILIANS SAVED"
RIFLE, ITEM, ARMOR = "STR_RIFLE", "STR_PERSONAL_ARMOR", "STR_PERSONAL_ARMOR_UC"
SCAN = 40          # soldier ids probed past the highest id the host held before the battle
DEBRIEF_S = 60     # the host's DebriefingState after the kill
W, POLL = 10.0, 0.2
ORDER = ["recovered_soldier_owned", "owner_agrees_after_command", "client_changes_armor"]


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


def craft_rifles(gc, craft_id):
    crafts = q(gc, {"cmd": "base_report", "base": CB}).get("crafts") or []
    return next(((c.get("items") or {}).get(RIFLE, 0) for c in crafts if c.get("id") == craft_id), None)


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
    r.ev.update({"seat": x.seat, "owners host / client": o,
                 "where host": {i: (record(x.host, i) or (None,))[0] for i in x.recovered}})
    for i, (h, c) in o.items():
        r.cell(f"soldier {i}: the host's owner is not the seat of {CB}'s owner", h == x.seat, f"host owner {h}")
        r.cell(f"soldier {i}: the client's owner differs from the host's", c == h, f"host {h}, client {c}")


def row_owner_agrees_after_command(x, r):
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
    r0 = craft_rifles(x.host, x.craft)
    eq = q(x.client, {"cmd": "craft_equip", "base": CB, "craft_id": x.craft, "item": RIFLE, "count": 1})
    shown, s = wait_until(lambda: r0 is not None and craft_rifles(x.host, x.craft) == r0 + 1
                          and craft_rifles(x.client, x.craft) == r0 + 1)
    o = owners(x)
    r.ev.update({"craft_equip": eq, "rifles before / host / client": [r0, craft_rifles(x.host, x.craft),
                                                                      craft_rifles(x.client, x.craft)],
                 "shown s": s, "owners host / client": o})
    if not r.cell("guard: the client's command reached both machines within W", eq.get("moved") and shown, r.ev):
        return
    x.commanded = True
    for i, (h, c) in o.items():
        r.cell(f"soldier {i}: the two machines disagree on its owner after the client's command", c == h,
               f"host {h}, client {c}")
        r.cell(f"soldier {i}: the host's owner is not the seat of {CB}'s owner", h == x.seat, f"host owner {h}")


def row_client_changes_armor(x, r):
    if not r.cell("guard: the soldiers stand at the base (owner_agrees_after_command)", x.commanded, x.commanded):
        return
    o = owners(x)
    mine = [i for i in x.recovered if o[i][1] == x.seat]
    r.ev["recovered the client lists as its own"] = mine
    if not r.cell("guard: the client lists a recovered soldier as its own", mine, o):
        return
    gave = [q(gc, {"cmd": "give_items", "item": ITEM, "count": 4, "base": CB}) for gc in (x.client, x.host)]
    sid = mine[0]
    f0 = q(x.client, {"cmd": "shared_stats"}).get("failCount")
    rep = q(x.client, {"cmd": "soldier_armor", "soldier_id": sid, "armor": ARMOR, "base": CB})
    worn, s = wait_until(lambda: (record(x.host, sid) or (None, None, None))[2] == ARMOR
                         and (record(x.client, sid) or (None, None, None))[2] == ARMOR)
    st = q(x.client, {"cmd": "shared_stats"})
    ah, ac = (record(x.host, sid) or (None, None, None))[2], (record(x.client, sid) or (None, None, None))[2]
    r.ev.update({"give_items client / host": gave, "soldier": sid, "soldier_armor": rep, "wait s": s,
                 "armor host / client": [ah, ac], "client failCount": [f0, st.get("failCount")],
                 "client lastFail": st.get("lastFail")})
    if not r.cell("non-vacuity: the client's armor screen sent the change", rep.get("moved") is True, rep):
        return
    r.cell("the host refused or ignored the client's armor change on its own recovered soldier", worn,
           f"host {ah}, client {ac}, lastFail {st.get('lastFail')!r}")
    r.cell("the client's failCount grew", st.get("failCount") == f0, [f0, st.get("failCount")])


def setup(js):
    """The client's battle, the host's debriefing, the client's adoption; returns the fixture object."""
    x = type("X", (), {})()
    x.host, x.client, x.commanded = js.host, js.client, False
    h, c = x.host, x.client
    x.seat = q(c, {"cmd": "get_coop"}).get("localSeat")
    owner = next((b.get("ownerPlayerName") for b in fixture.geo(h)["bases"] if b["name"] == CB), None)
    if x.seat is None or owner != CLIENT_PLAYER:
        raise RuntimeError(f"fixture: client localSeat {x.seat}, {CB} owner {owner!r} (want {CLIENT_PLAYER!r})")
    before = base_ids(h)
    top = max(before)
    while record(h, top + 1):       # soldiers of silent players, whom base_ids does not list
        top += 1
    geo.slow_clock(h, c)
    x.craft = fixture.fly_to_new_site(h, c, c)["id"]
    sbo._enter_battle(h, c, c)
    sbo._to_tactical(h, c, TAG)
    bo = [session.battle_state(gc).get("battleOwnerPlayerName") for gc in (h, c)]
    ae = h.cmd({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    x.ctx = {"loadGamePushes0": camp.log_count(c, camp.LOADGAME_PUSH)}
    k = h.cmd({"cmd": "battle_action", "action": "kill_unit_real", "faction": 1})
    if bo != [CLIENT_PLAYER] * 2 or ae.get("value") is not True or not k.get("ok") or not k.get("killed"):
        raise RuntimeError(f"fixture: battle owner host / client {bo}, autoEnd {ae}, kill {k}")
    t0 = time.time()
    while time.time() - t0 < DEBRIEF_S and "DebriefingState" not in camp.stack(h):
        if camp.top(h) == "NextTurnState":
            h.cmd({"cmd": "dismiss_popup"})
        time.sleep(0.1)
    hdeb = h.cmd({"cmd": "debrief_state"})
    shown, _ = camp.wait_until(lambda: camp.top(c) == "DebriefingState", camp.CLIENT_DEBRIEF_S)
    adopted, _ = camp.wait_until(lambda: camp.record(c).get("worldAdopted", 0) >= 1, camp.ADOPT_S)
    if hdeb.get("displayOnly") is not False or not shown or not adopted:
        raise RuntimeError(f"fixture: host debrief {hdeb.get('shown')}/{hdeb.get('displayOnly')}, client debrief "
                           f"{shown}, adopted {adopted}, host stack {camp.stack(h)}, client stack {camp.stack(c)}")
    saved = next((rw.get("qty") for rw in hdeb.get("rows") or [] if rw.get("item") == SAVED_ROW), None)
    x.recovered = [i for i in range(top + 1, top + 1 + SCAN) if record(h, i)]
    if not (saved and len(x.recovered) == saved):
        raise RuntimeError(f"fixture: {SAVED_ROW} {saved}, recovered soldiers on the host {x.recovered} "
                           f"(want as many as saved, at least 1); debriefing rows {hdeb.get('rows')}")
    return x


def main():
    t0, results, walls = time.time(), {}, {}
    js = None
    try:
        try:
            js = fixture.bring_up(TAG, PORTS, mods=(MOD,))
            x = setup(js)
            print(f"[{TAG}] recovered soldiers {x.recovered}, seat {x.seat}, setup {time.time() - t0:.1f}s",
                  flush=True)
        except Exception as e:
            print(f"CAPTURE boot (boot miss): {json.dumps({'error': short(e, 1500)})}", flush=True)
            for rid in ORDER:
                results[rid] = False
                print(f"EVIDENCE {rid}: {json.dumps({'boot': 'miss'})}\nFAIL {rid}: boot", flush=True)
            return 2
        for rid, fn in (("recovered_soldier_owned", row_recovered_soldier_owned),
                        ("owner_agrees_after_command", row_owner_agrees_after_command),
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
    print(f"\ntest_separate_recovered_civilian_owner: {len(ORDER) - len(failed)}/{len(ORDER)} passed "
          f"(fail={failed}) walls {json.dumps(walls)} in {time.time() - t0:.1f}s", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
