"""test_skirmish_client_squad.py: in a co-op Custom Battle (NEW BATTLE > COOP) the soldier the second player (the
client) chooses in its own EQUIP CRAFT joins the host's craft, seated for the client.

The host locks the craft (EQUIP CRAFT -> confirm), and the client's lobby then offers EQUIP CRAFT on the client's own
local craft. Before #212 the soldiers the client seated there reached the host through the legacy changeHost file
transfer (MAP_RESULT_HOST -> setClientSoldiers -> CoopState::loadWorld(111)); the host-authoritative battle start
dropped that path and put nothing in its place, so the battle held the host's crew alone: the client had no unit,
skipped its pre-battle equip screen and watched. Now the client sends its craft's crew (custom_battle_squad) once it
opened EQUIP CRAFT, and the host merges it onto its craft right before generation (coopMergeCustomBattleSquads).

ONE boot, test_skirmish_flow's lobby path with no harness seating (no newbattle_seat_soldier), lobby key 47764.
Staging: the host locks the craft and keeps ONE soldier on it; the client opens its EQUIP CRAFT and keeps ONE soldier
on its own craft; the host starts the battle (newbattle_ok) and both machines go through the battle entry spine.
Cells:
  staged   (precondition) the host's craft and the client's craft each carry exactly one soldier.
  squad    the battle holds two player soldiers on both machines: one seated for the host (coop 0) and one for the
           client (coop 1).
  equip    the host's pre-battle equip record counts the client's seat (equip.counted[1] true): the client had its
           own soldier to equip, as the host did.
  common   hash_now full: every bucket EQUAL; desyncSeen false on both; no new crash file.

One EVIDENCE line, one PASS / FAIL line per cell. One run is the result, no skip path. Exit 0 only when every cell
passes, else 2. Without the fix squad and equip FAIL (one soldier, the host's; the client's seat counts nothing).

Run:  python tools/coop_test/test_skirmish_client_squad.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state, assert_hash_clean  # noqa: E402
import test_host_combat as HC  # noqa: E402

KEY = "47764"                     # this file's lobby key
CONFIRM_EQUIP_CRAFT = 557         # CoopState COOP_DLG_CONFIRM_EQUIP_CRAFT
STEP_S = 60
CELLS = ("staged", "squad", "equip", "common")


def stack(gc):
    return [s.replace("class OpenXcom::", "") for s in session.states(gc)]


def top(gc):
    st = stack(gc)
    return st[-1] if st else None


def lobby(gc):
    return gc.cmd({"cmd": "lobby_state"})


def craft_crew(gc):
    """(base name, craft id, [crew soldier ids], [other soldier ids]) of this machine's Custom Battle base."""
    b = (gc.cmd({"cmd": "get_soldiers"}).get("bases") or [{}])[0]
    crew = [s for s in b.get("soldiers") or [] if s.get("craftId") not in (None, -1)]
    craft_id = crew[0]["craftId"] if crew else None
    rest = [s["id"] for s in b.get("soldiers") or [] if s.get("craftId") in (None, -1)]
    return b.get("name"), craft_id, [s["id"] for s in crew], rest


def keep_one(gc, what):
    """Leave exactly one soldier on this machine's craft (the first crew member), through the real toggle path."""
    base, craft_id, crew, rest = craft_crew(gc)
    assert craft_id is not None, f"FIXTURE: {what} craft has no crew to keep one of (base {base})"
    for sid in crew[1:]:
        r = gc.cmd({"cmd": "craft_assign", "soldier_id": sid, "craft_id": craft_id, "base": base, "on": False})
        assert r.get("ok"), f"FIXTURE: {what} craft_assign off soldier {sid}: {r}"
    return {"base": base, "craftId": craft_id, "kept": crew[0], "removed": crew[1:], "after": craft_crew(gc)[2]}


def common(host, client, crash0):
    try:
        assert_hash_clean(host, client, full=True, what="skirmish_client_squad common")
        hashed = "all buckets EQUAL"
    except AssertionError as e:
        hashed = str(e)[:400]
    ds = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    crash = sorted(session._crash_log_snapshot() - crash0)
    return (hashed == "all buckets EQUAL" and ds == [False, False] and not crash,
            f"hash {hashed}; desyncSeen host/client {ds} (want False/False); new crash files {crash} (want none)")


