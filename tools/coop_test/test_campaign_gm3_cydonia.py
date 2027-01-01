"""test_campaign_gm3_cydonia.py: the final mission in a PvP campaign where the host plays the aliens and the client plays
X-COM, on the host's one world. The X-COM player's YES on the final mission (real play's stack: the destination picker
under the confirmation) puts up its wait box; the host starts the mission in its world; both play both parts; the X-COM
player's part-2 abort with the alien host's YES ends the campaign as vanilla on both machines (no debriefing, the ending,
the statistics); both reach the main menu.

Boot: gm3, key 48027, dirs campaign_gm3_cydonia_host / _client. Bring-up: PF.start_pvp_campaign(alien_player="host"),
HOST0 / CLIENT0, gamemode 3 on both, coop_sides playsAliens host true / client false and oneWorld true on both as
preconditions, geo.slow_clock. Staging: SQ = the two lowest-id client base soldiers with recovery 0 alone on the
Skyranger (the client's own craft_assign; both machines list SQ aboard); the client drained to GeoscapeState;
open_select_destination then open_cydonia (stack [GeoscapeState, SelectDestinationState, ConfirmCydoniaState]); client
set_seed 1, confirm_cydonia; then the client's stack and co-op dialog sampled every POLL_S until both are in battle. A
bring-up, staging or abort-step miss is a setup failure: ONE "CAPTURE boot:" line (both stacks, battle_state phase /
side / turn / missionType, coop_dialog_info, get_coop, the last 40 engine log lines) and every remaining cell FAILs
"boot".
Row final_mission (one PASS / FAIL line per cell, one EVIDENCE line, one ROW line; a cell whose precondition was never
reached FAILs "blocked: <why>"):
  entry         both inBattle <= ENTRY_S; the client's wait between its YES and the entry: at least one sample, every
                sample's top a CoopState with code 3, or code 73 directly above a CoopState (once 73 shows, 3 is never
                on top again), and no sample holds SelectDestinationState; 0 new client WARN lines; the spine passed;
                both missionType STR_MARS_CYDONIA_LANDING; 0 new [coop-pvp] lines on both since the row's start.
  seat_census   census equal on both: faction 0 = SQ on seat 1, faction 1 on seat 0 with hasAI false, no other
                faction.
  stage_two     (host kill_all faction 1; with no host BriefingState: client END TURN, the host's NextTurnState
                closed) both stage-2 BriefingState <= STAGE_S; after the spine both BattlescapeState, turn 1,
                STR_MARS_THE_FINAL_ASSAULT, map and battleId equal (> stage 1's); census as seat_census with faction 0
                a non-empty subset of SQ.
  abort_ending  (client abort, its AbortMissionState OK, which asks nobody; then a poll every POLL_END_S, never
                a dismiss) within END_S both ending_state {ending 2, statistics true}; no DebriefingState at any poll;
                Slideshow / VideoState seen on both; the client's battleEnd {applied 1, reason abort, gameOver true},
                hashVerify (else lastHashVerify) = {battle_end, host seq}.
  main_menu     (host statistics_ok, then client) both [MainMenuState] <= MENU_S; both processes alive.
  no_desync     desyncSeen false on both before the abort; assert_hash_clean(full=True) EQUAL after each spine; 0 new
                crash files.
A failure looks like this: exit 2 - entry FAILs when the client's globe or destination picker shows between its YES and
the battle, or when the host starts no battle (seat_census .. no_desync then FAIL "blocked: both machines never reached
the stage-1 battlescape (entry)").
ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_gm3_cydonia.py
"""

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_campaign_battle_gm3_end as G3E  # noqa: E402

SILENT_SKIP = "expects that nobody but the one X-COM player decides about the last mission: a silent player in the same squad is asked too"

