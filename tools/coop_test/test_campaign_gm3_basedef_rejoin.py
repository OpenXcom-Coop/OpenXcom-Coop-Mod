"""test_campaign_gm3_basedef_rejoin.py: an attack on the X-COM player's base in a gm3 PvP campaign on the host's one
world whose battle start is interrupted by the X-COM player's lost game (host = the aliens, client = X-COM). Both
players see the base-defence window and close it; the start loses the X-COM player, so the host waits on its globe and
the attack waits; once the player is back and RESUME is pressed, the defence starts again for both and ends with both
debriefings and both back on the globe. The pinned values (title, bounds) were measured on two boots.

Boot: gm3, key 48037, dirs campaign_gm3_basedef_rejoin_host / _client / _client2. Bring-up and the tank as
test_campaign_gm3_basedef.py; client hold_battle_ready {on: true} (armed) before the attack; the attack as in
test_campaign_gm3_basedef.py (PF.stage_base_defense, both windows <= WINDOW_S, the client's "Let them in...", its
"Waiting for HostPlayer" box <= BOX_S, the host's OK). The window: host phase Handshake and client
hold_battle_ready.held true <= WATCH_S of the host's OK; client.kill(); W = W_S of host stacks every W_POLL. The rejoin
(test_failed_base_defense.rejoin()'s steps on KEY): client2 spawn / connect / join_tcp; host get_coop.resumeAck true
<= RESUME_ACK_S; profile_ok on a top Profile (the host); session.press_back_when_shown(host, "host RESUME",
codes=(60, 62)). A bring-up or staging miss is a setup failure: ONE "CAPTURE boot:" line and every remaining cell FAILs
"boot".
Row lost_start (one PASS / FAIL line per cell, one EVIDENCE line, one ROW line; a cell whose precondition was never
reached FAILs "blocked: <why>"):
  start_dropped  the window (host phase Handshake, client held true); after the kill: host UNWIND ("[coop-handshake]
                 failed battle start (") +1 reading "(partner dropped)" or "(partner lost)"; at W the host stack ends
                 [GeoscapeState, CoopState] with dialog 62, no BriefingState / BattlescapeState, inBattle false; host
                 get_coop.pvpBorrow.borrowed +0; the host's bases by name == HOST0's.
  start_again    resumeAck true, RESUME pressed; within AGAIN_S of RESUME both phase Active with equal battleId (plain
                 host popups drained meanwhile); both missionType STR_BASE_DEFENSE; the spine passed; client2's faction-0
                 units on seat 1.
  rejoined_end   (the kills, then client2's OK first and the host's OK, as test_campaign_gm3_basedef.py) host title
                 TITLE_WIN; client2's display-only debriefing equal (BES.DEBRIEF_FIELDS); client2 geo_clean <= OK_S,
                 debriefOkBranch "campaign-client-shared", worldAdopted 1; host top GeoscapeState <= HOST_OK_S with none
                 of X-COM's after-battle screens pushed, bases by name == HOST0's, noBases false, pvpBorrow.active false.
  no_desync      desyncSeen false on host and client2; 0 new crash files since the row's start (the hard-killed client
                 writes none).
A failure looks like this (a build where only the host shows the window): exit 2, 0/4 - start_dropped FAILs (the X-COM
machine shows no window, so no battle start to drop); the other three FAIL "blocked: no base defence start to drop
(start_dropped)".
ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_gm3_basedef_rejoin.py
"""

import glob
import json
import os
import re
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
import test_pvp_base_defense_screen as BDS  # noqa: E402

# ----- pins -----
KEY = "48037"
TAG = "campaign_gm3_basedef_rejoin"
TANK = "STR_TANK_LASER_CANNON"               # the tank given to the X-COM base
UFO_TYPE = "STR_BATTLESHIP"                  # the attacking UFO (replacement: a type the defences do not destroy)
# The defence (replacement: the nearest free cell the facility fits that touches a built facility, fac_build ok and
# both machines list it within 8 s).
DEFENCE = ("STR_MISSILE_DEFENSES", 0, 3)
MISSION = "STR_BASE_DEFENSE"
TITLE_WIN = "Base is saved"                    # the host's debriefing title after the win
UNWIND = "failed battle start ("
WAIT_BOX, LOST_BOX = 3, 62                     # the client's "Waiting for HostPlayer" box; the host's partner-lost dialog
KEEP = ("CoopState", "BriefingState", "BattlescapeState", "BaseDefenseState", "DebriefingState", "ConfirmLandingState", "Profile")
# ----- bounds (s) -----
# measured: both windows 0.01, the client's box 0.0, window 0.54 after the host's OK, resumeAck 0.21, both Active 0.56
# after RESUME
WINDOW_S, BOX_S, WATCH_S, W_S, W_POLL, RESUME_ACK_S, AGAIN_S = 8, 3, 135, 15.0, 0.2, 60, 60
DEBRIEF_S, CLIENT_DEBRIEF_S, OK_S, HOST_OK_S = 60, 20, 10, 60
CELLS = ["start_dropped", "start_again", "rejoined_end", "no_desync"]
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


