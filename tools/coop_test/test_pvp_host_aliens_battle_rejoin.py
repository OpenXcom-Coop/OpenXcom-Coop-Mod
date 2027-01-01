"""PvP campaign where the host plays the aliens (game mode 3): the X-COM player's drop and rejoin in a battle, and the
final mission's second part, on the host's one world.

An X-COM player who drops out of a battle is waited for: the host shows its wait dialog over the battle, a new X-COM
player joins on an empty user dir, the host's RESUME puts both back in the same battle with the X-COM player's last
walk kept, and the battle plays to its end with no save file on the X-COM player's machine. The final mission's second
part follows its first on both machines with the squad that survived. When the X-COM player is lost between the two
parts, the second part waits on the host and is offered again after the rejoin and the host's RESUME.

Rows and cells (host HostPlayer, client ClientPlayer, X-COM base XcomBase; one campaign per row through
pvp_fixture.start_pvp_campaign(alien_player="host"), then geo.slow_clock):
  rejoin (key 53362; user dirs host_aliens_rejoin_rejoin_host / _client / _client2): pvp_fixture.stage_landing_host at
    XcomBase + (0.35, 0.10), client set_seed 1 and confirm_landing, both in battle (<= 60 s), both briefings, both idle
    at turn 1; the rejoin test's baseline (battleId, the X-COM units' seats, hash); one walk of the client's lowest-id
    unit (the rejoin test's walk_far); client.kill(); the rejoin test's pause, rejoin (client2 on an empty user dir) and
    resume; one walk of another X-COM unit by client2; every alien killed (the host's kill_units_real), client2's END
    TURN, the host's boxes closed until its DebriefingState; client2's OK, then the host's.
    rejoin_paused  (host) within 30 s of the kill its wait dialog (CoopState 62, RESUME hidden) over the battle
                   ([.., BattlescapeState, CoopState]), inBattle true, phase Active, peerAbsent true, the same battleId
    rejoin_back    (both) after RESUME both tops BattlescapeState, both inBattle, battleId and mapFingerprint equal to
                   the values before the drop, the walked unit at its walked tile on both, hash_now full EQUAL; then
                   client2's walk applied on both (the final tile equal, not the start) and the hash EQUAL again
    rejoin_end     (both) both on GeoscapeState <= 60 s after the host's OK, shared_checksum equal <= 20 s after that,
                   no save file in client2's user dir
  part2 (key 53363; user dirs host_aliens_rejoin_part2_host / _client): the squad (the two lowest-id soldiers) alone on
    the Skyranger at its base; client open_select_destination, open_cydonia, set_seed 1, confirm_cydonia; both in part
    1 (<= 60 s), both briefings; every alien killed; the client's END TURN and the host's NextTurnState closed; both
    briefings of part 2.
    part2_starts      (both) both inBattle in part 2 (missionType STR_MARS_THE_FINAL_ASSAULT) <= 60 s after the END
                      TURN, the squad's survivors of part 1 as faction 0 on seat 1, census equal, hash_now full EQUAL
    part2_no_handoff  (both) no new [coop-pvp] line since the row start
  part2_drop (key 53364; user dirs host_aliens_rejoin_part2_drop_host / _client / _client2): as part2 up to the aliens
    killed; client hold_battle_ready on; the client's END TURN and the host's NextTurnState closed; the window (the
    host's event_state phase Handshake for battleId B1 + 1, the client held) <= 30 s; client.kill();
    test_stage2_failed_start's rejoin (client2 on an empty user dir, join_tcp, the host's resumeAck, profile_ok, RESUME).
    part2_waits  (host) within 15 s of the kill its stack ends [.., GeoscapeState, BriefingState, CoopState], the
                 CoopState code 62, world_state.has_battle true, held 1 s
    part2_again  (both) after RESUME the host's log has one "the waiting part 2 re-armed" line and one battle_offer
                 line (<= 60 s), both briefings, both inBattle in part 2 (missionType STR_MARS_THE_FINAL_ASSAULT, equal
                 battleId), census equal

One PASS / FAIL line per cell, one EVIDENCE and one ROW line per row; every row runs after a failure (a cell whose
precondition was never reached FAILs "blocked: <why>"). A failing cell prints one CAPTURE line (stacks, battle_state,
coop_dialog_info, get_coop and the last 60 engine log lines of each machine). A bring-up miss prints one CAPTURE line and
FAILs that row's cells "boot". No skip path. Exit 0 only when every cell passes, else 2. Rows can be named on the
command line (default: all three).

Run:  py -3 tools/coop_test/test_pvp_host_aliens_battle_rejoin.py [row ...]
"""

