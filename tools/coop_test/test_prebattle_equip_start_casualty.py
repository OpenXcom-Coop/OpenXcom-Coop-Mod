"""test_prebattle_equip_start_casualty.py: on the pre-battle equip screen of a battle that starts with an alien already
dead (a crashed UFO's power sources killed it during map generation), every move the HOST makes reaches the second
player at once, and the battle stays in step when the host presses OK (issue #265: the second player's pile kept
showing items the host had already taken, its pick-ups of them were refused, and the host's OK then sent every move at
once and the battle desynced: "synced diverged at action 3: sync").

ONE boot: shared_fixture.bring_up (a new SHARED campaign, both on the geoscape) -> session.bring_up_shared_mixed_battle
(js, OWNERS, to_tactical=False) (the roster's first two soldiers A = squad[0] and B = squad[1], both the host's (seat 0),
flown to a terror site and landed; returns with the host's briefing up) -> both briefings up -> the casualty staging ->
the host's briefing OK, then the client's -> the host's pre-battle equip screen up on A and its equip-open announce.
The staging (both briefings up, client first; staged items only): A stripped, then Y = one item of the first of
Y_TYPES that no item in the battle has, in A's right hand (battle_give) - so Y's ground cell holds Y alone. Then the
casualty: V = the first standing alien on a tile gets health 0
(battle_set_unit_state, absorbed, nothing sent) - the state a crashed UFO's power-source explosion leaves on its crew
(BattlescapeGenerator::explodePowerSources). The host's BattlescapeGame constructor settles it at the host's OK
(checkForCasualties: a hidden-explosion UnitDieBState), as on a crash site; that state stays queued under the equip
screen until the battlescape is shown.

Rows (in this order; each row ONE run):
  host_move_live  the host Ctrl-clicks X, the first item on its first ground page (vanilla's Ctrl-click fits it onto
        A). Pass: X on A on the host, and within LIVE_WAIT_S on the client too. Without the fix: X stays on the
        client's pile (the host's placement waits for a quiet battle that the queued death state never gives).
  host_pass_live  The host Ctrl-clicks Y on A
        (to the ground), presses NEXT to B and Ctrl-clicks Y's ground cell (onto B). Pass: after each click the client
        applies a new host ev within LIVE_WAIT_S with Y where the host has it, and Y on B on both at the end. Without
        the fix: no ev; Y stays on A on the client.
  host_ok_in_step  the host presses OK (ready; the client has nothing to equip, so turn 1 starts), then vanilla's
        "Turn 1" screen is closed on both machines (session.dismiss_battle_start_overlays) and the host's battle goes
        quiet (V's queued death plays, the turn-1 reveal follows it). Pass: every bucket EQUAL after the queues drain,
        desyncSeen false on both. Without the fix: the OK's sync carries every host move
        as one change (Y: owner B only - A -> ground -> B leaves Y's previousOwner as it was), the client's apply
        moves Y straight from A to B and records A as its previousOwner, and the battle desyncs.

Common asserts (each row): hash_now {full:true} every bucket EQUAL after the queues drain; desyncSeen false on both.

Each row prints ONE "EVIDENCE <id>:" line before its conditions are checked, then "PASS <id>" / "FAIL <id>: <message>".
Every wait is bounded. One run is the result; no skip path, no second boot. Exit 0 only when every row passes, 2
otherwise (a bring-up or spine failure is also 2). Run in the foreground to completion.

Run:  python tools/coop_test/test_prebattle_equip_start_casualty.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session
import shared_fixture
from session import battle_state
from test_client_items import strip_both
from test_delta_core import both, diff_buckets, desync_record, short
from test_delta_items import items_by_id
from test_prebattle_equip import (ANSWER_WAIT_S, CLICK_WAIT_S, DRAIN_WAIT_S, GROUND, GROUND_COLS, es, equip, inv_view,
                                  view_brief, wait_until, evidence, finish, drained, click, cell_of, item_view, stack,
                                  in_battle, turn)
from test_prebattle_equip_shared import spine_both_briefings

TAG = "prebattle_equip_start_casualty"   # the two user dirs: s<slot>_<TAG>_host / _client
PORTS = (49578, 49579, 47918)            # (host test label, client test label, the SHARED session port); unused
                                         # elsewhere
OWNERS = {0: 0, 1: 0}                    # both squad soldiers are the host's
FACTION_HOSTILE = 1
STATUS_DEAD = 6
LIVE_WAIT_S = 3.0                        # a host placement reaches the client within a few pump passes
Y_TYPES = ("STR_STUN_ROD", "STR_MEDI_KIT", "STR_MOTION_SCANNER")   # one-handed; none is in a new campaign's stores


def host_busy(gc):
    b = battle_state(gc)
    return {"isBusy": b.get("isBusy"), "pendingStates": b.get("pendingStates")}


def seqs(host, client):
    return [es(host).get("lastSeqEmitted"), es(client).get("lastSeqApplied")]


def host_screen_fails(host, what):
    hv = inv_view(host)
    if not (hv.get("open") and hv.get("top") and hv.get("preBattle")):
        return [f"{what}: no host equip screen (host stack {stack(host)}, inventory_view {view_brief(hv)})"]
    if hv.get("selectedItem") != -1:
        return [f"{what}: the host's cursor holds {hv.get('selectedItem')} (want empty)"]
    return []


def common_fails(host, client, what):
    if not (in_battle(host) and in_battle(client)):
        return [f"{what}: common asserts not run - a machine holds no battle"]
    fails = []
    got, _ = wait_until(lambda: drained(host, client), DRAIN_WAIT_S, 0.1)
    if not got:
        fails.append(f"{what}: the client never caught up (host lastSeqEmitted {es(host).get('lastSeqEmitted')}, "
                     f"client lastSeqApplied {es(client).get('lastSeqApplied')})")
    d = diff_buckets(host, client)
    if d:
        fails.append(f"{what}: hash_now full buckets differ: {d} (want every bucket EQUAL)")
    eh, ec = es(host), es(client)
    if eh.get("desyncSeen") or ec.get("desyncSeen"):
        fails.append(f"{what}: desyncSeen host={eh.get('desyncSeen')} client={ec.get('desyncSeen')} "
                     f"({desync_record(client, ec.get('desyncSeen'))}; want false on both)")
    return fails


def host_ctrl_click(host, client, ctx, rec, slot, x, y, where):
    """One host Ctrl-click; then wait (bounded) for the host's item to land `where(item_view)` and for the client to
    apply a new host ev with the item in the same place. Returns (landed on the host, the client followed)."""
    item = ctx["item"]
    s0 = seqs(host, client)
    rec["click"] = click(host, slot=slot, x=x, y=y, mod="ctrl")
    on_host, dth = wait_until(lambda: where(item_view(items_by_id(host), item)), ANSWER_WAIT_S, 0.05)
    live, dtc = wait_until(lambda: (es(client).get("lastSeqApplied") or 0) > (s0[1] or 0)
                           and item_view(items_by_id(client), item) == item_view(items_by_id(host), item),
                           LIVE_WAIT_S, 0.05)
    rec.update({"onHostWithin": dth if on_host else None, "clientWithin": dtc if live else None,
                "host": item_view(items_by_id(host), item), "client": item_view(items_by_id(client), item),
                "seq": [s0, seqs(host, client)], "latch": es(host).get("invHostDirty"), "hostBusy": host_busy(host)})
    return on_host, live


# ===================== the spine =====================


def spine_units(host, client, ctx):
    """A / B: the squad's units, both seat 0 on both machines."""
    squad = ctx["squad"]
    rec = {}
    for tag, gc in (("host", host), ("client", client)):
        us = {u.get("soldierId"): u for u in battle_state(gc).get("units", []) if u.get("soldierId") in squad}
        rec[tag] = {sid: [u.get("id"), u.get("coop")] for sid, u in us.items()}
    print(f"SPINE squad units: squad={squad} {json.dumps(rec, sort_keys=True, default=str)}", flush=True)
    if rec["host"] != rec["client"] or sorted(v[1] for v in rec["host"].values()) != [0, 0]:
        raise AssertionError(f"spine: squad units {rec} (want both seat 0, equal on both machines)")
    ctx["A"], ctx["B"] = rec["host"][squad[0]][0], rec["host"][squad[1]][0]


