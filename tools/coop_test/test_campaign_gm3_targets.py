"""test_campaign_gm3_targets.py: gm3 PvP campaign battles at a UFO and at an alien base (host = the aliens, client =
X-COM). In ONE gm3 campaign on the host's one world the X-COM player wins at a crashed UFO, aborts at a landed UFO and
destroys an alien base, each the alien host's own object; after each battle the target leaves the world on both machines
by vanilla's rule: the crashed UFO disappears, the landed UFO takes off, the destroyed base goes.

One boot: gm3, lobby key 48022, dirs campaign_gm3_targets_host / campaign_gm3_targets_client. Bring-up: the crash
baseline, PF.start_pvp_campaign(alien_player="host"); HOST0 / CLIENT0 / xb; geo.slow_clock. gamemode 3 on both,
coop_sides.playsAliens host true / client false and coop_sides.oneWorld true on both are preconditions. A bring-up,
staging or row-action miss is a setup failure: ONE "CAPTURE boot:" line (both stacks, battle_state phase / side / turn,
coop_dialog_info, get_coop, coop_sides, the last 40 engine log lines) and every remaining cell FAILs "boot".
Each row stages: SQ (the two lowest-id client soldiers in its base with recovery 0, alone on the Skyranger by the
client's craft_assign, equal on both machines <= 10 s); the HOST's target at X + the row's point (X = the client's
XcomBase) and the client's copy of it (same id; an alien base discovered) <= 10 s; the Skyranger forced out on the
HOST to X + point - (0.01, 0) on a fresh sortie (craft_force, mission false; a UFO is its destination "ufo:<id>", the
alien base is set by the client's own destination order, shared_cmd craft_retarget target "abase"); both clocks at
speed index 2, plain popups drained on both, until the client's landing prompt (<= 60 s), then speed index 0; client
set_seed 1 then confirm_landing, both inBattle, session.briefings_to_battlescape, the hash, the action, both
debriefings, the client's OK, the host's OK, the target.
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row; a row whose battle never
started FAILs its other six cells "blocked: <why>"):
  crashed_ufo_win: crashed UFO + X-COM wins (G2F.kill_all faction 1; client END TURN + the host's NextTurnState closed
     while no host debriefing).
  landed_ufo_abort: landed UFO + abort (client ABORT, its AbortMissionState OK, no vote, the alien host is told).
  alien_base_win: alien base + X-COM wins (spawn_alien_base race STR_SECTOID; host_alien_base_found; kill_all as
     crashed_ufo_win).
  <row>-entry: both inBattle <= 60 s of the confirm; session.briefings_to_battlescape passed; battle_state.missionType
     MISSION[row] on both; 0 new [coop-pvp] log lines on both since the row start.
  <row>-host: host DebriefingState <= 60 s, title TITLE[row], displayOnly false.
  <row>-client: the client's display-only DebriefingState <= 20 s, equal to the host's on BES.DEBRIEF_FIELDS.
  <row>-return: the client's OK first -> geo_clean <= 10 s; between its OK and its globe at most one CoopState push,
     and only the campaign-return dialog (code 74; allowed, never required); every SQ soldier where "base"
     (crashed_ufo_win, alien_base_win: missions == missions0 + 1); the Skyranger returning or at base
     (G3E.returning_or_at_base); once both are back on the globe after both OKs, the client's battleEnd.worldAdopted 1
     and shared_checksum equal on both <= 20 s.
  <row>-alien: the host's OK -> top GeoscapeState <= 60 s; coop_sides.playsAliens true; pvp_funds_shown.fundsShown
     G3E.FUNDS_SHOWN; the host's bases (name, coopBaseId) == the client's; no push of G3E.XCOM_SCREENS (X-COM's
     after-battle screens) on the host since its OK.
  <row>-target: crashed_ufo_win: <= 10 s no UFO with the target's id on the host or the client.
     landed_ufo_abort: host geo_set_speed idx 0, then <= LIFT_S the host's UFO status 0 (flying) or absent, then <=
     LIFT_S the client's copy the same. alien_base_win: <= 10 s no alien base with the target's id (alien_base_state)
     on the host or the client.
  <row>-common: event_state.desyncSeen false on both, 0 new crash files since the row's start,
     assert_hash_clean(full=True) EQUAL before the action.
The target's id is its identity on both machines (the host's object has coop false); each copy's coopId and coop
flag are EVIDENCE (the client's copy of an alien base reads coop true).
A failure looks like this: a target that stays after its battle FAILs <row>-target (the crashed UFO or the destroyed
base still listed on a machine, or the landed UFO still on the ground).

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_gm3_targets.py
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
import test_campaign_battle_gm3 as G3B  # noqa: E402
import test_campaign_battle_gm3_end as G3E  # noqa: E402

# ----- fixture values -----
KEY = "48022"
SEED = 1                                     # set on the X-COM CLIENT right before each confirm_landing
TITLE = {"crashed_ufo_win": "UFO is recovered", "landed_ufo_abort": "UFO is not recovered",
         "alien_base_win": "Alien Base destroyed"}
MISSION = {"crashed_ufo_win": "STR_UFO_CRASH_RECOVERY", "landed_ufo_abort": "STR_UFO_GROUND_ASSAULT",
           "alien_base_win": "STR_ALIEN_BASE_ASSAULT"}   # battle_state.missionType; the base's: spawn_alien_base's deployment
UFO = {"type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID",
       "trajectory": "P0", "hours": 240}
ABASE_MARKER = "STR_ALIEN_BASE"              # an alien base's marker name (its id counter), for the destination order
# the target: X (the X-COM base's lon, lat) plus these offsets; the Skyranger starts 0.01 rad short of it in longitude
POINT = {"crashed_ufo_win": (0.35, 0.10), "landed_ufo_abort": (-0.35, 0.10), "alien_base_win": (0.10, 0.35)}
KIND = {"crashed_ufo_win": "ufo", "landed_ufo_abort": "ufo", "alien_base_win": "alienBase"}
NAMES = {"crashed_ufo_win": "UFO", "landed_ufo_abort": "UFO", "alien_base_win": "alien base"}
SQUAD = 2
# ----- bounds -----
COPY_S = 10
SEAT_S = 10
LANDING_S = 60
BOTH_IN_S = 60
ABORT_S = 30
DEBRIEF_S = 60
CLIENT_DEBRIEF_S = 20
OK_S = 10
CHECKSUM_S = 20
TARGET_S = 10
LIFT_S = 30
CELLS = ("entry", "host", "client", "return", "alien", "target", "common")
ROWS = {r: [f"{r}-{c}" for c in CELLS] for r in ("crashed_ufo_win", "landed_ufo_abort", "alien_base_win")}
ALL_CELLS = ROWS["crashed_ufo_win"] + ROWS["landed_ufo_abort"] + ROWS["alien_base_win"]


class FixtureMiss(Exception):
    pass


RESULTS = []          # (cell, ok, detail)


def cell(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def block(names, why):
    for n in names:
        if n not in {x[0] for x in RESULTS}:
            cell(n, False, f"blocked: {why}")


def evidence(row, obj):
    print(f"EVIDENCE {row}: {json.dumps(obj, sort_keys=True, default=str)}", flush=True)


def row_verdict(row, names):
    bad = [n for n, ok, _ in RESULTS if n in names and not ok]
    print(f"ROW {row}: {'PASS' if not bad else 'FAIL'}" + (f" ({len(bad)} failing: {bad})" if bad else ""), flush=True)


def stack(gc):
    return session.states_stripped(gc)


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def ufos(gc):
    return [{k: u.get(k) for k in ("id", "coopId", "coop", "status")} for u in gc.ok({"cmd": "geo_state"}).get("ufos", [])]


def abases(gc):
    return [{k: a.get(k) for k in ("id", "coopId", "coop", "discovered", "race")}
            for a in gc.ok({"cmd": "alien_base_state"}).get("alienBases", [])]


def target_of(row, host, client, tid):
    """(the host's entries with id `tid` and coop false, the client's entries with id `tid`) of the world's target."""
    get = ufos if KIND[row] == "ufo" else abases
    return ([x for x in get(host) if not x.get("coop") and x.get("id") == tid],
            [x for x in get(client) if x.get("id") == tid])