import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_rejoin as CR  # noqa: E402
import test_stage2_failed_start as S2F  # noqa: E402
from test_pvp_host_aliens_landing import (safe, stack, top, q, in_battle, crash_set, checksum, log_mark,  # noqa: E402
                                          log_lines, briefings, census, census_bad, settle_globe, Row, RESULTS)
from test_pvp_host_aliens_after_battle import wait, live_aliens, client_settle  # noqa: E402
from test_pvp_host_aliens_battle_saves import (snap, idle, side, files, snapshot, check, land, kill_aliens,  # noqa: E402
                                               to_debriefing, both_to_globe, check_sides)

SILENT_SKIP = "expects that the battle waits for its one client before it begins or goes on: with more players the first one who is ready lets it begin"

KEYS = {"rejoin": "53362", "part2": "53363", "part2_drop": "53364"}
TAG = "host_aliens_rejoin"
BASE, HOST, CLIENT = "XcomBase", "HostPlayer", "ClientPlayer"
MT1, MT2 = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"
ROUTE = ["GeoscapeState", "SelectDestinationState", "ConfirmCydoniaState"]
GEO, BRF, COOP, BS = "GeoscapeState", "BriefingState", "CoopState", "BattlescapeState"
PVP_LINE = "[coop-pvp]"
WAITING_LINE = "part 2 waits for the partner"
BOTH_IN_S, IDLE_S, TOPS_S, PART2_S, WINDOW_S, WAITS_S, STEADY_S, REARM_S = 60, 30, 60, 60, 30, 15, 1.0, 60
DEBRIEF_S, CLIENT_DEBRIEF_S, ADOPT_S, GEO_S, CLEAN_S, KILL_PASSES = 60, 20, 30, 60, 20, 3
ROWS = {
    "rejoin": ["rejoin_paused", "rejoin_back", "rejoin_end"],
    "part2": ["part2_starts", "part2_no_handoff"],
    "part2_drop": ["part2_waits", "part2_again"],
}
SHUT_RC = (0, 1, -9, 9, 15, None, 3221226505, -1073740791)


# ---------------------------------------------------------------- reads (never raise)
def faction0(gc):
    return sorted(u["id"] for u in safe(lambda: battle_state(gc), {}).get("units") or []
                  if u.get("faction") == 0 and not u.get("isOut"))


def pos(gc, uid):
    u = next((u for u in safe(lambda: battle_state(gc), {}).get("units") or [] if u.get("id") == uid), None)
    return (u.get("x"), u.get("y"), u.get("z")) if u else None


def phase(gc):
    e = safe(lambda: event_state(gc), {})
    return {k: e.get(k) for k in ("phase", "battleId", "desyncSeen")}


def hash_bad(host, other, what):
    try:
        session.assert_hash_clean(host, other, full=True, what=what)
        return []
    except Exception as e:  # noqa: BLE001
        return [f"hash_now full ({what}): {str(e)[:300]}"]


def pvp_lines(gc, cur):
    return [ln.split("\t")[-1][:200] for ln in log_lines(gc, cur) if PVP_LINE in ln]