def stage_casualty(host, client, ctx, unit):
    """`unit` stripped and given Y; V: the first standing alien on a tile gets health 0 on both machines (client
    first)."""
    have = {it.get("type") for it in items_by_id(host).values()}
    t = next((t for t in Y_TYPES if t not in have), None)
    if t is None:
        raise AssertionError(f"spine: FIXTURE - every one of {Y_TYPES} is already in the battle")
    stripped = strip_both(host, client, unit)
    ctx["Y"] = both(host, client, {"cmd": "battle_give", "unit": unit, "item": t}, ("weaponId", "weaponSlot"))[
        "weaponId"]
    print(f"SPINE Y: unit {unit} stripped of {stripped}, given {t} -> Y {ctx['Y']} "
          f"{item_view(items_by_id(host), ctx['Y'])}", flush=True)
    us = battle_state(host).get("units", [])
    v = next((u.get("id") for u in us if u.get("faction") == FACTION_HOSTILE and u.get("onTile")
              and (u.get("health") or 0) > 0 and u.get("status") == 0), None)
    if v is None:
        raise AssertionError("spine: FIXTURE - no standing alien on a tile to stage the casualty on")
    r = [gc.cmd({"cmd": "battle_set_unit_state", "unit": v, "health": 0}) for gc in (client, host)]
    d = diff_buckets(host, client)
    rec = {"V": v, "set": [{k: x.get(k) for k in ("ok", "error", "health", "status")} for x in r], "diff": d}
    print(f"SPINE casualty: {json.dumps(rec, sort_keys=True, default=str)}", flush=True)
    if not all(x.get("ok") and x.get("health") == 0 for x in r) or d:
        raise AssertionError(f"spine: the casualty staging failed ({rec})")
    ctx["V"] = v