def capture_boot(err, host, client):
    cap = {}
    for gc in (host, client):
        try:
            bs = battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn")},
                            "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": gc.cmd({"cmd": "get_coop"}),
                            "coop_sides": gc.cmd({"cmd": "coop_sides"}), "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def bring_up(host, client, ev):
    """Spawn, the gm3 campaign (the HOST on the Alien team), HOST0 / CLIENT0 / xb, the crash baseline,
    geo.slow_clock."""
    ev["crashBaseline"] = len(crash_set())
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
    xb_index = next((i for i, b in enumerate(cg.get("bases", [])) if xb and b is xb), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    client0 = {"sides": sc, "funds": cg.get("funds"), "bases": G3E.world_bases(cg), "baseIndex": xb_index,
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
    return host0, client0, xb


def spawn_target(row, host, client, point, ev):
    """The HOST's own UFO or alien base at `point` and the client's copy of it (same id; an alien base discovered).
    Returns the target's id."""
    if KIND[row] == "ufo":
        sp = host.cmd(dict(UFO, cmd="spawn_ufo", state="crashed" if row == "crashed_ufo_win" else "landed",
                           lon=point[0], lat=point[1]))
        tid = sp.get("ufo_id") if sp.get("ok") else None
    else:
        sp = host.cmd({"cmd": "spawn_alien_base", "lon": point[0], "lat": point[1], "race": "STR_SECTOID"})
        fd = host.cmd({"cmd": "host_alien_base_found", "alien_base_id": sp.get("alien_base_id")}) if sp.get("ok") else {}
        tid = sp.get("alien_base_id") if fd.get("ok") else None
    real = target_of(row, host, client, tid)[0] if tid is not None else []
    ev.update(spawn=sp, hostTarget=real)
    if len(real) != 1:
        capture_boot(f"{row}: the host's {NAMES[row]} (spawn {sp}) not found in its own world", host, client)
    t0, copy = time.time(), None
    while copy is None and time.time() - t0 < COPY_S:
        copy = next((x for x in target_of(row, host, client, tid)[1] if KIND[row] == "ufo" or x.get("discovered")), None)
        if copy is None:
            time.sleep(0.1)
    ev.update(targetId=tid, copyS=round(time.time() - t0, 2), clientCopy=copy,
              coopIds={"host": real[0].get("coopId"), "client": copy and copy.get("coopId")},
              coopFlags={"host": real[0].get("coop"), "client": copy and copy.get("coop")})
    if copy is None:
        capture_boot(f"{row}: no copy of the host's {NAMES[row]} (id {tid}) on the client within {COPY_S} s", host, client)
    return tid


def seat_squad(row, host, client, xb, sky, sids, sq, ev):
    """SQ alone on the Skyranger by the client's own craft_assign; both machines' get_soldiers agree <= SEAT_S."""
    asg = [client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": xb["name"],
                       "soldier_id": sid, "on": False}) for sid in sids if sid not in sq]
    asg += [client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": xb["name"],
                        "soldier_id": sid, "on": True}) for sid in sq]
    if not all(r.get("ok") for r in asg):
        capture_boot(f"{row}: client craft_assign (SQ {sq}): {[r for r in asg if not r.get('ok')][:2]}", host, client)

    def aboard(gc):
        b = next((x for x in gc.ok({"cmd": "get_soldiers"}).get("bases", []) if x.get("name") == xb["name"]), None)
        return sorted(s["id"] for s in (b or {}).get("soldiers", []) if s.get("craftId") == sky["id"] and s.get("craft"))
    ok, secs = BES.wait_until(lambda: aboard(host) == sorted(sq) and aboard(client) == sorted(sq), SEAT_S)
    ev["seatS"] = secs
    if not ok:
        capture_boot(f"{row}: SQ {sq} not alone on the Skyranger on both within {SEAT_S} s (host {aboard(host)}, client "
                     f"{aboard(client)})", host, client)


