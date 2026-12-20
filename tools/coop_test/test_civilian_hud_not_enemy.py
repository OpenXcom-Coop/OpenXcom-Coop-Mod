"""test_civilian_hud_not_enemy.py: a civilian in sight is never listed among the spotted enemies on either machine.

The visible-unit indicator buttons beside the toolbar list, in order, the enemies the selected unit sees, then the
other spotted enemies, then the side's own wounded and stunned units. In single player a civilian (faction 2) is never
in the first two groups. In a co-op battle both machines must show the same: a civilian seen by X-COM gets no button,
and a real alien in sight still does.

ONE boot: test_client_shoot's classic terror boot (STR_TERROR_MISSION, map seed 1, client seats 8 / 9, host seat 10,
pin_ai_neutral), lobby key KEY, dirs civilian_hud_host / civilian_hud_client. Side 0 turn 1, parallel turns, staged
by battle_teleport_unit on both machines:
  C (8, the client's)  on C_TILE facing NORTH;  H (10, the host's) on H_TILE facing NORTH
  V (the lowest-id live civilian) on V_TILE;    A (1000000, an alien) on A_TILE
then each machine TABs away and back onto its own unit (the client onto C, the host onto H), which repaints the buttons.
Cells, per machine (host and client):
  <m>-seen     precondition: V and A are visible on that machine (battle_state visibleHere)
  <m>-alien    A is in hudUnits.ids within the enemy groups (index < hudUnits.enemies)      (guard)
  <m>-civ      V is not in hudUnits.ids within the enemy groups                            (fails without the fix)
  common       every hash bucket equal, desyncSeen false on both
One EVIDENCE line, one PASS/FAIL line per cell. No skip path; exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_civilian_hud_not_enemy.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
import test_client_shoot as CS  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
from test_seat_pacing import tab_select, SDLK_TAB  # noqa: E402

KEY = "49713"
FACTION_NEUTRAL = 2
C_ID, H_ID, A_ID = CS.C_ID, CS.H_ID, CS.A_ID
NORTH = 0
C_TILE, H_TILE = (12, 26, 0), (13, 26, 0)      # open road (test_client_shoot's C_TILE and its east neighbour)
V_TILE, A_TILE = (12, 23, 0), (13, 23, 0)      # three tiles north of each, in both soldiers' view
SETTLE_S = 1.0


def units(gc):
    return {u["id"]: u for u in battle_state(gc).get("units", [])}


def hud_view(gc):
    bs = battle_state(gc)
    hud = bs.get("hudUnits") or {}
    ub = {u["id"]: u for u in bs.get("units", [])}
    return bs, hud, ub


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("civilian_hud_host"))
    client = GameClient("client", None, make_user_dir("civilian_hud_client"))
    cells = {}
    try:
        CS.PORT = KEY
        CS.boot(host, client)
        ub = units(host)
        civs = sorted(i for i, u in ub.items() if u.get("faction") == FACTION_NEUTRAL and not u.get("isOut"))
        assert civs, "FIXTURE: no live civilian on the terror map"
        v_id = civs[0]
        for uid, tile in ((C_ID, C_TILE), (H_ID, H_TILE), (v_id, V_TILE), (A_ID, A_TILE)):
            CS.place(host, client, uid, tile, NORTH)
        for gc, uid in ((client, C_ID), (host, H_ID)):
            # one TAB away first, so the TAB back onto the unit repaints the buttons from where it now stands
            gc.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_TAB})
            time.sleep(0.15)
            assert tab_select(gc, uid), f"FIXTURE: {gc.name} TAB did not reach unit {uid}"
        time.sleep(SETTLE_S)
        ev = {"civilian": v_id}
        for gc in (host, client):
            m = gc.name
            bs, hud, ub = hud_view(gc)
            ids = list(hud.get("ids") or [])
            enemies = ids[:hud.get("enemies", 0)]
            sel = ub.get(bs.get("selectedId")) or {}
            ev[m] = {"selectedId": bs.get("selectedId"), "hud": hud,
                     "selVisibleUnits": sel.get("visibleUnits"),
                     "V": {k: (ub.get(v_id) or {}).get(k) for k in ("x", "y", "z", "faction", "originalFaction",
                                                                     "visible", "visibleHere")},
                     "A": {k: (ub.get(A_ID) or {}).get(k) for k in ("x", "y", "z", "faction", "visible",
                                                                     "visibleHere")}}
            cells[f"{m}-seen"] = (bool((ub.get(v_id) or {}).get("visibleHere"))
                                  and bool((ub.get(A_ID) or {}).get("visibleHere")))
            cells[f"{m}-alien"] = A_ID in enemies
            cells[f"{m}-civ"] = v_id not in enemies
        try:
            session.assert_hash_clean(host, client, full=True, what="civilian_hud")
            cells["common"] = True
        except AssertionError as e:
            cells["common"] = False
            ev["common"] = str(e)[:400]
        print(f"EVIDENCE civilian_hud: {json.dumps(ev, default=str)}", flush=True)
    except Exception as e:
        G3F.capture("boot", f"{type(e).__name__}: {str(e)[:600]}", (host, client))
        cells["boot"] = False
    finally:
        G3F.shut(host, client)
    for k, ok in cells.items():
        print(f"{'PASS' if ok else 'FAIL'} {k}", flush=True)
    fails = sum(1 for ok in cells.values() if not ok)
    print(f"test_civilian_hud_not_enemy: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