def spine_stage_casualty(host, client, ctx):
    stage_casualty(host, client, ctx, ctx["A"])


def spine_open_screen(host, client, ctx):
    """The host's briefing OK, then the client's: the host's pre-battle screen up on A, the equip-open announce,
    V settled (dead on both machines)."""
    h = host.cmd({"cmd": "click_widget", "match": "ok"})
    session.dismiss_client_briefing(client)

    def dead(gc):
        return next((u for u in battle_state(gc).get("units", []) if u.get("id") == ctx["V"]), {}).get("status") \
            == STATUS_DEAD

    g1, d1 = wait_until(lambda: inv_view(host).get("preBattle") is True and inv_view(host).get("top") is True,
                        ANSWER_WAIT_S)
    g2, d2 = wait_until(lambda: equip(host).get("openAnnounced") is True and dead(host) and dead(client)
                        and drained(host, client), ANSWER_WAIT_S)
    rec = {"hostOk": {k: h.get(k) for k in ("ok", "error")}, "hostScreenWithin": d1 if g1 else None,
           "announcedAndSettledWithin": d2 if g2 else None, "hostView": view_brief(inv_view(host)),
           "hostStack": stack(host), "clientStack": stack(client), "turn": [turn(host), turn(client)],
           "hostBusy": host_busy(host), "latch": es(host).get("invHostDirty")}
    print(f"SPINE screen: {json.dumps(rec, sort_keys=True, default=str)}", flush=True)
    if not (g1 and g2) or rec["hostView"].get("unitId") != ctx["A"]:
        raise AssertionError(f"spine: the host's pre-battle screen is not up on A {ctx['A']}, announced and V "
                             f"settled ({rec})")


# ===================== the rows =====================


def row_host_move_live(host, client, ctx):
    fails = host_screen_fails(host, "host_move_live")
    hv0 = inv_view(host)
    a = ctx.get("A")
    first = [g for g in (hv0.get("ground") or []) if (g.get("x") or 0) < GROUND_COLS]
    x = first[0]["id"] if first else None
    if not fails and hv0.get("unitId") != a:
        fails.append(f"host_move_live: the host's screen shows {hv0.get('unitId')} (want A {a})")
    if not fails and x is None:
        fails.append("host_move_live: nothing on the host's first ground page")
    ev = {"A": a, "X": x}
    if fails:
        evidence("host_move_live", ev)
        finish([f.replace("host_move_live: ", "host_move_live: precondition absent - ") for f in fails])
    ctx["item"] = x
    cell = cell_of(hv0, x)
    ev["clientBefore"] = item_view(items_by_id(client), x)
    on_host, live = host_ctrl_click(host, client, ctx, ev, GROUND, cell[0], cell[1],
                                    lambda it: (it or {}).get("owner") == a)
    evidence("host_move_live", ev)
    if not on_host:
        fails.append(f"host_move_live: FIXTURE - the host's Ctrl-click left X {x} at {ev['host']} (want on A {a})")
    elif not live:
        fails.append(f"host_move_live: X {x} is on A {a} on the host but on the client {ev['client']} {LIVE_WAIT_S} s "
                     f"later (want the same: the host's placement reaches the client while the equip phase is open; "
                     f"host latch {ev['latch']}, host {ev['hostBusy']}, seq {ev['seq']})")
    fails += common_fails(host, client, "host_move_live")
    finish(fails)


