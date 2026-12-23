"""PvP battle that starts with an alien already dead (a crashed UFO's power source killed it while the map was made),
the second player playing the aliens (gm2, issues #313 and #314) with "Enable XCOM Equipment for Aliens in PVP" on.

ONE boot: test_alien_equip's gm2 lobby and drive on MISSION (a Medium Scout: more than one alien), both briefings up.
The casualty: V = the first living alien in the unit list gets health 0 on both machines (battle_set_unit_state, client
first, nothing sent) - the state the explosion leaves: the host settles the death when it closes its briefing. V is the
unit the second player's equip screen would open on.

  client_opens_first  The second player presses OK first: its equip screen opens while the host still reads. Then NEXT
        and PREV through all units. Then the host presses OK and V's death arrives. Cells: opens_on_living (the screen is
        not on V), pages_skip_dead (V is never shown, every other alien with an inventory is), survives_the_death (the
        second player's game still runs STAY_S after the death arrived, its screen on a living alien).
        Without the fix: the screen opens on V, and the game crashes in Inventory::drawItems() when V loses its tile.
  leave_on_equip      Both are on the equip screen, V's death state is still queued on the host (precondition: isBusy).
        The second player leaves (a crashed game counts as the leave) and comes back in a fresh process. Cells:
        host_is_told (the waiting window 62 opens within TOLD_S and offers SAVE & QUIT), rejoined (RESUME, then the
        returned player's equip screen is up on a living alien), no_late_window (both press OK, turn 1 starts, and no
        co-op window opens on the host within LATE_S). Without the fix: no window at the leave, and 62 opens at turn 1
        over a partner who is back, with no way to close it.

One EVIDENCE line per row, one PASS / FAIL line per cell. One foreground run is the result; exit 0 only when every cell
passes, else 2.
Run:  python tools/coop_test/test_alien_equip_start_casualty.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_prebattle_equip as PEQ  # noqa: E402
import test_prebattle_equip_rejoin as PER  # noqa: E402
import test_alien_equip as AE  # noqa: E402

KEY = "49118"
MISSION = "STR_MEDIUM_SCOUT"
TAG = "alien_equip_start_casualty"
SCREEN_S, STAY_S, TOLD_S, LATE_S = 15, 3, 10, 6
STATUS_DEAD, WAIT_CODE = 6, 62
ROWS = {"client_opens_first": ("opens_on_living", "pages_skip_dead", "survives_the_death"),
        "leave_on_equip": ("host_is_told", "rejoined", "no_late_window")}


def unit(gc, uid):
    return next((u for u in battle_state(gc).get("units", []) if u.get("id") == uid), {})


def alive(gc):
    return gc.proc is not None and gc.proc.poll() is None


def shown(gc):
    v = AE.iv(gc)
    return v.get("unitId") if v.get("open") else None


def page(gc, widget, n):
    seen = []
    for _ in range(n):
        gc.cmd({"cmd": "inventory_click", "widget": widget})
        time.sleep(0.15)
        seen.append(shown(gc))
    return seen


def verdict(results, row, cells, ev):
    print(f"EVIDENCE {row}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    for name in ROWS[row]:
        ok, why = cells.get(name, (False, "not reached"))
        results[f"{row}.{name}"] = bool(ok)
        print(f"{'PASS' if ok else 'FAIL'} {name}: {why}", flush=True)


def stage(host, client):
    aliens = [u for u in battle_state(host).get("units", []) if u.get("faction") == 1 and not u.get("isOut")
              and u.get("onTile") and (u.get("health") or 0) > 0]
    ids = [u["id"] for u in aliens]
    assert len(ids) >= 2, f"SETUP: {MISSION} has {ids} living aliens (want at least 2)"
    r = [gc.cmd({"cmd": "battle_set_unit_state", "unit": ids[0], "health": 0}) for gc in (client, host)]
    assert all(x.get("ok") for x in r), f"SETUP: the casualty could not be staged {r}"
    return ids[0], ids[1:]


def row_client_opens_first(host, client, dead, living, results):
    cells, ev = {}, {"dead": dead, "living": living}
    session.dismiss_client_briefing(client)
    ev["screenS"] = AE.wait_until(lambda: PEQ.screen_up(client), SCREEN_S)[1]
    ev["hostTop"], ev["opened"] = G3F.top(host), shown(client)
    cells["opens_on_living"] = (ev["opened"] in living and ev["hostTop"] == "BriefingState",
                                f"the screen opened on {ev['opened']} (dead {dead}, living {living}), host top "
                                f"{ev['hostTop']} (want its briefing)")
    n = len(living) + 1
    ev["pages"] = {w: page(client, w, n) for w in ("next", "prev")}
    seen = set(ev["pages"]["next"] + ev["pages"]["prev"])
    cells["pages_skip_dead"] = (dead not in seen and None not in seen and len(seen) >= min(2, len(living)),
                                f"NEXT / PREV showed {sorted(seen, key=str)} (want living aliens, never {dead})")
    host.ok({"cmd": "click_widget", "match": "ok"})
    ev["hostScreenS"] = AE.wait_until(lambda: PEQ.screen_up(host), SCREEN_S)[1]
    ev["hostDead"] = AE.wait_until(lambda: unit(host, dead).get("status") == STATUS_DEAD, SCREEN_S)[0]
    try:
        ev["clientDead"] = AE.wait_until(lambda: unit(client, dead).get("status") == STATUS_DEAD, SCREEN_S)[0]
        time.sleep(STAY_S)
        ev["after"] = shown(client)
    except Exception as e:  # the game is gone
        ev["clientError"] = str(e)[:200]
    if "clientError" in ev:
        AE.wait_until(lambda: not alive(client), SCREEN_S)
    ev["clientRuns"] = alive(client)
    cells["survives_the_death"] = (ev["clientRuns"] and ev.get("clientDead") and ev.get("after") in living,
                                   f"client runs {ev['clientRuns']}, death arrived {ev.get('clientDead')}, screen on "
                                   f"{ev.get('after')} {ev.get('clientError', '')}")
    verdict(results, "client_opens_first", cells, ev)


def row_leave_on_equip(host, client, clients, living, results):
    cells, ev, rec = {}, {}, {}
    b = battle_state(host)
    ev["hostBusy"] = [b.get("isBusy"), b.get("pendingStates")]
    assert b.get("isBusy") is True, f"SETUP: the death state is not queued on the host {ev}"
    if alive(client):
        client.cmd({"cmd": "disconnect_to_menu"})
    told, ev["toldS"] = AE.wait_until(lambda: PER.host_paused(host), TOLD_S)
    d = host.cmd({"cmd": "coop_dialog_info"})
    ev["62"] = {k: d.get(k) for k in ("code", "title", "backVisible", "saveQuitVisible")}
    cells["host_is_told"] = (told and "reconnect" in (d.get("title") or "") and d.get("saveQuitVisible") is True,
                             f"the host's window at the leave: {ev['62']}, stack {G3F.stack(host)}")
    try:
        rj = PER.rejoin_and_resume(host, {"clients": clients, "port": KEY}, TAG, rec)
        up, _ = AE.wait_until(lambda: PEQ.screen_up(rj), SCREEN_S)
        ev["rejoin"] = rec
        cells["rejoined"] = (rec.get("resumed") and up and shown(rj) in living,
                             f"resumed {rec.get('resumed')}, equip screen {up} on {shown(rj) if up else None}")
        bar = {}
        started, why = AE.barrier(host, rj, host, rj, bar)
        t0, late = time.time(), None
        while time.time() - t0 < LATE_S and late is None:
            if "CoopState" in G3F.stack(host):
                late = host.cmd({"cmd": "coop_dialog_info"})
            time.sleep(0.25)
        ev["late"] = late and {k: late.get(k) for k in ("code", "title", "backVisible", "saveQuitVisible")}
        cells["no_late_window"] = (started and late is None, f"turn 1: {why}; window on the host: {ev['late']}")
    except Exception as e:
        ev["error"] = f"{type(e).__name__}: {e}"[:400]
    verdict(results, "leave_on_equip", cells, ev)


def main():
    t0, results, clients = time.time(), {}, []
    host = GameClient("host", None, make_user_dir(TAG + "_host", options=AE.HOST_OPTIONS))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    AE.MISSION = MISSION
    try:
        AE.bring_up(host, client, KEY, "client", TAG, 1)
        dead, living = stage(host, client)
        row_client_opens_first(host, client, dead, living, results)
        row_leave_on_equip(host, client, clients, living, results)
    except Exception as e:
        print(f"FAIL run: {type(e).__name__}: {str(e)[:600]}", flush=True)
        results["run"] = False
    finally:
        for gc in clients + [client, host]:
            try:
                gc.kill()
            except Exception:
                pass
    want = [f"{r}.{c}" for r, cs in ROWS.items() for c in cs]
    bad = [c for c in want if not results.get(c)] + [k for k in results if k not in want]
    print(f"\n{TAG}: {len(want) - len(bad)}/{len(want)} cells passed (fail={bad}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
