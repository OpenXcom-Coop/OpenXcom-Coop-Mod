"""test_campaign_gm3_basedef.py: an attack on the X-COM player's base in a gm3 PvP campaign on the host's one world
(host = the aliens, client = X-COM). The host runs the world. The X-COM player's base has one Missile Defenses, a UFO
reaches it and both players see the base-defence window; the X-COM player lets them in and the host's OK starts the
battle for both; X-COM wins, both see the debriefing and both go back to the globe with the base saved. Then the same
base is attacked with no defences left: no window opens, the battle starts by itself and the briefing is the first thing
the X-COM player can act on. (The "under attack!" alert is for an attack that no battle follows:
test_pvp_host_aliens_geoscape.py, row base_lost.) The pinned values (title, bounds) were measured on two boots.

Boot: gm3, key 48028, dirs campaign_gm3_basedef_host / _client. Bring-up: PF.start_pvp_campaign(alien_player="host"),
HOST0 / CLIENT0 (funds, the bases by name, the client's soldier ids); gamemode 3 on both,
coop_sides.playsAliens host true / client false and coop_sides.oneWorld true on both as preconditions; geo.slow_clock.
The tank: give_items STR_TANK_LASER_CANNON x1 into the X-COM base on both machines (a test command writes only its own
machine, and a client whose stores differ for 3 s loads the host's world again, over the base-defence window), TANK0 =
the host's base_report storage. The attack: PF.stage_base_defense(alien_player "host", UFO_TYPE, Missile Defenses at DEFENCE_CELL, built by the
client with build time 0 on both, the host's spawn_base_assault, both clocks at speed 1 until the host's window shows,
then speed 0). A bring-up or staging miss is a setup failure: ONE "CAPTURE boot:" line (both stacks, battle_state phase /
side / turn / missionType, coop_dialog_info, get_coop, the last 40 engine log lines) and every remaining cell FAILs
"boot".
Row base_defense (one PASS / FAIL line per cell, one EVIDENCE line, one ROW line; a cell whose precondition was never
reached FAILs "blocked: <why>"):
  defence_start   both tops the base-defence window <= WINDOW_S of the arrival; the client's "Let them in..." -> the
                  client's "Waiting for HostPlayer" box (CoopState 3) and "OK" on the host's window <= BOX_S; the host's
                  OK -> both inBattle <= ENTRY_S; the spine passed; both missionType STR_BASE_DEFENSE.
  seat_census     census equal on both: faction 0 on seat 1 (soldier ids a non-empty subset of CLIENT0's soldiers plus
                  one STR_TANK_LASER_CANNON vehicle unit), faction 1 on seat 0 with hasAI false.
  host_debrief    (host kill_all faction 1; while no host DebriefingState: client END TURN, the host's NextTurnState
                  closed) host DebriefingState <= DEBRIEF_S, title TITLE_WIN, displayOnly false; its page 3 Sell and
                  Transfer hidden.
  client_debrief  client display-only DebriefingState <= CLIENT_DEBRIEF_S; BES.debrief_view equal on
                  BES.DEBRIEF_FIELDS.
  client_return   (the client's OK first, G3E.client_back) client geo_clean <= OK_S; battleEnd.debriefOkBranch
                  "campaign-client-shared", worldAdopted 1; the X-COM base present. Its tank
                  storage vs TANK0: EVIDENCE.
  alien_home      (the host's OK, G3E.host_back) host top GeoscapeState <= HOST_OK_S with none of X-COM's after-battle
                  screens pushed; the host's bases by name == HOST0's (the base is saved).
  no_desync       desyncSeen false on both; 0 new crash files since the row's start; assert_hash_clean(full=True)
                  EQUAL before the kills.
Row no_defences, in the same campaign (the X-COM player's machine dismantles the Missile Defenses, then the host's
spawn_base_assault, both clocks at speed 1; nobody clicks anything until both briefings are up):
  briefing_first  no base-defence window on either machine and no "under attack!" alert (CraftErrorState) on the host;
                  before its BriefingState the client pushes only the wait box (CoopState) and the battle under the
                  briefing (BattlescapeState). The EVIDENCE line holds both machines' screens in order.
  battle_starts   both briefings <= ENTRY_S with nobody clicking anything; the spine passed; both missionType
                  STR_BASE_DEFENSE.
  alert_gone      (X-COM wins again, the client's OK, then the host's) no alert on either stack in the battle's
                  debriefing, none pushed on the way back to the globe; both stacks only the globe; no crash file.
A failure looks like this (a build where only the host shows the window): exit 2, 0/10 - defence_start FAILs (the X-COM
machine shows no window, so nobody lets them in and no battle starts); the other six FAIL "blocked: no base defence
(defence_start)", and the three of no_defences FAIL "blocked: the base_defense row did not end on both globes".
ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_gm3_basedef.py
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
import test_pvp_base_defense_screen as BDS  # noqa: E402
import test_shared_page3 as P3  # noqa: E402

# ----- pins -----
KEY = "48028"
TANK = "STR_TANK_LASER_CANNON"               # the tank given to the X-COM base (one tank unit in the battle on 2/2 boots)
UFO_TYPE = "STR_BATTLESHIP"                  # the attacking UFO (replacement: a type the defences do not destroy)
# The defence (replacement: the nearest free cell the facility fits that touches a built facility, fac_build ok and
# both machines list it within 8 s).
DEFENCE = ("STR_MISSILE_DEFENSES", 0, 3)
MISSION = "STR_BASE_DEFENSE"
TITLE_WIN = "Base is saved"                    # the host's debriefing title after the win
WAIT_BOX = 3                                   # the client's "Waiting for HostPlayer" box
# ----- bounds (s) -----
# measured: both windows 0.0, the client's box 0.01, both inBattle 0.55 after the host's OK, host debriefing 0.0 after
# the end turn, client 0.02, OKs 0.27 / 1.14
WINDOW_S, BOX_S, ENTRY_S, DEBRIEF_S, CLIENT_DEBRIEF_S, OK_S, HOST_OK_S = 8, 3, 60, 60, 20, 10, 60
CELLS = ["defence_start", "seat_census", "host_debrief", "client_debrief", "client_return", "alien_home", "no_desync"]
NO_DEFENCES_CELLS = ["briefing_first", "battle_starts", "alert_gone"]
ALERT = "CraftErrorState"                      # the window class of the attack alert
NO_ANSWER = ("CoopState", "BattlescapeState")  # the wait box (only "Disconnect") and the battle under the briefing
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
    return {"inBattle": b.get("inBattle"), "phase": b.get("phase"), "missionType": b.get("missionType"),
            "mapFingerprint": b.get("mapFingerprint"), "turn": b.get("turn"), "battleId": (b.get("authority") or {}).get("battleId")}


def census(gc):
    return [{k: u.get(k) for k in ("id", "faction", "coop", "hasAI", "isOut", "type", "soldierId")}
            for u in battle_state(gc).get("units", [])]


def storage(gc, base):
    r = gc.cmd({"cmd": "base_report", "base": base})
    return {"name": r.get("name"), "tank": (r.get("storage") or {}).get(TANK, 0), "error": r.get("error")}


def base_names(g):
    """The one world's bases by name, as this machine lists them."""
    return sorted(b.get("name") for b in g.get("bases", []))


