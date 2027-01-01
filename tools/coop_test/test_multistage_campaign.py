"""test_multistage_campaign.py: a SHARED co-op campaign's Cydonia stage change hands stage 2 to both players, and the
campaign won there ends on both machines, in SHARED and in SEPARATE.

Boot shared: test_cydonia_coop_start.py's SHARED bring-up - session.new_campaign(campaign_mode="shared") on lobby PORT,
the squad split (the host's Skyranger CRAFT seats SQUAD; set_soldier_owner gives the first to seat 0 and the second to
seat 1 on both machines), discover_research RESEARCH on BOTH machines (a fresh SHARED campaign has no discovered
research, so the research cell needs a non-zero count), open_cydonia, set_seed SEED right before confirm_cydonia -
then the stage-1 spine (session.briefings_to_battlescape: both briefings, both equip screens, turn 1). MAP_FP pinned,
pin_ai_neutral (the 12 landing aliens), hash clean; the client's stack bottom is GeoscapeState; the host's
researchMode.seats[1].count is RESEARCH_COUNT and equals both machines' liveCount (a pre-stage guard, measured 3 of
3).

  campaign_stage_two: stage 2 for both players in a SHARED campaign, the kill-all route (as test_multistage.py's
      stage_two_for_both): the host kills every alien (kill_unit_real faction 1), the chain settles, END TURN client
      then host, the host closes its NextTurnState (finishBattle(false, 2) -> vanilla's next-stage branch).
      Stage-entry cells (stage_two_for_both's): the client shows the stage-2 BriefingState within ENTRY_S of the
      host's close, its missionType is STR_MARS_THE_FINAL_ASSAULT, the client's `stage` record applied 1, the host's
      emitted 1 (read right after the close). Then the stage-2 spine and the stage-2 cells: both turn 1 on
      STR_MARS_THE_FINAL_ASSAULT; the client's stack bottom is still GeoscapeState; desyncSeen false on both;
      research: the host's event_state.researchMode.seats[1].count at stage 2 is > 0 and equals its stage-1 count
      (RESEARCH_COUNT); the host is alive; no new crash file.

Without the fix (no stage writer): the four stage-entry cells fail (the host died 1.0 s after its close, and the
client left to [GoToMainMenuState, CoopState], so its missionType reads None); every pre-stage cell passes. Host
liveness and crash files are EVIDENCE only until stage 2 is reached (the host's own event_state read can fault on the
freed stage-1 screen). The research cell is a stage-2 cell: without the fix its stage-1 half reads RESEARCH_COUNT and
its stage-2 half is never reached.

  shared_win_ending: goes on in stage 2. The objective is destroyed (field_poke objectivesDestroyed 1, client first) and
      both players press END TURN: the host's turn change ends the battle and the campaign at once, so its last battle
      events and the ending leave together. A busy client handles the ending before those events; the test-only
      hold_battle_events command forces that order, and the events apply in the pass that brought the ending
      (HELD_SHARED_MS 0). Cells: ending_state ending END_WIN and statistics on both within END_S, no DebriefingState on
      either machine at any poll; battle_end_helpers.last_events_cells on the client (the battle's end applied and its
      state reset, no desync, no turn window after an ending screen, at least one event queued at the release); the
      client alive; no new crash file.

Boot separate: the same bring-up in a SEPARATE campaign on lobby PORT_SEPARATE (the squad is the host's own), the
stage-1 kill-all route and the stage-2 spine.

  separate_win_ending: shared_win_ending's steps and cells. The events apply HELD_SEPARATE_MS after the ending, when it
      has closed the battle window.

Without the fix the client gets a turn window over the ending and no statistics (shared), or reads the closed battle
window and crashes (separate).

Each row prints ONE "EVIDENCE <row>:" line before its verdict, then "PASS <row>" or "FAIL <row>: <cells>" and, on a FAIL,
ONE "CAPTURE <row>:" line (both machines' event_state, battle_state, stack and log tail). A bring-up step past its bound
fails its boot's rows `boot` with one CAPTURE line. ONE foreground run, no skip path; exit 0 only when every row passes,
2 otherwise.

Run:  python tools/coop_test/test_multistage_campaign.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import battle_end_helpers as BES
import geo
import session
from session import pin_ai_neutral, assert_hash_clean
from test_cydonia_coop_start import _craft_and_soldiers, _seat, _aboard
from test_multistage import (FixtureMiss, short, rc, stack, eview, evidence, capture, step, run_spine, IDLE_S,
                                FACTION_PLAYER)
from test_multistage_end import (bview, stage_guards, kill_all, close_end_turn, entry_cells, record_cells,
                                    liveness_cells, MISSION_LANDING, MISSION_FINAL)

# ----- the boot (SEED 1 set right before confirm_cydonia: the same fingerprint on 4 of 4 boots) -----
PORT = "48574"
SEED = 1
MAP_FP = -3.7087676953867494e+18
CRAFT, SQUAD = 1, [1, 2]                         # the host's Skyranger and the first two of its roster
SEATS = {1: 0, 2: 1}                             # X-COM id -> coop seat (the squad split)
ALIEN_IDS = list(range(1000000, 1000012))
RESEARCH = ["STR_PLASMA_PISTOL"]                 # as test_client_research does
RESEARCH_COUNT = 1                               # liveCount on both machines and the host's seats[1].count

# ----- the SEPARATE boot and the campaign won in stage 2 -----
PORT_SEPARATE = "48577"
HELD_SHARED_MS, HELD_SEPARATE_MS = 0, 500        # the ending is on the client this long when the last events apply
END_WIN, END_S, POLL_S = 1, 30, 0.2


def bottom(gc):
    st = stack(gc)
    return st[0] if isinstance(st, list) and st else st


def boot_campaign(host, client):
    m = [host, client]
    step("spawn + connect", lambda: (host.spawn(), host.connect(), client.spawn(), client.connect()), m)
    step("new_campaign shared", lambda: session.new_campaign(host, client, port=PORT, campaign_mode="shared"), m)
    craft, roster, base = step("craft and roster", lambda: _craft_and_soldiers(host), m)
    if craft != CRAFT or roster[:2] != SQUAD:
        raise FixtureMiss(f"craft {craft} roster {roster} (want craft {CRAFT}, roster starting {SQUAD})")

    def split():
        _seat(host, craft, roster, base)
        for gc in (host, client):
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": roster[0], "owner": 0})
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": roster[1], "owner": 1})
        host.wait_for("shared squad seated", lambda: (_aboard(host, craft) == SQUAD) or None, timeout=30)

    step("squad split", split, m)

    def research():
        for gc in (host, client):
            for topic in RESEARCH:
                r = gc.cmd({"cmd": "discover_research", "topic": topic})
                if not (r.get("ok") and r.get("researched") is True):
                    raise FixtureMiss(f"{gc.name} discover_research {topic}: {r}")

    step("discover_research on both machines", research, m)

    def cydonia():
        host.ok({"cmd": "open_cydonia", "craft_id": craft})
        host.wait_for("Cydonia confirmation", lambda: session.has_state(host, "ConfirmCydoniaState") or None)
        host.ok({"cmd": "set_seed", "seed": SEED})
        session.confirm_final_mission(host, client)

    step("open_cydonia + set_seed + confirm_cydonia", cydonia, m)
    step("stage-1 spine", lambda: session.briefings_to_battlescape(host, client), m)
    hb, cb = bview(host), bview(client)
    bad = []
    if hb.get("mapFingerprint") != MAP_FP or cb.get("mapFingerprint") != MAP_FP:
        bad.append(f"mapFingerprint host={hb.get('mapFingerprint')!r} client={cb.get('mapFingerprint')!r} "
                   f"(baked {MAP_FP!r}, SEED {SEED})")
    if (hb.get("side"), hb.get("turn"), hb.get("missionType")) != (FACTION_PLAYER, 1, MISSION_LANDING):
        bad.append(f"host (side, turn, mission)={(hb.get('side'), hb.get('turn'), hb.get('missionType'))}")
    if hb.get("xcom") != SEATS or cb.get("xcom") != SEATS:
        bad.append(f"X-COM seats host={hb.get('xcom')} client={cb.get('xcom')} (want {SEATS})")
    if bad:
        raise FixtureMiss("bring-up pins: " + "; ".join(bad))
    pinned = step("pin_ai_neutral", lambda: pin_ai_neutral(host, client, tag="test_multistage_campaign"), m)
    if sorted(pinned) != ALIEN_IDS:
        raise FixtureMiss(f"pin_ai_neutral pinned {pinned} (want {ALIEN_IDS})")
    step("wait_host_idle", lambda: session.wait_host_idle(host, client, timeout=IDLE_S), m)
    step("hash clean at bring-up", lambda: assert_hash_clean(host, client, full=True, what="bring-up"), m)
    return {"mapFingerprint": hb.get("mapFingerprint"), "pinned": len(pinned), "clientStack": stack(client)}


def row_campaign_stage_two(host, client, ctx, crash0):
    g = []
    stage_guards(host, client, ctx, g)
    ctx["bottom1"] = bottom(client)
    if ctx["bottom1"] != "GeoscapeState":
        g.append(f"client stack bottom before the stage {stack(client)} (want GeoscapeState)")
    he, ce = eview(host), eview(client)
    ctx["research1"] = he.get("seat1Research")
    ctx["live1"] = [he.get("liveResearch"), ce.get("liveResearch")]
    if ctx["research1"] != RESEARCH_COUNT or ctx["live1"] != [RESEARCH_COUNT, RESEARCH_COUNT]:
        g.append(f"research before the stage: host seats[1].count {ctx['research1']}, liveCount host/client "
                 f"{ctx['live1']} (want {RESEARCH_COUNT} each)")
    kill_all(host, client, ALIEN_IDS, g, "stage 1")
    hb, cb = bview(host), bview(client)
    if hb.get("xcom") != SEATS or cb.get("xcom") != SEATS:
        g.append(f"survivors host={hb.get('xcom')} client={cb.get('xcom')} (want {SEATS})")
    ctx["t_close"] = close_end_turn(host, client, g)
    ctx["hostStageAtClose"] = eview(host).get("stage")    # finishBattle ran inside dismiss_popup
    ctx["hostRcAtClose"] = rc(host)
    if g:
        evidence("campaign_stage_two", {"guards": g, "ctx": ctx})
        return [f"pre-stage: {m}" for m in g]
    fails = entry_cells(host, client, ctx, MISSION_FINAL)
    stage_two = {}
    if not fails:
        ctx["inStage2"] = True
        try:
            _pressed, ctx["spineS"] = run_spine(host, client)
            stage_two = record_cells(host, client, ctx, fails, {})
            hb, cb = bview(host), bview(client)
            stage_two["battle"] = {"host": hb, "client": cb}
            for name, b in (("host", hb), ("client", cb)):
                if b.get("turn") != 1 or b.get("missionType") != MISSION_FINAL:
                    fails.append(f"{name} turn/missionType={b.get('turn')}/{b.get('missionType')} "
                                 f"(want 1/{MISSION_FINAL})")
            ctx["bottom2"] = bottom(client)
            if ctx["bottom2"] != "GeoscapeState":
                fails.append(f"client stack bottom after the stage {stack(client)} (want GeoscapeState)")
            ctx["research2"] = eview(host).get("seat1Research")
            r1, r2 = ctx["research1"], ctx["research2"]
            if not (isinstance(r2, int) and r2 > 0 and r2 == r1):
                fails.append(f"research: host researchMode.seats[1].count stage 1 {r1} -> stage 2 {r2} (want > 0 and "
                             f"equal)")
        except Exception as e:
            fails.append(f"stage-2 spine / cells: {short(e, 600)}")
    liveness_cells(host, ctx, crash0, fails)
    evidence("campaign_stage_two", {
        "b1": ctx.get("b1"), "bottom": [ctx.get("bottom1"), ctx.get("bottom2")],
        "researchCount": [ctx.get("research1"), ctx.get("research2")], "live1": ctx.get("live1"),
        "entry": ctx.get("entry"),
        "clientBriefingS": ctx.get("clientBriefingS"), "spineS": ctx.get("spineS"), "stage_two": stage_two,
        "hostRc": rc(host), "newCrashFiles": ctx.get("newCrashFiles")})
    return fails


# ===================== the campaign won in stage 2, the ending before the battle's last events =====================


def boot_separate(host, client):
    """The SEPARATE campaign in stage 2 of Cydonia, the host's own two soldiers aboard."""
    m = [host, client]
    step("spawn + connect", lambda: (host.spawn(), host.connect(), client.spawn(), client.connect()), m)
    step("new_campaign separate",
         lambda: session.new_campaign(host, client, port=PORT_SEPARATE, campaign_mode="coop"), m)
    craft, roster, base = step("craft and roster", lambda: _craft_and_soldiers(host), m)
    step("squad", lambda: (_seat(host, craft, roster, base), host.wait_for(
        "squad seated", lambda: (_aboard(host, craft, base) == sorted(roster[:2])) or None, timeout=30)), m)

    def cydonia():
        host.ok({"cmd": "open_cydonia", "craft_id": craft})
        host.wait_for("Cydonia confirmation", lambda: session.has_state(host, "ConfirmCydoniaState") or None)
        host.ok({"cmd": "set_seed", "seed": SEED})
        session.confirm_final_mission(host, client)

    step("open_cydonia + set_seed + confirm_cydonia", cydonia, m)
    step("stage-1 spine", lambda: session.briefings_to_battlescape(host, client), m)
    g = []
    step("pin_ai_neutral", lambda: pin_ai_neutral(host, client, tag="test_multistage_campaign"), m)
    killed = kill_all(host, client, None, g, "stage 1")
    if g:
        raise FixtureMiss("; ".join(g))
    host.ok({"cmd": "battle_action", "action": "end_turn_button"})    # alone: the client has no soldier in this battle
    step("the host's turn change", lambda: BES.close_host_nextturn(host), m)
    step("stage-2 spine", lambda: session.briefings_to_battlescape(host, client), m)
    return {"killed": len(killed or []), "clientStack": stack(client)}


