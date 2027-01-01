"""Row gm3_rearm: the final mission in a PvP campaign where the host plays the aliens and the client plays X-COM, on the
host's one world, whose X-COM player is lost between part 1 and part 2. Part 2 WAITS on the alien host (part 1's results
kept); after the rejoin and the alien host's RESUME the same part 2 is offered again and both play it.

ONE boot (gm3, key KEY, dirs gm3_rearm_host / _client / _client2). Bring-up and staging =
test_campaign_gm3_cydonia.py's bring_up / stage / capture_boot copied with KEY and the row id as parameters (that
file reads its own KEY inside them): SQ alone on the Skyranger, the client's open_select_destination {Skyranger,
STR_SKYRANGER}, open_cydonia, set_seed SEED, confirm_cydonia; a miss is a setup failure (ONE CAPTURE line, every cell
FAILs "boot"). Then part 1 (entry <= ENTRY_S, the spine, hash); kill_all faction 1, client hold_battle_ready {on: true},
client END TURN + the host's NextTurnState closed, the window (host Handshake battleId B1 + 1, client held) <= WINDOW_S;
client.kill(), W of host stacks at POLL; test_stage2_failed_start's rejoin() (client2, join_tcp NAME, resumeAck <= RJ,
profile_ok, RESUME); part 2.

  gm3_rearm_1 GUARD part 1 (both inBattle, the spine, MT1 on both, 0 new [coop-pvp] lines on both since the row's start)
              + the window (precondition; a failure ends the row).
  gm3_rearm_2 FIX   PARK +1 and UNWIND +0.
  gm3_rearm_3 FIX   the alien host waits inside part 2 at W: [.., GeoscapeState, BriefingState, CoopState] 62
              backVisible false, has_battle true, PART2 Idle / MT2 / FP2, gamemode 3, the host's bases == the client's.
  gm3_rearm_4 GUARD the rejoin reaches RESUME (resumeAck <= RJ, RESUME pressed, RESUMED_GUARD +0, client2 never > 30 s
              on 52).
  gm3_rearm_5 FIX   part 2 starts for both: has_battle true at RESUME; REARM +1 and OFFER +1 <= REARM_S; the spine to
              turn 1; PART2 host == client2 (Active, battleId > B1 + 1, turn 1, MT2, FP2, xcom == XCOM2); census seats;
              hash EQUAL; UNWIND 0.
  gm3_rearm_6 GUARD desyncSeen false on host and client before the kill and on host and client2 at the end; part 1's
              hash EQUAL.
  gm3_rearm_7 GUARD CRASH 0 (no new crash file in this lane's crash folder since the row's start).
UNWIND / PARK counted since the kill, REARM / OFFER since the RESUME press (test_stage2_failed_start's needles). PART2 =
test_stage2_failed_start's part2(). FP2 / XCOM2 / B1 read at run time. EVIDENCE before each verdict; a failed row prints
ONE CAPTURE line. ONE foreground run, no skip path; exit 0 only when every cell passes, else 2. A failure looks like
this: gm3_rearm_3 FAILs with the host's stack [BriefingState, CoopState] when the final mission's start popped the
host's Geoscape; gm3_rearm_2 / _3 / _5 FAIL with UNWIND +1 and no part 2 on the host when the lost partner unwinds part
2 instead of keeping it waiting.

Run:  python tools/coop_test/test_stage2_gm3_rearm.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_campaign_battle_gm3_end as G3E  # noqa: E402
import test_stage2_failed_start as S2F  # noqa: E402
from test_campaign_gm3_cydonia import (stack, has, bview, census, seats_bad, attempt, crash_set, aboard,  # noqa: E402
                                            SEED, SQUAD, ROUTE, MISSION_1, MISSION_2, PVP_LINE, ABOARD_S)
from test_stage2_failed_start import (Row, Stop, q, short, ev, log, since, dlg, part2, wait, rejoin,  # noqa: E402
                                         UNWIND, PARK, REARM, OFFER)

SILENT_SKIP = "expects that the battle waits for its one client before it begins or goes on: with more players the first one who is ready lets it begin"

# ----- lobby key, user-dir tag, missions -----
KEY, TAG = "48607", "gm3_rearm"
MT1, MT2 = MISSION_1, MISSION_2
GEO, BRF, COOP = "GeoscapeState", "BriefingState", "CoopState"
# ----- bounds (s) -----
ENTRY_S, WINDOW_S, W, POLL, RJ, REARM_S = 60, 30, 15.0, 0.2, 60, 60
CELLS = ["gm3_rearm_%d" % i for i in range(1, 8)]


class FixtureMiss(Exception):
    pass


def capture_boot(err, host, client, rid):
    """test_campaign_gm3_cydonia's capture_boot with the row id a parameter: ONE CAPTURE line, then FixtureMiss."""
    cap = {}
    for gc in (host, client):
        try:
            bs = session.battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "rc": None if gc.proc is None else gc.proc.poll(),
                            "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn", "missionType")},
                            "event_state": ev(gc), "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}),
                            "get_coop": gc.cmd({"cmd": "get_coop"}), "coop_sides": gc.cmd({"cmd": "coop_sides"}),
                            "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE {rid}: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def bring_up(host, client, bev, key, rid):
    """test_campaign_gm3_cydonia's bring_up with KEY and the row id as parameters; NAME = host get_coop.clientName."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, key, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client, rid)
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
    name = S2F.coop(host).get("clientName")
    bev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0, gamemode=[ch.get("gamemode"), cc.get("gamemode")], NAME=name)
    if not (ch.get("gamemode") == 3 and cc.get("gamemode") == 3 and sh.get("playsAliens") is True
            and sc.get("playsAliens") is False and sh.get("oneWorld") is True and sc.get("oneWorld") is True):
        capture_boot(f"bring-up preconditions: gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} "
                     f"(want 3), coop_sides host {sh} client {sc} (want playsAliens true / false, oneWorld true on both)",
                     host, client, rid)
    if not xb or not sky or len(sids) < SQUAD or not name:
        capture_boot(f"the client has no real base / Skyranger / {SQUAD} soldiers, or the host no client name (base "
                     f"{xb and xb.get('name')}, sky {sky}, soldiers {sids}, clientName {name!r})", host, client, rid)
    geo.slow_clock(host, client)
    return client0


def stage(host, client, client0, bev, rid):
    """test_campaign_gm3_cydonia's stage (SQ, the route, set_seed, confirm_cydonia) with the row id a parameter.
    Returns (sq, t_confirm)."""
    sky, base = client0["sky"], client0["base"]
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    recs = {sid: G3E.srec(client, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        capture_boot(f"fewer than {SQUAD} client base soldiers with recovery 0: "
                     f"{ {s: (recs[s].get('where'), recs[s].get('recovery')) for s in sids} }", host, client, rid)
    asg = [client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": base,
                       "soldier_id": sid, "on": False}) for sid in sids]
    asg += [client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": base,
                        "soldier_id": sid, "on": True}) for sid in sq]
    if not all(r.get("ok") for r in asg):
        capture_boot(f"client craft_assign (SQ {sq}): {[r for r in asg if not r.get('ok')][:2]}", host, client, rid)
    ok, bev["aboardS"] = BES.wait_until(lambda: aboard(host, base, sky["id"]) == sorted(sq)
                                        and aboard(client, base, sky["id"]) == sorted(sq), ABOARD_S, 0.1)
    if not ok:
        capture_boot(f"SQ {sq} not alone on the Skyranger on both within {ABOARD_S} s (host {aboard(host, base, sky['id'])}, "
                     f"client {aboard(client, base, sky['id'])})", host, client, rid)
    drained, _hit = geo.drain_popups(client)
    if (stack(client) or [None])[-1] != GEO:
        capture_boot(f"client top {stack(client)} after drain_popups {drained} (want GeoscapeState)", host, client, rid)
    osd = client.cmd({"cmd": "open_select_destination", "craft_id": sky["id"], "craft_type": "STR_SKYRANGER"})
    oc = client.cmd({"cmd": "open_cydonia", "craft_id": sky["id"]}) if osd.get("ok") else {}
    route = stack(client)
    bev.update(SQ=sq, drained=drained, openSelectDestination=osd, openCydonia=oc, clientRoute=route)
    if not osd.get("ok") or not oc.get("ok") or route != ROUTE:
        capture_boot(f"the route: open_select_destination {osd}, open_cydonia {oc}, client stack {route} (want {ROUTE})", host, client, rid)
    sd = client.cmd({"cmd": "set_seed", "seed": SEED})
    t_confirm = time.time()
    cf = client.cmd({"cmd": "confirm_cydonia"})
    if not sd.get("ok") or not cf.get("ok"):
        capture_boot(f"client set_seed {sd} / confirm_cydonia {cf}", host, client, rid)
    bev["stacksAfterConfirm"] = [stack(host), stack(client)]
    return sq, t_confirm


def part1_and_window(r, host, client, ctx, bev, tc):
    """Part 1 and the window; gm3_rearm_1 (precondition: a failure raises Stop)."""
    e = {"bring-up": bev}
    ok_in, _s = BES.wait_until(lambda: bool(bview(host).get("inBattle")) and bool(bview(client).get("inBattle")), ENTRY_S)
    e["entry s"] = round(time.time() - tc, 2)
    sp = attempt(lambda: session.briefings_to_battlescape(host, client), "spine passed") if ok_in else (False, "no entry")
    hb, cb = bview(host), bview(client)
    b1 = hb.get("battleId")
    ctx["hash1"] = attempt(lambda: session.assert_hash_clean(host, client, full=True, what="part 1"), "EQUAL") if sp[0] \
        else (False, "not reached")
    e.update({"spine": sp, "part 1": {"host": hb, "client": cb}, "hash1": ctx["hash1"]})
    b2, ok_w = (b1 + 1 if isinstance(b1, int) else None), False
    if ok_in and sp[0]:
        a = {}
        G2F.kill_all(host, client, 1, a, "kills")
        e["kills"] = [k.get("how") for k in a.get("kills") or []]
        e["hold"] = q(client, {"cmd": "hold_battle_ready", "on": True})
        n_h = len(log(host))
        if not has(host, BRF):
            e["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
            e["closeNext"] = BES.close_host_nextturn(host)
        t1, he, held = time.time(), {}, None
        while time.time() - t1 < WINDOW_S:
            he, held = ev(host), q(client, {"cmd": "hold_battle_ready"}).get("held")
            if he.get("phase") == "Handshake" and he.get("battleId") == b2 and held is True:
                ok_w = True
                break
            time.sleep(POLL)
        hs = he.get("stage") if isinstance(he.get("stage"), dict) else {}
        e.update({"window s": round(time.time() - t1, 2), "host": {k: he.get(k) for k in ("phase", "battleId")}, "held": held,
                  "stage": {k: hs.get(k) for k in ("emitted", "fromBattleId", "toBattleId", "nextStage")},
                  "handoff": since(host, n_h, "stage hand-off - battle %s -> %s offered (stageOf)" % (b1, b2)),
                  "offer": since(host, n_h, "battle_offer sent (battleId=%s," % b2), "hostStack": stack(host)})
    pw = part2(host)
    pvp = [len(since(host, ctx["n0"][0], PVP_LINE)), len(since(client, ctx["n0"][1], PVP_LINE))]
    ctx.update({"B1": b1, "B2": b2, "FP2": pw.get("mapFingerprint"), "XCOM2": pw.get("xcom"),
                "desync0": [ev(host).get("desyncSeen"), ev(client).get("desyncSeen")]})
    e.update({"PART2 host at window": pw, "desync before kill": ctx["desync0"], "new [coop-pvp] lines (host, client)": pvp})
    st = e.get("stage") or {}
    ok = (ok_in and sp[0] and pvp == [0, 0]
          and hb.get("missionType") == MT1 and cb.get("missionType") == MT1 and ok_w and (e.get("hold") or {}).get("armed") is True
          and st.get("emitted") == 1 and st.get("toBattleId") == b2 and st.get("nextStage") == MT2 and len(e["handoff"]) == 1
          and len(e["offer"]) == 1 and e["hostStack"] == [GEO, BRF])
    r.cell("gm3_rearm_1", "GUARD", "part 1 (both inBattle, spine, %s, 0 new [coop-pvp] lines on both since the row's "
           "start); the window: host stage emitted 1 / toBattleId B1 + 1 / nextStage %s, "
           "+1 hand-off, +1 battle_offer (battleId=B1 + 1), "
           "host Handshake B1 + 1, client held, host stack [GeoscapeState, BriefingState]" % (MT1, MT2), ok, e)
    if not ok:
        raise Stop("gm3_rearm_1 (precondition) failed")


def part2_starts(r, host, c2, ctx, n_k):
    """Part 2; gm3_rearm_5."""
    label = ("part 2 starts for both: has_battle at RESUME; REARM +1 and OFFER +1 within %d s of RESUME, the spine to turn 1, PART2 host "
             "== client2: Active, battleId > B1 + 1, turn 1, %s, FP2, xcom XCOM2; census seats; hash EQUAL; UNWIND 0" % (REARM_S, MT2))
    evd = {"has_battle at RESUME": ctx.get("hasBattleAtResume")}
    if "t_resume" not in ctx:
        return r.cell("gm3_rearm_5", "FIX", label, False, dict(evd, why="no RESUME"))
    n_r = ctx["n_resume"]
    if ctx.get("hasBattleAtResume") is not True:
        evd.update({"why": "no part 2 on the host", "REARM": since(host, n_r, REARM), "OFFER": since(host, n_r, OFFER),
                    "UNWIND": since(host, n_k, UNWIND), "host stack": stack(host), "client2 stack": stack(c2)})
        return r.cell("gm3_rearm_5", "FIX", label, False, evd)
    try:
        evd["rearm s"] = wait("REARM and OFFER", lambda: since(host, n_r, REARM) and since(host, n_r, OFFER), REARM_S)
        t = time.time()
        session.briefings_to_battlescape(host, c2)
        evd["spine s"] = round(time.time() - t, 2)
    except Exception as e:  # a timed-out wait or a spine that raised: gm3_rearm_5's own evidence
        evd["wait"] = short(e, 400)
    hp, cp = part2(host), part2(c2)
    hcen, ccen = census(host), census(c2)
    seats = seats_bad(hcen, ccen, ctx["SQ"], subset=True)
    h2 = attempt(lambda: session.assert_hash_clean(host, c2, full=True, what="part 2"), "EQUAL") if "wait" not in evd \
        else (False, "not reached")
    evd.update({"REARM": since(host, n_r, REARM), "OFFER": since(host, n_r, OFFER), "PART2 host": hp, "PART2 client2": cp,
                "census": {"host": hcen, "client2": ccen}, "seats bad": seats, "hash2": h2,
                "UNWIND": since(host, n_k, UNWIND)})
    ok = (len(evd["REARM"]) == 1 and len(evd["OFFER"]) == 1 and "wait" not in evd and not evd["UNWIND"] and not seats and h2[0]
          and isinstance(hp.get("battleId"), int) and hp["battleId"] > ctx["B2"] and hp["battleId"] == cp.get("battleId")
          and all(p.get("phase") == "Active" and p.get("turn") == 1 and p.get("missionType") == MT2 and p.get("mapFingerprint") == ctx["FP2"]
                  and p.get("xcom") == ctx["XCOM2"] for p in (hp, cp)))
    r.cell("gm3_rearm_5", "FIX", label, ok, evd)


def row_gm3_rearm(r, host, client, ctx, bev, tc):
    part1_and_window(r, host, client, ctx, bev, tc)
    n_k = len(log(host))
    client.kill()
    tk, polls = time.time(), []
    first = dict(ev(host), t=round(time.time() - tk, 2))
    while time.time() - tk < W:
        polls.append([round(time.time() - tk, 2), stack(host), ev(host).get("phase"), dlg(host).get("code")])
        time.sleep(POLL)
    park, unw = since(host, n_k, PARK), since(host, n_k, UNWIND)
    why = [w for w in ("(partner dropped)", "(partner lost)") if any(w in ln for ln in park + unw)]
    path = {"first poll after the kill": {k: v for k, v in first.items() if k != "stage"}, "reason": why,
            "loss path (first poll)": {"Idle": "-2 receive", "Handshake": "-3 send"}.get(first.get("phase"), "?"),
            "host after": [p for i, p in enumerate(polls) if i == 0 or p[1:] != polls[i - 1][1:]]}
    r.cell("gm3_rearm_2", "FIX", "PARK +1 and UNWIND +0", len(park) == 1 and not unw and len(why) == 1,
           {"PARK": park, "UNWIND": unw, "path": path})
    hs, d, hasb, hp = stack(host), dlg(host), q(host, {"cmd": "world_state"}).get("has_battle"), part2(host)
    hco, wb = G3E.coop(host), G3E.world_bases(q(host, {"cmd": "geo_state"}))
    ok3 = (isinstance(hs, list) and hs[-3:] == [GEO, BRF, COOP] and d.get("code") == 62 and d.get("backVisible") is False
           and hasb is True and hp.get("phase") == "Idle" and hp.get("missionType") == MT2 and hp.get("mapFingerprint") == ctx["FP2"]
           and hco.get("gamemode") == 3 and wb == ctx["CLIENT0"]["bases"])
    r.cell("gm3_rearm_3", "FIX", "the alien host waits inside part 2: stack ends [GeoscapeState, BriefingState, CoopState], "
           "dialog 62 backVisible false, has_battle true, PART2 Idle / %s / FP2, gamemode 3, the host's bases (name, "
           "coopBaseId) == the client's" % MT2, ok3,
           {"stack": hs, "dialog": d, "has_battle": hasb, "PART2 host": hp, "gamemode": hco.get("gamemode"),
            "host bases": wb, "client bases": ctx["CLIENT0"]["bases"], "HOST0 bases": bev["HOST0"]["bases"]})
    evd, n_j = {}, len(log(host))
    ok4 = rejoin(host, ctx, KEY, TAG, n_j, evd)
    ctx["hasBattleAtResume"] = q(host, {"cmd": "world_state"}).get("has_battle") if "t_resume" in ctx else None
    r.cell("gm3_rearm_4", "GUARD", "the rejoin reaches RESUME: host resumeAck true within %d s, RESUME pressed, "
           "RESUMED_GUARD +0 since the join, client2 never > 30 s on CoopState 52" % RJ, ok4, evd)
    c2 = ctx["client2"]
    part2_starts(r, host, c2, ctx, n_k)
    d_end = [ev(host).get("desyncSeen"), ev(c2).get("desyncSeen")]
    r.cell("gm3_rearm_6", "GUARD", "desyncSeen false on host and client before the kill and on host and client2 at the "
           "row's end; part 1's hash EQUAL", ctx["desync0"] == [False, False] and d_end == [False, False]
           and ctx["hash1"][0] is True,
           {"before the kill (host, client)": ctx["desync0"], "at the end (host, client2)": d_end, "hash part 1": ctx["hash1"]})


def main():
    t0, ctx, bev = time.time(), {}, {}
    crash0 = crash_set()
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    r = Row("gm3_rearm", CELLS[:6])
    booted = False
    try:
        try:
            client0 = bring_up(host, client, bev, KEY, "gm3_rearm")
            ctx["n0"] = [len(log(host)), len(log(client))]
            sq, tc = stage(host, client, client0, bev, "gm3_rearm")
            ctx.update(name=bev["NAME"], SQ=sq, CLIENT0=client0)
            booted = True
            print("[stage2_gm3_rearm] gm3_rearm boot ok: %s (%.1f s)"
                  % (json.dumps(bev, sort_keys=True, default=str), time.time() - t0), flush=True)
        except Exception as e:  # noqa: BLE001  a bring-up / staging miss (FixtureMiss) or a probe that raised: setup failure
            if not isinstance(e, FixtureMiss):
                try:
                    capture_boot(short(e, 300), host, client, "gm3_rearm")
                except FixtureMiss:
                    pass
            print("EVIDENCE gm3_rearm boot: %s" % short(e, 600), flush=True)
            for cid in CELLS:
                print("FAIL %s: boot (setup failure)" % cid, flush=True)
            r.fails += list(CELLS)
        if booted:
            try:
                row_gm3_rearm(r, host, client, ctx, bev, tc)
            # the precondition, a timed-out wait, or a raising test command / kill(): the row ends here
            except Exception as e:
                r.stop(short(e))
            new = sorted(crash_set() - crash0)
            r.cell("gm3_rearm_7", "GUARD", "CRASH 0 (no new crash file in this lane's crash folder since the row's "
                   "start)", not new, [os.path.basename(f) for f in new])
            if r.fails:
                S2F.capture("gm3_rearm", host, ctx)
    finally:
        for gc in (ctx.get("client2"), client, host):
            try:
                if gc is not None and gc.proc is not None and gc.proc.poll() is None:
                    gc.shutdown()
            except Exception as e:  # noqa: BLE001
                print("FAIL gm3_rearm shutdown (%s): %s" % (gc.name, short(e, 300)), flush=True)
                r.fails.append("shutdown %s" % gc.name)
    print(("PASS gm3_rearm" if not r.fails else "FAIL gm3_rearm: %s" % " ".join(r.fails)), flush=True)
    passed = len([c for c in CELLS if c not in r.fails])
    print("\n==== gm3 PvP Cydonia part 2 after a lost X-COM player: %d/%d cells PASS, wall %.1f s ====" % (
        passed, len(CELLS), time.time() - t0), flush=True)
    return 0 if not r.fails else 2


if __name__ == "__main__":
    sys.exit(main())
