"""test_campaign_battle_gm3.py: a gm3 PvP campaign battle's entry (host = the aliens, client = X-COM). The X-COM
client's landing at a mission site of the host's one world starts ONE battle on both machines, generated and run by the
alien host; the seats are gm3's; the X-COM player moves a soldier and the alien host moves an alien through its own UI;
the alien seat and the X-COM seat read the one research list.

The pinned values below (SEED_ENTRY, TOPIC, POINT) were each measured on two boots. The host makes the battle
map, so SEED_ENTRY is set on the host too: set on the client alone the map differed from boot to boot, and on some maps
the first alien stood with no free tile beside it. The walk targets are read at run time.

The boot: gm3, lobby key 48011, user dirs campaign_battle_gm3_host / campaign_battle_gm3_client. Bring-up:
PF.start_pvp_campaign(alien_player="host"); crash baseline; HOST0 / CLIENT0; geo.slow_clock. Staging: TOPIC
unresearched on both, then discover_research TOPIC on both (client first: one research list), then
PF.stage_landing_host at X + POINT (X = the client's base): the client's squad of two (the two lowest ids), the host's
mission site and the client's copy of it, the host's craft_force of the Skyranger, the landing prompt on the client.
A bring-up or staging step past its bound is a setup failure: ONE "CAPTURE boot:" line (both stacks, battle_state
phase / side / turn, coop_dialog_info, get_coop, coop_sides, the last 40 engine log lines) and every remaining cell
FAILs "boot".
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row; every row runs after a failure unless its
precondition was never reached, then each of its cells FAILs "blocked: <why>"):
  gamemode  gamemode 3 on both; coop_sides.playsAliens host true, client false; coop_sides.oneWorld true on both (at
     bring-up).
  entry: set_seed SEED_ENTRY on both, the client's confirm_landing; both inBattle <= 60 s; session.briefings_to_battlescape.
     entry-reached (both inBattle, the spine passed, turn 1, mapFingerprint equal on both), entry-seats (faction 0
     seat 1 = the squad, faction 1 seat 0 without AI, no other faction, equal on both), entry-one-world (0 new
     [coop-pvp] log lines on both and 0 new client "offerBattle() called on a non-host machine" lines since the row
     start), entry-research (research_check on both machines: TOPIC true for seat 0 and seat 1), entry-common.
  xcom_move: reactions 0 (G3F); S / S_DEST by rule; the client walks S: xcom_move-walk, xcom_move-side (client END
     TURN: side 1), xcom_move-common.
  alien_move: A / A_DEST by rule; host TAB, tab_select, one real click: alien_move-sel, alien_move-ctx, alien_move-pos,
     alien_move-side (host END TURN: turn 2, side 0), alien_move-common.
  <row>-common: event_state.desyncSeen false on both, 0 new crash files in the row, assert_hash_clean(full=True) EQUAL.
Walk targets, read at run time from the HOST's tile_info: S = the lowest-id live faction-0 unit, S_DEST = the first of
its eight neighbours on its level (N, NE, E, SE, S, SW, W, NW) with no unit, a floor part and no object part; A / A_DEST
the same for faction 1.
A failure looks like this: the X-COM client generates the battle alone. gamemode PASSes; entry-reached FAILs (client
inBattle true, host false), entry-one-world FAILs (the non-host warning +1); every other cell FAILs "blocked: the
alien host never entered the battle (entry-reached)". The file ends after alien_move (test_campaign_battle_gm3_end
covers the battle's end).

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_battle_gm3.py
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
import repro_atom_side_begin as RSB  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402

SILENT_SKIP = {2: "gives the host and the client the same research, and the first X-COM player is a silent one here"}

# ----- pinned values, each measured on two boots -----
KEY = "48011"
SEED_ENTRY = 1                               # set on both machines right before the X-COM client's confirm_landing
TOPIC = "STR_LASER_WEAPONS"                  # the first of LASER / MOTION_SCANNER / MEDI_KIT unresearched on both
POINT = (0.35, 0.10)                         # the site: X + POINT
SQUAD = 2
WARN = "offerBattle() called on a non-host machine - ignoring"
PVP_LOG = "[coop-pvp]"
NEIGH = (("N", 0, -1), ("NE", 1, -1), ("E", 1, 0), ("SE", 1, 1), ("S", 0, 1), ("SW", -1, 1), ("W", -1, 0), ("NW", -1, -1))
# ----- bounds -----
BOTH_IN_S = 60
STEP_S = 30
ALL_CELLS = ["gamemode",
             "entry-reached", "entry-seats", "entry-one-world", "entry-research", "entry-common",
             "xcom_move-walk", "xcom_move-side", "xcom_move-common",
             "alien_move-sel", "alien_move-ctx", "alien_move-pos", "alien_move-side", "alien_move-common"]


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


def coop(gc):
    r = gc.cmd({"cmd": "get_coop"})
    return {k: r.get(k) for k in ("gamemode", "coopDialog", "inBattle")}


def side_flags(gc):
    r = gc.cmd({"cmd": "coop_sides"})
    return {k: r.get(k) for k in ("gamemode", "playsAliens", "oneWorld")}


def real_bases(g):
    return [{"name": b.get("name"), "lon": round(b.get("lon") or 0.0, 9), "lat": round(b.get("lat") or 0.0, 9)}
            for b in g.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")]


def census(gc):
    return [{k: u.get(k) for k in ("id", "faction", "coop", "hasAI", "isOut")} for u in battle_state(gc).get("units", [])]


def in_battle(gc):
    return bool(battle_state(gc).get("inBattle"))


def log_mark(gc):
    try:
        return os.path.getsize(os.path.join(gc.user_dir, "openxcom.log"))
    except OSError:
        return 0


def log_count_since(gc, needle, cur):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(cur)
            return sum(1 for ln in f.read().splitlines() if needle in ln)
    except OSError:
        return 0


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


def common(row, host, client, crash0):
    """<row>-common: desyncSeen false on both, 0 new crash files since the row began, every hash bucket EQUAL."""
    eh, ec = event_state(host), event_state(client)
    new = sorted(crash_set() - crash0)
    bad = []
    if eh.get("desyncSeen") is not False or ec.get("desyncSeen") is not False:
        bad.append(f"desyncSeen host {eh.get('desyncSeen')!r} client {ec.get('desyncSeen')!r} (want false on both)")
    if new:
        bad.append(f"{len(new)} new crash file(s) in the row (first {os.path.basename(new[0])})")
    try:
        session.assert_hash_clean(host, client, full=True)
    except Exception as e:  # noqa: BLE001
        bad.append(f"hash_now full: {str(e)[:400]}")
    cell(f"{row}-common", not bad, "; ".join(bad) or "desyncSeen false on both, 0 new crash files, hash_now full EQUAL")


def walk_target(host, faction):
    """The walk-target rule on the HOST's map: the lowest-id live unit of `faction` and the first of its eight
    neighbours (N, NE, E, SE, S, SW, W, NW) on its level with no unit, a floor part and no object part. Returns (id,
    tile, dest or None, neighbours)."""
    live = sorted((u for u in battle_state(host).get("units", []) if u.get("faction") == faction and not u.get("isOut")),
                  key=lambda u: u["id"])
    if not live:
        return None, None, None, []
    u = live[0]
    tile, dest, seen = (u["x"], u["y"], u["z"]), None, []
    for nm, dx, dy in NEIGH:
        p = (u["x"] + dx, u["y"] + dy, u["z"])
        ti = host.cmd({"cmd": "tile_info", "x": p[0], "y": p[1], "z": p[2]})
        parts = ti.get("parts") or {}
        fl, ob = (parts.get("floor") or {}).get("mapDataID"), (parts.get("object") or {}).get("mapDataID")
        seen.append([nm, ti.get("error") or [ti.get("unit"), fl, ob]])
        if dest is None and not ti.get("error") and ti.get("unit") == -1 and fl not in (None, -1) and ob == -1:
            dest = p
    return u["id"], tile, dest, seen


def bring_up(host, client, ev):
    """Spawn, the gm3 campaign (the HOST on the Alien team), HOST0 / CLIENT0, geo.slow_clock; the gamemode cell."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    ch, cc = coop(host), coop(client)
    sh, sc = side_flags(host), side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    rp = host.ok({"cmd": "research_probe", "names": [], "tail": 0})
    host0 = {"sides": sh, "funds": hg.get("funds"), "ids": rp.get("ids"),
             "daysPassed": rp.get("daysPassed"), "monthsPassed": rp.get("monthsPassed")}
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    client0 = {"sides": sc, "funds": cg.get("funds"), "base": xb and xb.get("name"),
               "sky": sky and {"type": sky.get("type"), "id": sky.get("id")}, "soldiers": sids}
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0)
    geo.slow_clock(host, client)
    gbad = [f"get_coop.gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} (want 3 on both)"] \
        if not (ch.get("gamemode") == 3 and cc.get("gamemode") == 3) else []
    gbad += [f"coop_sides.playsAliens host {sh.get('playsAliens')!r} client {sc.get('playsAliens')!r} (want true / false)"] \
        if not (sh.get("playsAliens") is True and sc.get("playsAliens") is False) else []
    gbad += [f"coop_sides.oneWorld host {sh.get('oneWorld')!r} client {sc.get('oneWorld')!r} (want true on both)"] \
        if not (sh.get("oneWorld") is True and sc.get("oneWorld") is True) else []
    cell("gamemode", not gbad, "; ".join(gbad) or "gamemode 3 on both; playsAliens host true, client false; oneWorld true "
         "on both")
    if not xb or not sky or len(sids) < SQUAD:
        capture_boot(f"the client has no real base / Skyranger / {SQUAD} soldiers (base {xb and xb.get('name')}, sky {sky}, "
                     f"soldiers {sids})", host, client)
    return host0, client0, xb