def stage_row(row, host, client, xb, client0, ev):
    """SQ, the target and the client's copy, the Skyranger on its way, the landing prompt, set_seed + confirm. Returns
    (sq, missions0, tid). A miss before the confirm = setup failure."""
    geo.slow_clock(host, client)
    sky = client0["sky"]
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    recs = {sid: G3E.srec(client, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        seen = {s: (recs[s].get("where"), recs[s].get("recovery")) for s in sids}
        capture_boot(f"{row}: fewer than {SQUAD} client soldiers in base with recovery 0: {seen}", host, client)
    seat_squad(row, host, client, xb, sky, sids, sq, ev)
    missions0 = {sid: G3E.srec(client, sid).get("missions") for sid in sq}
    ev.update(SQ=sq, missions0=missions0, clientIdsBefore=G3E.probe(client).get("ids"))
    dx, dy = POINT[row]
    point = [xb["lon"] + dx, xb["lat"] + dy]
    ev["point"] = point
    tid = spawn_target(row, host, client, point, ev)
    force = {"cmd": "craft_force", "craft_id": sky["id"], "craft_type": sky["type"], "status": "STR_OUT",
             "lon": point[0] - 0.01, "lat": point[1], "fuel": 999999, "lowFuel": False, "mission": False}
    if KIND[row] == "ufo":
        force["dest"] = f"ufo:{tid}"
    cf = host.cmd(force)
    if not cf.get("ok"):
        capture_boot(f"{row}: host craft_force {cf}", host, client)
    if KIND[row] == "alienBase":
        order = client.cmd({"cmd": "shared_cmd", "jcmd": "craft_retarget", "baseId": client0["baseIndex"],
                            "payload": {"craftId": sky["id"], "craftType": sky["type"], "targetType": "abase",
                                        "targetId": tid, "targetMarker": ABASE_MARKER, "lon": point[0], "lat": point[1]}})
        ev["order"] = order
        if not order.get("ok"):
            capture_boot(f"{row}: client craft_retarget to the alien base: {order}", host, client)

    def prompt():
        if session.has_state(client, "ConfirmLandingState"):
            return True
        for gc in (host, client):
            if not session.has_state(gc, "ConfirmLandingState"):
                geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None
    t1 = time.time()
    try:
        client.wait_for("client landing prompt", prompt, timeout=LANDING_S, interval=0.1)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"{row}: client landing prompt: {e}", host, client)
    for gc in (host, client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    ev.update(promptS=round(time.time() - t1, 2), hostStackAtPrompt=stack(host))
    host.ok({"cmd": "set_seed", "seed": SEED})   # the host makes the battle
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED}), client.cmd({"cmd": "confirm_landing"})
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"{row}: client set_seed {sd} / confirm_landing {cl}", host, client)
    return sq, missions0, tid