# ----- pins -----
KEY = "48027"
SEED = 1                                     # set on the X-COM CLIENT right before confirm_cydonia
SQUAD = 2
MISSION_1, MISSION_2 = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"
ROUTE = ["GeoscapeState", "SelectDestinationState", "ConfirmCydoniaState"]
WARN = "offerBattle() called on a non-host machine - ignoring"
PVP_LINE = "[coop-pvp]"
WAIT, DOWNLOAD = 3, 73                       # the client's "Waiting for HostPlayer" box and battle-download dialog
END_LOSE = 2
# ----- bounds (s) -----
ENTRY_S, STAGE_S, ABORT_S, END_S, MENU_S, ABOARD_S, POLL_S, POLL_END_S = 60, 30, 30, 30, 30, 10, 0.02, 0.5
CELLS = ["entry", "seat_census", "stage_two", "abort_ending", "main_menu", "no_desync"]
RESULTS = []          # (cell, ok, detail)


class FixtureMiss(Exception):
    pass


def cell(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def block(names, why):
    for n in names:
        if n not in {x[0] for x in RESULTS}:
            cell(n, False, f"blocked: {why}")


def rc(gc):
    return None if gc.proc is None else gc.proc.poll()


def stack(gc):
    try:
        return session.states_stripped(gc)
    except Exception as e:  # noqa: BLE001
        return f"probe failed ({type(e).__name__}: {str(e)[:120]}), rc={rc(gc)}"


def has(gc, name):
    st = stack(gc)
    return isinstance(st, list) and any(name in s for s in st)


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def bview(gc):
    b = battle_state(gc)
    return {"inBattle": b.get("inBattle"), "missionType": b.get("missionType"), "mapFingerprint": b.get("mapFingerprint"),
            "turn": b.get("turn"), "side": b.get("side"), "battleId": (b.get("authority") or {}).get("battleId")}


def census(gc):
    return [{k: u.get(k) for k in ("id", "faction", "coop", "hasAI", "isOut")} for u in battle_state(gc).get("units", [])]


def ending(gc):
    r = gc.cmd({"cmd": "ending_state"})
    return {k: r.get(k) for k in ("hasSave", "ending", "statistics", "campaignEnded")}


def attempt(fn, ok_text):
    try:
        fn()
        return True, ok_text
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {str(e)[:400]}"


def seats_bad(hcen, ccen, sq, subset):
    """seat_census' census rule on both machines; subset=True (stage 2): faction-0 ids a non-empty subset of SQ."""
    bad = []
    for nm, cen in (("host", hcen), ("client", ccen)):
        f0 = sorted(u["id"] for u in cen if u.get("faction") == 0)
        if (subset and (not f0 or not set(f0) <= set(sq))) or (not subset and f0 != sorted(sq)):
            bad.append(f"{nm}: faction 0 ids {f0} (want {'a non-empty subset of ' if subset else ''}SQ {sorted(sq)})")
        bad += [f"{nm}: unit {u['id']} faction 0 seat {u.get('coop')}" for u in cen if u.get("faction") == 0 and u.get("coop") != 1]
        bad += [] if any(u.get("faction") == 1 for u in cen) else [f"{nm}: no faction 1 unit"]
        bad += [f"{nm}: unit {u['id']} faction 1 seat {u.get('coop')} hasAI {u.get('hasAI')}" for u in cen
                if u.get("faction") == 1 and (u.get("coop") != 0 or u.get("hasAI") is not False)]
        bad += [f"{nm}: unit {u['id']} faction {u.get('faction')}" for u in cen if u.get("faction") not in (0, 1)]
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop"), u.get("hasAI")) for u in cen)  # noqa: E731
    if key(hcen) != key(ccen):
        bad.append(f"census (id, faction, seat, hasAI) host {key(hcen)} != client {key(ccen)}")
    return bad


def wait_bad(samples):
    """The client's wait over the samples taken before its entry (no BattlescapeState on its stack): [] when there is
    at least one, every one's top is a CoopState with code 3 (until a 73 shows) or code 73 directly above a CoopState,
    and none holds SelectDestinationState."""
    pre = [s for s in samples if not (isinstance(s["stack"], list) and "BattlescapeState" in s["stack"])]
    if not pre:
        return ["no client sample between its YES and the entry"]
    bad, seen73 = [], False
    for s in pre:
        st = s["stack"] if isinstance(s["stack"], list) else []
        top, code = (st or [""])[-1], s["code"]
        if "SelectDestinationState" in st:
            bad.append(f"t {s['t']}: SelectDestinationState on the stack {st}")
        elif top == "CoopState" and code == WAIT and not seen73:
            pass
        elif top == "CoopState" and code == DOWNLOAD and len(st) >= 2 and st[-2] == "CoopState":
            seen73 = True
        else:
            bad.append(f"t {s['t']}: top {top or s['stack']} code {code} stack {st[-3:]}")
        if len(bad) >= 3:
            break
    return bad


def capture_boot(err, host, client):
    cap = {}
    for gc in (host, client):
        try:
            bs = battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "rc": rc(gc),
                            "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn", "missionType")},
                            "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": gc.cmd({"cmd": "get_coop"}),
                            "coop_sides": gc.cmd({"cmd": "coop_sides"}), "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def bring_up(host, client, ev):
    """test_campaign_battle_gm3_end's bring_up with this file's KEY."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    ch, cc = G3E.coop(host), G3E.coop(client)
    sh, sc = G3E.side_flags(host), G3E.side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    rp = G3E.probe(host)
    host0 = {"sides": sh, "funds": hg.get("funds"), "bases": G3E.world_bases(hg), "ids": rp.get("ids"),
             "daysPassed": rp.get("daysPassed"), "monthsPassed": rp.get("monthsPassed")}
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    client0 = {"sides": sc, "funds": cg.get("funds"), "bases": G3E.world_bases(cg), "base": xb and xb.get("name"),
               "sky": sky and {"type": sky.get("type"), "id": sky.get("id")}, "soldiers": sids}
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0, gamemode=[ch.get("gamemode"), cc.get("gamemode")])
    if not (ch.get("gamemode") == 3 and cc.get("gamemode") == 3 and sh.get("playsAliens") is True
            and sc.get("playsAliens") is False and sh.get("oneWorld") is True and sc.get("oneWorld") is True):
        capture_boot(f"bring-up preconditions: gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} (want 3), "
                     f"coop_sides host {sh} client {sc} (want playsAliens true / false, oneWorld true on both)", host, client)
    if not xb or not sky or len(sids) < SQUAD:
        capture_boot(f"the client has no real base / Skyranger / {SQUAD} soldiers (base {xb and xb.get('name')}, sky {sky}, "
                     f"soldiers {sids})", host, client)
    geo.slow_clock(host, client)
    return client0


def aboard(gc, base, craft_id):
    return sorted(s["id"] for s in PF._soldiers_in(gc, base) if s.get("craftId") == craft_id and s.get("craft"))


def sample_until_both_in(host, client, t0):
    """A sample every POLL_S until both inBattle (<= ENTRY_S): the client's co-op dialog first, then its stack."""
    out = []
    while time.time() - t0 < ENTRY_S:
        d = client.cmd({"cmd": "coop_dialog_info"})
        s = stack(client)
        out.append({"t": round(time.time() - t0, 2), "stack": s, "code": d.get("code") if d.get("present") else None,
                    "title": d.get("title") if d.get("present") else None})
        if bview(host).get("inBattle") and bview(client).get("inBattle"):
            break
        time.sleep(POLL_S)
    return out


