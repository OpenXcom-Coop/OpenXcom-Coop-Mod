"""test_options_ok_partner_walk.py: the host presses OK in the battle's options while the second player's walk runs;
the walk still ends and the second player's next order runs.

Reported on a SHARED campaign: the host changed a MULTIPLAYER option (Follow Teammate Actions with Camera) while the
second player's soldier walked; the second player then stayed on "Please wait for <host>'s action to finish" with
nothing moving. OK in the battle's options rebuilds the battle screen (OptionsBaseState::restart) whatever was changed,
so the test only opens the MULTIPLAYER tab and presses OK.

ONE boot: test_client_shoot's classic terror boot (lobby key KEY). C (8, the client's) on C_TILE facing east with its
TU at max; the client's walk dial WALK_DIAL on both machines; the host camera on the lane. Steps:
  1. host: the battle menu key -> GAME OPTIONS -> MULTIPLAYER (the options screen stays open)
  2. client: walk order C -> WALK_DEST (4 tiles; the host steps it under its options screen)
  3. host: as soon as C has left C_TILE on the host, OK
  4. client: walk order C -> BACK_DEST (2 tiles)
Cells:
  options-open   precondition: after 1 the host's top state is OptionsMultiplayerState
  mid-walk-ok    precondition: OK was pressed while the walk ran (C off C_TILE and short of WALK_DEST on the host,
                 the host busy) and the host's top state is BattlescapeState afterwards
  walk-ends      after 3, within WALK_END_S: C on WALK_DEST on both, the host idle (busyOwnerSeat -1), the client's
                 order slot empty                                                       (fails without the fix)
  rebuilt-after  after 3, the host's battle screen was rebuilt (stack GeoscapeState, BattlescapeState), so the
                 changed options take effect                                            (guard)
  next-order    after 4, within NEXT_END_S: C on BACK_DEST on both, the order never held on the client, the
                 client's wait text empty at the end                                    (fails without the fix)
  common         every hash bucket equal, desyncSeen false on both
One EVIDENCE line, one PASS/FAIL line per cell. No skip path; exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_options_ok_partner_walk.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import test_client_shoot as CS  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
from test_inventory import order_done  # noqa: E402
from test_inventory_held import read_key  # noqa: E402
from test_synced_options_ui import click_exact, top_is  # noqa: E402

KEY = "47281"
C_ID = CS.C_ID
EAST = 2
C_TILE = (12, 26, 0)        # open road (test_client_shoot's C_TILE); C faces east
WALK_DEST = (16, 26, 0)     # open road, 4 tiles east (test_path_preview_partner_walk's C_DEST)
BACK_DEST = (14, 26, 0)     # open road, 2 tiles back west
CAMERA = (14, 26, 0)        # the host camera on the lane
WALK_DIAL = 40              # the client's battleXcomSpeed: test_host_screens measured ~780 ms a tile at dial 40
MENU_S = 5.0                # a menu step reaches its next top state
START_S = 5.0               # the walk leaves C_TILE on the host
WALK_END_S = 8.0            # ~2 x the 4-tile walk at dial 40
NEXT_END_S = 6.0            # ~2 x the 2-tile walk at dial 40, plus the answer
POLL_S = 0.02


def jt(t):
    return {"x": t[0], "y": t[1], "z": t[2]}


def pos(gc, uid):
    u = session.units_by_id(battle_state(gc)).get(uid) or {}
    return (u.get("x"), u.get("y"), u.get("z")) if u else None


def wait_until(pred, timeout, interval=POLL_S):
    t0 = time.time()
    while True:
        try:
            v = pred()
        except Exception:
            v = None
        if v:
            return True, round(time.time() - t0, 2)
        if time.time() - t0 >= timeout:
            return False, round(time.time() - t0, 2)
        time.sleep(interval)


def view(host, client):
    """Both machines' fields for the EVIDENCE line."""
    eh, ec = event_state(host), event_state(client)
    bh, bc = battle_state(host), battle_state(client)
    return {
        "C": {"host": pos(host, C_ID), "client": pos(client, C_ID)},
        "host": {"stack": session.states_stripped(host), "busyOwnerSeat": eh.get("busyOwnerSeat"),
                 "isBusy": bh.get("isBusy"), "contextsOpened": eh.get("contextsOpened"),
                 "lastSeqEmitted": eh.get("lastSeqEmitted"), "queueDepth": eh.get("queueDepth"),
                 "coopWaitText": bh.get("coopWaitText")},
        "client": {"top": session.top_state(client), "inFlight": ec.get("inFlight"),
                   "busyOwnerSeat": ec.get("busyOwnerSeat"), "coopPendingIntent": bc.get("coopPendingIntent"),
                   "coopWaitText": bc.get("coopWaitText"), "lastDeny": ec.get("lastDeny"),
                   "lastSeqApplied": ec.get("lastSeqApplied"), "queueDepth": ec.get("queueDepth")},
    }


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("options_ok_walk_host"))
    client = GameClient("client", None, make_user_dir("options_ok_walk_client"))
    cells = {}
    ev = {}
    try:
        CS.PORT = KEY
        CS.boot(host, client)
        ev["tBoot"] = round(time.time() - t0, 1)
        client.ok({"cmd": "set_option", "name": "battleXcomSpeed", "value": WALK_DIAL})
        CS.wait_seat_dial(host, client, 1, "xcom", WALK_DIAL)
        ev["placed"] = CS.place(host, client, C_ID, C_TILE, EAST)
        ev["tu"] = CS.set_tu_both(host, client, C_ID, CS.TU_MAX)
        host.cmd({"cmd": "battle_camera_center", "x": CAMERA[0], "y": CAMERA[1], "z": CAMERA[2]})
        session.wait_host_idle(host, client, timeout=10)

        # 1. the host's options screen, MULTIPLAYER tab
        ui = ev["1_menu"] = {}
        host.ok({"cmd": "inject_input", "kind": "key", "key": read_key(host.user_dir, "keyBattleOptions")})
        ui["pause"] = wait_until(lambda: top_is(host, "PauseState"), MENU_S)
        ui["gameOptions"] = click_exact(host, "GAME OPTIONS", ui)
        ui["battleOptions"] = wait_until(lambda: top_is(host, "OptionsBattlescapeState"), MENU_S)
        ui["multiplayer"] = click_exact(host, "MULTIPLAYER", ui)
        ui["open"] = wait_until(lambda: top_is(host, "OptionsMultiplayerState"), MENU_S)
        cells["options-open"] = bool(ui["open"][0])

        # 2. the client's walk; 3. OK as soon as C has left C_TILE on the host
        w = ev["2_walk"] = {"resp": client.cmd({"cmd": "battle_intent", "kind": "walk", "actor": C_ID,
                                                "dest": jt(WALK_DEST)})}
        w["started"] = wait_until(lambda: pos(host, C_ID) not in (None, C_TILE), START_S)
        before_ok = ev["3_before_ok"] = view(host, client)
        ok_t = time.time()
        ev["3_ok"] = click_exact(host, "OK", ev)
        ev["3_rebuilt"] = wait_until(lambda: top_is(host, "BattlescapeState"), MENU_S)
        ev["3_after_ok"] = view(host, client)
        cells["mid-walk-ok"] = (bool(w["started"][0]) and before_ok["C"]["host"] not in (C_TILE, WALK_DEST)
                                and before_ok["host"]["busyOwnerSeat"] == 1 and bool(ev["3_ok"])
                                and bool(ev["3_rebuilt"][0]))

        ended = wait_until(lambda: (pos(host, C_ID) == WALK_DEST and pos(client, C_ID) == WALK_DEST
                                    and order_done(host, client)), WALK_END_S, 0.1)
        ev["3_walk_end"] = {"waited": ended, "sinceOk": round(time.time() - ok_t, 2), "view": view(host, client)}
        cells["walk-ends"] = bool(ended[0])
        rebuilt = wait_until(lambda: session.states_stripped(host) == ["GeoscapeState", "BattlescapeState"], MENU_S)
        ev["3_rebuilt_after"] = {"waited": rebuilt, "stack": session.states_stripped(host)}
        cells["rebuilt-after"] = bool(rebuilt[0])

        # 4. the client's next order
        n = ev["4_next"] = {"resp": client.cmd({"cmd": "battle_intent", "kind": "walk", "actor": C_ID,
                                                "dest": jt(BACK_DEST)})}
        held, texts = [], set()

        def next_done():
            bc = battle_state(client)
            if bc.get("coopPendingIntent") is not None:
                held.append(bc.get("coopPendingIntent"))
            if bc.get("coopWaitText"):
                texts.add(bc.get("coopWaitText"))
            return pos(host, C_ID) == BACK_DEST and pos(client, C_ID) == BACK_DEST and order_done(host, client)
        n["waited"] = wait_until(next_done, NEXT_END_S, 0.1)
        n["held"] = held[:3]
        n["heldSamples"] = len(held)
        n["waitTexts"] = sorted(texts)
        n["view"] = view(host, client)
        cells["next-order"] = (bool(n["waited"][0]) and not held and not n["view"]["client"]["coopWaitText"])

        try:
            session.assert_hash_clean(host, client, full=True, what="options_ok_partner_walk")
            cells["common"] = (not event_state(host).get("desyncSeen")) and not event_state(client).get("desyncSeen")
        except AssertionError as e:
            cells["common"] = False
            ev["common"] = str(e)[:400]
    except Exception as e:
        G3F.capture("boot", f"{type(e).__name__}: {str(e)[:600]}", (host, client))
        cells["boot"] = False
    finally:
        print(f"EVIDENCE options_ok_partner_walk: {json.dumps(ev, default=str)}", flush=True)
        G3F.shut(host, client)
    for k, ok in cells.items():
        print(f"{'PASS' if ok else 'FAIL'} {k}", flush=True)
    fails = sum(1 for ok in cells.values() if not ok)
    print(f"test_options_ok_partner_walk: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