# ---------------------------------------------------------------- shared steps
def walk(host, mover, uid, rec):
    """One walk of uid by mover (the rejoin test's walk_far), then both idle. Returns the unit's tile on the host."""
    rec.update(unit=uid, start=pos(host, uid))
    try:
        rec["last"] = CR.walk_far(host, mover, uid, rec) or {}
    except Exception as e:  # noqa: BLE001
        rec["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    rec["idle"] = wait(lambda: idle(host) and idle(mover), IDLE_S, 0.2)[0]
    rec.update(host=pos(host, uid), mover=pos(mover, uid))
    return rec["host"]


def walked(rec):
    return rec.get("host") is not None and rec["host"] != rec.get("start") and rec.get("mover") == rec["host"]


def win(row, host, other, rec):
    """Every alien killed, the END TURN, the host's boxes closed until its DebriefingState; the other machine's
    debriefing and its world adopted; its OK, then the host's; both on GeoscapeState; checksums equal. Returns the
    reasons the end was not reached ([] when it was)."""
    rec["kill"] = kill_aliens(host, other)
    reached = to_debriefing(host, other)
    hd = q(host, "debrief_state")
    rec["hostDebrief"] = {k: hd.get(k) for k in ("shown", "displayOnly", "title")}
    if not reached or not hd.get("shown"):
        return [f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})"]
    cok, csecs = wait(lambda: q(other, "debrief_state").get("shown") is True, CLIENT_DEBRIEF_S, 0.25)
    aok, asecs = wait(lambda: (BES.record(other).get("worldAdopted") or 0) >= 1, ADOPT_S, 0.25)
    rec.update(otherDebrief=cok, otherDebriefS=csecs, displayOnly=q(other, "debrief_state").get("displayOnly"),
               adopted=aok, adoptS=asecs)
    rec["otherOk"] = BES.press_ok(other)
    client_settle(other, rec)
    rec["hostOk"] = BES.press_ok(host)
    on_globe, gsecs, seen = both_to_globe(host, other, GEO_S)
    same, csum = wait(lambda: checksum(host) and checksum(host) == checksum(other), CLEAN_S, 0.5)
    rec.update(globe=on_globe, globeS=gsecs, dismissed=seen, checksumEqual=same, checksumS=csum,
               stacks=[stack(host), stack(other)])
    bad = [] if cok else [f"no {other.name} DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(other)})"]
    bad += [f"{n} OK not pressed: {rec[k].get('note')}" for n, k in ((other.name, "otherOk"), ("host", "hostOk"))
            if not rec[k].get("pressed")]
    return bad


# ---------------------------------------------------------------- rejoin
def row_rejoin(row, host, client, ctx):
    cells = ROWS["rejoin"]
    spine = land(row, host, client, ctx)
    if spine is not True:
        snapshot("rejoin entry", host, client)
        return row.block(cells, f"the battle did not start: {spine}")
    x = SimpleNamespace(tag=f"{TAG}_rejoin", host=host, client=client, client2=None, b0=None, t0=None, split0=None)
    try:
        CR.baseline(SimpleNamespace(rid="rejoin"), x, client)
    except Exception as e:  # noqa: BLE001
        snapshot("rejoin baseline", host, client)
        return row.block(cells, f"baseline: {type(e).__name__}: {str(e)[:300]}")
    units = faction0(host)
    w1 = row.ev.setdefault("walk", {})
    tile = walk(host, client, units[0], w1) if units else None
    pre = row.ev["beforeDrop"] = {"host": snap(host), "client": snap(client), "unit": units[0] if units else None,
                                  "tile": tile, "b0": x.b0}
    if not walked(w1):
        snapshot("rejoin walk", host, client)
        return row.block(cells, f"the client's walk did not apply on both: {w1}")
    client.kill()
    ok, pv = CR.pause(x)
    row.ev["pause"] = pv
    d, b = pv.get("dialog") or {}, pv.get("battle") or {}
    check(row, "rejoin_paused", [] if ok else [f"no wait dialog over the battle within {CR.W_PAUSE:.0f} s of the kill: stack "
                                               f"{pv.get('stack')}, dialog {d}, battle {b}"],
          f"code {d.get('code')} '{d.get('title')}' over the battle {pv.get('stack', [])[-2:]} {pv.get('s')} s after the "
          f"kill, inBattle {b.get('inBattle')}, phase {b.get('phase')}, peerAbsent {b.get('peerAbsent')}, battleId "
          f"{b.get('battleId')}", host)
    if not ok:
        return row.block(cells, "the host never showed its wait dialog over the battle")
    ev = row.ev.setdefault("rejoin", {})
    acked = CR.rejoin(x, KEYS["rejoin"], ev)
    c2 = ctx["client2"] = x.client2
    resumed = acked and CR.resume(x, ev)
    if not resumed:
        snapshot("rejoin resume", host, c2)
        return row.block(cells, f"no RESUME (resumeAck wait: {ev.get('ack wait', 'passed')}; RESUME {ev.get('RESUME')})")
    back_cell(row, host, c2, pre)
    rec = row.ev.setdefault("win", {})
    bad = win(row, host, c2, rec)
    gained = sorted(files(c2))
    if not bad:
        bad += [] if rec["globe"] else [f"not both on GeoscapeState {GEO_S} s after the host's OK (host {stack(host)}, "
                                        f"client2 {stack(c2)})"]
        bad += [] if rec["checksumEqual"] else [f"checksums differ host {checksum(host)} client2 {checksum(c2)} "
                                                f"{CLEAN_S} s after"]
    bad += [f"client2's user dir holds {gained}"] if gained else []
    check(row, "rejoin_end", bad, f"both on GeoscapeState {rec.get('globeS')} s after the host's OK, checksums equal "
                                  f"{rec.get('checksumS')} s after, no save file in client2's user dir", host, c2)