def stage(host, client, client0, ev):
    """SQ and the route, the client's confirm_cydonia, the samples up to both inBattle. Returns (sq, w0, pvp0, t_confirm,
    samples). A miss before the confirm = setup failure."""
    sky, base = client0["sky"], client0["base"]
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    recs = {sid: G3E.srec(client, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        capture_boot(f"fewer than {SQUAD} client base soldiers with recovery 0: "
                     f"{ {s: (recs[s].get('where'), recs[s].get('recovery')) for s in sids} }", host, client)
    asg = [client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": base,
                       "soldier_id": sid, "on": False}) for sid in sids]
    asg += [client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": base,
                        "soldier_id": sid, "on": True}) for sid in sq]
    if not all(r.get("ok") for r in asg):
        capture_boot(f"client craft_assign (SQ {sq}): {[r for r in asg if not r.get('ok')][:2]}", host, client)
    ok, ev["aboardS"] = BES.wait_until(lambda: aboard(host, base, sky["id"]) == sorted(sq)
                                       and aboard(client, base, sky["id"]) == sorted(sq), ABOARD_S, 0.1)
    if not ok:
        capture_boot(f"SQ {sq} not alone on the Skyranger on both within {ABOARD_S} s (host {aboard(host, base, sky['id'])}, "
                     f"client {aboard(client, base, sky['id'])})", host, client)
    drained, _hit = geo.drain_popups(client)
    if (stack(client) or [None])[-1] != "GeoscapeState":
        capture_boot(f"client top {stack(client)} after drain_popups {drained} (want GeoscapeState)", host, client)
    osd = client.cmd({"cmd": "open_select_destination", "craft_id": sky["id"], "craft_type": "STR_SKYRANGER"})
    oc = client.cmd({"cmd": "open_cydonia", "craft_id": sky["id"]}) if osd.get("ok") else {}
    route = stack(client)
    ev.update(SQ=sq, drained=drained, openSelectDestination=osd, openCydonia=oc, clientRoute=route, hostStackAtConfirm=stack(host))
    if not osd.get("ok") or not oc.get("ok") or route != ROUTE:
        capture_boot(f"the route: open_select_destination {osd}, open_cydonia {oc}, client stack {route} (want {ROUTE})",
                     host, client)
    w0 = BES.log_count(client, WARN)
    pvp0 = [BES.log_count(host, PVP_LINE), BES.log_count(client, PVP_LINE)]
    host.ok({"cmd": "set_seed", "seed": SEED})   # the host makes the battle
    sd = client.cmd({"cmd": "set_seed", "seed": SEED})
    t_confirm = time.time()
    cf = client.cmd({"cmd": "confirm_cydonia"})
    if not sd.get("ok") or not cf.get("ok"):
        capture_boot(f"client set_seed {sd} / confirm_cydonia {cf}", host, client)
    samples = sample_until_both_in(host, client, t_confirm)
    ev["samples"] = {"n": len(samples), "first": samples[:3], "last": samples[-2:]}
    return sq, w0, pvp0, t_confirm, samples