def row_host_pass_live(host, client, ctx):
    fails = host_screen_fails(host, "host_pass_live")
    a, b, y = ctx.get("A"), ctx.get("B"), ctx.get("Y")
    yh = item_view(items_by_id(host), y) if y is not None else None
    if not fails and inv_view(host).get("unitId") != a:
        fails.append(f"host_pass_live: the host's screen shows {inv_view(host).get('unitId')} (want A {a})")
    if not fails and not (yh and yh.get("owner") == a and yh.get("slot")):
        fails.append(f"host_pass_live: Y {y} is not on A {a} on the host ({yh})")
    ev = {"A": a, "B": b, "Y": y, "yHostBefore": yh, "yClientBefore": item_view(items_by_id(client), y)}
    if fails:
        evidence("host_pass_live", ev)
        finish([f.replace("host_pass_live: ", "host_pass_live: precondition absent - ") for f in fails])
    ctx["item"] = y
    # 1. Y from A to the ground
    ev["toGround"] = {}
    g_host, g_live = host_ctrl_click(host, client, ctx, ev["toGround"], yh["slot"], yh.get("slotX") or 0,
                                     yh.get("slotY") or 0,
                                     lambda it: (it or {}).get("onTile") is True and it.get("owner") in (None, -1))
    # 2. NEXT to B
    before = inv_view(host).get("unitId")
    ev["next"] = click(host, widget="next")
    on_b, _ = wait_until(lambda: inv_view(host).get("unitId") == b, CLICK_WAIT_S)
    # 3. Y from the ground onto B
    hv = inv_view(host)
    cell = cell_of(hv, y)
    ev["onB"] = {"screen": [before, hv.get("unitId")], "cell": cell}
    b_host = b_live = None
    if g_host and on_b and cell and cell[0] is not None and cell[0] < GROUND_COLS:
        b_host, b_live = host_ctrl_click(host, client, ctx, ev["onB"], GROUND, cell[0], cell[1],
                                         lambda it: (it or {}).get("owner") == b)
    evidence("host_pass_live", ev)
    if not g_host:
        fails.append(f"host_pass_live: FIXTURE - the host's Ctrl-click left Y {y} at {ev['toGround'].get('host')} "
                     f"(want on the ground)")
    elif not g_live:
        fails.append(f"host_pass_live: Y {y} is on the ground on the host but on the client "
                     f"{ev['toGround'].get('client')} {LIVE_WAIT_S} s later (host latch {ev['toGround'].get('latch')}, "
                     f"seq {ev['toGround'].get('seq')})")
    if not on_b or not cell or cell[0] is None or cell[0] >= GROUND_COLS:
        fails.append(f"host_pass_live: FIXTURE - NEXT did not reach B {b} with Y on its first ground page "
                     f"({ev['onB']})")
    elif not b_host:
        fails.append(f"host_pass_live: FIXTURE - the host's Ctrl-click left Y {y} at {ev['onB'].get('host')} (want on "
                     f"B {b})")
    elif not b_live:
        fails.append(f"host_pass_live: Y {y} is on B {b} on the host but on the client {ev['onB'].get('client')} "
                     f"{LIVE_WAIT_S} s later (host latch {ev['onB'].get('latch')}, seq {ev['onB'].get('seq')})")
    fails += common_fails(host, client, "host_pass_live")
    finish(fails)