def stage_landing(host, client, xb, client0, ev):
    """Staging: TOPIC unresearched on both, discover_research TOPIC on both (client first), then
    PF.stage_landing_host at xb + POINT with the squad of the two lowest ids (the host's site, the client's copy, the
    host's craft_force, the landing prompt on the client). A miss = setup failure. Returns the squad."""
    pre = [host.cmd({"cmd": "is_researched", "topic": TOPIC}).get("researched"),
           client.cmd({"cmd": "is_researched", "topic": TOPIC}).get("researched")]
    if pre != [False, False]:
        capture_boot(f"research staging: {TOPIC} researched host/client {pre} (want false on both)", host, client)
    dc = client.cmd({"cmd": "discover_research", "topic": TOPIC})
    dh = host.cmd({"cmd": "discover_research", "topic": TOPIC})
    ev["topic"] = {"topic": TOPIC, "pre": pre, "discoverClient": dc, "discoverHost": dh}
    if dc.get("researched") is not True or dh.get("researched") is not True:
        capture_boot(f"discover_research {TOPIC}: client {dc}, host {dh} (want researched true on both)", host, client)
    squad = client0["soldiers"][:SQUAD]
    t0 = time.time()
    try:
        st = PF.stage_landing_host(host, client, xb, POINT, squad=squad)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.stage_landing_host: {str(e)[:400]}", host, client)
    ev.update(squad=st["squad"], siteHost=st["site_id"], siteClient=st["site_id"], craftId=st["craft_id"],
              promptS=round(time.time() - t0, 2), hostStackAtPrompt=stack(host))
    return st["squad"]