def check_entry(host, client, sq, w0, pvp0, tc, samples, ev, ctx):
    ok = bool(bview(host).get("inBattle")) and bool(bview(client).get("inBattle"))
    secs = round(time.time() - tc, 2)
    ev.update(entryS=secs, stacksAtEntry=[stack(host), stack(client)])
    wait = wait_bad(samples)
    sp_ok, sp_detail = attempt(lambda: session.briefings_to_battlescape(host, client), "spine passed") if ok else (False, "")
    warn = BES.log_count(client, WARN) - w0
    pvp = [BES.log_count(host, PVP_LINE) - pvp0[0], BES.log_count(client, PVP_LINE) - pvp0[1]]
    hb, cb = bview(host), bview(client)
    ev.update(warnDelta=warn, pvpLines=pvp, battle1={"host": hb, "client": cb})
    bad = [f"the client's wait: {'; '.join(wait)}"] if wait else []
    bad += [f"{warn} new client log line(s) '{WARN}' (want 0)"] if warn != 0 else []
    bad += [f"new '{PVP_LINE}' lines host / client {pvp} since the row's start (want [0, 0])"] if pvp != [0, 0] else []
    if not ok:
        bad.append(f"inBattle host/client {[hb.get('inBattle'), cb.get('inBattle')]} {secs} s after the confirm (want both; "
                   f"stacks host {ev['stacksAtEntry'][0]} client {ev['stacksAtEntry'][1]})")
    elif not sp_ok:
        bad.append(f"session.briefings_to_battlescape raised {sp_detail} (stacks {[stack(host), stack(client)]})")
    else:
        bad += [f"{nm} missionType {b.get('missionType')!r} (want {MISSION_1!r})" for nm, b in (("host", hb), ("client", cb))
                if b.get("missionType") != MISSION_1]
    pre = len([s for s in samples if not (isinstance(s["stack"], list) and "BattlescapeState" in s["stack"])])
    cell("entry", not bad, "; ".join(bad) or f"both inBattle {secs} s after the confirm; the client's wait on all {pre} sample(s) "
         f"between its YES and the entry, never SelectDestinationState; 0 non-host warnings; spine passed; {MISSION_1}; "
         f"0 new '{PVP_LINE}' lines")
    if not (ok and sp_ok):
        ctx["blocked"] = "both machines never reached the stage-1 battlescape (entry)"