def back_cell(row, host, c2, pre):
    tops, ts = wait(lambda: top(host) == BS and top(c2) == BS, TOPS_S, 0.25)
    calm = wait(lambda: idle(host) and idle(c2), IDLE_S, 0.2)[0]
    now = {"host": snap(host), "client2": snap(c2)}
    u, t = pre["unit"], pre["tile"]
    at = {"host": pos(host, u), "client2": pos(c2, u)}
    row.ev["back"] = {"tops": tops, "topsS": ts, "idle": calm, "now": now, "unitAt": at}
    bad = [] if tops else [f"tops host {top(host)} client2 {top(c2)} {TOPS_S} s after RESUME"]
    bad += [f"{nm} inBattle {s['inBattle']}" for nm, s in now.items() if not s["inBattle"]]
    bad += [f"{nm} battleId {s['battleId']} (want {pre['b0']})" for nm, s in now.items() if s["battleId"] != pre["b0"]]
    fp0 = pre["host"]["mapFingerprint"]
    bad += [f"{nm} mapFingerprint {s['mapFingerprint']!r} (want {fp0!r})" for nm, s in now.items()
            if fp0 is None or s["mapFingerprint"] != fp0]
    bad += [f"{nm}: unit {u} at {p} (want the walked tile {t})" for nm, p in at.items() if p != t]
    bad += hash_bad(host, c2, "after RESUME")
    other = next((v for v in faction0(host) if v != u), u)
    w2 = row.ev.setdefault("walk2", {})
    walk(host, c2, other, w2)
    bad += [] if walked(w2) else [f"client2's walk of unit {other} did not apply on both: {w2}"]
    bad += hash_bad(host, c2, "after client2's walk")
    check(row, "rejoin_back", bad, f"tops BattlescapeState {ts} s after RESUME, battleId {pre['b0']} and mapFingerprint as "
                                   f"before the drop, unit {u} at {t} on both, hash EQUAL; client2 walked unit {other} to "
                                   f"{w2.get('host')}, hash EQUAL", host, c2)