def entry_cell(row, host, client, cur_h, cur_c, ev):
    """<row>-entry: both inBattle, the spine, the battle's mission type on both, no [coop-pvp] line. Returns True when
    the battle runs."""
    both, secs = BES.wait_until(lambda: G3B.in_battle(host) and G3B.in_battle(client), BOTH_IN_S)
    ev.update(bothInS=secs if both else None, stacksAfterConfirm={"host": stack(host), "client": stack(client)})
    bad = [] if both else [f"not both inBattle within {BOTH_IN_S} s of the confirm (stacks host {stack(host)} client "
                           f"{stack(client)})"]
    if both:
        try:
            session.briefings_to_battlescape(host, client)
        except Exception as e:  # noqa: BLE001
            bad.append(f"session.briefings_to_battlescape: {str(e)[:300]}")
            both = False
    bh, bc = battle_state(host), battle_state(client)
    mt = [bh.get("missionType"), bc.get("missionType")]
    pvp = [G3B.log_count_since(host, G3B.PVP_LOG, cur_h), G3B.log_count_since(client, G3B.PVP_LOG, cur_c)]
    ev.update(turn=[bh.get("turn"), bc.get("turn")], mapFingerprint=[bh.get("mapFingerprint"), bc.get("mapFingerprint")],
              missionType=mt, pvpLines=pvp,
              aliens=len([u for u in bh.get("units", []) if u.get("faction") == 1 and not u.get("isOut")]))
    if both and mt != [MISSION[row]] * 2:
        bad.append(f"battle_state.missionType host/client {mt} (want {MISSION[row]} on both)")
    bad += [f"{G3B.PVP_LOG} lines host/client {pvp} since the row start (want 0 on both)"] if pvp != [0, 0] else []
    cell(f"{row}-entry", not bad, "; ".join(bad) or f"both inBattle {secs} s, spine passed, missionType {MISSION[row]} on "
         f"both, 0 new {G3B.PVP_LOG} lines on both")
    return both