def row_win_ending(rid, host, client, held_ms):
    crash0 = session._crash_log_snapshot()
    views = {"host": bview(host), "client": bview(client)}
    pre = [f"{nm} turn/missionType={v.get('turn')}/{v.get('missionType')} (want 1/{MISSION_FINAL})"
           for nm, v in views.items() if v.get("turn") != 1 or v.get("missionType") != MISSION_FINAL]
    if pre:
        evidence(rid, {"precondition": pre, "stacks": [stack(host), stack(client)]})
        return [f"precondition 'both in stage 2, turn 1' missing: {'; '.join(pre)}"]
    cursor = geo._log_cursor(client)
    BES.hold_events_past_ending(client, held_ms)
    for gc in (client, host):
        gc.ok({"cmd": "field_poke", "class": "battle", "field": "objectivesDestroyed", "restore": False, "value": 1})
    for gc in (client, host):
        gc.ok({"cmd": "battle_action", "action": "end_turn_button"})
    f, reached, debrief, t0 = [], {}, {}, time.time()
    while len(reached) < 2 and time.time() - t0 < END_S:
        for gc in (host, client):
            t = round(time.time() - t0, 2)
            if any("DebriefingState" in s for s in stack(gc)):
                debrief.setdefault(gc.name, t)
            e = gc.ok({"cmd": "ending_state"})
            if e.get("ending") == END_WIN and e.get("statistics"):
                reached.setdefault(gc.name, t)
        time.sleep(POLL_S)
    if len(reached) < 2:
        f.append(f"ending {END_WIN} + statistics not on both within {END_S}s: {reached}; stacks host {stack(host)} "
                 f"client {stack(client)}")
    if debrief:
        f.append(f"a DebriefingState was on a stack (s after END TURN): {debrief}")
    bad, last = BES.last_events_cells(client, cursor, held=True)
    f += bad
    if rc(client) is not None:
        f.append(f"client process exited rc={rc(client)}")
    new_crash = sorted(os.path.basename(p) for p in session._crash_log_snapshot() - crash0)
    if new_crash:
        f.append(f"new crash file(s) {new_crash}")
    evidence(rid, {"heldMs": held_ms, "reached": reached, "lastEvents": last, "newCrashFiles": new_crash,
                   "end": [stack(host), stack(client)]})
    return f