# ---------------------------------------------------------------- the final mission
def part1(row, host, client, ctx):
    """The squad alone on the Skyranger at its base, the client's route to the final mission, set_seed 1,
    confirm_cydonia; both in part 1 (<= BOTH_IN_S), both briefings, both idle at turn 1. Returns True or why part 1
    did not start."""
    x = ctx["x"]
    sky = next(c for c in x.get("crafts") or [] if "SKYRANGER" in (c.get("type") or ""))
    q(host, "craft_force", craft_id=sky["id"], craft_type=sky["type"], status="STR_READY", lon=x["lon"], lat=x["lat"])
    settle_globe(host, client)
    ids = sorted(s["id"] for s in PF._soldiers_in(client, BASE))
    if len(ids) < 2:
        return f"{len(ids)} soldiers at {BASE}"
    squad = ctx["squad"] = ids[:2]
    for sid in ids:
        q(client, "craft_assign", craft_id=sky["id"], craft_type=sky["type"], base=BASE, soldier_id=sid, on=sid in squad)
    row.ev["route"] = [q(client, "open_select_destination", craft_id=sky["id"], craft_type=sky["type"]),
                       q(client, "open_cydonia", craft_id=sky["id"]), stack(client)]
    if stack(client) != ROUTE:
        return f"the route: client stack {stack(client)} (want {ROUTE})"
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    row.ev["confirm"] = q(client, "confirm_cydonia")
    ok, secs = wait(lambda: in_battle(host) and in_battle(client), BOTH_IN_S, 0.1)
    spine = briefings(host, client) if ok else "not both inBattle"
    calm = wait(lambda: idle(host) and idle(client) and side(host) == (1, 0), IDLE_S, 0.2)[0] if spine is True else False
    p1 = {"host": snap(host), "client": snap(client)}
    ctx["B1"] = p1["host"]["battleId"]
    row.ev["part1"] = {"bothIn": ok, "secs": secs, "spine": spine, "idle": calm, "battle": p1,
                       "hostStack": stack(host), "faction0": faction0(host)}
    if spine is not True:
        return spine
    if not calm:
        return f"not both idle at (1, 0) within {IDLE_S} s ({side(host)}, {stack(host)}, {stack(client)})"
    mts = [p1["host"]["missionType"], p1["client"]["missionType"]]
    return True if mts == [MT1, MT1] else f"part 1 missionType {mts} (want {MT1} on both)"


def kill_part1(row, host, client, ctx):
    """Every alien of part 1 killed (the host's kill_units_real, again while any is left, at most KILL_PASSES).
    Records the X-COM survivors. Returns True when no alien is left."""
    passes = []
    while live_aliens(host) and len(passes) < KILL_PASSES:
        passes.append(kill_aliens(host, client))
    ctx["survivors"] = faction0(host)
    row.ev["kills"] = {"passes": passes, "survivors": ctx["survivors"], "live": live_aliens(host)}
    return not live_aliens(host)


def end_part1(row, host, client):
    """The client's END TURN and the host's NextTurnState closed (unless the host already shows a briefing)."""
    rec = row.ev.setdefault("endTurn", {})
    if BRF not in stack(host):
        rec["endTurn"] = q(client, "battle_action", action="end_turn_button")
        rec["closeNext"] = safe(lambda: BES.close_host_nextturn(host))
    rec["stacks"] = [stack(host), stack(client)]


def part2_bad(host, other, survivors):
    """What differs from both machines in part 2 with the survivors as faction 0 and equal censuses."""
    now = {"host": snap(host), other.name: snap(other)}
    bad = [f"{nm} inBattle {s['inBattle']}" for nm, s in now.items() if not s["inBattle"]]
    bad += [f"{nm} missionType {s['missionType']!r} (want {MT2})" for nm, s in now.items() if s["missionType"] != MT2]
    bad += [f"battleId host {now['host']['battleId']} {other.name} {now[other.name]['battleId']}"] \
        if now["host"]["battleId"] != now[other.name]["battleId"] else []
    f0 = {"host": faction0(host), other.name: faction0(other)}
    bad += [f"{nm} faction 0 {ids} (want part 1's survivors {survivors})" for nm, ids in f0.items() if ids != survivors]
    bad += census_bad(host, other, survivors)
    return bad, now