def row_entry(host, client, host0, client0, squad, ctx, ev, crash0):
    names = ["entry-reached", "entry-seats", "entry-one-world", "entry-research", "entry-common"]
    w0 = BES.log_count(client, WARN)
    cur_h, cur_c = log_mark(host), log_mark(client)
    host.ok({"cmd": "set_seed", "seed": SEED_ENTRY})   # the host makes the battle
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED_ENTRY}), client.cmd({"cmd": "confirm_landing"})
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"client set_seed {sd} / confirm_landing {cl}", host, client)
    ev["stacksAfterConfirm"] = [stack(host), stack(client)]
    ok, secs = BES.wait_until(lambda: in_battle(host) and in_battle(client), BOTH_IN_S)
    hin, cin = in_battle(host), in_battle(client)
    ev.update(bothInS=secs, inBattle=[hin, cin], stacksAtWait=[stack(host), stack(client)])
    sp_ok, sp_detail = False, "not run (not both inBattle)"
    if hin and cin:
        try:
            session.briefings_to_battlescape(host, client)
            sp_ok, sp_detail = True, "spine passed"
        except Exception as e:  # noqa: BLE001
            sp_detail = f"session.briefings_to_battlescape raised: {str(e)[:300]} (stacks {[stack(host), stack(client)]})"
            ev["clientDialog"] = client.cmd({"cmd": "coop_dialog_info"})
    bh, bc = battle_state(host), battle_state(client)
    turn, fp = [bh.get("turn"), bc.get("turn")], [bh.get("mapFingerprint"), bc.get("mapFingerprint")]
    ev.update(turn=turn, mapFingerprint=fp)
    if cin and not hin:
        ebad = [f"the client's local battle: client inBattle true, host inBattle false {secs} s after the confirm "
                f"(stacks host {ev['stacksAtWait'][0]} client {ev['stacksAtWait'][1]})"]
    elif not (hin and cin):
        ebad = [f"inBattle host/client {[hin, cin]} {secs} s after the confirm (want both)"]
    else:
        ebad = [] if sp_ok else [sp_detail]
        ebad += [f"turn {turn} (want [1, 1])"] if turn != [1, 1] else []
        ebad += [f"mapFingerprint host {fp[0]!r} != client {fp[1]!r}"] if fp[0] != fp[1] or fp[0] is None else []
    cell("entry-reached", not ebad, "; ".join(ebad) or f"both inBattle {secs} s, spine passed, turn 1 on both, mapFingerprint "
         f"{fp[0]!r} on both")
    pvp = [log_count_since(host, PVP_LOG, cur_h), log_count_since(client, PVP_LOG, cur_c)]
    warn = BES.log_count(client, WARN) - w0
    ev.update(pvpLines=pvp, warnDelta=warn)
    obad = [f"{PVP_LOG} lines host/client {pvp} since the row start (want 0 on both)"] if pvp != [0, 0] else []
    obad += [f"{warn} new client log line(s) '{WARN}' (want 0)"] if warn != 0 else []
    cell("entry-one-world", not obad, "; ".join(obad) or f"0 new {PVP_LOG} lines on both, 0 non-host warnings")
    if not hin:
        ctx["blocked"] = "the alien host never entered the battle (entry-reached)"
    elif not cin:
        ctx["blocked"] = "the X-COM client never entered the battle (entry-reached)"
    if ctx["blocked"]:
        block(names, ctx["blocked"])
        return names
    hcen, ccen = census(host), census(client)
    ev.update(censusHost=hcen, censusClient=ccen)
    sbad = []
    for nm, cen in (("host", hcen), ("client", ccen)):
        f0 = [u for u in cen if u.get("faction") == 0]
        f1 = [u for u in cen if u.get("faction") == 1]
        if sorted(u["id"] for u in f0) != sorted(squad):
            sbad.append(f"{nm}: faction 0 ids {sorted(u['id'] for u in f0)} (want the squad {sorted(squad)})")
        sbad += [f"{nm}: unit {u['id']} faction 0 seat {u.get('coop')}" for u in f0 if u.get("coop") != 1]
        if not f1:
            sbad.append(f"{nm}: no faction 1 unit")
        sbad += [f"{nm}: unit {u['id']} faction 1 seat {u.get('coop')} hasAI {u.get('hasAI')}" for u in f1
                 if u.get("coop") != 0 or u.get("hasAI") is not False]
        sbad += [f"{nm}: unit {u['id']} faction {u.get('faction')}" for u in cen if u.get("faction") not in (0, 1)]
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop")) for u in cen)  # noqa: E731
    if key(hcen) != key(ccen):
        sbad.append(f"census (id, faction, seat) host {key(hcen)} != client {key(ccen)}")
    cell("entry-seats", not sbad, "; ".join(sbad) or f"census equal on both: faction 0 = the squad {sorted(squad)} on seat 1, "
         f"faction 1 on seat 0 without AI ({len(hcen)} units)")
    rbad, rcs = [], {}
    for gc in (host, client):
        rc = gc.cmd({"cmd": "research_check", "topic": TOPIC})
        seats = {e.get("seat"): e.get("researched") for e in rc.get("seats") or []}
        rcs[gc.name] = rc
        rbad += [f"{gc.name} seat {s} researched {seats.get(s)!r} (want true: the one research list)"
                 for s in (0, 1) if seats.get(s) is not True]
    ev["researchCheck"] = rcs
    cell("entry-research", not rbad, "; ".join(rbad) or f"{TOPIC}: seat 0 and seat 1 true on both machines")
    common("entry", host, client, crash0)
    if not sp_ok or turn != [1, 1]:
        ctx["blocked"] = "the entry spine did not reach turn 1 (entry-reached)"
    return names


