"""test_client_large_unit_walk_camera.py: the second player's machine (the client) keeps drawing its map while a
Cyberdisc (a 2x2 unit) walks in its view during the alien turn.

On the client, a walking unit is drawn by its walk replay. When the step's `walk_step` envelope arrives, the replay
switches to drawing the unit from the step's destination, and the camera follows the walker (it sets the view level,
and centres on a walker that is visible and off screen). Both camera moves draw the map at once. A 2x2 unit drawn from
its destination while it still stands on the tile it leaves gets a negative body part, so its sprite frame is missing
and the draw throws. The throw leaves the map surface locked, so SDL refuses every later blit of the map (the map area
stays black while the rest of the screen draws), and the next frame's draw throws again outside any handler (the
client crashes). Both are what a player reported: a black map after an end turn, and a crash at end turn when the save
of that battle was resumed.

Fixture: tools/coop_test/fixtures/terror_cyberdisc_walk.sav, the player's save (a Terror Site battle on turn 3, the
second player's go in traditional turns), committed unedited. Its saved RNG makes the alien turn the same on every
run: a Cyberdisc walks south through (29,14,0) and (29,15,0) in the client's view.

Boot (lobby key 48245, user dirs large_unit_walk_host / _client): the host gets the fixture, the client an EMPTY dir.
The host loads it, hosts as "Player", the client joins as "Player3", the host presses RESUME. The client presses END
TURN (its go ends the player side), and each machine closes a NextTurnState whenever one is on top, as its player
would, until both are back on the player side.
  resumed           both machines in the battle (phase Active), BattlescapeState on top, turn 3 side 0, activeSeat 1
                    (the client's go), and at least one live Cyberdisc (type CYBERDISC_TYPE)
  client_survives   through the alien turn the client never logs [FATAL] and keeps answering commands
  alien_turn_done   both machines reach turn 4, side 0 within TURN_S
  cyberdisc_walked  a Cyberdisc's host position changed during the alien turn, and every Cyberdisc stands on the
                    same tile on both machines
  map_drawn         on the client, at the player side: the map is drawn (hiddenMovementShown true) and its surface is
                    not left locked (mapSurfaceLocked 0)
  common            every hash bucket EQUAL, desyncSeen false on both, no new crash file (a draw throw inside the
                    client's network apply writes one: "Exception in updateCoopTask")

One EVIDENCE line, then one PASS / FAIL line per cell. A cell whose precondition failed FAILs "not reached". One run is
the result, no skip path. Exit 0 only when every cell passes, else 2. Run it in the foreground to completion.

Run:  python tools/coop_test/test_client_large_unit_walk_camera.py
"""

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

SILENT_SKIP = "loads a file that was saved for two players, and nobody else may join that campaign"

FIXTURE = os.path.join(HERE, "fixtures", "terror_cyberdisc_walk.sav")
SAVE = os.path.basename(FIXTURE)
KEY = "48245"
HOST_NAME, CLIENT_NAME = "Player", "Player3"     # the save's coopPlayers
SAVED_TURN, CLIENT_SEAT = 3, 1                   # the save's turn and coopActiveSeat (the client's go)
CYBERDISC_TYPE = "STR_CYBERDISC_TERRORIST"
TOPS_S, TURN_S = 60, 150
CELLS = ("resumed", "client_survives", "alien_turn_done", "cyberdisc_walked", "map_drawn", "common")


def short(e, n=400):
    s = f"{type(e).__name__}: {e}"
    return s if len(s) <= n else s[:n] + "..."


def log_lines(gc):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
            return f.read().splitlines()
    except OSError:
        return []


def fatal_lines(gc):
    return [ln.split("\t")[-1][:300] for ln in log_lines(gc) if "[FATAL]" in ln][:3]


def cyberdiscs(gc):
    return {u["id"]: (u.get("x"), u.get("y"), u.get("z")) for u in battle_state(gc).get("units", [])
            if u.get("type") == CYBERDISC_TYPE and not u.get("isOut")}


def view(gc):
    b, e = battle_state(gc), event_state(gc)
    return {"inBattle": b.get("inBattle"), "phase": b.get("phase"), "turn": b.get("turn"), "side": b.get("side"),
            "activeSeat": (e.get("coopEndTurnTally") or {}).get("activeSeat"), "top": session.top_state(gc),
            "hiddenMovementShown": b.get("hiddenMovementShown"), "mapSurfaceLocked": b.get("mapSurfaceLocked"),
            "desyncSeen": e.get("desyncSeen")}


def close_next_turn(gc):
    st = gc.cmd({"cmd": "get_state"}).get("states") or []
    if st and "NextTurnState" in st[-1]:
        return gc.cmd({"cmd": "close_nextturn"}).get("ok")
    return None