def row_part2(row, host, client, ctx):
    cells = ROWS["part2"]
    cur = {gc.name: log_mark(gc) for gc in (host, client)}
    started = part1(row, host, client, ctx)
    if started is not True:
        snapshot("part2 part 1", host, client)
        return row.block(cells, f"part 1 did not start: {started}")
    if not kill_part1(row, host, client, ctx):
        snapshot("part2 kills", host, client)
        return row.block(cells, f"aliens left after {KILL_PASSES} kill passes: {live_aliens(host)}")
    t_end = time.time()
    end_part1(row, host, client)
    ok, secs = wait(lambda: all(in_battle(gc) and snap(gc)["missionType"] == MT2 for gc in (host, client)), PART2_S, 0.2)
    secs = round(time.time() - t_end, 2)
    rec = row.ev.setdefault("part2", {"bothIn": ok, "secsAfterEndTurn": secs, "stacks": [stack(host), stack(client)]})
    if not ok:
        bad = [f"not both inBattle in {MT2} within {PART2_S} s after the END TURN (host {snap(host)} {stack(host)}, "
               f"client {snap(client)} {stack(client)})"]
    else:
        spine = briefings(host, client)
        calm = wait(lambda: idle(host) and idle(client), IDLE_S, 0.2)[0] if spine is True else False
        rec.update(spine=spine, idle=calm)
        bad = [] if spine is True else [f"part 2 briefings: {spine}"]
        bad += [] if calm or spine is not True else [f"not both idle within {IDLE_S} s ({stack(host)}, {stack(client)})"]
        more, now = part2_bad(host, client, ctx["survivors"])
        rec["battle"] = now
        bad += more
        bad += hash_bad(host, client, "part 2") if spine is True else []
    check(row, "part2_starts", bad, f"both in {MT2} {secs} s after the END TURN with part 1's survivors "
                                    f"{ctx['survivors']} on seat 1, census equal, hash EQUAL", host, client)
    lines = {gc.name: pvp_lines(gc, cur[gc.name]) for gc in (host, client)}
    row.ev["pvpLines"] = lines
    check(row, "part2_no_handoff", [f"{n}: {len(v)} new {PVP_LINE} line(s): {v[:3]}" for n, v in lines.items() if v],
          f"no new {PVP_LINE} line on either machine", host, client)


def row_part2_drop(row, host, client, ctx):
    cells = ROWS["part2_drop"]
    started = part1(row, host, client, ctx)
    if started is not True:
        snapshot("part2_drop part 1", host, client)
        return row.block(cells, f"part 1 did not start: {started}")
    if not kill_part1(row, host, client, ctx):
        snapshot("part2_drop kills", host, client)
        return row.block(cells, f"aliens left after {KILL_PASSES} kill passes: {live_aliens(host)}")
    name = q(host, "get_coop").get("clientName") or CLIENT
    b1 = ctx["B1"]
    b2 = b1 + 1 if isinstance(b1, int) else None
    w = row.ev.setdefault("window", {"B1": b1})
    w["hold"] = q(client, "hold_battle_ready", on=True)
    end_part1(row, host, client)
    t1, he, held, opened = time.time(), {}, None, False
    while time.time() - t1 < WINDOW_S:
        he, held = phase(host), q(client, "hold_battle_ready").get("held")
        if he.get("phase") == "Handshake" and he.get("battleId") == b2 and held is True:
            opened = True
            break
        time.sleep(0.2)
    w.update(opened=opened, secs=round(time.time() - t1, 2), host=he, held=held, hostStack=stack(host),
             clientStack=stack(client), part2Host=snap(host), client=phase(client))
    if not opened:
        snapshot("part2_drop window", host, client)
        return row.block(cells, f"no window within {WINDOW_S} s (host {he}, client held {held}, host stack {stack(host)})")
    n_k = len(S2F.log(host))
    client.kill()
    t_k, polls, since, waits = time.time(), [], None, False
    while time.time() - t_k < WAITS_S:
        hs, d = stack(host), q(host, "coop_dialog_info")
        hb = q(host, "world_state").get("has_battle")
        p = [hs[-4:], d.get("code"), d.get("backVisible"), hb]
        if not polls or polls[-1][1:] != p:
            polls.append([round(time.time() - t_k, 2)] + p)
        if hs[-3:] == [GEO, BRF, COOP] and d.get("code") == 62 and hb is True:
            since = since or time.time()
            if time.time() - since >= STEADY_S:
                waits = True
                break
        else:
            since = None
        time.sleep(0.2)
    row.ev["afterKill"] = {"polls": polls[:20], "waitingLine": S2F.since(host, n_k, WAITING_LINE),
                           "unwind": S2F.since(host, n_k, S2F.UNWIND), "part2Host": snap(host)}
    last = polls[-1] if polls else None
    check(row, "part2_waits", [] if waits else [f"the host did not wait inside part 2 within {WAITS_S} s of the kill "
                                                f"(last [t, stack, code, backVisible, has_battle] {last})"],
          f"host stack {last[1] if last else None}, code 62, has_battle true {last[0] if last else None} s after the "
          f"kill", host)
    s2 = {"name": name}
    evd = row.ev.setdefault("rejoin", {})
    resumed = S2F.rejoin(host, s2, KEYS["part2_drop"], f"{TAG}_part2_drop", len(S2F.log(host)), evd)
    c2 = ctx["client2"] = s2.get("client2")
    evd["verdict"] = resumed
    again_cell(row, host, c2, ctx, s2, evd)