def check_seats(host, client, sq, ev, ctx):
    hcen, ccen = census(host), census(client)
    ctx["hash"].append(("stage 1",) + attempt(lambda: session.assert_hash_clean(host, client, full=True, what="stage 1"), "EQUAL"))
    ev.update(census1={"host": hcen, "client": ccen})
    bad = seats_bad(hcen, ccen, sq, subset=False)
    cell("seat_census", not bad, "; ".join(bad) or f"census equal on both ({len(hcen)} units): SQ {sorted(sq)} on seat 1, faction 1 on seat "
         "0 without AI")


def check_stage_two(host, client, sq, ev, ctx):
    a = {}
    ev["stage1Action"] = a
    b1 = bview(host).get("battleId")
    G2F.kill_all(host, client, 1, a, "kills")
    if not has(host, "BriefingState"):
        a["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        a["closeNext"] = BES.close_host_nextturn(host)
    ok, secs = BES.wait_until(lambda: has(host, "BriefingState") and has(client, "BriefingState"), STAGE_S, 0.1)
    ev.update(stage2BriefingS=secs, stacksAtStage2=[stack(host), stack(client)])
    bad = [] if ok else [f"not both stage-2 BriefingState within {STAGE_S} s (stacks host {stack(host)} client {stack(client)})"]
    sp_ok, sp_detail = attempt(lambda: session.briefings_to_battlescape(host, client), "spine passed") if ok else (False, "")
    bad += [f"stage-2 briefings_to_battlescape raised {sp_detail} (stacks {[stack(host), stack(client)]})"] if ok and not sp_ok else []
    hb, cb = bview(host), bview(client)
    ev.update(battle2={"host": hb, "client": cb}, battleId1=b1)
    if ok and sp_ok:
        ctx["hash"].append(("stage 2",) + attempt(lambda: session.assert_hash_clean(host, client, full=True, what="stage 2"), "EQUAL"))
        hcen, ccen = census(host), census(client)
        ev["census2"] = {"host": hcen, "client": ccen}
        for nm, gc, b in (("host", host, hb), ("client", client, cb)):
            if (stack(gc) or [None])[-1] != "BattlescapeState" or b.get("turn") != 1 or b.get("missionType") != MISSION_2:
                bad.append(f"{nm} top {(stack(gc) or [None])[-1]} turn {b.get('turn')} missionType {b.get('missionType')!r} (want "
                           f"BattlescapeState, 1, {MISSION_2!r})")
        if hb.get("mapFingerprint") is None or hb.get("mapFingerprint") != cb.get("mapFingerprint"):
            bad.append(f"mapFingerprint host {hb.get('mapFingerprint')!r} != client {cb.get('mapFingerprint')!r}")
        if not (isinstance(hb.get("battleId"), int) and isinstance(b1, int) and hb.get("battleId") > b1
                and cb.get("battleId") == hb.get("battleId")):
            bad.append(f"battleId host {hb.get('battleId')} client {cb.get('battleId')} (want equal and > stage 1's {b1})")
        bad += seats_bad(hcen, ccen, sq, subset=True)
    cell("stage_two", not bad, "; ".join(bad) or f"both stage-2 briefings {secs} s; turn 1 {MISSION_2} on both, map and battleId "
         f"{hb.get('battleId')} (> {b1}) equal; census as seat_census")
    if not (ok and sp_ok):
        ctx["blocked"] = "both machines never reached the stage-2 battlescape (stage_two)"


def check_ending(host, client, ev, ctx):
    ctx["desync"] = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    v = ev.setdefault("retreat", {})
    v["abort"] = client.cmd({"cmd": "battle_action", "action": "abort"})
    ok, v["abortStateS"] = BES.wait_until(lambda: (stack(client) or [None])[-1] == "AbortMissionState", ABORT_S, 0.1)
    if not ok:
        capture_boot(f"no client AbortMissionState within {ABORT_S} s (stack {stack(client)})", host, client)
    d = client.cmd({"cmd": "dismiss_popup"})
    v["dismiss"] = d.get("handled")
    if d.get("handled") != "AbortMissionState":
        capture_boot(f"client dismiss_popup {d} (want handled AbortMissionState)", host, client)
    try:
        v["retreat"] = session.pvp_retreat(host, host)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"session.pvp_retreat(host, host): {str(e)[:300]}", host, client)
    p = ev.setdefault("poll", {"debrief": {}, "slideshow": {}, "video": {}, "statistics": {}, "polls": []})
    tv = time.time()
    while True:
        ts = round(time.time() - tv, 2)
        for gc in (host, client):
            st, e = stack(gc), ending(gc)
            p["polls"].append([ts, gc.name, st, e])
            for key, name in (("debrief", "DebriefingState"), ("slideshow", "SlideshowState"), ("video", "VideoState")):
                if isinstance(st, list) and any(name in s for s in st):
                    p[key].setdefault(gc.name, ts)
            if e.get("ending") == END_LOSE and e.get("statistics"):
                p["statistics"].setdefault(gc.name, ts)
        if sorted(p["statistics"]) == ["client", "host"] or ts >= END_S:
            break
        time.sleep(max(0.0, POLL_END_S - (time.time() - tv - ts)))
    eh, ec = event_state(host), event_state(client)
    hbe, cbe = eh.get("battleEnd") or {}, ec.get("battleEnd") or {}
    hv = cbe.get("hashVerify") if isinstance(cbe.get("hashVerify"), dict) else ec.get("lastHashVerify")
    ev.update(battleEnd={"host": hbe, "client": cbe}, clientVerify=hv)
    both = sorted(p["statistics"]) == ["client", "host"]
    bad = [] if both else [f"ending {END_LOSE} + statistics not on both within {END_S} s: {p['statistics']} (last host {ending(host)} "
                           f"client {ending(client)})"]
    bad += [f"a DebriefingState on a stack (s after the abort): {p['debrief']}"] if p["debrief"] else []
    seen = {n for k in ("slideshow", "video") for n in p[k]}
    bad += [f"SlideshowState / VideoState seen on {sorted(seen)} (want both)"] if seen != {"client", "host"} else []
    bad += [f"client battleEnd {k} {cbe.get(k)!r} (want {w!r})" for k, w in (("applied", 1), ("reason", "abort"), ("gameOver", True))
            if cbe.get(k) != w]
    if not isinstance(hv, dict) or hv.get("kind") != "battle_end" or hv.get("seq") != hbe.get("seq"):
        bad.append(f"client battle_end verify {hv} (want kind battle_end, seq {hbe.get('seq')})")
    cell("abort_ending", not bad, "; ".join(bad) or f"ending {END_LOSE} + statistics on both at {p['statistics']} s; no debriefing; "
         f"slideshow / video on both; the client applied battle_end (abort, gameOver) hash-clean at seq {hbe.get('seq')}")
    if not both:
        ctx["blocked"] = "the ending never reached both statistics screens (abort_ending)"


