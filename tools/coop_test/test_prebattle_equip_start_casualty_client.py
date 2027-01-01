"""test_prebattle_equip_start_casualty_client.py: on the pre-battle equip screen of a battle that starts with an alien
already dead (a crashed UFO's power sources killed it during map generation), the second player's own placements are
carried out (issue #265: "2nd player could not equip anything"; the host's side is
test_prebattle_equip_start_casualty.py).

ONE boot: shared_fixture.bring_up (a new SHARED campaign, both on the geoscape) -> session.bring_up_shared_mixed_battle
(js, OWNERS, to_tactical=False) (the roster's first two soldiers: H = squad[0] the host's (seat 0), C = squad[1] the
client's (seat 1), flown to a terror site and landed; returns with the host's briefing up) -> both briefings up -> the
staging -> the host's briefing OK, then the client's -> both pre-battle equip screens up, the equip-open announce.
The staging (both briefings up, client first; staged items only): C stripped, then Y = one item of the first of
test_prebattle_equip_start_casualty.Y_TYPES that no item in the battle has, in C's right hand (battle_give). Then the
casualty: V = the first standing alien on a tile gets health 0 (battle_set_unit_state, absorbed, nothing sent) - the
state a crashed UFO's power-source explosion leaves on its crew. The host's BattlescapeGame constructor settles it at the
host's briefing OK (checkForCasualties: a hidden-explosion UnitDieBState) and that state stays queued under the equip
screen until the battlescape is shown.

Row (ONE run):
  client_move_live  the client's screen on C: the client Ctrl-clicks Y in C's right hand (vanilla's Ctrl-click moves it
        to the ground). Pass: Y on the ground on both machines within LIVE_WAIT_S. Without the fix: the host denies the
        placement `busy` (its queued death state counts as a running action), Y stays in C's hand.

Common asserts: hash_now {full:true} every bucket EQUAL after the queues drain; desyncSeen false on both.

The row prints ONE "EVIDENCE <id>:" line before its conditions are checked, then "PASS <id>" / "FAIL <id>: <message>".
Every wait is bounded. One run is the result; no skip path, no second boot. Exit 0 only when the row passes, 2
otherwise (a bring-up or spine failure is also 2). Run in the foreground to completion.

Run:  python tools/coop_test/test_prebattle_equip_start_casualty_client.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session
import shared_fixture
from session import battle_state
from test_delta_core import short
from test_delta_items import items_by_id
from test_prebattle_equip import (es, inv_view, view_brief, wait_until, evidence, finish, drained, click, item_view,
                                  stack, ANSWER_WAIT_S)
from test_prebattle_equip_shared import spine_both_briefings, spine_open_screens
from test_prebattle_equip_shared import spine_units as shared_spine_units
from test_prebattle_equip_start_casualty import (LIVE_WAIT_S, STATUS_DEAD, common_fails, host_busy, stage_casualty)

SILENT_NO_COMPARE = "ends before turn 1, and the host still has the death to show that it shows at the start of the turn"

TAG = "prebattle_equip_start_casualty_client"   # the two user dirs: s<slot>_<TAG>_host / _client
PORTS = (49582, 49583, 47919)            # (host test label, client test label, the SHARED session port); unused
                                         # elsewhere
OWNERS = {0: 0, 1: 1}                    # squad[0] -> seat 0 (host), squad[1] -> seat 1 (client)


def on_ground(it):
    return (it or {}).get("onTile") is True and it.get("owner") in (None, -1)


# ===================== the spine =====================


def spine_stage_casualty(host, client, ctx):
    stage_casualty(host, client, ctx, ctx["C"])


def spine_settled(host, client, ctx):
    """V dead on both machines and the client caught up, with both pre-battle screens still up."""
    def dead(gc):
        return next((u for u in battle_state(gc).get("units", []) if u.get("id") == ctx["V"]), {}).get("status") \
            == STATUS_DEAD

    got, dt = wait_until(lambda: dead(host) and dead(client) and drained(host, client), ANSWER_WAIT_S)
    rec = {"settledWithin": dt if got else None, "hostBusy": host_busy(host), "hostView": view_brief(inv_view(host)),
           "clientView": view_brief(inv_view(client))}
    print(f"SPINE settled: {json.dumps(rec, sort_keys=True, default=str)}", flush=True)
    if not got:
        raise AssertionError(f"spine: V {ctx['V']} is not dead on both machines with the queues drained ({rec})")


# ===================== the row =====================


def row_client_move_live(host, client, ctx):
    c, y = ctx.get("C"), ctx.get("Y")
    fails = []
    cv = inv_view(client)
    yc = item_view(items_by_id(client), y) if y is not None else None
    if not (cv.get("open") and cv.get("top") and cv.get("preBattle")) or cv.get("unitId") != c:
        fails.append(f"client_move_live: the client's pre-battle screen is not up on C {c} (client stack "
                     f"{stack(client)}, inventory_view {view_brief(cv)})")
    elif cv.get("selectedItem") != -1:
        fails.append(f"client_move_live: the client's cursor holds {cv.get('selectedItem')} (want empty)")
    if not fails and not (yc and yc.get("owner") == c and yc.get("slot")):
        fails.append(f"client_move_live: Y {y} is not on C {c} on the client ({yc})")
    ev = {"C": c, "Y": y, "yBefore": [item_view(items_by_id(host), y), yc], "hostBusyBefore": host_busy(host)}
    if fails:
        evidence("client_move_live", ev)
        finish([f.replace("client_move_live: ", "client_move_live: precondition absent - ") for f in fails])
    deny0 = es(client).get("lastDeny")
    ev["click"] = click(client, slot=yc["slot"], x=yc.get("slotX") or 0, y=yc.get("slotY") or 0, mod="ctrl")
    got, dt = wait_until(lambda: on_ground(item_view(items_by_id(host), y))
                         and on_ground(item_view(items_by_id(client), y)), LIVE_WAIT_S, 0.05)
    bc = battle_state(client)
    ev.update({"landedWithin": dt if got else None,
               "yAfter": [item_view(items_by_id(host), y), item_view(items_by_id(client), y)],
               "lastDeny": [deny0, es(client).get("lastDeny")], "clientPending": bc.get("coopPendingIntent"),
               "clientInFlight": bc.get("inFlight"), "hostBusyAfter": host_busy(host)})
    evidence("client_move_live", ev)
    if not got:
        fails.append(f"client_move_live: Y {y} is not on the ground on both machines {LIVE_WAIT_S} s after the "
                     f"client's Ctrl-click (host {ev['yAfter'][0]}, client {ev['yAfter'][1]}; client lastDeny "
                     f"{ev['lastDeny'][1]}, pending {ev['clientPending']}; host {ev['hostBusyAfter']}) (want both on "
                     f"the ground: the host carries out the client's placement while the equip phase is open)")
    fails += common_fails(host, client, "client_move_live")
    finish(fails)


# ===================== main =====================

STEPS = (
    (None, spine_both_briefings),
    (None, shared_spine_units),
    (None, spine_stage_casualty),
    (None, spine_open_screens),
    (None, spine_settled),
    ("client_move_live", row_client_move_live),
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
        print(f"\ntest_prebattle_equip_start_casualty_client: {len(passed)}/{len(ROWS)} passed (pass={passed} "
              f"fail={failed}{'' if spine_ok else ' SPINE FAILED'}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if (results and all(results.values()) and spine_ok) else 2


if __name__ == "__main__":
    sys.exit(main())