def alive(gc):
    return gc is not None and gc.proc is not None and gc.proc.poll() is None


def stack(gc):
    try:
        return session.states_stripped(gc)
    except Exception as e:  # noqa: BLE001
        return f"probe failed ({type(e).__name__}: {str(e)[:120]})"


def has(gc, name):
    st = stack(gc)
    return isinstance(st, list) and any(name in s for s in st)


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def coop(gc):
    return gc.cmd({"cmd": "get_coop"})


def pvp(gc):
    return coop(gc).get("pvpBorrow") or {}


def two_world_starts(p):
    """get_coop.pvpBorrow.borrowed: the battles the host ran in the other player's world (two worlds); 0 on one world."""
    return p.get("borrowed") or 0


def dlg(gc):
    r = gc.cmd({"cmd": "coop_dialog_info"})
    return {k: r.get(k) for k in ("present", "code", "title", "backVisible")}


def bview(gc):
    b = battle_state(gc)
    return {"inBattle": b.get("inBattle"), "phase": b.get("phase"), "missionType": b.get("missionType"),
            "mapFingerprint": b.get("mapFingerprint"), "turn": b.get("turn"), "battleId": (b.get("authority") or {}).get("battleId")}


def base_names(g):
    """The one world's bases by name, as this machine lists them."""
    return sorted(b.get("name") for b in g.get("bases", []))