# ===================== main =====================


def run_boot(tag, up, rows, results):
    host = GameClient("host", None, make_user_dir(f"{tag}_host"))
    client = GameClient("client", None, make_user_dir(f"{tag}_client"))
    try:
        try:
            info = up(host, client)
            print(f"[test_multistage_campaign] boot {tag} ok: {info}", flush=True)
        except Exception as e:
            for rid, _fn in rows:
                results[rid] = False
                print(f"FAIL {rid}: boot (setup failure) {short(e, 600)}", flush=True)
            capture(rows[0][0], [host, client], short(e, 600))
            return
        for rid, fn in rows:
            try:
                fails = fn(host, client)
            except FixtureMiss as e:
                fails = [f"SETUP-FAILURE {e}"]
                evidence(rid, {"setupFailure": str(e)})
            except Exception as e:
                fails = [short(e, 600)]
                evidence(rid, {"exception": short(e, 600)})
            results[rid] = not fails
            if fails:
                print(f"FAIL {rid}: {len(fails)} cell(s): " + " | ".join(fails), flush=True)
                capture(rid, [host, client], "row failed")
            else:
                print(f"PASS {rid}", flush=True)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[test_multistage_campaign] shutdown {gc.name}: {short(e)}", flush=True)


def main():
    t0 = time.time()
    crash0 = session._crash_log_snapshot()
    ctx, results = {}, {}
    run_boot("multistage_campaign", boot_campaign,
             (("campaign_stage_two", lambda h, c: row_campaign_stage_two(h, c, ctx, crash0)),
              ("shared_win_ending", lambda h, c: row_win_ending("shared_win_ending", h, c, HELD_SHARED_MS))), results)
    run_boot("multistage_separate", boot_separate,
             (("separate_win_ending", lambda h, c: row_win_ending("separate_win_ending", h, c, HELD_SEPARATE_MS)),),
             results)
    order = ["campaign_stage_two", "shared_win_ending", "separate_win_ending"]
    passed = [r for r in order if results.get(r)]
    failed = [r for r in order if not results.get(r)]
    print(f"\ntest_multistage_campaign: {len(passed)}/{len(order)} passed (pass={passed} fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