def again_cell(row, host, c2, ctx, s2, evd):
    if "t_resume" not in s2 or c2 is None:
        return check(row, "part2_again", [f"no RESUME: {evd.get('wait') or evd.get('join') or evd.get('RESUME')}"], "",
                     host, c2)
    n_r, rec = s2["n_resume"], row.ev.setdefault("again", {})
    lines = lambda: (S2F.since(host, n_r, S2F.REARM), S2F.since(host, n_r, S2F.OFFER))  # noqa: E731
    ok, secs = wait(lambda: all(lines()), REARM_S, 0.25)
    rearm, offer = lines()
    rec.update(offered=ok, offeredS=secs, rearm=rearm, offer=offer)
    bad = [f"after RESUME the host's log has {len(rearm)} re-armed and {len(offer)} battle_offer line(s) within "
           f"{REARM_S} s (want 1 each)"] if (len(rearm), len(offer)) != (1, 1) else []
    spine = briefings(host, c2) if ok else "not offered"
    calm = wait(lambda: idle(host) and idle(c2), IDLE_S, 0.2)[0] if spine is True else False
    rec.update(spine=spine, idle=calm)
    bad += [] if spine is True else [f"part 2 briefings: {spine}"]
    if spine is True:
        more, now = part2_bad(host, c2, ctx["survivors"])
        rec["battle"] = now
        bad += more
    check(row, "part2_again", bad, f"part 2 offered again {secs} s after RESUME, both in {MT2} with part 1's survivors "
                                   f"{ctx['survivors']}, census equal", host, c2)


# ---------------------------------------------------------------- boots
def run_row(name):
    host = GameClient("host", None, make_user_dir(f"{TAG}_{name}_host"))
    client = GameClient("client", None, make_user_dir(f"{TAG}_{name}_client"))
    ctx, row, t_row, err = {"host": host, "client": client, "client2": None}, Row(name, ROWS[name]), time.time(), None
    row.ev["crash0"] = len(crash_set())
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        PF.start_pvp_campaign(host, client, KEYS[name], alien_player="host")
        geo.slow_clock(host, client)
        ctx["x"] = check_sides(host, client)
    except Exception as e:  # noqa: BLE001
        snapshot(f"boot {name}", host, client)
        row.block(ROWS[name], f"boot: {type(e).__name__}: {str(e)[:300]}")
        ctx["x"] = None
    if ctx["x"] is not None:
        try:
            ROW_FNS[name](row, host, client, ctx)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:400]}"
            snapshot(name, host, ctx["client2"] or client)
    row.ev["newCrash"] = len(crash_set()) - row.ev["crash0"]
    row.ev["wallS"] = round(time.time() - t_row, 1)
    row.finish(err)
    for gc in (ctx["client2"], client, host):
        if gc is not None:
            safe(lambda gc=gc: gc.shutdown(expected_returncodes=SHUT_RC), 0)


ROW_FNS = {"rejoin": row_rejoin, "part2": row_part2, "part2_drop": row_part2_drop}


def main():
    wanted = sys.argv[1:] or list(ROWS)
    t0 = time.time()
    for name in ROWS:
        if name in wanted:
            run_row(name)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: rejoin and the final mission's second part on the host's one world: "
          f"{passed}/{len(RESULTS)} cells PASS, wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