def run(host, client, crash0, ev):
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    # the host steps out to the battle settings and locks the craft (EQUIP CRAFT -> confirm)
    host.ok({"cmd": "lobby_action"})
    host.wait_for("host at battle settings", lambda: (top(host) == "NewBattleState") or None, timeout=STEP_S)
    host.ok({"cmd": "newbattle_equip"})
    host.wait_for("host confirm-craft gate", lambda: (lambda d: d if d.get("code") == CONFIRM_EQUIP_CRAFT else None)(
        host.cmd({"cmd": "coop_dialog_info"})), timeout=20)
    host.ok({"cmd": "coop_dialog_yes"})
    host.wait_for("host craft screen", lambda: session.has_state(host, "CraftInfoState"), timeout=20)
    ev["host"] = keep_one(host, "host")
    host.ok({"cmd": "dismiss_popup"})
    host.wait_for("host back at battle settings", lambda: (top(host) == "NewBattleState") or None, timeout=20)
    # the client opens its own EQUIP CRAFT from the lobby and keeps one soldier on its craft
    client.wait_for("client EQUIP CRAFT offered", lambda: lobby(client).get("buttonVisible") or None, timeout=30)
    client.ok({"cmd": "lobby_action"})
    client.wait_for("client craft screen", lambda: session.has_state(client, "CraftInfoState"), timeout=20)
    ev["client"] = keep_one(client, "client")
    client.ok({"cmd": "dismiss_popup"})
    client.wait_for("client back in the lobby", lambda: (top(client) == "LobbyMenu") or None, timeout=20)
    time.sleep(1.5)  # the client's squad census runs every 500 ms
    staged = len(ev["host"]["after"]) == 1 and len(ev["client"]["after"]) == 1
    cells = {"staged": (staged, f"host craft crew {ev['host']['after']}, client craft crew {ev['client']['after']} "
                                f"(want one each)")}
    # the battle: the host's OK, then both machines through briefing, pre-battle equip and turn 1
    host.ok({"cmd": "newbattle_ok"})
    entry_err = None
    try:
        session.briefings_to_battlescape(host, client)
    except Exception as e:
        entry_err = f"{type(e).__name__}: {str(e)[:500]}"
    ev["entryError"] = entry_err
    seats = {}
    for gc in (host, client):
        units = [u for u in battle_state(gc).get("units") or [] if u.get("faction") == 0 and not u.get("isOut")]
        seats[gc.name] = sorted((u.get("coop"), u.get("id")) for u in units)
    ev["seats"] = seats
    want = lambda s: len(s) == 2 and sorted(x[0] for x in s) == [0, 1]  # noqa: E731
    cells["squad"] = (entry_err is None and want(seats["host"]) and want(seats["client"]),
                      f"player soldiers (seat, id) host {seats['host']} client {seats['client']} (want two, seats 0 "
                      f"and 1, on both); battle entry error {entry_err}")
    counted = (event_state(host).get("equip") or {}).get("counted") or []
    ev["equipCounted"] = counted
    cells["equip"] = (len(counted) > 1 and counted[1] is True,
                      f"host equip.counted {counted} (want seat 1 true: the client had its soldier to equip)")
    cells["common"] = common(host, client, crash0)
    return cells


def main():
    t0 = time.time()
    crash0 = session._crash_log_snapshot()
    host = GameClient("host", 49978, make_user_dir("skirmish_client_squad_host"))
    client = GameClient("client", 49979, make_user_dir("skirmish_client_squad_client"))
    ev, failed = {}, []
    try:
        try:
            cells = run(host, client, crash0, ev)
        except Exception as e:
            cells, ev["error"] = {}, f"{type(e).__name__}: {str(e)[:800]}"
        print(f"EVIDENCE skirmish_client_squad: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
        for c in CELLS:
            ok, detail = cells.get(c, (False, "not reached"))
            print(f"{'PASS' if ok else 'FAIL'} {c}: {detail}", flush=True)
            if not ok:
                failed.append(c)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[skirmish_client_squad] shutdown {gc.name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
    print(f"\ntest_skirmish_client_squad: {len(CELLS) - len(failed)}/{len(CELLS)} cells passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