def check_menu(host, client, ev):
    m = {"host": host.cmd({"cmd": "statistics_ok"}), "client": client.cmd({"cmd": "statistics_ok"})}
    ok, secs = BES.wait_until(lambda: stack(host) == ["MainMenuState"] and stack(client) == ["MainMenuState"], MENU_S)
    ev["menus"] = dict(m, secs=secs, stacks=[stack(host), stack(client)], rc=[rc(host), rc(client)])
    bad = [] if ok else [f"not both [MainMenuState] within {MENU_S} s (stacks host {stack(host)} client {stack(client)}; "
                         f"statistics_ok {m})"]
    bad += [f"{gc.name} process exited rc={rc(gc)}" for gc in (host, client) if rc(gc) is not None]
    cell("main_menu", not bad, "; ".join(bad) or f"both main menus {secs} s after the statistics OKs; both alive")


def check_common(host, client, ctx, crash0):
    if "desync" not in ctx:          # the abort never ran (stage_two blocked it): desyncSeen now
        ctx["desync"] = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    new = sorted(crash_set() - crash0)
    bad = [f"desyncSeen before the abort host {ctx['desync'][0]!r} client {ctx['desync'][1]!r} (want false on both)"] \
        if ctx["desync"] != [False, False] else []
    bad += [f"hash_now full after the {w} spine: {d}" for w, ok, d in ctx["hash"] if not ok]
    bad += [f"{len(new)} new crash file(s) since the row's start (first {os.path.basename(new[0])})"] if new else []
    cell("no_desync", not bad, "; ".join(bad) or f"desyncSeen false on both before the abort; hash EQUAL after "
         f"{len(ctx['hash'])} spine(s); 0 new crash files")