def attempt(fn, ok_text):
    try:
        fn()
        return True, ok_text
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {str(e)[:400]}"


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
                            "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def bring_up(host, client, ev):
    """The gm3 campaign on the host's one world (the HOST on the Alien team), HOST0 / CLIENT0, geo.slow_clock."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    ch, cc = G3E.coop(host), G3E.coop(client)
    sh, sc = G3E.side_flags(host), G3E.side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    rp = G3E.probe(host)
    host0 = {"funds": hg.get("funds"), "bases": base_names(hg), "ids": rp.get("ids"),
             "daysPassed": rp.get("daysPassed"), "monthsPassed": rp.get("monthsPassed")}
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    client0 = {"funds": cg.get("funds"), "bases": base_names(cg),
               "base": xb and xb.get("name"), "soldiers": sids}
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0, gamemode=[ch.get("gamemode"), cc.get("gamemode")],
              sides={"host": sh, "client": sc})
    if not (ch.get("gamemode") == 3 and cc.get("gamemode") == 3
            and sh.get("playsAliens") is True and sc.get("playsAliens") is False and sh.get("oneWorld") is True
            and sc.get("oneWorld") is True):
        capture_boot(f"bring-up preconditions: gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} (want 3), "
                     f"coop_sides host {sh} client {sc} (want playsAliens true / false, oneWorld true on both)", host, client)
    if not xb or not sids:
        capture_boot(f"the client has no X-COM base / soldiers (base {xb and xb.get('name')}, soldiers {sids})", host, client)
    geo.slow_clock(host, client)
    return host0, client0


def attack(host, client, client0, ev):
    """The tank, then the attack: the UFO at the defended base, both windows, the client's "Let them in...", the host's
    OK. Each step runs only when the one before it held. Returns the attack record."""
    a = ev.setdefault("attack", {})
    base = client0["base"]
    gi = {gc.name: gc.cmd({"cmd": "give_items", "item": TANK, "count": 1, "base": base}) for gc in (client, host)}
    st0 = {gc.name: storage(gc, base) for gc in (host, client)}
    a.update(giveItems=gi, TANK0=st0["host"]["tank"], storageBefore=st0)
    if not all(g.get("ok") for g in gi.values()) or any(s["name"] != base or s["tank"] < 1 for s in st0.values()):
        capture_boot(f"give_items {TANK} into {base}: {gi}, base_report {st0} (the item missing = setup failure)", host, client)
    try:
        st = PF.stage_base_defense(host, client, "host", UFO_TYPE, [DEFENCE], base=base)
    except AssertionError as e:
        capture_boot(f"PF.stage_base_defense: {str(e)[:400]}", host, client)
    ta = time.time()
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
    if a["hostOk"] is None:
        return a
    ok, secs = BES.wait_until(lambda: bool(bview(host).get("inBattle")) and bool(bview(client).get("inBattle")), ENTRY_S)
    a.update(entered=ok, entryS=secs, stacksAtEntry=[stack(host), stack(client)])
    return a


def check_start(host, client, a, ev, ctx):
    v = a.get("views") or {}
    if not a.get("windows"):
        bad = [f"{gc.name} window found {v.get(gc.name, {}).get('found')} top {v.get(gc.name, {}).get('top')} (stack {st})"
               for gc, st in zip((host, client), a.get("stacksAtWindows") or [None, None]) if not v.get(gc.name, {}).get("top")]
        cell("defence_start", False, f"not both on the base-defence window within {WINDOW_S} s of the arrival: " + "; ".join(bad)
             + (" (the X-COM machine shows no window)" if not v.get("client", {}).get("found") else ""))
        ctx["blocked"] = "no base defence (defence_start)"
        return
    if a.get("letIn") is None:
        cell("defence_start", False, f"the client's window shows no {BDS.LET_IN!r} (client {v.get('client')})")
        ctx["blocked"] = "no base defence (defence_start)"
        return
    bad = [] if a.get("boxed") else [f"client box {a.get('clientBox')} and host buttons {a.get('hostView', {}).get('buttons')} "
                                     f"{BOX_S} s after {BDS.LET_IN!r} (want box code {WAIT_BOX} and {BDS.OK!r} on the host)"]
    if a.get("hostOk") is None:
        cell("defence_start", False, "; ".join(bad + [f"the host's window shows no {BDS.OK!r} ({a.get('hostView')})"]))
        ctx["blocked"] = "no base defence (defence_start)"
        return
    ok = a.get("entered")
    sp_ok, sp_detail = attempt(lambda: session.briefings_to_battlescape(host, client), "spine passed") if ok else (False, "")
    hb, cb = bview(host), bview(client)
    ev.update(battle={"host": hb, "client": cb})
    if not ok:
        bad.append(f"inBattle host / client {[hb.get('inBattle'), cb.get('inBattle')]} {a.get('entryS')} s after the host's OK "
                   f"(want both; stacks {[stack(host), stack(client)]})")
    elif not sp_ok:
        bad.append(f"session.briefings_to_battlescape raised {sp_detail} (stacks {[stack(host), stack(client)]})")
    else:
        bad += [f"{nm} missionType {b.get('missionType')!r} (want {MISSION!r})" for nm, b in (("host", hb), ("client", cb))
                if b.get("missionType") != MISSION]
    cell("defence_start", not bad, "; ".join(bad) or f"both windows {a['windowsS']} s after the arrival; the client's "
         f"{BDS.LET_IN!r} -> its box {WAIT_BOX} and the host's {BDS.OK!r} ({a['boxS']} s); the host's OK -> both inBattle "
         f"{a['entryS']} s; spine passed; {MISSION} on both")
    if not hb.get("inBattle"):
        ctx["blocked"] = "no base defence (defence_start)"
    elif not (ok and sp_ok):
        ctx["blocked"] = "both machines never reached the battlescape (defence_start)"


def check_seats(host, client, client0, ev, ctx):
    hcen, ccen = census(host), census(client)
    ctx["hash"] = attempt(lambda: session.assert_hash_clean(host, client, full=True, what="before the kills"), "EQUAL")
    ev.update(census={"host": hcen, "client": ccen}, hash=ctx["hash"][1])
    bad = []
    for nm, cen in (("host", hcen), ("client", ccen)):
        f0 = [u for u in cen if u.get("faction") == 0]
        sol = sorted(u.get("soldierId") for u in f0 if u.get("soldierId", -1) != -1)
        veh = [u.get("type") for u in f0 if u.get("soldierId", -1) == -1]
        if not sol or not set(sol) <= set(client0["soldiers"]):
            bad.append(f"{nm}: faction-0 soldier ids {sol} (want a non-empty subset of CLIENT0's {client0['soldiers']})")
        if veh != [TANK]:
            bad.append(f"{nm}: faction-0 vehicle units {veh} (want exactly one {TANK})")
        bad += [f"{nm}: unit {u['id']} faction 0 seat {u.get('coop')}" for u in f0 if u.get("coop") != 1]
        bad += [] if any(u.get("faction") == 1 for u in cen) else [f"{nm}: no faction 1 unit"]
        bad += [f"{nm}: unit {u['id']} faction 1 seat {u.get('coop')} hasAI {u.get('hasAI')}" for u in cen
                if u.get("faction") == 1 and (u.get("coop") != 0 or u.get("hasAI") is not False)]
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop"), u.get("hasAI"), u.get("type")) for u in cen)  # noqa: E731
    bad += [f"census host {key(hcen)} != client {key(ccen)}"] if key(hcen) != key(ccen) else []
    cell("seat_census", not bad, "; ".join(bad) or f"census equal on both ({len(hcen)} units): X-COM soldiers and the {TANK} on seat 1, faction 1 "
         "on seat 0 without AI")


def check_end(host, client, client0, host0, ev, ctx):
    a = ev.setdefault("end", {})
    ctx["desync"] = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    G2F.kill_all(host, client, 1, a, "kills")
    if not has(host, "DebriefingState"):
        a["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        a["closeNext"] = BES.close_host_nextturn(host)
    ok, secs = BES.wait_until(lambda: has(host, "DebriefingState"), DEBRIEF_S)
    hdeb = G3E.deb(host)
    ev["hostDebrief"] = {k: v for k, v in hdeb.items() if k != "widgets"}
    if not ok:
        cell("host_debrief", False, f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
        ctx["blocked"] = "the host's debriefing never opened (host_debrief)"
        return
    flip = P3.to_page2(host)
    hp3 = G3E.page3(host)
    ev["hostPage3"] = dict(hp3, flipped=flip)
    hbad = [f"debrief_state.{k}={hdeb.get(k)!r} (want {w!r})" for k, w in (("title", TITLE_WIN), ("displayOnly", False)) if hdeb.get(k) != w]
    hbad += [f"page 3 not reached (page {hp3.get('page')}, onTop {hp3.get('onTop')})"] if hp3.get("page") != 2 else []
    hbad += [f"page 3 {k} {hp3.get(k)!r} (want false)" for k in ("sellVisible", "transferVisible") if hp3.get(k) is not False]
    cell("host_debrief", not hbad, "; ".join(hbad) or f"host DebriefingState {secs} s, title {TITLE_WIN!r}, displayOnly false; page 3 Sell and "
         "Transfer hidden")
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                         and d.get("displayOnly") is True)(G3E.deb(client)), CLIENT_DEBRIEF_S)
    cdeb = G3E.deb(client)
    hv, cv = BES.debrief_view(hdeb), BES.debrief_view(cdeb)
    ev["clientDebrief"] = {k: v for k, v in cdeb.items() if k != "widgets"}
    cbad = [] if cok else [f"no client display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(client)})"]
    cbad += [f"client {k}={cv.get(k)!r} != host {hv.get(k)!r}" for k in BES.DEBRIEF_FIELDS if cok and cv.get(k) != hv.get(k)]
    cell("client_debrief", not cbad,
         "; ".join(cbad) or f"client display-only debriefing {csecs} s, equal on DEBRIEF_FIELDS")
    # the client's OK first
    cur_c = G3E.log_mark(client)
    t_ok = time.time()
    pk = BES.press_ok(client)
    steps = G3E.client_back(client, timeout=OK_S)
    gok, _gs = BES.wait_until(lambda: BES.geo_clean(client), max(0.0, OK_S - (time.time() - t_ok)))
    crec, cg = BES.record(client), client.ok({"cmd": "geo_state"})
    cst = storage(client, client0["base"])
    ev["clientOk"] = {"press": pk, "steps": steps, "geoS": round(time.time() - t_ok, 2), "stack": stack(client),
                      "events": G3E.ui_events(client, cur_c)[:16],
                      "battleEnd": {k: crec.get(k) for k in ("debriefOkBranch", "worldAdopted", "chain", "applied", "reason")},
                      "bases": base_names(cg), "storageAfterReturn": cst, "tankVsTANK0": [cst["tank"], ev["attack"]["TANK0"]],
                      "time": cg.get("time")}
    rbad = [] if gok else [f"client not on a clean GeoscapeState {OK_S} s after its OK (stack {stack(client)})"]
    rbad += [f"battleEnd.{k} {crec.get(k)!r} (want {w!r})" for k, w in (("debriefOkBranch", "campaign-client-shared"),
             ("worldAdopted", 1)) if crec.get(k) != w]
    rbad += [f"the client's bases {base_names(cg)} (want its base {client0['base']!r} present)"] \
        if client0["base"] not in base_names(cg) else []
    cell("client_return", not rbad, "; ".join(rbad) or f"client geo_clean; campaign-client-shared, worldAdopted 1; {client0['base']} present "
         f"(tank {cst['tank']} vs TANK0 {ev['attack']['TANK0']}: EVIDENCE)")
    # the host's OK: nothing dismissed until its globe is steady or an X-COM after-battle screen is pushed
    cur_h = G3E.log_mark(host)
    hk = BES.press_ok(host)
    hgok, hgs, pushed = G3E.host_back(host, cur_h, timeout=HOST_OK_S)
    cleanup = None if hgok else G2F.drain_host(host)
    hg = host.ok({"cmd": "geo_state"})
    ev["hostOk"] = {"press": hk, "onGlobe": hgok, "geoS": hgs, "pushed": pushed, "cleanup": cleanup, "stack": stack(host),
                    "funds": hg.get("funds"), "bases": base_names(hg), "probe": G3E.probe(host),
                    "time": hg.get("time"), "events": G3E.ui_events(host, cur_h)[:16]}
    abad = [] if hgok or pushed else [f"host top {(stack(host) or [None])[-1]} {HOST_OK_S} s after its OK (want GeoscapeState)"]
    abad += [f"host pushed {pushed} since its OK (want none of X-COM's after-battle screens)"] if pushed else []
    abad += [f"host bases {base_names(hg)} (want HOST0's {host0['bases']})"] if base_names(hg) != host0["bases"] else []
    cell("alien_home", not abad, "; ".join(abad) or f"host on its globe ({hgs} s), no X-COM after-battle screen pushed; bases "
         f"{base_names(hg)} == HOST0's")


def check_common(host, client, ctx, crash0):
    if "desync" not in ctx:
        ctx["desync"] = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    after = [event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen")]
    new = sorted(crash_set() - crash0)
    bad = [f"desyncSeen host / client {ctx['desync']} before the kills, {after} at the end (want false on both)"] \
        if ctx["desync"] != [False, False] or after != [False, False] else []
    bad += [f"hash_now full before the kills: {ctx['hash'][1]}"] if not ctx["hash"][0] else []
    bad += [f"{len(new)} new crash file(s) since the row's start (first {os.path.basename(new[0])})"] if new else []
    cell("no_desync", not bad, "; ".join(bad) or "desyncSeen false on both; hash EQUAL before the kills; 0 new crash files")


def run_row(host, client, host0, client0, ev):
    ctx = {"blocked": None}
    crash0 = crash_set()
    a = attack(host, client, client0, ev)
    check_start(host, client, a, ev, ctx)
    if ctx["blocked"]:
        block(CELLS, ctx["blocked"])
        return
    check_seats(host, client, client0, ev, ctx)
    check_end(host, client, client0, host0, ev, ctx)
    if ctx["blocked"]:
        block(CELLS[:-1], ctx["blocked"])
    check_common(host, client, ctx, crash0)


def pushed(gc, cur):
    return [e[1] for e in G3E.ui_events(gc, cur) if e[0] == "push"]


def no_defences(host, client, base, ev):
    """The second attack: no defences, no window. The battle starts by itself, the briefing first."""
    crash0 = crash_set()
    ftype, fx, fy = DEFENCE
    geo.slow_clock(host, client)
    index = [b.get("name") for b in client.ok({"cmd": "geo_state"}).get("bases", [])].index(base)
    ev["dismantle"] = client.cmd({"cmd": "shared_cmd", "jcmd": "fac_dismantle", "baseId": index, "payload": {"x": fx, "y": fy}})

    def has_defence(gc):
        b = next(b for b in gc.ok({"cmd": "geo_state"}).get("bases", []) if b.get("name") == base)
        return any(f.get("type") == ftype for f in b.get("facilities", []))
    ok, _ = BES.wait_until(lambda: not has_defence(host) and not has_defence(client), 8)
    if not ok:
        block(NO_DEFENCES_CELLS, f"{ftype} still in {base} ({ev['dismantle']})")
        return
    for gc in (host, client):
        geo.drain_popups(gc)
    cur_h, cur_c = G3E.log_mark(host), G3E.log_mark(client)
    ev["assault"] = host.cmd({"cmd": "spawn_base_assault", "base": base, "type": UFO_TYPE})
    for gc in (host, client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 1})
    entered, secs = BES.wait_until(lambda: has(host, "BriefingState") and has(client, "BriefingState"), ENTRY_S)
    ph, pc = pushed(host, cur_h), pushed(client, cur_c)
    ev.update(briefingsS=secs, stacksAtBriefing=[stack(host), stack(client)],
              screens={"host": G3E.ui_events(host, cur_h), "client": G3E.ui_events(client, cur_c)})
    first = next((t for t in pc if t not in NO_ANSWER), None)
    bad = [f"the client's first window to act on is {first} (pushed {pc}; want BriefingState)"] if first != "BriefingState" else []
    bad += [f"the host pushed {ph} (want no {ALERT})"] if ALERT in ph else []
    bad += [f"a base-defence window opened (host {ph}, client {pc})"] if "BaseDefenseState" in ph + pc else []
    cell("briefing_first", not bad, "; ".join(bad) or f"no base-defence window, no alert on the host; the client pushed {pc}")
    if not entered:
        cell("battle_starts", False, f"not both on the briefing {ENTRY_S} s after the attack (stacks {ev['stacksAtBriefing']})")
        block(NO_DEFENCES_CELLS, "no battle (battle_starts)")
        return
    sp_ok, sp = attempt(lambda: session.briefings_to_battlescape(host, client), "spine passed")
    kinds = [bview(gc).get("missionType") for gc in (host, client)]
    bad = [f"session.briefings_to_battlescape raised {sp}"] if not sp_ok else []
    bad += [f"missionType {kinds} (want {MISSION} on both)"] if kinds != [MISSION, MISSION] else []
    cell("battle_starts", not bad, "; ".join(bad) or f"both briefings {secs} s after the attack, nothing clicked; spine passed; "
         f"{MISSION} on both")
    if not sp_ok:
        block(NO_DEFENCES_CELLS, "both machines never reached the battlescape (battle_starts)")
        return
    a = ev.setdefault("end", {})
    G2F.kill_all(host, client, 1, a, "kills")
    if not has(host, "DebriefingState"):
        client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        BES.close_host_nextturn(host)
    BES.wait_until(lambda: has(host, "DebriefingState") and has(client, "DebriefingState"), DEBRIEF_S)
    cur_h, cur_c = G3E.log_mark(host), G3E.log_mark(client)
    deb = a["debriefStacks"] = [stack(host), stack(client)]
    a["clientOk"] = BES.press_ok(client)
    a["clientSteps"] = G3E.client_back(client, timeout=OK_S)
    a["hostOk"] = BES.press_ok(host)
    a["hostBack"] = G3E.host_back(host, cur_h, timeout=HOST_OK_S)
    after = a["stacks"] = [stack(host), stack(client)]
    ph, pc = pushed(host, cur_h), pushed(client, cur_c)
    a["pushed"] = {"host": ph, "client": pc}
    bad = [] if all("DebriefingState" in s and ALERT not in s for s in deb) else [f"debriefing stacks {deb} (want no {ALERT})"]
    bad += [f"{ALERT} pushed after the debriefing (host {ph}, client {pc})"] if ALERT in ph + pc else []
    bad += [f"stacks {after} (want only the globe on both)"] if after != [["GeoscapeState"], ["GeoscapeState"]] else []
    new = sorted(crash_set() - crash0)
    bad += [f"new crash files {[os.path.basename(p) for p in new]}"] if new else []
    cell("alert_gone", not bad, "; ".join(bad) or "no alert in the debriefing or on the way back; only the globe on both")


def main():
    host = GameClient("host", None, make_user_dir("campaign_gm3_basedef_host"))
    client = GameClient("client", None, make_user_dir("campaign_gm3_basedef_client"))
    t0, ev, ev2 = time.time(), {}, {}
    try:
        try:
            host0, client0 = bring_up(host, client, ev)
            run_row(host, client, host0, client0, ev)
            if [stack(host), stack(client)] == [["GeoscapeState"], ["GeoscapeState"]]:
                no_defences(host, client, client0["base"], ev2)
            else:
                block(NO_DEFENCES_CELLS, f"the base_defense row did not end on both globes ({stack(host)} / {stack(client)})")
        finally:
            print(f"EVIDENCE no_defences: {json.dumps(ev2, sort_keys=True, default=str)}", flush=True)
            print(f"EVIDENCE base_defense: {json.dumps(dict(ev, wall=round(time.time() - t0, 1)), sort_keys=True, default=str)}", flush=True)
    except FixtureMiss as e:
        block(CELLS + NO_DEFENCES_CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block(CELLS + NO_DEFENCES_CELLS, f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            host.shutdown()
        finally:
            client.shutdown()
    fails = [n for n, ok, _ in RESULTS if not ok]
    for row, cells in (("base_defense", CELLS), ("no_defences", NO_DEFENCES_CELLS)):
        failing = [n for n in fails if n in cells]
        print(f"ROW {row}: {'PASS' if not failing else 'FAIL'}" + (f" ({len(failing)} failing: {failing})" if failing else ""),
              flush=True)
    print(f"\n==== test_campaign_gm3_basedef: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(CELLS) + len(NO_DEFENCES_CELLS) else 2)


if __name__ == "__main__":
    main()
