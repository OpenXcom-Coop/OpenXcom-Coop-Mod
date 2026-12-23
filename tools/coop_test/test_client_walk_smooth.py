"""test_client_walk_smooth.py: the second player's machine (the client) shows a soldier the host walks out of the craft
as ONE smooth walk, step after step, without the walker stopping on a tile between two steps.

The client shows a partner's walk as a display-only replay (CoopGhost's walk ghost): the host emits one `walk_step` per
step it completed, and the client animates that step over a fixed duration (vanilla's frames for the step times the
walker's seat pace). The walk looks smooth only when the next step's ghost starts as the previous one ends. If the next
step arrives late (the host emits it late, the network or the client's pump holds it, or the client's main loop
stalls), the walker stands still on the tile in between; if it arrives early, the running ghost is cut and the walker
jumps.

Probe: event_state `walkTiming` (TEST-ONLY, CoopDelta.h): wall-clock stamps (one clock on one machine, so host and
client stamps compare) of each step's host start and emit, the client's receipt, apply and ghost start (with the ghost
duration fixed then), and each machine's main-loop frame gaps of 50 ms or more.

The fix: the host sends the display-only `walk_start` cue when it STARTS a step (coopOnWalkStepStarted), and the
client starts the step's ghost on it; the `walk_step` ev then takes the running ghost over. Without it the client
starts each step only when the host has finished it, one step late, and stands still wherever a longer step (a turn,
a diagonal) follows a shorter one: lag, stall and cut FAIL, every other cell passes.

ONE boot: test_ai_origins's default NEW BATTLE (STR_UFO_GROUND_ASSAULT, small scout, roster and map seed 1), lobby
key 47731, aliens pinned, ghost stepper on. One row:
  host_walk_out  the host's real-UI walk of its soldier 8 out of the Skyranger down the front ramp (14-15, 16-18, 0)
                 onto the ground, then under the craft to its rear landing gear: DEST (14,24,0) beside the gear leg
                 (14,25,0), 8 steps. The client seat holds the two soldiers at the back of the craft (13, 14), so
                 soldier 8 stands on the top of the ramp with nothing in its way. Both cameras start on the walker,
                 and the host must walk every step animated (an off-screen walk runs instantly in vanilla).
Cells:
  walk     (precondition) the walker reached the destination on both machines; the host emitted >= MIN_STEPS steps and
           the client received and applied every one of them, in step order.
  latency  every step's client `walk_step` apply comes at most LATENCY_MS after the host emitted it.
  lag      the client starts showing every step at most LAG_MS after the host started it: start(k) - hstart(k), where
           start is the client ghost's start (its `walk_start` cue, else the `walk_step` apply) and hstart the host's
           step start (its `walk_start` cue, else its `walk_step` emit less the step's frames).
  stall    from one step to the next the client's walker takes at most STALL_MS longer than the host's did (the host
           also stands while it turns, and one late frame makes its step longer): (start(k+1) - start(k)) -
           (hstart(k+1) - hstart(k)) <= STALL_MS. A main-loop gap of the client between the two starts (at most
           FRAME_GAP_MS, the frames cell) is the machine's and is taken off.
  cut      no ghost is cut more than CUT_MS before its end: (start(k) + ghostMs(k)) - start(k+1) <= CUT_MS.
  frames   the client's main loop ran no frame gap over FRAME_GAP_MS during the walk.
  common   hash_now full: every bucket EQUAL; desyncSeen false on both; no new crash file.

One EVIDENCE line (every step's emit / rx / apply / ghostMs, the latencies, stalls and the frame gaps), one PASS / FAIL
line per cell. One run is the result, no skip path. Exit 0 only when every cell passes, else 2. Run it in the
foreground to completion.

Run:  python tools/coop_test/test_client_walk_smooth.py
Watch it (two game windows, 5 s holds before and after the walk):
      $env:OXC_HARNESS_WINDOWED = "1"; python tools/coop_test/test_client_walk_smooth.py --watch 5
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
import test_seat_pacing as SPC  # noqa: E402

KEY = "47731"                     # this file's lobby key
CLIENT_INDEXES = (5, 6)           # the roster indexes seated to the client: the two soldiers at the back of the craft
SEATED = [13, 14]                 # their soldier ids
WALKER = 8                        # the host's soldier at the front of the craft, on the top of its ramp
SEED_MAP = 1                      # test_ai_origins': set_seed in pre_ok right before newbattle_ok
MAP_FP = -4.48310638993e+18       # test_ai_origins' default NEW BATTLE map (STR_UFO_GROUND_ASSAULT, small scout)
TU_MAX = 255
STEP_S = 40
MIN_STEPS = 4
DEST = (14, 24, 0)                # on the ground under the craft, beside its rear landing gear (14,25,0): 8 steps
LATENCY_MS = 120                  # emit -> apply, one machine, loopback
LAG_MS = 120                      # the client starting a step after the host started it
STALL_MS = 60                     # the walker standing between two steps longer than the host's
CUT_MS = 60                       # a ghost cut short by the next step
FRAME_GAP_MS = 120                # one client main-loop frame
ROW = "host_walk_out"
CELLS = ("walk", "latency", "lag", "stall", "cut", "frames", "common")


def units(gc):
    return session.units_by_id(battle_state(gc))


def upos(u):
    return (u.get("x"), u.get("y"), u.get("z")) if u else None


def timing(gc):
    return event_state(gc).get("walkTiming") or {}


def wait_until(pred, timeout, interval=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True, round(time.time() - t0, 2)
        time.sleep(interval)
    return bool(pred()), round(time.time() - t0, 2)


def common(host, client, crash0):
    try:
        assert_hash_clean(host, client, full=True, what="client_walk_smooth common")
        hashed = "all buckets EQUAL"
    except AssertionError as e:
        hashed = str(e)[:400]
    ds = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    crash = sorted(session._crash_log_snapshot() - crash0)
    return (hashed == "all buckets EQUAL" and ds == [False, False] and not crash,
            f"hash {hashed}; desyncSeen host/client {ds} (want False/False); new crash files {crash} (want none)")


def seat_back(host, seated):
    """The client seat gets the craft's two BACK soldiers (roster indexes CLIENT_INDEXES), so the soldiers at its front,
    on the top of the ramp, are the host's and nothing stands between WALKER and the way out."""
    ids = []
    for i in CLIENT_INDEXES:
        r = host.cmd({"cmd": "newbattle_seat_soldier", "seat": session.COOP_SEAT_1, "index": i})
        assert r.get("ok"), f"FIXTURE: newbattle_seat_soldier index {i} to the client seat: {r}"
        ids.append(r["soldierId"])
    seated["soldierIds"] = ids