def run(host, client, cells, ev):
    session.resume_campaign_battle(host, client, SAVE, port=KEY, host_name=HOST_NAME, client_name=CLIENT_NAME)
    session.press_back_when_shown(host, "host RESUME", codes=(60, 62))
    t0 = time.time()
    while time.time() - t0 < TOPS_S and not all(session.top_state(gc) == "BattlescapeState" for gc in (host, client)):
        time.sleep(0.1)
    v0 = {gc.name: view(gc) for gc in (host, client)}
    cd0 = {gc.name: cyberdiscs(gc) for gc in (host, client)}
    ev["resumed"] = {"view": v0, "cyberdiscs": cd0, "topsS": round(time.time() - t0, 2)}
    ok = all(v["inBattle"] and v["phase"] == "Active" and v["top"] == "BattlescapeState" and v["turn"] == SAVED_TURN
             and v["side"] == 0 and v["activeSeat"] == CLIENT_SEAT for v in v0.values()) and bool(cd0["host"])
    cells["resumed"] = (ok, f"(phase, top, turn, side, activeSeat) "
                            f"{[(v['phase'], v['top'], v['turn'], v['side'], v['activeSeat']) for v in v0.values()]} "
                            f"(want Active, BattlescapeState, {SAVED_TURN}, 0, {CLIENT_SEAT} on both); host "
                            f"Cyberdiscs {cd0['host']} (want at least one)")
    if not ok:
        raise RuntimeError("resumed failed")

    client.ok({"cmd": "battle_action", "action": "end_turn_button"})
    t0, dead, samples, last = time.time(), None, [], None
    while time.time() - t0 < TURN_S:
        fatal = fatal_lines(client)
        if fatal:
            dead = {"fatal": fatal, "s": round(time.time() - t0, 2)}
            break
        try:
            vs = (view(host), view(client))
            for gc in (host, client):
                close_next_turn(gc)
        except Exception as e:
            dead = {"error": short(e), "fatal": fatal_lines(client), "s": round(time.time() - t0, 2)}
            break
        cur = [(v["turn"], v["side"], v["top"]) for v in vs]
        if cur != last:
            samples.append([round(time.time() - t0, 2)] + cur)
            last = cur
        if all(v["turn"] == SAVED_TURN + 1 and v["side"] == 0 and v["top"] == "BattlescapeState" for v in vs):
            break
        time.sleep(0.1)
    ev["alienTurn"] = {"s": round(time.time() - t0, 2), "samples": samples[-12:], "dead": dead}
    cells["client_survives"] = (dead is None, f"client {dead} (want no [FATAL] and every command answered)"
                                if dead else "the client logged no [FATAL] and answered every command")
    if dead:
        raise RuntimeError("client_survives failed")
    session.wait_host_idle(host, client, timeout=30)
    v1 = {gc.name: view(gc) for gc in (host, client)}
    ev["after"] = v1
    ok = all(v["turn"] == SAVED_TURN + 1 and v["side"] == 0 for v in v1.values())
    cells["alien_turn_done"] = (ok, f"(turn, side) {[(v['turn'], v['side']) for v in v1.values()]} after "
                                    f"{ev['alienTurn']['s']} s (want ({SAVED_TURN + 1}, 0) on both within {TURN_S} s)")
    cd1 = {gc.name: cyberdiscs(gc) for gc in (host, client)}
    ev["cyberdiscsAfter"] = cd1
    moved = sorted(i for i, p in cd1["host"].items() if cd0["host"].get(i) not in (None, p))
    cells["cyberdisc_walked"] = (bool(moved) and cd1["host"] == cd1["client"],
                                 f"host Cyberdiscs {cd0['host']} -> {cd1['host']} (moved {moved}, want at least one); "
                                 f"client {cd1['client']} (want the host's)")
    vc = v1["client"]
    cells["map_drawn"] = (vc["hiddenMovementShown"] is True and vc["mapSurfaceLocked"] == 0,
                          f"client hiddenMovementShown {vc['hiddenMovementShown']} (want True), mapSurfaceLocked "
                          f"{vc['mapSurfaceLocked']} (want 0)")
    try:
        session.assert_hash_clean(host, client, full=True, what="after the alien turn")
        cells["hash"] = (True, "all buckets EQUAL")
    except AssertionError as e:
        cells["hash"] = (False, short(e, 500))


def main():
    t_start = time.time()
    crash0 = session._crash_log_snapshot()
    host = GameClient("host", None, make_user_dir("large_unit_walk_host", saves=(FIXTURE,)))
    client = GameClient("client", None, make_user_dir("large_unit_walk_client"))
    cells, ev = {}, {}
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        run(host, client, cells, ev)
        ds = [event_state(gc).get("desyncSeen") for gc in (host, client)]
        ev["desyncSeen"] = ds
    except Exception as e:
        ev["error"] = short(e, 600)
    finally:
        for gc in (host, client):
            try:
                if gc.proc is not None and gc.proc.poll() is None:
                    gc.shutdown()
            except Exception as e:
                print(f"[large_unit_walk] shutdown {gc.name}: {short(e, 200)}", flush=True)
    crash = sorted(session._crash_log_snapshot() - crash0)
    ev["newCrashFiles"] = crash
    if "hash" in cells or crash:
        hash_ok, hash_detail = cells.pop("hash", (False, "not reached"))
        ds = ev.get("desyncSeen")
        cells["common"] = (hash_ok and ds == [False, False] and not crash,
                           f"hash {hash_detail}; desyncSeen {ds} (want [False, False]); new crash files {crash} "
                           f"(want none)")
    print(f"EVIDENCE large_unit_walk: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    fails = 0
    for name in CELLS:
        ok, detail = cells.get(name, (False, f"not reached: {ev.get('error')}"))
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)
    print(f"\ntest_client_large_unit_walk_camera: {'PASS' if not fails else 'FAIL'} ({fails} of {len(CELLS)} cells "
          f"failed) in {time.time() - t_start:.1f}s", flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