def logl(gc):
    p = os.path.join(gc.user_dir, "openxcom.log")
    return open(p, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(p) else []


def since(gc, n0, needle):
    return [ln.split("\t")[-1][:240] for ln in logl(gc)[n0:] if needle in ln]


def drain_host(host, out, t_ref):
    dd, _hit = geo.drain_popups(host, interest=geo.popup(*KEEP))
    if dd:
        out.append([round(time.time() - t_ref, 2), dd])


def capture_boot(err, *machines):
    cap = {}
    for gc in machines:
        if not alive(gc):
            continue
        try:
            bs = battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn", "missionType")},
                            "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": coop(gc), "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def bring_up(host, client, ev):
    """test_campaign_gm3_basedef.py's bring_up with this file's KEY."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    ch, cc = G3E.coop(host), G3E.coop(client)
    sh, sc = G3E.side_flags(host), G3E.side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    host0 = {"noBases": ch.get("noBases"), "funds": hg.get("funds"), "bases": base_names(hg)}
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    client0 = {"noBases": cc.get("noBases"), "bases": base_names(cg), "base": xb and xb.get("name")}
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0, gamemode=[ch.get("gamemode"), cc.get("gamemode")],
              sides={"host": sh, "client": sc})
    if not (ch.get("gamemode") == 3 and cc.get("gamemode") == 3 and ch.get("noBases") is False and cc.get("noBases") is False
            and sh.get("playsAliens") is True and sc.get("playsAliens") is False and sh.get("oneWorld") is True
            and sc.get("oneWorld") is True):
        capture_boot(f"bring-up preconditions: gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} (want 3), "
                     f"noBases host {ch.get('noBases')!r} client {cc.get('noBases')!r} (want false / false), coop_sides host "
                     f"{sh} client {sc} (want playsAliens true / false, oneWorld true on both)", host, client)
    if not xb:
        capture_boot("the client has no X-COM base", host, client)
    geo.slow_clock(host, client)
    return host0, client0


def attack(host, client, client0, ev):
    """The tank, the client's battle-ready hold, then the attack (as test_campaign_gm3_basedef.py): the UFO at the
    defended base, both windows, the client's "Let them in...", the host's OK. Returns the attack record."""
    a = ev.setdefault("attack", {})
    base = client0["base"]
    gi = host.cmd({"cmd": "give_items", "item": TANK, "count": 1, "base": base})
    a["giveItems"] = gi
    if not gi.get("ok"):
        capture_boot(f"host give_items {TANK} into {base}: {gi} (the item missing = setup failure)", host, client)
    h = client.cmd({"cmd": "hold_battle_ready", "on": True})
    a.update(hold=h, pvpBefore=pvp(host))
    if h.get("armed") is not True:
        capture_boot(f"client hold_battle_ready {h} (want armed true)", host, client)
    try:
        st = PF.stage_base_defense(host, client, "host", UFO_TYPE, [DEFENCE], base=base)
    except AssertionError as e:
        capture_boot(f"PF.stage_base_defense: {str(e)[:400]}", host, client)
    a.update(arriveS=st["arrive s"], ufo=st["ufo"], stacksAtArrival=[st["host stack"], st["client stack"]])
    ok, secs = BDS.wait(lambda: BDS.view(host).get("top") and BDS.view(client).get("top"), WINDOW_S)
    a.update(windows=ok, windowsS=secs, views={"host": BDS.view(host), "client": BDS.view(client)},
             stacksAtWindows=[stack(host), stack(client)])
    if not ok:
        return a
    a["letIn"] = BDS.press(client, BDS.LET_IN)
    if a["letIn"] is None:
        return a
    ok, secs = BDS.wait(lambda: BDS.box(client).get("code") == WAIT_BOX and BDS.OK in BDS.shown(BDS.view(host)), BOX_S)
    a.update(boxed=ok, boxS=secs, clientBox=BDS.box(client), hostView=BDS.view(host))
    a["hostOk"] = BDS.press(host, BDS.OK)
    a["tOk"] = time.time()
    return a


def no_start(a):
    """Why the attack never reached the host's OK, or None."""
    v = a.get("views") or {}
    if not a.get("windows"):
        who = [f"{n} window found {v.get(n, {}).get('found')} top {v.get(n, {}).get('top')} (stack {st})"
               for n, st in zip(("host", "client"), a.get("stacksAtWindows") or [None, None]) if not v.get(n, {}).get("top")]
        return (f"not both on the base-defence window within {WINDOW_S} s of the arrival: " + "; ".join(who)
                + (" (the X-COM machine shows no window)" if not v.get("client", {}).get("found") else ""))
    if a.get("letIn") is None:
        return f"the client's window shows no {BDS.LET_IN!r} (client {v.get('client')})"
    if not a.get("boxed"):
        return (f"client box {a.get('clientBox')} and host buttons {a.get('hostView', {}).get('buttons')} {BOX_S} s after "
                f"{BDS.LET_IN!r} (want box code {WAIT_BOX} and {BDS.OK!r} on the host)")
    if a.get("hostOk") is None:
        return f"the host's window shows no {BDS.OK!r} ({a.get('hostView')})"
    return None


def check_start_dropped(host, client, host0, a, ev, ctx):
    p0 = a["pvpBefore"]
    why_not = no_start(a)
    if why_not:
        ev["noStart"] = {"battle": [bview(host), bview(client)], "stacks": [stack(host), stack(client)]}
        cell("start_dropped", False, f"no base defence start to drop: {why_not}")
        ctx["blocked"] = "no base defence start to drop (start_dropped)"
        return
    w, drained, tw = ev.setdefault("window", {}), [], a["tOk"]

    def window():
        return bview(host).get("phase") == "Handshake" and client.cmd({"cmd": "hold_battle_ready"}).get("held") is True
    ok = False
    while time.time() - tw < WATCH_S:
        if window():
            ok = True
            break
        drain_host(host, drained, tw)
        time.sleep(0.2)
    w.update(ok=ok, s=round(time.time() - tw, 2), drained=drained, stacks=[stack(host), stack(client)], pvp=pvp(host),
             battle=bview(host))
    if not ok:
        cell("start_dropped", False, f"no window within {WATCH_S} s of the host's OK: host battle {bview(host)}, client held "
             f"{client.cmd({'cmd': 'hold_battle_ready'}).get('held')!r} (stacks host {stack(host)} client {stack(client)})")
        ctx["blocked"] = "no base defence start to interrupt (start_dropped)"
        return
    n_h = len(logl(host))
    client.kill()
    tk = time.time()
    first, polls = dict(bview(host), t=round(time.time() - tk, 2)), []
    while time.time() - tk < W_S:
        st = stack(host)
        if not polls or polls[-1][1] != st:
            polls.append([round(time.time() - tk, 2), st])
        time.sleep(W_POLL)
    unw = since(host, n_h, UNWIND)
    why = re.findall(r"\((partner dropped|partner lost)\)", " ".join(unw))
    hst, hd, hb, hco, hg = stack(host), dlg(host), bview(host), coop(host), host.ok({"cmd": "geo_state"})
    hp = hco.get("pvpBorrow") or {}
    ev["atW"] = {"lossPath": {"Idle": "-2 receive", "Handshake": "-3 send"}.get(first.get("phase"), "?"), "firstPoll": first,
                 "UNWIND": unw, "stacks": polls, "dialog": hd, "battle": hb, "pvp": hp, "noBases": hco.get("noBases"),
                 "gamemode": hco.get("gamemode"), "funds": hg.get("funds"), "bases": base_names(hg),
                 "coopPvpLog": since(host, n_h, "[coop-pvp]")}
    bad = [] if len(unw) == 1 and why else [f"host UNWIND lines {unw} (want 1 reading (partner dropped) or (partner lost))"]
    bad += [f"host stack at W {hst} dialog {hd.get('code')} (want it to end [GeoscapeState, CoopState] with dialog {LOST_BOX})"] \
        if not isinstance(hst, list) or hst[-2:] != ["GeoscapeState", "CoopState"] or hd.get("code") != LOST_BOX else []
    bad += [f"host stack {hst} holds a battle screen"] if has(host, "BriefingState") or has(host, "BattlescapeState") else []
    bad += [f"host inBattle {hb.get('inBattle')!r} (want false)"] if hb.get("inBattle") is not False else []
    bad += [f"host pvpBorrow.borrowed +{two_world_starts(hp) - two_world_starts(p0)} (want +0)"] \
        if two_world_starts(hp) != two_world_starts(p0) else []
    bad += [f"host bases {base_names(hg)} (want HOST0's {host0['bases']})"] if base_names(hg) != host0["bases"] else []
    cell("start_dropped", not bad, "; ".join(bad) or f"window {w['s']} s after the host's OK (Handshake, client held); after the "
         f"drop UNWIND +1 ({why[0]}); at W [GeoscapeState, CoopState] dialog {LOST_BOX}, inBattle false; no two-world start; "
         f"the host's bases {base_names(hg)} == HOST0's")
    if hb.get("inBattle") is not False or hd.get("code") != LOST_BOX:
        ctx["blocked"] = "the host never waited on its globe after the drop (start_dropped)"


def rejoin(host, x, ev):
    """test_failed_base_defense.rejoin()'s steps on KEY. Returns the RESUME time or None."""
    j = ev.setdefault("rejoin", {})
    c2 = x["client2"] = GameClient("client2", None, make_user_dir(TAG + "_client2"))
    c2.spawn(); c2.connect()
    tj = time.time()
    j["join_tcp"] = c2.cmd({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEY, "player": "ClientPlayer"})
    ok, j["resumeAckS"] = BES.wait_until(lambda: coop(host).get("resumeAck") is True, RESUME_ACK_S)
    j.update(hostStack=stack(host), hostDialog=dlg(host), client2Stack=stack(c2), client2Dialog=dlg(c2))
    if not ok:
        return None, f"host resumeAck not true within {RESUME_ACK_S} s of client2's join"
    if session.has_state(host, "Profile"):
        j["hostProfileOk"] = host.cmd({"cmd": "profile_ok"})
        time.sleep(0.5)
    try:
        j["RESUME"] = session.press_back_when_shown(host, "host RESUME", codes=(60, 62))
    except Exception as e:  # noqa: BLE001
        return None, f"host RESUME: {str(e)[:300]}"
    j["resumeS"] = round(time.time() - tj, 2)
    return time.time(), None


def check_start_again(host, x, ev, ctx):
    tr, err = rejoin(host, x, ev)
    c2 = x["client2"]
    if tr is None:
        cell("start_again", False, f"the rejoin: {err} (host {stack(host)} {dlg(host)}, client2 {stack(c2)} {dlg(c2)})")
        ctx["blocked"] = "the X-COM player never got back (start_again)"
        return
    g, drained = ev.setdefault("again", {}), []
    while time.time() - tr < AGAIN_S:
        hb, cb = bview(host), bview(c2)
        if hb.get("phase") == "Active" and cb.get("phase") == "Active" and hb.get("battleId") and hb.get("battleId") == cb.get("battleId"):
            g["activeS"] = round(time.time() - tr, 2)
            break
        drain_host(host, drained, tr)
        time.sleep(0.25)
    hb, cb, hp = bview(host), bview(c2), pvp(host)
    g.update(drained=drained, battle={"host": hb, "client2": cb}, pvp=hp, stacks=[stack(host), stack(c2)])
    bad = [] if "activeS" in g else [f"not both phase Active with equal battleId within {AGAIN_S} s of RESUME (host {hb}, "
                                     f"client2 {cb}; stacks host {stack(host)} client2 {stack(c2)})"]
    sp_ok = False
    if "activeS" in g:
        try:
            session.briefings_to_battlescape(host, c2)
            sp_ok = True
        except Exception as e:  # noqa: BLE001
            bad.append(f"session.briefings_to_battlescape raised {str(e)[:300]}")
        hb, cb = bview(host), bview(c2)
        bad += [f"{nm} missionType {b.get('missionType')!r} (want {MISSION!r})" for nm, b in (("host", hb), ("client2", cb))
                if b.get("missionType") != MISSION]
        f0 = [u for u in battle_state(c2).get("units", []) if u.get("faction") == 0]
        g["client2Faction0"] = [{k: u.get(k) for k in ("id", "coop", "type", "soldierId")} for u in f0]
        bad += [] if f0 else ["client2: no faction-0 unit"]
        bad += [f"client2: unit {u['id']} faction 0 seat {u.get('coop')} (want 1)" for u in f0 if u.get("coop") != 1]
    cell("start_again", not bad, "; ".join(bad) or f"resumeAck {ev['rejoin']['resumeAckS']} s, RESUME; both Active (battleId "
         f"{hb.get('battleId')}) {g.get('activeS')} s after RESUME; spine passed; {MISSION} on both; client2's units on seat 1")
    if not sp_ok:
        ctx["blocked"] = "no defence after the rejoin (start_again)"


def check_end(host, x, host0, ev, ctx):
    c2, e = x["client2"], ev.setdefault("end", {})
    ctx["desync"] = [event_state(host).get("desyncSeen"), event_state(c2).get("desyncSeen")]
    G2F.kill_all(host, c2, 1, e, "kills")
    if not has(host, "DebriefingState"):
        e["endTurn"] = c2.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        e["closeNext"] = BES.close_host_nextturn(host)
    ok, secs = BES.wait_until(lambda: has(host, "DebriefingState"), DEBRIEF_S)
    hdeb = G3E.deb(host)
    e["hostDebrief"] = {k: v for k, v in hdeb.items() if k != "widgets"}
    if not ok:
        cell("rejoined_end", False, f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
        return
    bad = [f"host debrief_state.{k}={hdeb.get(k)!r} (want {w_!r})" for k, w_ in (("title", TITLE_WIN), ("displayOnly", False))
           if hdeb.get(k) != w_]
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                         and d.get("displayOnly") is True)(G3E.deb(c2)), CLIENT_DEBRIEF_S)
    cdeb = G3E.deb(c2)
    hv, cv = BES.debrief_view(hdeb), BES.debrief_view(cdeb)
    e["client2Debrief"] = {k: v for k, v in cdeb.items() if k != "widgets"}
    bad += [] if cok else [f"no client2 display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(c2)})"]
    bad += [f"client2 {k}={cv.get(k)!r} != host {hv.get(k)!r}" for k in BES.DEBRIEF_FIELDS if cok and cv.get(k) != hv.get(k)]
    # client2's OK first
    cur_c = G3E.log_mark(c2)
    t_ok = time.time()
    pk = BES.press_ok(c2)
    steps = G3E.client_back(c2, timeout=OK_S)
    gok, gs = BES.wait_until(lambda: BES.geo_clean(c2), max(0.0, OK_S - (time.time() - t_ok)))
    crec = BES.record(c2)
    e["client2Ok"] = {"press": pk, "steps": steps, "geoS": round(time.time() - t_ok, 2), "stack": stack(c2),
                      "noBases": G3E.coop(c2).get("noBases"), "events": G3E.ui_events(c2, cur_c)[:16],
                      "battleEnd": {k: crec.get(k) for k in ("debriefOkBranch", "worldAdopted", "applied", "reason")},
                      "bases": base_names(c2.ok({"cmd": "geo_state"}))}
    bad += [] if gok else [f"client2 not on a clean GeoscapeState {OK_S} s after its OK (stack {stack(c2)})"]
    bad += [f"client2 battleEnd.{k} {crec.get(k)!r} (want {w_!r})" for k, w_ in (("debriefOkBranch", "campaign-client-shared"),
            ("worldAdopted", 1)) if crec.get(k) != w_]
    # the host's OK: nothing dismissed until its globe is steady or an X-COM after-battle screen is pushed
    cur_h = G3E.log_mark(host)
    hk = BES.press_ok(host)
    hgok, hgs, pushed = G3E.host_back(host, cur_h, timeout=HOST_OK_S)
    cleanup = None if hgok else G2F.drain_host(host)
    hco, hg = G3E.coop(host), host.ok({"cmd": "geo_state"})
    pv = hco.get("pvpBorrow") or {}
    e["hostOk"] = {"press": hk, "onGlobe": hgok, "geoS": hgs, "pushed": pushed, "cleanup": cleanup, "stack": stack(host),
                   "noBases": hco.get("noBases"), "funds": hg.get("funds"), "bases": base_names(hg),
                   "events": G3E.ui_events(host, cur_h)[:16], "pvpBorrow": pv}
    bad += [] if hgok or pushed else [f"host top {(stack(host) or [None])[-1]} {HOST_OK_S} s after its OK (want GeoscapeState)"]
    bad += [f"host pushed {pushed} since its OK (want none of X-COM's after-battle screens)"] if pushed else []
    bad += [f"host bases {base_names(hg)} (want HOST0's {host0['bases']})"] if base_names(hg) != host0["bases"] else []
    bad += [f"host noBases {hco.get('noBases')!r} (want false)"] if hco.get("noBases") is not False else []
    bad += [f"host pvpBorrow.active {pv.get('active')!r} (want false)"] if pv.get("active") is not False else []
    cell("rejoined_end", not bad, "; ".join(bad) or f"host title {TITLE_WIN!r} ({secs} s); client2's display-only debriefing equal; client2 "
         f"geo_clean, campaign-client-shared, worldAdopted 1; host on its globe ({hgs} s), no X-COM after-battle screen pushed, "
         f"bases == HOST0's, noBases false, active false")