def run_row(host, client, client0, ev):
    ctx = {"blocked": None, "hash": []}
    crash0 = crash_set()
    sq, w0, pvp0, tc, samples = stage(host, client, client0, ev)
    check_entry(host, client, sq, w0, pvp0, tc, samples, ev, ctx)
    for fn in (lambda: check_seats(host, client, sq, ev, ctx),
               lambda: check_stage_two(host, client, sq, ev, ctx),
               lambda: check_ending(host, client, ev, ctx), lambda: check_menu(host, client, ev)):
        if ctx["blocked"]:
            break
        fn()
    if ctx["blocked"] and ctx["blocked"].endswith("(entry)"):
        block(CELLS, ctx["blocked"])
        return
    if ctx["blocked"]:
        block(CELLS[:-1], ctx["blocked"])
    check_common(host, client, ctx, crash0)


def main():
    host = GameClient("host", None, make_user_dir("campaign_gm3_cydonia_host"))
    client = GameClient("client", None, make_user_dir("campaign_gm3_cydonia_client"))
    t0, ev = time.time(), {}
    try:
        try:
            client0 = bring_up(host, client, ev)
            run_row(host, client, client0, ev)
        finally:
            try:
                with open(os.path.join(host.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as fh:
                    ev["hostGuestLines"] = [ln.rstrip() for ln in fh if "[coop-guest" in ln]
            except OSError as e:
                ev["hostGuestLines"] = f"unreadable: {e}"
            print(f"EVIDENCE final_mission: {json.dumps(dict(ev, wall=round(time.time() - t0, 1)), sort_keys=True, default=str)}", flush=True)
    except FixtureMiss as e:
        block(CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block(CELLS, f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            host.shutdown()
        finally:
            client.shutdown()
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"ROW final_mission: {'PASS' if not fails else 'FAIL'}" + (f" ({len(fails)} failing: {fails})" if fails else ""), flush=True)
    print(f"\n==== test_campaign_gm3_cydonia: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(CELLS) else 2)


if __name__ == "__main__":
    main()