def act(row, host, client, ev):
    """crashed_ufo_win / alien_base_win: the kills, then END TURN; landed_ufo_abort: X-COM's abort. A step miss = setup
    failure."""
    a = {}
    ev["action"] = a
    if row in ("crashed_ufo_win", "alien_base_win"):
        t0 = time.time()
        G2F.kill_all(host, client, 1, a, "kills")
        a["killS"] = round(time.time() - t0, 2)
        if "DebriefingState" not in stack(host):
            a["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
            a["closeNext"] = BES.close_host_nextturn(host)
        return
    a["abort"] = client.cmd({"cmd": "battle_action", "action": "abort"})
    ok, secs = BES.wait_until(lambda: (stack(client) or [None])[-1] == "AbortMissionState", ABORT_S)
    a["abortStateS"] = secs
    if not ok:
        capture_boot(f"landed_ufo_abort: no client AbortMissionState within {ABORT_S} s (stack {stack(client)})",
                     host, client)
    d = client.cmd({"cmd": "dismiss_popup"})
    a["dismiss"] = d.get("handled")
    if d.get("handled") != "AbortMissionState":
        capture_boot(f"landed_ufo_abort: client dismiss_popup {d} (want handled AbortMissionState)", host, client)
    try:
        a["retreat"] = session.pvp_retreat(host, host)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"landed_ufo_abort: session.pvp_retreat(host, host): {str(e)[:300]}", host, client)


def target_cell(row, host, client, tid, ev):
    bad = []
    if row == "landed_ufo_abort":
        ev["liftSpeed"] = host.cmd({"cmd": "geo_set_speed", "idx": 0}).get("ok")
        ok, secs = BES.wait_until(lambda: all(u.get("status") == 0 for u in target_of(row, host, client, tid)[0]), LIFT_S)
        cok, csecs = BES.wait_until(lambda: all(u.get("status") == 0 for u in target_of(row, host, client, tid)[1]), LIFT_S) \
            if ok else (False, 0)
        ht, ct = target_of(row, host, client, tid)
        ev.update(liftS=[secs if ok else None, csecs if cok else None], targetAfter={"host": ht, "client": ct})
        if not ok:
            bad.append(f"after {LIFT_S} s at speed idx 0 the host's UFO {ht} (want status 0 or absent)")
        elif not cok:
            bad.append(f"{LIFT_S} s after the host's UFO lifted, the client's copy {ct} (want status 0 or absent)")
        detail = f"the landed UFO lifted or gone on the host ({secs} s), then on the client ({csecs} s)"
    else:
        ok, secs = BES.wait_until(lambda: target_of(row, host, client, tid) == ([], []), TARGET_S)
        ht, ct = target_of(row, host, client, tid)
        ev.update(goneS=secs if ok else None, targetAfter={"host": ht, "client": ct})
        if not ok:
            bad.append(f"after {TARGET_S} s the host's {NAMES[row]} {ht} and the client's copy {ct} (want both gone)")
        detail = f"the {NAMES[row]} (id {tid}) gone from both machines ({secs} s)"
    cell(f"{row}-target", not bad, "; ".join(bad) or detail)