def check_common(host, x, ctx, crash0):
    c2 = x["client2"]
    if "desync" not in ctx:
        ctx["desync"] = [event_state(host).get("desyncSeen"), event_state(c2).get("desyncSeen") if alive(c2) else None]
    after = [event_state(host).get("desyncSeen"), event_state(c2).get("desyncSeen") if alive(c2) else None]
    new = sorted(crash_set() - crash0)
    bad = [f"desyncSeen host / client2 {ctx['desync']} before the kills, {after} at the end (want false on both)"] \
        if ctx["desync"] != [False, False] or after != [False, False] else []
    bad += [f"{len(new)} new crash file(s) since the row's start (first {os.path.basename(new[0])})"] if new else []
    cell("no_desync", not bad, "; ".join(bad) or "desyncSeen false on host and client2; 0 new crash files")


def run_row(host, client, x, host0, client0, ev):
    ctx = {"blocked": None}
    crash0 = crash_set()
    a = attack(host, client, client0, ev)
    check_start_dropped(host, client, host0, a, ev, ctx)
    if ctx["blocked"]:
        block(CELLS, ctx["blocked"])
        return
    check_start_again(host, x, ev, ctx)
    if ctx["blocked"]:
        block(["rejoined_end"], ctx["blocked"])
    else:
        check_end(host, x, host0, ev, ctx)
    check_common(host, x, ctx, crash0)


def main():
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    x = {"client2": None}
    t0, ev = time.time(), {}
    try:
        try:
            host0, client0 = bring_up(host, client, ev)
            run_row(host, client, x, host0, client0, ev)
        finally:
            print(f"EVIDENCE lost_start: {json.dumps(dict(ev, wall=round(time.time() - t0, 1)), sort_keys=True, default=str)}", flush=True)
    except FixtureMiss as e:
        block(CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block(CELLS, f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        for gc in (x["client2"], client, host):
            try:
                if gc is not None and gc.proc is not None:
                    gc.shutdown()
            except Exception as e:  # noqa: BLE001
                print(f"[ERROR] shutdown {gc.name}: {e}", flush=True)
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"ROW lost_start: {'PASS' if not fails else 'FAIL'}" + (f" ({len(fails)} failing: {fails})" if fails else ""), flush=True)
    print(f"\n==== test_campaign_gm3_basedef_rejoin: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(CELLS) else 2)


if __name__ == "__main__":
    main()