def row_host_ok_in_step(host, client, ctx):
    fails = host_screen_fails(host, "host_ok_in_step")
    if fails:
        evidence("host_ok_in_step", {})
        finish([f.replace("host_ok_in_step: ", "host_ok_in_step: precondition absent - ") for f in fails])
    s0 = seqs(host, client)
    ev = {"ok": click(host, widget="ok"), "yBefore": [item_view(items_by_id(host), ctx.get("Y")),
                                                      item_view(items_by_id(client), ctx.get("Y"))]}
    got, dt = wait_until(lambda: equip(host).get("open") is False or (equip(host).get("ready") or [None])[0] is True,
                         ANSWER_WAIT_S)
    wait_until(lambda: (es(client).get("lastSeqApplied") or 0) > (s0[1] or 0), ANSWER_WAIT_S)
    # turn 1 starts behind the OK under vanilla's "Turn 1" screen on both machines. Once the host's screen is closed
    # it plays V's queued death and sends the turn-1 reveal after it, so the asserts read the battle once it is quiet.
    quiet = dq = None
    if got:
        for gc in (host, client):
            session.dismiss_battle_start_overlays(gc)
        quiet, dq = wait_until(lambda: host_busy(host).get("isBusy") is False, DRAIN_WAIT_S, 0.1)
    fails += common_fails(host, client, "host_ok_in_step")
    ev.update({"quietWithin": dq if quiet else None, "hostBusyAfter": host_busy(host)})
    ev.update({"readyOrClosedWithin": dt if got else None, "equip": equip(host), "seq": [s0, seqs(host, client)],
               "turn": [turn(host), turn(client)], "yAfter": [item_view(items_by_id(host), ctx.get("Y")),
                                                             item_view(items_by_id(client), ctx.get("Y"))],
               "desyncSeen": [es(host).get("desyncSeen"), es(client).get("desyncSeen")]})
    evidence("host_ok_in_step", ev)
    if not got:
        fails.insert(0, f"host_ok_in_step: FIXTURE - the host's OK neither set equip.ready[0] nor closed the phase "
                        f"({ev['equip']})")
    finish(fails)


STEPS = (
    (None, spine_both_briefings),
    (None, spine_units),
    (None, spine_stage_casualty),
    (None, spine_open_screen),
    ("host_move_live", row_host_move_live),
    ("host_pass_live", row_host_pass_live),
    ("host_ok_in_step", row_host_ok_in_step),
)
ROWS = [n for n, _ in STEPS if n]


def main():
    t0 = time.time()
    results = {}
    spine_ok = True
    try:
        js = shared_fixture.bring_up(TAG, PORTS)
    except Exception as e:  # a bring-up failure fails the whole run
        print(f"FAIL boot: {type(e).__name__}: {e}", flush=True)
        return 2
    host, client = js.host, js.client
    try:
        try:
            _, _, squad = session.bring_up_shared_mixed_battle(js, OWNERS, to_tactical=False)
        except Exception as e:
            print(f"FAIL boot: {type(e).__name__}: {e} (host {stack(host)}, client {stack(client)})", flush=True)
            return 2
        ctx = {"squad": squad}
        print(f"[{TAG}] boot ok: squad={squad} at {time.time() - t0:.1f}s", flush=True)
        for name, fn in STEPS:
            if not spine_ok:
                break
            try:
                fn(host, client, ctx)
                if name:
                    results[name] = True
                    print(f"PASS {name}", flush=True)
            except Exception as e:
                kind = "" if isinstance(e, AssertionError) else f"{type(e).__name__}: "
                if name:
                    results[name] = False
                    print(f"FAIL {name}: {kind}{e}", flush=True)
                else:
                    spine_ok = False
                    print(f"SPINE FAIL {fn.__name__}: {kind}{e}", flush=True)
    finally:
        try:
            js.shutdown()
        except Exception as e:
            print(f"[{TAG}] shutdown: {short(e)}", flush=True)
        passed = [n for n in ROWS if results.get(n)]
        failed = [n for n in ROWS if not results.get(n)]
        print(f"\ntest_prebattle_equip_start_casualty: {len(passed)}/{len(ROWS)} passed (pass={passed} "
              f"fail={failed}{'' if spine_ok else ' SPINE FAILED'}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if (results and all(results.values()) and spine_ok) else 2


if __name__ == "__main__":
    sys.exit(main())