def end_row(row, host, client, tid, sq, missions0, client0, ctx, ev):
    """Both debriefings, the client's OK, the host's OK, the target; the row's cells (not -entry / -common)."""
    names = [f"{row}-{c}" for c in ("host", "client", "return", "alien", "target")]
    sky0 = client0["sky"]
    ok, secs = BES.wait_until(lambda: "DebriefingState" in stack(host), DEBRIEF_S)
    hdeb = G3E.deb(host)
    ev["hostDebrief"] = {k: hdeb.get(k) for k in ("title", "displayOnly", "rating", "total", "rows")}
    if not ok:
        cell(f"{row}-host", False, f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
        ctx["blocked"] = f"the host's debriefing never opened ({row}-host)"
        block(names, ctx["blocked"])
        return
    hbad = [f"debrief_state.{k}={hdeb.get(k)!r} (want {w!r})" for k, w in (("title", TITLE[row]), ("displayOnly", False))
            if hdeb.get(k) != w]
    cell(f"{row}-host", not hbad, "; ".join(hbad) or f"host DebriefingState {secs} s, title {TITLE[row]!r}, displayOnly false")
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                         and d.get("displayOnly") is True)(G3E.deb(client)), CLIENT_DEBRIEF_S)
    cdeb = G3E.deb(client)
    hv, cv = BES.debrief_view(hdeb), BES.debrief_view(cdeb)
    ev["clientDebrief"] = {k: cdeb.get(k) for k in ("title", "displayOnly", "rating", "total")}
    cbad = [] if cok else [f"no client display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(client)})"]
    cbad += [f"client {k}={cv.get(k)!r} != host {hv.get(k)!r}" for k in BES.DEBRIEF_FIELDS if cok and cv.get(k) != hv.get(k)]
    cell(f"{row}-client", not cbad, "; ".join(cbad) or f"client display-only debriefing {csecs} s, equal on DEBRIEF_FIELDS")
    # the client's OK first
    cur_c = G3E.log_mark(client)
    t_ok = time.time()
    pk = BES.press_ok(client)
    csteps = G3E.client_back(client)
    gok, _gs = BES.wait_until(lambda: BES.geo_clean(client), max(0.0, OK_S - (time.time() - t_ok)))
    cev = G3E.ui_events(client, cur_c)
    crec, csky = BES.record(client), G3E.sky_of(client, sky0)
    csq = {sid: G3E.srec(client, sid) for sid in sq}
    ev["clientOk"] = {"press": pk.get("pressed"), "steps": csteps, "geoClean": gok, "geoS": round(time.time() - t_ok, 2),
                      "events": cev[:16], "debriefOkBranch": crec.get("debriefOkBranch"), "sky": csky,
                      "sq": {sid: {k: csq[sid].get(k) for k in ("where", "missions", "dead")} for sid in sq},
                      "ids": G3E.probe(client).get("ids")}
    rbad = [] if gok else [f"client not on a clean GeoscapeState {OK_S} s after its OK (stack {stack(client)})"]
    rbad += G3E.return_rule_bad(cev)
    for sid in sq:
        r = csq[sid]
        want_m = missions0[sid] + 1 if isinstance(missions0[sid], int) else None
        if r.get("where") != "base" or (row != "landed_ufo_abort" and r.get("missions") != want_m):
            rbad.append(f"SQ {sid}: where {r.get('where')!r} missions {r.get('missions')!r} (want 'base'"
                        + (f", missions {want_m}" if row != "landed_ufo_abort" else "") + ")")
    if not G3E.returning_or_at_base(csky):
        rbad.append(f"client Skyranger {csky} (want returning: STR_OUT to its own base, or at base {list(G3E.AT_BASE)})")
    # then the host's OK: nothing dismissed until its globe is steady or an X-COM screen is pushed
    cur_h = G3E.log_mark(host)
    hk = BES.press_ok(host)
    hgok, hgs, pushed = G3E.host_back(host, cur_h)
    cleanup = None
    if not hgok:
        cleanup = G2F.drain_host(host)
    hsides, hg, cg = G3E.side_flags(host), host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    funds = host.cmd({"cmd": "pvp_funds_shown"})
    hb, cb = G3E.world_bases(hg), G3E.world_bases(cg)
    ev["hostOk"] = {"press": hk.get("pressed"), "onGlobe": hgok, "geoS": hgs, "pushed": pushed, "cleanup": cleanup,
                    "stack": stack(host), "sides": hsides,
                    "funds": {k: funds.get(k) for k in ("funds", "fundsShown", "alienHere")}, "bases": hb, "clientBases": cb,
                    "probe": G3E.probe(host), "events": G3E.ui_events(host, cur_h)[:16]}
    abad = [] if hgok or pushed else [f"host top {(stack(host) or [None])[-1]} {G3E.HOST_OK_S} s after its OK (want "
                                      f"GeoscapeState)"]
    abad += [f"host pushed {pushed} since its OK (want none of X-COM's after-battle screens)"] if pushed else []
    abad += [f"host coop_sides.playsAliens {hsides.get('playsAliens')!r} (want true)"] if hsides.get("playsAliens") is not True else []
    abad += [f"host pvp_funds_shown.fundsShown {funds.get('fundsShown')!r} (want {G3E.FUNDS_SHOWN})"] \
        if funds.get("fundsShown") != G3E.FUNDS_SHOWN else []
    abad += [f"host bases {hb} != client bases {cb}"] if hb != cb or not hb else []
    cell(f"{row}-alien", not abad, "; ".join(abad) or f"host on its globe ({hgs} s), playsAliens true, fundsShown "
         f"{G3E.FUNDS_SHOWN}, bases equal on both {hb}, no X-COM after-battle screen pushed")
    # once both are back on the globe: the client adopted the host's world, and it is equal on both
    cks_ok, cks_s = BES.wait_until(lambda: (lambda h, c: bool(h) and h == c)(G3E.checksum(host), G3E.checksum(client)),
                                   CHECKSUM_S)
    hck, cck = G3E.checksum(host), G3E.checksum(client)
    adopted = BES.record(client).get("worldAdopted")
    ev["checksum"] = {"equal": cks_ok, "s": cks_s, "host": hck, "client": cck, "worldAdopted": adopted}
    rbad += [f"client battleEnd.worldAdopted {adopted!r} (want 1)"] if (adopted or 0) < 1 else []
    rbad += [f"shared_checksum host {hck} != client {cck} {CHECKSUM_S} s after both OKs"] if not cks_ok else []
    cell(f"{row}-return", not rbad, "; ".join(rbad) or f"client geo_clean; worldAdopted {adopted}; shared_checksum equal "
         f"({cks_s} s); every SQ soldier in base" + ("" if row == "landed_ufo_abort" else " with missions + 1")
         + f"; Skyranger {csky}")
    target_cell(row, host, client, tid, ev)
    ev["times"] = {"host": host.ok({"cmd": "geo_state"}).get("time"), "client": client.ok({"cmd": "geo_state"}).get("time")}
    if not hgok:
        ctx["blocked"] = f"the alien host never went back to its globe ({row}-alien)"
    elif not gok:
        ctx["blocked"] = f"the X-COM client never reached its geoscape ({row}-return)"