def row_xcom_move(host, client, ctx, ev):
    names = ["xcom_move-walk", "xcom_move-side", "xcom_move-common"]
    if ctx["blocked"]:
        block(names, ctx["blocked"])
        return names
    crash0 = crash_set()
    try:
        ev["reactions"] = G3F.reactions_zero(host, client)
        sid, tile, dest, seen = walk_target(host, 0)
        ev.update(S=sid, S_tile=tile, S_DEST=dest, S_neighbours=seen)
        if dest is None:
            cell("xcom_move-walk", False, f"staging: no free neighbour for S {sid} at {tile} by the rule (setup failure): "
                 f"{seen}")
        else:
            ctx0 = event_state(host).get("closedContexts") or []
            prev = session.walk_action_id(host)
            ev["walk"] = {k: v for k, v in session.send_walk(client, sid, dest).items() if k in ("ok", "error", "iseq")}
            session.wait_walk_settled(host, client, prev, timeout=STEP_S)
            new = G3F.new_contexts(ctx0, event_state(host).get("closedContexts"))
            ps = [G3F.pos(host, sid), G3F.pos(client, sid)]
            ev.update(newContexts=new, Spos=ps)
            ok, detail = G3F.ctx_cell(new, "intent", sid)
            wbad = [] if ok else [detail]
            wbad += [f"S {sid} at host/client {ps} (want {dest} on both)"] if ps != [dest, dest] else []
            cell("xcom_move-walk", not wbad,
                 "; ".join(wbad) or f"one {{intent, walk, {sid}}} context; S on {dest} on both")
    except Exception as e:  # noqa: BLE001
        cell("xcom_move-walk", False, f"{type(e).__name__}: {str(e)[:400]}")
    try:
        ev["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        RSB.drive_side_change(host, client, 1, timeout=STEP_S)
    except Exception as e:  # noqa: BLE001
        ev["sideError"] = str(e)[:300]
    ts = [(battle_state(gc).get("turn"), battle_state(gc).get("side")) for gc in (host, client)]
    ev["turnSide"] = ts
    cell("xcom_move-side", [s for _t, s in ts] == [1, 1], f"(turn, side) host/client {ts} (want side 1 on both after the client's END "
         f"TURN){'; ' + ev['sideError'] if ev.get('sideError') else ''}")
    common("xcom_move", host, client, crash0)
    if [s for _t, s in ts] != [1, 1]:
        ctx["blocked"] = "the aliens' side never began on both (xcom_move-side)"
    return names


def row_alien_move(host, client, ctx, ev):
    names = ["alien_move-sel", "alien_move-ctx", "alien_move-pos", "alien_move-side", "alien_move-common"]
    if ctx["blocked"]:
        block(names, ctx["blocked"])
        return names
    crash0 = crash_set()
    try:
        aid, tile, dest, seen = walk_target(host, 1)
        ev.update(A=aid, A_tile=tile, A_DEST=dest, A_neighbours=seen, sel0=battle_state(host).get("selectedId"))
        host.ok({"cmd": "inject_input", "kind": "key", "key": G3F.SDLK_TAB})   # ONE TAB first, as in test_pvp_gm3
        time.sleep(0.15)
        ev["tab"] = G3F.tab_select(host, aid)
        sel = battle_state(host).get("selectedId")
        ev["sel"] = sel
        cell("alien_move-sel", sel == aid, f"host selectedId {sel} before the click (want A {aid})")
        if dest is None:
            block(["alien_move-ctx", "alien_move-pos"], f"staging: no free neighbour for A {aid} at {tile} by the rule "
                  f"(setup failure): {seen}")
        elif sel != aid:
            block(["alien_move-ctx", "alien_move-pos"], "staging (the host's TAB never selected A)")
        else:
            b_ctx = event_state(host).get("closedContexts") or []
            G3F.real_click_walk(host, dest)
            G3F.walk_done(host, client, aid, dest, ev)
            new = G3F.new_contexts(b_ctx, event_state(host).get("closedContexts"))
            pa, sides = [G3F.pos(host, aid), G3F.pos(client, aid)], [battle_state(gc).get("side") for gc in (host, client)]
            ev.update(newContexts=new, Apos=pa, sides=sides)
            ok, detail = G3F.ctx_cell(new, "host", aid)
            cell("alien_move-ctx", ok, detail)
            cell("alien_move-pos", pa == [dest, dest] and sides == [1, 1], f"A {aid} host/client {pa} (want {dest} on "
                 f"both; {ev.get('walkS')} s), side {sides} (want 1 on both)")
    except Exception as e:  # noqa: BLE001
        block(["alien_move-sel", "alien_move-ctx", "alien_move-pos"], f"{type(e).__name__}: {str(e)[:400]}")
    try:
        ev["endTurn"] = host.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        RSB.drive_side_change(host, client, 0, want_turn_min=2, timeout=STEP_S)
    except Exception as e:  # noqa: BLE001
        ev["sideError"] = str(e)[:300]
    ts = [(battle_state(gc).get("turn"), battle_state(gc).get("side")) for gc in (host, client)]
    ev["turnSide"] = ts
    cell("alien_move-side", ts == [(2, 0), (2, 0)], f"(turn, side) host/client {ts} (want (2, 0) on both after the host's END TURN)"
         f"{'; ' + ev['sideError'] if ev.get('sideError') else ''}")
    common("alien_move", host, client, crash0)
    return names


def run(host, client):
    ctx = {"blocked": None}
    ev0 = {}
    host0, client0, xb = bring_up(host, client, ev0)
    crash0 = crash_set()   # the crash baseline: staging and the entry count in entry-common
    evidence("gamemode", ev0)
    row_verdict("gamemode", ["gamemode"])
    ev1 = {}
    squad = stage_landing(host, client, xb, client0, ev1)
    names = row_entry(host, client, host0, client0, squad, ctx, ev1, crash0)
    evidence("entry", ev1)
    row_verdict("entry", names)
    ev2 = {}
    names = row_xcom_move(host, client, ctx, ev2)
    evidence("xcom_move", ev2)
    row_verdict("xcom_move", names)
    ev3 = {}
    names = row_alien_move(host, client, ctx, ev3)
    evidence("alien_move", ev3)
    row_verdict("alien_move", names)


def main():
    host = GameClient("host", None, make_user_dir("campaign_battle_gm3_host"))
    client = GameClient("client", None, make_user_dir("campaign_battle_gm3_client"))
    t0 = time.time()
    try:
        run(host, client)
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
    print(f"\n==== test_campaign_battle_gm3: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