def bring_up(host, client):
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    seated, mine = {}, {}
    session.drive_to_battlescape(host, client, seated, seat_client=False, pre_seat=lambda h: seat_back(h, mine),
                                 pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": SEED_MAP}))
    pinned = session.pin_ai_neutral(host, client, tag="client_walk_smooth")
    session.wait_host_idle(host, client, timeout=STEP_S)
    assert_hash_clean(host, client, full=True, what="client_walk_smooth bring-up")
    fps = [battle_state(gc).get("mapFingerprint") for gc in (host, client)]
    assert fps == [MAP_FP, MAP_FP], f"mapFingerprint host/client {fps} (want {MAP_FP})"
    assert mine.get("soldierIds") == SEATED and pinned, f"seated {mine.get('soldierIds')} pinned {pinned}"
    print(f"[client_walk_smooth] boot ok: MAP_FP {fps[0]!r} seated {SEATED} pinned {len(pinned)}", flush=True)


def order_walk(host, client):
    """One real-UI walk order: host soldier WALKER out of the craft down its front ramp, then under the craft to its
    rear landing gear (DEST). Returns (walker, start, dest, actionId, tried)."""
    uid = WALKER
    start = upos(units(host).get(uid))
    CSH.set_tu_both(host, client, uid, TU_MAX)
    assert SPC.tab_select(host, uid), f"FIXTURE: host soldier {uid} could not be selected"
    pr = host.cmd({"cmd": "path_probe", "unit": uid, "x": DEST[0], "y": DEST[1], "z": DEST[2]})
    # path_probe's end tile sums the path's direction vectors, which leave out the level the ramp drops (its endZ
    # stays on the deck): the route ends on DEST's x/y; the walk cell checks the z
    tu = (units(host).get(uid) or {}).get("tu", 0)
    assert ((pr.get("steps") or 0) >= MIN_STEPS and (pr.get("endX"), pr.get("endY")) == DEST[:2]
            and (pr.get("tuCost") or 0) <= tu), f"FIXTURE: no route for soldier {uid} {start} -> {DEST} (TU {tu}): {pr}"
    for gc in (host, client):
        HC.stage_camera(gc, start)
    prev = session.walk_action_id(host)
    SPC.real_click_walk(host, DEST)
    moved, _ = wait_until(lambda: session.walk_action_id(host) != prev, 2)
    assert moved, f"FIXTURE: the host's click on {DEST} started no walk of soldier {uid} (path_probe {pr})"
    return uid, start, DEST, session.walk_action_id(host), {"probeSteps": pr.get("steps"), "probeTu": pr.get("tuCost")}

def steps_of(t, what, action_id):
    return sorted((s for s in t.get("steps") or [] if s.get("what") == what and s.get("actionId") == action_id),
                  key=lambda s: s.get("stepIndex", -1))


def run_walk(host, client, crash0):
    ev = {}
    t0 = timing(client).get("now") or 0
    wp0 = (event_state(host).get("walkPace") or {}).get(str(WALKER)) or {}
    uid, start, dest, action_id, ev["tried"] = order_walk(host, client)
    ev.update(walker=uid, start=start, dest=dest, actionId=action_id)
    ok, ev["settleS"] = wait_until(lambda: upos(units(host).get(uid)) == dest and upos(units(client).get(uid)) == dest
                                   and (event_state(client).get("ghostQueueDepth") or 0) == 0, STEP_S)
    try:
        session.wait_host_idle(host, client, timeout=STEP_S)
    except Exception as e:
        ev["idleError"] = str(e)[:300]
    wp1 = (event_state(host).get("walkPace") or {}).get(str(uid)) or {}
    pace = {k: (wp1.get(k) or 0) - (wp0.get(k) or 0) for k in ("animated", "instant")}
    ev["hostWalkPace"] = pace
    ht, ct = timing(host), timing(client)
    emits, rxs, applies = steps_of(ht, "emit", action_id), steps_of(ct, "rx", action_id), steps_of(ct, "apply", action_id)
    n = len(emits)
    idx = [s.get("stepIndex") for s in emits]
    ev["steps"] = [{"k": e.get("stepIndex"), "from": e.get("from"), "to": e.get("to"), "emit": e.get("t"),
                    "rx": (rxs[i].get("t") if i < len(rxs) else None),
                    "apply": (applies[i].get("t") if i < len(applies) else None),
                    "ghostMs": (applies[i].get("ghostMs") if i < len(applies) else None)} for i, e in enumerate(emits)]
    walk_ok = (ok and dest[2] < start[2] and pace["instant"] == 0 and pace["animated"] >= n
               and n >= MIN_STEPS and len(rxs) == n and len(applies) == n and idx == list(range(n))
               and [s.get("stepIndex") for s in applies] == idx)
    cells = {"walk": (walk_ok, f"walker {uid} {start} -> {dest} on both {ok} ({ev['settleS']} s); host emitted {n} steps "
                               f"(want >= {MIN_STEPS}, indexes {idx}); client rx {len(rxs)} apply {len(applies)} (want {n}); "
                               f"down to the ground {dest[2] < start[2]}; host walked it animated {pace} "
                               f"(want instant 0, animated >= {n})")}
    if not walk_ok:
        return cells, ev
    lat = [applies[i]["t"] - emits[i]["t"] for i in range(n)]
    net = [rxs[i]["t"] - emits[i]["t"] for i in range(n)]
    hstarts = {s.get("stepIndex"): s for s in steps_of(ht, "hstart", action_id)}
    gstarts = {s.get("stepIndex"): s for s in steps_of(ct, "start", action_id)}
    dur = [(gstarts.get(k) or applies[i]).get("ghostMs") or 0 for i, k in enumerate(idx)]
    # the host's step start: its `walk_start` cue; a build without the cue: its step end less the step's frames
    hs = [hstarts[k]["t"] if k in hstarts else emits[i]["t"] - dur[i] for i, k in enumerate(idx)]
    # the client's ghost start: the cue's ghost; without one: the `walk_step` apply that started it
    cs = [gstarts[k]["t"] if k in gstarts else applies[i]["t"] for i, k in enumerate(idx)]
    lag = [cs[i] - hs[i] for i in range(n)]
    host_pause = [max(0, hs[i + 1] - emits[i]["t"]) for i in range(n - 1)]       # the host standing (turning) between steps
    client_pause = [max(0, cs[i + 1] - (cs[i] + dur[i])) for i in range(n - 1)]  # the client's walker standing
    # a client main-loop gap that began between the two starts (its stamp `t` is its end)
    gaps = [sum(g["gapMs"] for g in ct.get("frameGaps") or [] if cs[i] <= g["t"] - g["gapMs"] < cs[i + 1]) for i in range(n - 1)]
    stalls = [max(0, (cs[i + 1] - cs[i]) - (hs[i + 1] - hs[i]) - gaps[i]) for i in range(n - 1)]  # longer than the host did
    cuts = [max(0, (cs[i] + dur[i]) - cs[i + 1]) for i in range(n - 1)]
    walk_lo, walk_hi = hs[0] - 2000, cs[-1] + dur[-1]
    fgaps = [g for g in ct.get("frameGaps") or [] if walk_lo <= g.get("t", 0) <= walk_hi and g.get("t", 0) >= t0]
    ev.update(latencyMs=lat, rxLatencyMs=net, lagMs=lag, ghostMs=dur, hostPauseMs=host_pause, clientPauseMs=client_pause,
              cueStarted=sorted(gstarts), clientFrameGaps=fgaps,
              hostFrameGaps=[g for g in ht.get("frameGaps") or [] if walk_lo <= g.get("t", 0) <= walk_hi])
    cells["latency"] = (max(lat) <= LATENCY_MS, f"emit -> apply per step {lat} ms (want all <= {LATENCY_MS}); "
                                                 f"emit -> rx {net} ms")
    cells["lag"] = (max(lag) <= LAG_MS, f"client ghost start - host step start per step {lag} ms (want all <= {LAG_MS}); "
                                        f"steps the host's walk_start cue started on the client {sorted(gstarts)}")
    cells["stall"] = (max(stalls) <= STALL_MS, f"client walker longer from step to step than the host {stalls} ms "
                                               f"(want all <= {STALL_MS}, client main-loop gaps {gaps} ms taken off); "
                                               f"client standing {client_pause} ms, host "
                                               f"standing {host_pause} ms, ghost {dur} ms")
    cells["cut"] = (max(cuts) <= CUT_MS, f"client ghost cut short by the next step {cuts} ms (want all <= {CUT_MS})")
    worst = max([g.get("gapMs", 0) for g in fgaps] or [0])
    cells["frames"] = (worst <= FRAME_GAP_MS, f"client main-loop gaps >= 50 ms during the walk {fgaps} (want none over "
                                              f"{FRAME_GAP_MS})")
    cells["common"] = common(host, client, crash0)
    return cells, ev


def report(cells, ev):
    print(f"EVIDENCE {ROW}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    failed = []
    for c in CELLS:
        ok, detail = cells.get(c, (False, "not reached"))
        print(f"{'PASS' if ok else 'FAIL'} {ROW}-{c}: {detail}", flush=True)
        if not ok:
            failed.append(f"{ROW}-{c}")
    print(f"ROW {ROW}: {'PASS' if not failed else 'FAIL'}", flush=True)
    return failed


def watch_seconds(argv):
    """`--watch N`: hold N seconds on the battlescape before the walk and after it, for a person watching the two
    windows (run with OXC_HARNESS_WINDOWED=1). 0, the default, holds nothing."""
    if "--watch" in argv:
        i = argv.index("--watch")
        return float(argv[i + 1]) if i + 1 < len(argv) else 5.0
    return 0.0


def hold(seconds, what):
    if seconds > 0:
        print(f"[client_walk_smooth] watch: holding {seconds:g} s {what}", flush=True)
        time.sleep(seconds)


def main(argv=()):
    t0 = time.time()
    watch = watch_seconds(list(argv))
    crash0 = session._crash_log_snapshot()
    host = GameClient("host", 49974, make_user_dir("client_walk_smooth_host", options={"coopGhostStepper": True}))
    client = GameClient("client", 49975, make_user_dir("client_walk_smooth_client", options={"coopGhostStepper": True}))
    try:
        try:
            bring_up(host, client)
            hold(watch, "before the walk (restore the two game windows from the taskbar now)")
            cells, ev = run_walk(host, client, crash0)
        except Exception as e:
            cells, ev = {}, {"error": f"{type(e).__name__}: {str(e)[:800]}"}
        failed = report(cells, ev)
        hold(watch, "after the walk")
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[client_walk_smooth] shutdown {gc.name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
    print(f"\ntest_client_walk_smooth: {len(CELLS) - len(failed)}/{len(CELLS)} cells passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
