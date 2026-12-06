"""test_client_walk_drop.py: the second player's machine (the client) keeps drawing a soldier that walks off a ledge and
drops one level, and does not crash.

A unit that steps onto a tile with no floor drops to the level below as the next step of the same walk. Vanilla moves
it straight down: BattleUnit::startWalking keeps the body facing (0-7), puts the down direction (Pathfinding::DIR_DOWN,
9) in the vertical direction and sets status FLYING. The host streams that step as a `walk_step` with `dir` 9. The
client draws a walk step with its walk replay, which used the step's `dir` as the body facing and drew status WALKING.
A walking soldier's legs frame is 56 + 24 x facing + phase, so facing 9 asks for frames 272-279 of a 275-frame sprite
sheet (a civilian's walking frame, 8 + 8 x facing + phase, is past its 76 frames too). The sprite throws "Frame(s)
missing" in the next frame's map draw, outside any handler, and the client crashes. A player saw it when a civilian
dropped through a floor during the alien turn of a terror mission.

ONE boot: test_host_combat's roster-pinned terror skirmish (STR_TERROR_MISSION, map seed 1), lobby key 48249, aliens
and civilians pinned. The client's soldier (8) stands on the upper floor at LEDGE facing west, the tile west of it
(AIR) has no floor, and GROUND below AIR has one. Both cameras are centred on AIR at level 1. The client orders a walk
to GROUND; the path is LEDGE -> AIR (west) -> GROUND (straight down).
If the map changes, the boot's map fingerprint check fails. Another ledge must meet the same rule: an upper-floor tile
with a floor and no object, beside a floorless tile with no wall between them, over a ground tile with a floor, no
object and no unit, where path_probe reports a 2-step path.

Cells:
  drop          (precondition) the host walked the soldier LEDGE -> AIR -> GROUND, the second step straight down
                (walk record dir 9), and it stands on GROUND on the host.
  client_alive  the client process still runs, never logged [FATAL] and answered every command.
  client_drawn  the client stands the soldier on GROUND, enqueued one walk replay per step (2), and drew the soldier
                moving during the walk (drawProbe movingCover).
  common        hash_now full: every bucket EQUAL; desyncSeen false on both; no new crash file.

One EVIDENCE line, then one PASS / FAIL line per cell. A cell whose precondition failed FAILs "not reached". One run is
the result, no skip path. Exit 0 only when every cell passes, else 2. Run it in the foreground to completion.

Run:  python tools/coop_test/test_client_walk_drop.py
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
import test_client_shoot as CSH  # noqa: E402

KEY = "48249"
C_ID = 8
TU_MAX = 255
LEDGE, AIR, GROUND = (30, 45, 1), (29, 45, 1), (29, 45, 0)
FACE_WEST, DIR_DOWN = 6, 9
WALK_S = 20
CELLS = ("drop", "client_alive", "client_drawn", "common")


def short(e, n=400):
    s = f"{type(e).__name__}: {e}"
    return s if len(s) <= n else s[:n] + "..."


def upos(u):
    return (u.get("x"), u.get("y"), u.get("z")) if u else None


def unit_at(gc, uid):
    return upos(session.units_by_id(battle_state(gc)).get(uid))


def fatal_lines(gc):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
            return [ln.split("\t")[-1][:300] for ln in f if "[FATAL]" in ln][:3]
    except OSError:
        return []


def client_dead(client):
    """None while the client process runs and logged no [FATAL], else what was seen."""
    rc = client.proc.poll() if client.proc is not None else None
    fatal = fatal_lines(client)
    return {"returncode": rc, "fatal": fatal} if rc is not None or fatal else None


def bring_up(host, client):
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    seated = {}
    session.drive_to_battlescape(host, client, seated, mission=HC.MISSION, seat_count=2,
                                 pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": HC.SEED_MAP}))
    pinned = session.pin_ai_neutral(host, client, tag="client_walk_drop")
    session.wait_host_idle(host, client, timeout=WALK_S)
    assert_hash_clean(host, client, full=True, what="client_walk_drop bring-up")
    fps = [battle_state(gc).get("mapFingerprint") for gc in (host, client)]
    assert fps == [HC.MAP_FP, HC.MAP_FP], f"mapFingerprint host/client {fps} (want {HC.MAP_FP})"
    assert seated.get("soldierIds") == [C_ID, 9] and pinned, f"seated {seated.get('soldierIds')} pinned {pinned}"


def run(host, client, cells, ev):
    ev["place"] = CSH.place(host, client, C_ID, LEDGE, FACE_WEST)
    ev["tu"] = CSH.set_tu_both(host, client, C_ID, TU_MAX)
    pr = host.cmd({"cmd": "path_probe", "unit": C_ID, "x": GROUND[0], "y": GROUND[1], "z": GROUND[2]})
    ev["pathProbe"] = {k: pr.get(k) for k in ("reachable", "steps", "endX", "endY", "endZ", "error")}
    if not (pr.get("reachable") and pr.get("steps") == 2):
        cells["drop"] = (False, f"path_probe {LEDGE} -> {GROUND}: {ev['pathProbe']} (want reachable in 2 steps)")
        raise RuntimeError("drop premise failed")
    for gc in (host, client):
        HC.stage_camera(gc, AIR)
    time.sleep(0.3)
    d0 = event_state(client).get("drawProbe") or {}
    g0 = event_state(client).get("ghostEnqueued") or 0
    prev = session.walk_action_id(host)
    ev["intent"] = session.send_walk(client, C_ID, GROUND)

    t0, dead, at = time.time(), None, None
    while time.time() - t0 < WALK_S:
        dead = client_dead(client)
        if dead:
            break
        try:
            at = (unit_at(host, C_ID), unit_at(client, C_ID))
            done = (at == (GROUND, GROUND) and (event_state(client).get("ghostQueueDepth") or 0) == 0
                    and (session.last_walk(host) or {}).get("actionId", 0) != prev
                    and (session.last_walk(host) or {}).get("active") is False)
        except Exception as e:
            dead = {"error": short(e), **(client_dead(client) or {})}
            break
        if done:
            break
        time.sleep(0.05)
    ev["walkS"], ev["at"], ev["dead"] = round(time.time() - t0, 2), at, dead

    hw = session.last_walk(host) or {}
    steps = [(tuple(s["from"][k] for k in "xyz"), s.get("dir"), tuple(s["to"][k] for k in "xyz"))
             for s in hw.get("steps") or []]
    ev["hostSteps"] = steps
    host_at = unit_at(host, C_ID)
    want = [(LEDGE, FACE_WEST, AIR), (AIR, DIR_DOWN, GROUND)]
    cells["drop"] = (hw.get("actionId", 0) != prev and steps == want and host_at == GROUND,
                     f"host walk steps {steps} (want {want}); soldier on {host_at} on the host (want {GROUND})")

    if dead is None:
        dead = client_dead(client)
    cells["client_alive"] = (dead is None, f"client {dead} (want running, no [FATAL], every command answered)"
                             if dead else "the client runs, logged no [FATAL] and answered every command")
    if dead:
        raise RuntimeError("client_alive failed")

    session.wait_host_idle(host, client, timeout=WALK_S)
    d1 = event_state(client).get("drawProbe") or {}
    g1 = event_state(client).get("ghostEnqueued") or 0
    f0 = d0.get("frame") or 0
    moving = [c[2] for c in (d1.get("movingCover") or []) if c[0] >= f0 and c[1] == C_ID]
    client_at = unit_at(client, C_ID)
    ev.update(clientGhosts=g1 - g0, movingFrames=len(moving))
    cells["client_drawn"] = (client_at == GROUND and g1 - g0 == 2 and len(moving) > 0,
                             f"client soldier on {client_at} (want {GROUND}); walk replays {g1 - g0} (want 2); "
                             f"frames drawn moving {len(moving)} (want > 0)")
    try:
        assert_hash_clean(host, client, full=True, what="client_walk_drop after the walk")
        cells["hash"] = (True, "all buckets EQUAL")
    except AssertionError as e:
        cells["hash"] = (False, short(e, 500))


def main():
    t_start = time.time()
    crash0 = session._crash_log_snapshot()
    host = GameClient("host", None, make_user_dir("client_walk_drop_host", options={"coopGhostStepper": True}))
    client = GameClient("client", None, make_user_dir("client_walk_drop_client", options={"coopGhostStepper": True}))
    cells, ev = {}, {}
    try:
        bring_up(host, client)
        run(host, client, cells, ev)
        ev["desyncSeen"] = [event_state(gc).get("desyncSeen") for gc in (host, client)]
    except Exception as e:
        ev["error"] = short(e, 600)
    finally:
        for gc in (host, client):
            try:
                if gc.proc is not None and gc.proc.poll() is None:
                    gc.shutdown()
            except Exception as e:
                print(f"[client_walk_drop] shutdown {gc.name}: {short(e, 200)}", flush=True)
    crash = sorted(session._crash_log_snapshot() - crash0)
    ev["newCrashFiles"] = crash
    if "hash" in cells or crash:
        hash_ok, hash_detail = cells.pop("hash", (False, "not reached"))
        ds = ev.get("desyncSeen")
        cells["common"] = (hash_ok and ds == [False, False] and not crash,
                           f"hash {hash_detail}; desyncSeen {ds} (want [False, False]); new crash files {crash} "
                           f"(want none)")
    print(f"EVIDENCE client_walk_drop: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    fails = 0
    for name in CELLS:
        ok, detail = cells.get(name, (False, f"not reached: {ev.get('error')}"))
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)
    print(f"\ntest_client_walk_drop: {'PASS' if not fails else 'FAIL'} ({fails} of {len(CELLS)} cells failed) in "
          f"{time.time() - t_start:.1f}s", flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
