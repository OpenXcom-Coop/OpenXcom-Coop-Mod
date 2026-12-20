"""test_path_preview_partner_walk.py: the host's path preview arrows survive the second player's walk and behave as in single player.

With the path preview on (battleNewPreviewPath = arrows + TU cost), a first click on a tile draws arrows along the route and
a second click on the same tile walks it. Clicking a different tile replaces the arrows with the new route and does not walk.
The second player's walk orders are checked and run on the host, through the same pathfinder that holds the host player's
preview. The host's arrows must still clear and redraw exactly as in single player afterwards. The mirror leg checks the
same on the second player's machine while the host's walk plays there.

ONE boot: test_client_shoot's classic terror boot (STR_TERROR_MISSION, map seed 1, client seats 8 / 9, host seat 10,
pin_ai_neutral), lobby key KEY, dirs path_preview_host / path_preview_client, both with battleNewPreviewPath 3.
Staged by battle_teleport_unit on both machines: C (8, the client's) on C_TILE facing EAST, H (10, the host's) on H_TILE
facing WEST, both on the open road. Steps, all real clicks (map_tile_click):
  1. host: click H_DEST            -> arrows on H_ROUTE, H stays
  2. client: click C_DEST twice    -> C walks to C_DEST (its order runs on the host)
  3. host: click H_DEST2           -> arrows on H_ROUTE2 only, H stays (the preview is replaced, not confirmed)
  4. host: click H_DEST2 again     -> H walks to H_DEST2, no tile keeps an arrow
then the mirror on the second player's machine (C now on C_DEST, H on H_DEST2):
  5. client: click C2_DEST         -> arrows on C2_ROUTE, C stays
  6. host: click H3_DEST twice     -> H walks to H3_DEST (clear of C2_ROUTE)
  7. client: click C2_DEST2        -> arrows on C2_ROUTE2 only, C stays
  8. client: click C2_DEST2 again  -> C walks to C2_DEST2, no tile keeps an arrow
Cells:
  host-preview      precondition: after 1, the host's marked tiles are H_ROUTE and H has not moved
  client-walked     precondition: after 2, C stands on C_DEST on both machines
  host-held         after 2, the host's marked tiles are still H_ROUTE                                    (guard)
  host-no-walk      after 3, H still stands on H_TILE                                                      (fails without the fix)
  host-new-route    after 3, the host's marked tiles are exactly H_ROUTE2                                  (fails without the fix)
  host-confirm      after 4, H stands on H_DEST2 and the host marks no tile
  client-preview    precondition: after 5, the client's marked tiles are C2_ROUTE and C has not moved
  host-walked       precondition: after 6, H stands on H3_DEST on both machines
  client-held       after 6, the client's marked tiles are still C2_ROUTE                                 (guard)
  client-no-walk    after 7, C still stands on C_DEST
  client-new-route  after 7, the client's marked tiles are exactly C2_ROUTE2
  client-confirm    after 8, C stands on C2_DEST2 and the client marks no tile
  common            every hash bucket equal, desyncSeen false on both
One EVIDENCE line, one PASS/FAIL line per cell. No skip path; exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_path_preview_partner_walk.py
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
from test_seat_pacing import tab_select  # noqa: E402

KEY = "49715"
SDLK_HOME = 278                    # Options::keyBattleCenterUnit default
OPTS = {"battleNewPreviewPath": 3}  # PATH_ARROWS | PATH_TU_COST
C_ID, H_ID = CS.C_ID, CS.H_ID
EAST, WEST = 2, 6
C_TILE, C_DEST = (12, 26, 0), (16, 26, 0)          # open road (test_client_shoot's C_TILE, four tiles east)
H_TILE, H_DEST, H_DEST2 = (32, 26, 0), (28, 26, 0), (29, 26, 0)   # open road (test_client_shoot's AUTO_TARGET, west of it)
H_ROUTE = {(x, 26, 0) for x in (28, 29, 30, 31)}
H_ROUTE2 = {(x, 26, 0) for x in (29, 30, 31)}
C2_DEST, C2_DEST2, H3_DEST = (20, 26, 0), (19, 26, 0), (25, 26, 0)   # open road (test_client_shoot's LONG_WALK_DEST)
C2_ROUTE = {(x, 26, 0) for x in (17, 18, 19, 20)}
C2_ROUTE2 = {(x, 26, 0) for x in (17, 18, 19)}
CLICK_SETTLE_S = 0.6
POLL_S = 0.1


def view(gc):
    bs = battle_state(gc)
    ub = {u["id"]: u for u in bs.get("units", [])}
    pos = {uid: (ub[uid]["x"], ub[uid]["y"], ub[uid]["z"]) for uid in (C_ID, H_ID)}
    marked = {tuple(t[:3]) for t in (bs.get("previewTiles") or [])}
    return {"pos": pos, "marked": marked, "tiles": bs.get("previewTiles"), "pathPreviewed": bs.get("pathPreviewed"),
            "isBusy": bs.get("isBusy"), "selectedId": bs.get("selectedId")}


def click(gc, tile):
    """centre on the selected unit (HOME), then one real left click on `tile`"""
    gc.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_HOME})
    time.sleep(0.3)
    r = gc.cmd({"cmd": "map_tile_click", "x": tile[0], "y": tile[1], "z": tile[2]})
    assert r.get("clicked"), f"FIXTURE: {gc.name} click on {tile} not delivered: {r}"
    time.sleep(CLICK_SETTLE_S)


def wait_idle(gc, timeout=15):
    gc.wait_for(f"{gc.name} idle", lambda: (not battle_state(gc).get("isBusy")) or None, timeout=timeout, interval=POLL_S)


def jsonable(v):
    return {k: (sorted(x) if isinstance(x, set) else x) for k, x in v.items()}


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("path_preview_host", options=OPTS))
    client = GameClient("client", None, make_user_dir("path_preview_client", options=OPTS))
    cells = {}
    ev = {}
    try:
        CS.PORT = KEY
        CS.boot(host, client)
        CS.place(host, client, C_ID, C_TILE, EAST)
        CS.place(host, client, H_ID, H_TILE, WEST)
        assert tab_select(host, H_ID), "FIXTURE: host TAB did not reach H"
        assert tab_select(client, C_ID), "FIXTURE: client TAB did not reach C"

        click(host, H_DEST)
        v1 = ev["1_host_preview"] = view(host)
        cells["host-preview"] = v1["marked"] == H_ROUTE and v1["pos"][H_ID] == H_TILE

        click(client, C_DEST)
        click(client, C_DEST)
        host.wait_for("C on C_DEST on both", lambda: all(view(g)["pos"][C_ID] == C_DEST for g in (host, client)) or None,
                      timeout=15, interval=POLL_S)
        wait_idle(host)
        wait_idle(client)
        v2 = ev["2_host_after_client_walk"] = view(host)
        cells["client-walked"] = v2["pos"][C_ID] == C_DEST and view(client)["pos"][C_ID] == C_DEST
        cells["host-held"] = v2["marked"] == H_ROUTE

        click(host, H_DEST2)
        wait_idle(host)
        v3 = ev["3_host_click_other_tile"] = view(host)
        cells["host-no-walk"] = v3["pos"][H_ID] == H_TILE
        cells["host-new-route"] = v3["marked"] == H_ROUTE2

        click(host, H_DEST2)
        host.wait_for("H walk settled", lambda: (view(host)["pos"][H_ID] != H_TILE and not battle_state(host).get("isBusy"))
                      or None, timeout=15, interval=POLL_S)
        v4 = ev["4_host_confirm"] = view(host)
        cells["host-confirm"] = v4["pos"][H_ID] == H_DEST2 and not v4["marked"]

        click(client, C2_DEST)
        v5 = ev["5_client_preview"] = view(client)
        cells["client-preview"] = v5["marked"] == C2_ROUTE and v5["pos"][C_ID] == C_DEST

        click(host, H3_DEST)
        click(host, H3_DEST)
        host.wait_for("H on H3_DEST on both", lambda: all(view(g)["pos"][H_ID] == H3_DEST for g in (host, client)) or None,
                      timeout=15, interval=POLL_S)
        wait_idle(host)
        wait_idle(client)
        v6 = ev["6_client_after_host_walk"] = view(client)
        cells["host-walked"] = v6["pos"][H_ID] == H3_DEST and view(host)["pos"][H_ID] == H3_DEST
        cells["client-held"] = v6["marked"] == C2_ROUTE

        click(client, C2_DEST2)
        wait_idle(client)
        v7 = ev["7_client_click_other_tile"] = view(client)
        cells["client-no-walk"] = v7["pos"][C_ID] == C_DEST
        cells["client-new-route"] = v7["marked"] == C2_ROUTE2

        click(client, C2_DEST2)
        client.wait_for("C walk settled", lambda: (view(client)["pos"][C_ID] != C_DEST
                                                   and not battle_state(client).get("isBusy")) or None,
                        timeout=15, interval=POLL_S)
        v8 = ev["8_client_confirm"] = view(client)
        cells["client-confirm"] = v8["pos"][C_ID] == C2_DEST2 and not v8["marked"]
        try:
            session.assert_hash_clean(host, client, full=True, what="path_preview")
            cells["common"] = True
        except AssertionError as e:
            cells["common"] = False
            ev["common"] = str(e)[:400]
    except Exception as e:
        G3F.capture("boot", f"{type(e).__name__}: {str(e)[:600]}", (host, client))
        cells["boot"] = False
    finally:
        print(f"EVIDENCE path_preview: {json.dumps({k: jsonable(v) if isinstance(v, dict) else v for k, v in ev.items()}, default=str)}",
              flush=True)
        G3F.shut(host, client)
    for k, ok in cells.items():
        print(f"{'PASS' if ok else 'FAIL'} {k}", flush=True)
    fails = sum(1 for ok in cells.values() if not ok)
    print(f"test_path_preview_partner_walk: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