def common(row, host, client, crash0, hash_res):
    eh, ec = event_state(host), event_state(client)
    new = sorted(crash_set() - crash0)
    bad = []
    if eh.get("desyncSeen") is not False or ec.get("desyncSeen") is not False:
        bad.append(f"desyncSeen host {eh.get('desyncSeen')!r} client {ec.get('desyncSeen')!r} (want false on both)")
    if new:
        bad.append(f"{len(new)} new crash file(s) in the row (first {os.path.basename(new[0])})")
    if hash_res[0] is not True:
        bad.append(f"hash_now full before the action: {hash_res[1]}")
    cell(f"{row}-common", not bad, "; ".join(bad) or "desyncSeen false on both, 0 new crash files, hash_now full EQUAL before "
         "the action")


def run_row(row, host, client, xb, client0, ctx):
    ev = {}
    if ctx["blocked"]:
        block(ROWS[row], ctx["blocked"])
        evidence(row, {"blocked": ctx["blocked"]})
        row_verdict(row, ROWS[row])
        return
    crash0 = crash_set()
    cur_h, cur_c = G3B.log_mark(host), G3B.log_mark(client)
    try:
        sq, missions0, tid = stage_row(row, host, client, xb, client0, ev)
        if not entry_cell(row, host, client, cur_h, cur_c, ev):
            ev.update(target=target_of(row, host, client, tid), sky=G3E.sky_of(client, client0["sky"]),
                      stacks={"host": stack(host), "client": stack(client)})
            block(ROWS[row], f"the {NAMES[row]} battle never started on both machines ({row}-entry)")
            if not (stack(host)[-1:] == ["GeoscapeState"] and stack(client)[-1:] == ["GeoscapeState"]):
                ctx["blocked"] = f"a machine left off its globe after {row}-entry (stacks {ev['stacks']})"
        else:
            try:
                session.assert_hash_clean(host, client, full=True)
                hash_res = (True, "EQUAL")
            except Exception as e:  # noqa: BLE001
                hash_res = (False, str(e)[:400])
            ev["hash"] = hash_res[1]
            act(row, host, client, ev)
            end_row(row, host, client, tid, sq, missions0, client0, ctx, ev)
            common(row, host, client, crash0, hash_res)
    finally:
        evidence(row, ev)
    row_verdict(row, ROWS[row])


def main():
    host = GameClient("host", None, make_user_dir("campaign_gm3_targets_host"))
    client = GameClient("client", None, make_user_dir("campaign_gm3_targets_client"))
    t0 = time.time()
    try:
        ev0 = {}
        try:
            _host0, client0, xb = bring_up(host, client, ev0)
        finally:
            evidence("bring-up", ev0)
        ctx = {"blocked": None}
        for row in ("crashed_ufo_win", "landed_ufo_abort", "alien_base_win"):
            run_row(row, host, client, xb, client0, ctx)
    except FixtureMiss as e:
        block(ALL_CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block(ALL_CELLS, f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            host.shutdown()
        finally:
            client.shutdown()
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== test_campaign_gm3_targets: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
