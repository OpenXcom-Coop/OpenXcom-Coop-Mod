"""test_campaign_battle_gm2.py: a gm2 PvP campaign battle end to end (host = X-COM, client = the aliens):
entry with the right seats, the alien player moves an alien, an X-COM win and an X-COM loss, and after each the alien player sees
the host's debriefing and returns to the host's world with its alien side intact (a replica, funds shown as $1 000).

The pinned values below (seeds, map fingerprints, the alien A and its destination, the debriefing titles) were each
measured on two boots.

The boot: gm2, lobby key 47938, user dirs campaign_battle_gm2_host / campaign_battle_gm2_client, the test mod
Coop_Medal_Test on both (a soldier's first mission earns a medal). Bring-up:
PF.start_pvp_campaign(alien_player="client"); crash baseline; geo.slow_clock; the host sells the base's stock of every
Skyranger loadout type and the squad's second soldier is made a squaddie on both. A bring-up or entry landing step past
its bound is a setup failure: ONE "CAPTURE boot:" line, every row FAILs "boot".
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row; every row runs after a
failure unless its precondition was never reached, then each of its cells FAILs "blocked: <why>"):
  entry: squad of two, site, craft forced out, landing, host set_seed SEED_WIN, confirm_landing, both inBattle
     <= 180 s, session.briefings_to_battlescape.
     entry-gamemode (gamemode 2 on both, read at entry), entry-reached (the spine; turn 1 and MAP_FP_WIN on both),
     entry-seats (entry census: faction 0 seat 0, faction 1 seat 1 without AI, equal on both), entry-role (coop_sides:
     playsAliens client true / host false, oneWorld true on both, at entry), entry-walk (host END TURN; the client walks A to A_DEST: one new host
     context {intent, walk, A}, A on A_DEST on both; client END TURN; side 0 turn 2).
  win, X-COM wins: both soldiers stripped of their items on both machines, one alien stunned, the squad's first
     soldier killed; host kill_unit_real every live alien, chain settled after each; host END TURN; the host's
     NextTurnState closed. win-host, win-client, win-return (the client back on a clean geoscape holds the host's
     bases, and once the host's OK is through both world checksums are equal), win-alien (the client plays the aliens,
     is a replica and is shown $1 000), win-no994 (no CoopState 994 on the host after the client's OK; a 994 is never
     drained), win-hostok, win-xcom-windows (after its OK the X-COM host is shown, with the right rows, the dead soldier
     lost in service, the survivor's medal and its promotion to sergeant, what the craft could not be re-equipped with
     and that the captured alien died for want of a containment), win-alien-windows (from its OK to the end of the row
     the alien client opens none of X-COM's after-battle windows, and its battleEnd.chain is empty), win-earned (both
     machines' worlds hold the medal, the promotion and the death).
  days, three game days pass: days-frozen (the client still plays the aliens, is shown $1 000 and holds the host's
     UFOs and mission sites; the host's days advance).
  loss, X-COM loses (a second battle, SEED_LOSS): host kill_unit_real every live X-COM unit (the last kill ends the
     X-COM side by itself: the wait stops at NextTurnState on both); host END TURN; NextTurnState closed.
     loss-host, loss-client, loss-no994, loss-alien (as win-alien, and the client holds the host's bases),
     loss-hostok, loss-xcom-windows (the host is shown both dead soldiers lost in service), loss-alien-windows.
  Each row's <row>-common cell: event_state.desyncSeen false on both, 0 new crash files in the row, in a battle
     hash_now EQUAL.
A failure looks like this: at the battle-blob load the gm2 alien client's entry snapshot fails
(CoopState 995 over its briefing) and its streamer floods crash logs, so the spine stops at the client's briefing:
entry-gamemode and entry-seats PASS, every other cell FAILs. If the alien client works through X-COM's after-battle
windows, exactly win-alien-windows and loss-alien-windows FAIL.

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_battle_gm2.py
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
from test_campaign_followups import LOADOUT_TYPES, MEDAL_MOD, MEDAL_TR, MEDAL_TYPE  # noqa: E402
from test_pvp_host_aliens_landing import log_mark, screens as ui_events  # noqa: E402

# ----- pinned values, each measured on two boots -----
KEY = "47938"
SEED_WIN = 1
MAP_FP_WIN = 5.996615470105667e+18
A_ID = 1000000                      # the lowest-id live alien at SEED_WIN
A_DEST = (3, 15, 1)                 # A's first free floor neighbour (N holds an object part)
SHOWN_FUNDS = 1000                  # the funds the alien player is shown
TITLE_WIN = "Aliens defeated"
SEED_LOSS = 1
MAP_FP_LOSS = -4.990271614617468e+18  # EVIDENCE only
TITLE_LOSS = "Craft is lost"
SQUAD = 2
SITE = {"mission": "STR_ALIEN_RESEARCH", "deployment": "STR_MEDIUM_SCOUT", "race": "STR_SECTOID", "hours": 240}
# ----- bounds -----
BOTH_IN_S = 180
LANDING_S = 180
STEP_S = 60
DEBRIEF_S = 60
CLIENT_DEBRIEF_S = 20
ADOPT_S = 20          # the client's world checksum equals the host's once it adopted the host's post-battle world
OK_S = 10
DRAIN_S = 60
WATCH994_S = 3.0      # a host 994, when one appeared, showed 0.78 s / 1.14 s after the client's OK
KILL_S = 45
REJECT_LINE = "rejected client progress blob"   # the host's log line before its 994 (TCP writeHostMapSaveProgressFile)
# ----- X-COM's after-battle windows -----
BASE = "XcomBase"
XCOM_WINDOWS = BES.FOLLOWUPS + ("ManageAlienContainmentState", "SellState", "ErrorMessageState")
WIN_WINDOWS = ["CommendationLateState", "CommendationState", "PromotionsState", "CannotReequipState", "ErrorMessageState"]
LOSS_WINDOWS = ["CommendationLateState"]
SQUADDIE = 1                          # SoldierRank: a squaddie who fought is promoted to sergeant (one per five soldiers)
SERGEANT, SERGEANT_TR = "STR_SERGEANT", "Sergeant"
NO_PRISON = "no alien containment facility"   # en-US STR_ALIEN_DIES_NO_ALIEN_CONTAINMENT_FACILITY
STATUS_UNCONSCIOUS = 7                # src/Mod/Unit.h enum UnitStatus
UNIT_S = 15


class FixtureMiss(Exception):
    pass


class Blocked(Exception):
    pass


RESULTS = []          # (cell, ok, detail)


def cell(name, ok, detail):
    RESULTS.append((name, bool(ok), detail))
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)


def block(names, why):
    for n in names:
        cell(n, False, f"blocked: {why}")


def evidence(row, obj):
    print(f"EVIDENCE {row}: {json.dumps(obj, sort_keys=True, default=str)}", flush=True)


def row_verdict(row, names):
    bad = [n for n, ok, _ in RESULTS if n in names and not ok]
    print(f"ROW {row}: {'PASS' if not bad else 'FAIL'}" + (f" ({len(bad)} failing: {bad})" if bad else ""), flush=True)


def stack(gc):
    return session.states_stripped(gc)


def top(gc):
    st = stack(gc)
    return st[-1] if st else None


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def coop(gc):
    r = gc.cmd({"cmd": "get_coop"})
    s = gc.cmd({"cmd": "coop_sides"})
    f = gc.cmd({"cmd": "pvp_funds_shown"})
    return {"gamemode": r.get("gamemode"), "coopDialog": r.get("coopDialog"), "campaignReplica": r.get("campaignReplica"),
            "playsAliens": s.get("playsAliens"), "oneWorld": s.get("oneWorld"), "fundsShown": f.get("fundsShown")}


def geo_view(gc):
    g = gc.ok({"cmd": "geo_state"})
    return {"funds": g.get("funds"),
            # every base but a display copy of the other player's base (on one world the alien machine sees X-COM's
            # bases as another player's, coopBase, and they are still real)
            "realBases": [{k: (round(b.get(k), 6) if k in ("lon", "lat") else b.get(k)) for k in ("name", "lon", "lat", "coopBaseId")}
                          for b in g.get("bases", []) if not b.get("coopIcon")],
            "ufoUnique": sorted(u.get("uniqueId") for u in g.get("ufos", [])),
            "siteIds": [m.get("id") for m in g.get("missionSites", [])]}


def alien_bad(c):
    """The alien client's side after a return: it plays the aliens, is a replica and is shown SHOWN_FUNDS."""
    bad = [f"client playsAliens {c.get('playsAliens')!r} (want true)"] if c.get("playsAliens") is not True else []
    bad += [f"client campaignReplica {c.get('campaignReplica')!r} (want true)"] if c.get("campaignReplica") is not True else []
    bad += [f"client fundsShown {c.get('fundsShown')!r} (want {SHOWN_FUNDS})"] if c.get("fundsShown") != SHOWN_FUNDS else []
    return bad


def checksums_equal(host, client, bound):
    """(equal, seconds, diff): wait until both world checksums are equal."""
    def chk(gc):
        return {k: v for k, v in gc.cmd({"cmd": "shared_checksum"}).items() if k.startswith("chk")}
    t0 = time.time()
    while True:
        h, c = chk(host), chk(client)
        if h and h == c:
            return True, round(time.time() - t0, 2), {}
        if time.time() - t0 > bound:
            return False, round(time.time() - t0, 2), {k: (h.get(k), c.get(k)) for k in sorted(set(h) | set(c))
                                                         if h.get(k) != c.get(k)}
        time.sleep(0.25)


def census(gc):
    return [{k: u.get(k) for k in ("id", "faction", "coop", "hasAI", "isOut")} for u in battle_state(gc).get("units", [])]


def host_soldiers(host):
    b = next((b for b in host.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    return [s["id"] for s in (b or {}).get("soldiers", [])]


def hash_ok(host, client):
    try:
        session.assert_hash_clean(host, client, full=True)
        return True, "EQUAL"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:400]


def common(row, host, client, crash0, in_battle, ctx):
    eh, ec = event_state(host), event_state(client)
    new = sorted(crash_set() - crash0)
    bad = []
    if eh.get("desyncSeen") is not False or ec.get("desyncSeen") is not False:
        bad.append(f"desyncSeen host {eh.get('desyncSeen')!r} client {ec.get('desyncSeen')!r} (want false on both)")
    if new:
        bad.append(f"{len(new)} new crash file(s) in the row (first {os.path.basename(new[0])})")
    if in_battle is not None:
        if in_battle[0] is not True:
            bad.append(f"hash_now full: {in_battle[1]}")
    cell(f"{row}-common", not bad, "; ".join(bad) or "desyncSeen false on both, 0 new crash files"
         + (", hash_now full EQUAL" if in_battle is not None else ""))
    ctx.setdefault("crash", {})[row] = len(new)


def capture_boot(err, host, client):
    cap = {}
    for gc in (host, client):
        try:
            bs = battle_state(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn")},
                            "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": gc.cmd({"cmd": "get_coop"}),
                            "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def to_battle(host, client, lon_off, seed, ev, boot):
    """Squad of two, a site at b0 + lon_off, the Skyranger forced out to it, the landing wait, host set_seed, confirm_landing, both
    inBattle. A miss: boot=True -> setup failure (CAPTURE boot:), else Blocked. Returns the site id."""
    def miss(err):
        if boot:
            capture_boot(err, host, client)
        raise Blocked(err)
    geo.slow_clock(host, client)
    b0 = session._campaign_base0(host)
    sky = next((c for c in b0.get("crafts", []) if "SKYRANGER" in c.get("type", "")), None)
    sids = host_soldiers(host)
    if not sky or len(sids) < SQUAD:
        miss(f"no Skyranger or fewer than {SQUAD} soldiers (sky {sky}, soldiers {sids})")
    for sid in sids:
        host.ok({"cmd": "craft_assign", "craft_id": sky["id"], "soldier_id": sid, "on": False})
    for sid in sids[:SQUAD]:
        host.ok({"cmd": "craft_assign", "craft_id": sky["id"], "soldier_id": sid, "on": True})
    site = host.ok(dict(SITE, cmd="spawn_mission_site", lon=b0["lon"] + lon_off, lat=b0["lat"] + 0.10))
    if not site.get("ok"):
        miss(f"spawn_mission_site {site}")
    step = 0.01 if lon_off > 0 else -0.01
    host.ok({"cmd": "craft_force", "craft_id": sky["id"], "status": "STR_OUT", "lon": b0["lon"] + lon_off - step,
             "lat": b0["lat"] + 0.10, "dest": f"site:{site['site_id']}", "fuel": 999999, "lowFuel": False})

    def prompt():
        if session.has_state(host, "ConfirmLandingState"):
            return True
        for gc in (host, client):
            geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None
    try:
        host.wait_for("landing prompt", prompt, timeout=LANDING_S, interval=0.5)
    except Exception as e:  # noqa: BLE001
        miss(f"landing prompt: {e}")
    host.ok({"cmd": "set_seed", "seed": seed})
    host.ok({"cmd": "confirm_landing"})
    ok, secs = BES.wait_until(lambda: bool(battle_state(host).get("inBattle"))
                              and bool(battle_state(client).get("inBattle")), BOTH_IN_S)
    ev.update(squad=sids[:SQUAD], site=site["site_id"], bothInS=secs)
    if not ok:
        miss(f"not both inBattle within {BOTH_IN_S} s of confirm_landing")
    return site["site_id"]


def spine(host, client, ev):
    """session.briefings_to_battlescape; returns (ok, detail). Turn and map are read after it."""
    try:
        session.briefings_to_battlescape(host, client)
        return True, "spine passed"
    except Exception as e:  # noqa: BLE001
        ev["spineError"] = str(e)[:400]
        ev["stacksAtSpine"] = [stack(host), stack(client)]
        ev["clientDialog"] = client.cmd({"cmd": "coop_dialog_info"})
        return False, f"session.briefings_to_battlescape raised: {str(e)[:300]} (stacks {ev['stacksAtSpine']})"


def kill_all(host, client, faction, ev, key):
    """host kill_unit_real every live unit of `faction`; after each, wait (<= KILL_S) for the chain to settle (host idle, top
    BattlescapeState, the client caught up, held 1 s) or for the side to end (NextTurnState on both, or the host's
    DebriefingState)."""
    rows = []
    for uid in [u["id"] for u in battle_state(host).get("units", []) if u.get("faction") == faction and not u.get("isOut")]:
        r = host.cmd({"cmd": "battle_action", "action": "kill_unit_real", "unit": uid})
        t0, since, how = time.time(), None, "timeout"
        while time.time() - t0 < KILL_S:
            hs, cs = stack(host), stack(client)
            if "DebriefingState" in hs or (hs[-1:] == ["NextTurnState"] and cs[-1:] == ["NextTurnState"]):
                how = "side ended"
                break
            bs, ec, eh = battle_state(host), event_state(client), event_state(host)
            idle = (not bs.get("isBusy") and bs.get("pendingStates") == 0 and hs[-1:] == ["BattlescapeState"]
                    and eh.get("lastSeqEmitted") == ec.get("lastSeqApplied"))
            since = (since or time.time()) if idle else None
            if since and time.time() - since >= 1.0:
                how = "settled"
                break
            time.sleep(0.2)
        rows.append({"unit": uid, "ok": r.get("ok"), "error": r.get("error"), "how": how, "s": round(time.time() - t0, 2)})
    ev[key] = rows
    return rows


def stage_windows_globe(host, client, ev):
    """On the globe, before the squad boards: the host sells the base's stock of every Skyranger loadout type (what the
    battle costs the craft cannot be replaced) and the squad's second soldier is a squaddie on both machines. Returns the
    squad's names [the one who dies, the survivor]; raises on a miss."""
    def stock(gc):
        return next((b.get("items") or {} for b in gc.ok({"cmd": "geo_state"}).get("bases", []) if b.get("name") == BASE), {})
    s0 = stock(host)
    ev["sells"] = [(t, s0[t], host.cmd({"cmd": "sell", "item": t, "count": s0[t], "base": BASE}).get("ok"))
                   for t in LOADOUT_TYPES if s0.get(t, 0) > 0]
    ok, _s = BES.wait_until(lambda: all(stock(gc).get(t, 0) == 0 for gc in (host, client) for t in LOADOUT_TYPES), UNIT_S)
    if not ok:
        raise FixtureMiss(f"loadout stock not 0 on both within {UNIT_S} s: {ev['sells']}")
    squad = host_soldiers(host)[:SQUAD]
    ranks = [gc.cmd({"cmd": "set_soldier_rank", "soldierId": squad[1], "rank": SQUADDIE}) for gc in (client, host)]
    if [r.get("rank") for r in ranks] != [SQUADDIE, SQUADDIE]:
        raise FixtureMiss(f"set_soldier_rank {squad[1]} on the client and the host: {ranks}")
    return [BES.soldier_rec(host, sid=s).get("name") for s in squad]


def stage_windows_battle(host, client, squad, ev):
    """In the battle, on X-COM's turn: the squad's items deleted on both machines, one alien other than A_ID stunned and
    the squad's first soldier killed. Raises on a miss."""
    uid = {u.get("soldierId"): u["id"] for u in battle_state(host).get("units", []) if u.get("faction") == 0}
    ev["units"] = uid
    ev["strip"] = []
    for sid in squad:
        rh, rc = BES.both(host, client, {"cmd": "battle_strip_unit", "unit": uid.get(sid)})
        ev["strip"].append([rh.get("deleted"), rc.get("deleted")])
        if not (rh.get("ok") and rc.get("ok") and rh.get("deleted") and sorted(rh["deleted"]) == sorted(rc.get("deleted") or [])):
            raise Blocked(f"battle_strip_unit {uid.get(sid)}: host {rh} client {rc}")

    def status(gc, unit):
        return next((u.get("status") for u in battle_state(gc).get("units", []) if u["id"] == unit), None)
    stun = next(u["id"] for u in battle_state(host).get("units", [])
                if u.get("faction") == 1 and not u.get("isOut") and u["id"] != A_ID)
    r = host.cmd({"cmd": "battle_action", "action": "kill_unit_real", "unit": stun, "stun": True})
    settled = BES.chain_settled(host, client, stable=1.0, timeout=KILL_S)[:2]
    ev["stun"] = {"unit": stun, "ok": r.get("ok"), "settled": settled, "status": [status(gc, stun) for gc in (host, client)]}
    if ev["stun"]["status"] != [STATUS_UNCONSCIOUS] * 2 or not settled[0]:
        raise Blocked(f"alien {stun} not unconscious and settled on both: {ev['stun']}")
    r = host.cmd({"cmd": "battle_action", "action": "kill_unit_real", "unit": uid[squad[0]]})
    settled = BES.chain_settled(host, client, stable=1.0, timeout=KILL_S)[:2]
    ev["soldierKill"] = {"killed": r.get("killed"), "settled": settled, "status": [status(gc, uid[squad[0]]) for gc in (host, client)]}
    if ev["soldierKill"]["status"] != [BES.STATUS_DEAD] * 2 or not settled[0]:
        raise Blocked(f"soldier {squad[0]} not dead and settled on both: {ev['soldierKill']}")


def windows_cells(row, host, client, cur, hscreens, want, dead, survivor, ev):
    """<row>-xcom-windows: the windows the host worked through after its OK, in opening order, == want, with their rows.
    <row>-alien-windows: no X-COM window opened on the alien client since its OK (log offset cur), its chain empty."""
    plain = lambda n: BES.strip_prefix(n or "").strip(". ")
    seen = [s for s in hscreens if s.get("top") in XCOM_WINDOWS]
    order = [s["top"] for i, s in enumerate(seen) if i == 0 or seen[i - 1]["top"] != s["top"]][::-1]
    rows = {s["top"]: s.get("rows") for s in reversed(seen)}
    ev["xcomWindows"] = {"order": order, "rows": rows}
    bad = [] if order == want else [f"the host was shown {order} (want {want})"]
    late = [r[0] for r in rows.get("CommendationLateState") or [] if r]
    bad += [f"the lost-in-service rows {rows.get('CommendationLateState')} lack {n!r}" for n in dead if plain(n) not in late]
    if survivor:
        name = plain(survivor)
        medal, promo = rows.get("CommendationState") or [], rows.get("PromotionsState")
        if [MEDAL_TR, ""] not in medal or not any(r and r[0] == name for r in medal):
            bad.append(f"the medal rows {medal} lack {MEDAL_TR!r} or {name!r}")
        if promo != [[name, SERGEANT_TR, BASE]]:
            bad.append(f"the promotion rows {promo} (want {[[name, SERGEANT_TR, BASE]]})")
        if not rows.get("CannotReequipState"):
            bad.append(f"the cannot-re-equip rows {rows.get('CannotReequipState')} (want at least one)")
        if NO_PRISON not in str(rows.get("ErrorMessageState")):
            bad.append(f"the message {rows.get('ErrorMessageState')!r} (want ... {NO_PRISON!r} ...)")
    cell(f"{row}-xcom-windows", not bad, "; ".join(bad) or f"the X-COM host was shown {order} with the right rows")
    pushed = [e[2] for e in ui_events(client, cur) if e[1] == "push"]
    opened, rec = [w for w in pushed if w in XCOM_WINDOWS], BES.record(client)
    ev["alienWindows"] = {"opened": opened, "chain": rec.get("chain"), "forced": rec.get("forced"), "page3": rec.get("page3"),
                          "events": [e[1:] for e in ui_events(client, cur)][:24]}
    bad = [f"the alien client opened {opened} after its OK (want none)"] if opened else []
    bad += [f"no GeoscapeState opened after its OK (opened {pushed})"] if "GeoscapeState" not in pushed else []
    bad += [f"client battleEnd.chain={rec.get('chain')!r} (want [])"] if rec.get("chain") != [] else []
    cell(f"{row}-alien-windows", not bad, "; ".join(bad) or "no X-COM window on the alien client after its OK; chain []")


def earned_cell(host, client, squad, ev):
    """win-earned: the battle's medal, promotion and death are in both machines' worlds (squad: the dead one, the survivor)."""
    bad, got = [], {}
    for gc in (host, client):
        d, s = (BES.soldier_rec(gc, sid=sid) for sid in squad)
        medals = [c.get("type") for c in (s.get("diary") or {}).get("commendations") or []]
        got[gc.name] = {"rank": s.get("rankString"), "medals": medals, "dead": d.get("dead")}
        if got[gc.name] != {"rank": SERGEANT, "medals": [MEDAL_TYPE], "dead": True}:
            bad.append(f"{gc.name} {got[gc.name]} (want {SERGEANT}, [{MEDAL_TYPE}], the other soldier dead)")
    ev["earned"] = got
    cell("win-earned", not bad, "; ".join(bad) or f"both worlds hold soldier {squad[1]} as {SERGEANT} with {MEDAL_TYPE}, and {squad[0]} dead")


def window_text(gc):
    """The text of the top window's Text widgets."""
    return " ".join(w.get("text") or "" for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
                    if (w.get("type") or "").endswith("::Text") and w.get("text"))


def end_and_debrief(host, client):
    """host END TURN + the host's NextTurnState closed (unless the host already debriefs); then the host's DebriefingState."""
    if "DebriefingState" not in stack(host):
        host.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        BES.close_host_nextturn(host)
    return BES.wait_until(lambda: "DebriefingState" in stack(host), DEBRIEF_S)


def drain_host(host, timeout=DRAIN_S, interval=0.4):
    """The host's OK + follow-ups down to GeoscapeState, NEVER draining a CoopState 994: a 994 on top stops the
    drain. Other CoopStates -> coop_dialog_back, the debriefing / follow-ups -> dismiss_popup, BES.WAIT_TOPS left alone.
    A follow-up's list rows and a message window's text are read into its screen entry ("rows") first.
    Returns (reached, screens, stopped_on_994)."""
    screens, t0 = [], time.time()
    while time.time() - t0 < timeout:
        t = top(host) or ""
        if t == "GeoscapeState":
            return True, screens, False
        if any(n in t for n in BES.WAIT_TOPS):
            time.sleep(interval)
            continue
        if "CoopState" in t:
            d = host.cmd({"cmd": "coop_dialog_info"})
            if d.get("code") == 994:
                screens.append({"t": round(time.time() - t0, 2), "top": t, "code": 994, "title": d.get("title")})
                return False, screens, True
            r = host.cmd({"cmd": "coop_dialog_back"})
            screens.append({"t": round(time.time() - t0, 2), "top": t, "code": d.get("code"), "resp": r.get("ok")})
        else:
            ent = {"t": round(time.time() - t0, 2), "top": t}
            if t in BES.FOLLOWUPS:
                fu = host.cmd({"cmd": "followup_state"})
                ent["rows"] = fu.get("rows") if fu.get("isTop") and fu.get("state") == t else None
            elif t == "ErrorMessageState":
                ent["rows"] = window_text(host)
            r = host.cmd({"cmd": "dismiss_popup"})
            ent["resp"] = r.get("handled") or r.get("error")
            screens.append(ent)
        time.sleep(interval)
    return False, screens, False


def battle_end_cells(row, host, client, title, site_id, ev, windows, dead, survivor=None, soldiers0=None):
    """The debriefings and both returns, shared by win and loss. Cells: <row>-host, <row>-client, the client's return cell(s),
    <row>-no994, <row>-hostok, then windows_cells' two (windows, dead and survivor: what the host is to be shown)."""
    ok, secs = BES.wait_until(lambda: "DebriefingState" in stack(host), DEBRIEF_S)
    hdeb = host.cmd({"cmd": "debrief_state"})
    ev["hostDebrief"] = {k: hdeb.get(k) for k in ("shown", "onTop", "displayOnly", "title", "rating", "total")}
    hbad = [] if ok else [f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})"]
    hbad += [f"debrief_state.{k}={hdeb.get(k)!r} (want {w!r})" for k, w in (("title", title), ("displayOnly", False))
             if hdeb.get(k) != w]
    if row == "win":
        cell("win-host", not hbad, "; ".join(hbad) or f"host DebriefingState {secs} s, title {title!r}, displayOnly false")
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                         and d.get("displayOnly") is True)(client.cmd({"cmd": "debrief_state"})),
                                CLIENT_DEBRIEF_S)
    cdeb = client.cmd({"cmd": "debrief_state"})
    hv, cv = BES.debrief_view(hdeb), BES.debrief_view(cdeb)
    ev["clientDebrief"] = cv
    cbad = [] if cok else [f"no client display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(client)})"]
    cbad += [f"client {k}={cv.get(k)!r} != host {hv.get(k)!r}" for k in BES.DEBRIEF_FIELDS if cok and cv.get(k) != hv.get(k)]
    cell(f"{row}-client", not cbad, "; ".join(cbad) or f"client display-only debriefing {csecs} s, equal on DEBRIEF_FIELDS")
    # the client's OK first
    rejects0 = BES.log_count(host, REJECT_LINE)
    cur = log_mark(client)
    t_ok = time.time()
    pk = BES.press_ok(client)
    reached, screens = BES.drain(client, timeout=OK_S)
    gok, gsecs = BES.wait_until(lambda: BES.geo_clean(client), OK_S)
    g, c = geo_view(client), coop(client)
    hbases = geo_view(host)["realBases"]
    ev["clientReturn"] = {"ok": pk, "drain": screens, "geoS": round(time.time() - t_ok, 2), "stack": stack(client), "coop": c,
                          "geo": g, "hostBases": hbases}
    rbad = []
    if not pk.get("pressed") or (pk.get("resp") or {}).get("handled") != "DebriefingState":
        rbad.append(f"client OK {pk}")
    if not gok:
        rbad.append(f"client not geo_clean within {OK_S} s of its OK (stack {stack(client)})")
    if g["realBases"] != hbases:
        rbad.append(f"client real bases {g['realBases']} (want the host's {hbases})")
    if row == "win":
        abad = alien_bad(c)
        cell("win-alien", not abad, "; ".join(abad) or f"client plays the aliens, is a replica, shown {SHOWN_FUNDS}")
    else:
        rbad += alien_bad(c)
        cell("loss-alien", not rbad, "; ".join(rbad) or f"client geo_clean {gsecs} s after its OK; plays the aliens, is a "
             f"replica, shown {SHOWN_FUNDS}; real bases == the host's")
    # watch the host, never drain a 994
    watch, tw = [], time.time()
    while time.time() - t_ok < WATCH994_S:
        if top(host) == "CoopState":
            d = host.cmd({"cmd": "coop_dialog_info"})
            if d.get("code") == 994:
                watch.append({"t": round(time.time() - t_ok, 2), "code": 994, "title": d.get("title")})
                break
        time.sleep(0.1)
    rejects = BES.log_count(host, REJECT_LINE) - rejects0
    ev["hostWatch"] = {"seen": watch, "rejectLines": rejects, "watchedS": round(time.time() - tw, 2)}
    nbad = [f"host CoopState 994 {watch[0]['title']!r} {watch[0]['t']} s after the client's OK"] if watch else []
    nbad += [f"{rejects} new host log line(s) '{REJECT_LINE}'"] if rejects else []
    cell(f"{row}-no994", not nbad, "; ".join(nbad) or f"no CoopState 994 on the host within {WATCH994_S} s of the client's "
         f"OK, 0 '{REJECT_LINE}' lines")
    # the host's OK
    hk = BES.press_ok(host)
    hreached, hscreens, on994 = drain_host(host)
    gok, gsecs = BES.wait_until(lambda: BES.geo_clean(host), DRAIN_S) if hreached else (False, 0)
    hg = geo_view(host) if gok else {}
    ev["hostOk"] = {"ok": hk, "drain": hscreens, "stack": stack(host), "siteIds": hg.get("siteIds")}
    kbad = []
    if on994:
        kbad.append("a CoopState 994 sits over the host's debriefing (never drained)")
    elif not gok:
        kbad.append(f"host not geo_clean within {DRAIN_S} s of its OK (stack {stack(host)}, screens {hscreens})")
    if not any(s.get("resp") == "DebriefingState" for s in hscreens) and (hk.get("resp") or {}).get("handled") != "DebriefingState":
        kbad.append(f"the host's debriefing OK was never handled (press {hk}, screens {hscreens})")
    if gok and site_id in (hg.get("siteIds") or []):
        kbad.append(f"site {site_id} still in the host's missionSites {hg.get('siteIds')}")
    if row == "loss":
        sol = host_soldiers(host) if gok else None
        ev["soldiers"] = [soldiers0, sol and len(sol)]
        if sol is None or soldiers0 is None or len(sol) != soldiers0 - SQUAD:
            hbad.append(f"host soldiers {soldiers0} -> {sol and len(sol)} (want down by {SQUAD})")
        cell("loss-host", not hbad, "; ".join(hbad) or f"host DebriefingState, title {title!r}; soldiers {soldiers0} "
             f"-> {soldiers0 - SQUAD}")
    cell(f"{row}-hostok", not kbad, "; ".join(kbad) or f"host geo_clean {gsecs} s after its OK; site {site_id} gone")
    if row == "win":
        same, secs, d = checksums_equal(host, client, ADOPT_S)
        ev["checksum"] = {"equal": same, "s": secs, "diff": d}
        if not same:
            rbad.append(f"world checksums differ {ADOPT_S} s after the host's OK (host, client): {d}")
        cell("win-return", not rbad, "; ".join(rbad) or f"client geo_clean {gsecs} s after its OK holding the host's bases; "
             f"world checksums equal {secs} s after the host's OK")
    windows_cells(row, host, client, cur, hscreens, windows, dead, survivor, ev)


def run(host, client):
    ctx = {"blocked": None}
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="client")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    bases0 = geo_view(client)["realBases"]
    geo.slow_clock(host, client)
    print(f"[bring-up] gamemode {gm}; client real bases {bases0}", flush=True)

    # ===== entry =====
    names = ["entry-gamemode", "entry-reached", "entry-seats", "entry-role", "entry-walk", "entry-common"]
    crash0, ev = crash_set(), {"clientBases": bases0}
    try:
        squad_names = stage_windows_globe(host, client, ev)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"stage_windows_globe: {e}", host, client)
    site1 = to_battle(host, client, 0.35, SEED_WIN, ev, boot=True)
    ch, cc = coop(host), coop(client)
    hcen, ccen = census(host), census(client)
    ev.update(coopAtEntry={"host": ch, "client": cc}, censusHost=hcen, censusClient=ccen, stacksAtEntry=[stack(host), stack(client)])
    cell("entry-gamemode", ch.get("gamemode") == 2 and cc.get("gamemode") == 2,
         f"get_coop.gamemode host {ch.get('gamemode')} client {cc.get('gamemode')} (want 2 on both)")
    sp_ok, sp_detail = spine(host, client, ev)
    bh, bc = battle_state(host), battle_state(client)
    turn, fp = [bh.get("turn"), bc.get("turn")], [bh.get("mapFingerprint"), bc.get("mapFingerprint")]
    ev.update(turn=turn, mapFingerprint=fp)
    ebad = [] if sp_ok else [sp_detail]
    ebad += [f"turn {turn} (want [1, 1])"] if turn != [1, 1] else []
    ebad += ([f"mapFingerprint {fp} (want both {MAP_FP_WIN!r}, SEED_WIN {SEED_WIN})"]
             if fp != [MAP_FP_WIN, MAP_FP_WIN] else [])
    cell("entry-reached", not ebad, "; ".join(ebad) or f"turn 1 on both, mapFingerprint {MAP_FP_WIN!r} on both")
    sbad = []
    for nm, cen in (("host", hcen), ("client", ccen)):
        live = [u for u in cen if not u.get("isOut")]
        f0 = [u for u in live if u.get("faction") == 0]
        f1 = [u for u in cen if u.get("faction") == 1]
        if not f0 or not f1:
            sbad.append(f"{nm}: faction 0 units {len(f0)}, faction 1 units {len(f1)} (want both > 0)")
        sbad += [f"{nm}: unit {u['id']} faction 0 seat {u.get('coop')}" for u in f0 if u.get("coop") != 0]
        sbad += [f"{nm}: unit {u['id']} faction 1 seat {u.get('coop')} hasAI {u.get('hasAI')}" for u in f1
                 if u.get("coop") != 1 or u.get("hasAI") is not False]
        sbad += [f"{nm}: unit {u['id']} faction {u.get('faction')}" for u in cen if u.get("faction") not in (0, 1)]
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop")) for u in cen)
    if key(hcen) != key(ccen):
        sbad.append(f"census (id, faction, seat) host {key(hcen)} != client {key(ccen)}")
    cell("entry-seats", not sbad, "; ".join(sbad) or f"entry census equal on both: faction 0 seat 0, faction 1 seat 1 without AI "
         f"({len(hcen)} units)")
    rbad = [f"client playsAliens {cc.get('playsAliens')!r} (want true)"] if cc.get("playsAliens") is not True else []
    rbad += [f"host playsAliens {ch.get('playsAliens')!r} (want false)"] if ch.get("playsAliens") is not False else []
    rbad += [f"{nm} oneWorld {x.get('oneWorld')!r} (want true)" for nm, x in (("host", ch), ("client", cc))
             if x.get("oneWorld") is not True]
    cell("entry-role", not rbad, "; ".join(rbad) or "playsAliens client true, host false, one world on both at the battle entry")
    in_battle = None
    if not ebad:
        try:
            host.cmd({"cmd": "battle_action", "action": "end_turn_button"})
            RSB.drive_side_change(host, client, 1, timeout=STEP_S)
            ctx0 = event_state(host).get("closedContexts") or []
            prev = session.walk_action_id(host)
            ev["walk"] = {k: v for k, v in session.send_walk(client, A_ID, A_DEST).items() if k in ("ok", "error", "iseq")}
            session.wait_walk_settled(host, client, prev, timeout=STEP_S)
            seen = {c.get("actionId") for c in ctx0}
            new = [c for c in (event_state(host).get("closedContexts") or []) if c.get("actionId") not in seen]
            apos = [session.pos_of(session.unit_of(host, A_ID)), session.pos_of(session.unit_of(client, A_ID))]
            in_battle = hash_ok(host, client)
            client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
            RSB.drive_side_change(host, client, 0, want_turn_min=2, timeout=STEP_S)
            ts = [(battle_state(gc).get("turn"), battle_state(gc).get("side")) for gc in (host, client)]
            ev.update(newContexts=new, Apos=apos, turnSide=ts)
            wbad = []
            if [(c.get("origin"), c.get("kind"), c.get("actorId")) for c in new] != [("intent", "walk", A_ID)]:
                wbad.append(f"new host contexts {new} (want exactly one {{intent, walk, {A_ID}}})")
            if apos != [tuple(A_DEST), tuple(A_DEST)]:
                wbad.append(f"A {A_ID} at host/client {apos} (want {A_DEST} on both)")
            if ts != [(2, 0), (2, 0)]:
                wbad.append(f"(turn, side) host/client {ts} (want (2, 0) on both)")
            cell("entry-walk", not wbad, "; ".join(wbad) or f"one {{intent, walk, {A_ID}}} context; A on {A_DEST} on both; side 0 "
                 f"turn 2 on both")
        except Exception as e:  # noqa: BLE001
            cell("entry-walk", False, f"{type(e).__name__}: {str(e)[:400]}")
            in_battle = hash_ok(host, client)
    else:
        block(["entry-walk"], "the entry spine did not reach turn 1 (entry-reached)")
        ctx["blocked"] = "the battle entry stopped at the spine (entry-reached)"
        in_battle = (False, "turn 1 never reached")
    common("entry", host, client, crash0, in_battle, ctx)
    evidence("entry", ev)
    row_verdict("entry", names)
    squad = ev.get("squad")

    # ===== win =====
    names = ["win-host", "win-client", "win-return", "win-alien", "win-no994", "win-hostok", "win-xcom-windows",
             "win-alien-windows", "win-earned", "win-common"]
    if ctx["blocked"]:
        block(names, ctx["blocked"])
    else:
        crash0, ev = crash_set(), {}
        try:
            stage_windows_battle(host, client, squad, ev)
        except Blocked as e:
            ctx["blocked"] = str(e)
            block(names, str(e))
        else:
            kill_all(host, client, 1, ev, "kills")
            in_battle = hash_ok(host, client) if top(host) == "BattlescapeState" else (False, f"host top {top(host)}")
            end_and_debrief(host, client)
            battle_end_cells("win", host, client, TITLE_WIN, site1, ev, WIN_WINDOWS, squad_names[:1], squad_names[1])
            earned_cell(host, client, squad, ev)
            common("win", host, client, crash0, in_battle, ctx)
        evidence("win", ev)
    row_verdict("win", names)

    # ===== days =====
    names = ["days-frozen", "days-common"]
    clean = [BES.geo_clean(host), BES.geo_clean(client)]
    if ctx["blocked"] or clean != [True, True]:
        ctx["blocked"] = ctx["blocked"] or f"not both on a clean geoscape after win (host/client {clean}: {stack(host)} / {stack(client)})"
        block(names, ctx["blocked"])
    else:
        crash0 = crash_set()
        d0 = host.ok({"cmd": "research_probe", "names": [], "tail": 0}).get("daysPassed")
        r = geo.skip_ingame_time(host, client, minutes=4320, speed_idx=5, real_timeout=60)
        d1 = host.ok({"cmd": "research_probe", "names": [], "tail": 0}).get("daysPassed")
        g, c, hg = geo_view(client), coop(client), geo_view(host)
        clean = [BES.geo_clean(host), BES.geo_clean(client)]
        ev = {"days": [d0, d1], "skip": {k: r.get(k) for k in ("game_minutes", "timed_out", "dismissed")}, "client": g, "coop": c,
              "host": hg}
        fbad = [f"client playsAliens {c.get('playsAliens')!r} (want true)"] if c.get("playsAliens") is not True else []
        fbad += [f"client fundsShown {c.get('fundsShown')!r} (want {SHOWN_FUNDS})"] if c.get("fundsShown") != SHOWN_FUNDS else []
        fbad += [f"client UFOs {g['ufoUnique']} != host UFOs {hg['ufoUnique']}"] if g["ufoUnique"] != hg["ufoUnique"] else []
        fbad += [f"client mission sites {g['siteIds']} != host sites {hg['siteIds']}"] if g["siteIds"] != hg["siteIds"] else []
        fbad += [f"host daysPassed {d0} -> {d1} (want >= +3)"] if not (isinstance(d0, int) and isinstance(d1, int) and d1 - d0 >= 3) else []
        fbad += [f"geo_clean host/client {clean} (stacks {stack(host)} / {stack(client)})"] if clean != [True, True] else []
        cell("days-frozen", not fbad, "; ".join(fbad) or f"client plays the aliens, shown {SHOWN_FUNDS}, holds the host's UFOs / sites; host "
             f"days {d0} -> {d1}; both on a clean geoscape")
        common("days", host, client, crash0, None, ctx)
        evidence("days", ev)
        if clean != [True, True]:
            ctx["blocked"] = f"not both on a clean geoscape after days ({stack(host)} / {stack(client)})"
    row_verdict("days", names)

    # ===== loss =====
    names = ["loss-host", "loss-client", "loss-no994", "loss-alien", "loss-hostok", "loss-xcom-windows",
             "loss-alien-windows", "loss-common"]
    if ctx["blocked"]:
        block(names, ctx["blocked"])
    else:
        crash0, ev = crash_set(), {}
        try:
            soldiers0 = len(host_soldiers(host))
            site2 = to_battle(host, client, -0.35, SEED_LOSS, ev, boot=False)
            dead2 = [BES.soldier_rec(host, sid=s).get("name") for s in ev["squad"]]
            sp_ok, sp_detail = spine(host, client, ev)
            bh, bc = battle_state(host), battle_state(client)
            ev.update(turn=[bh.get("turn"), bc.get("turn")], mapFingerprint=[bh.get("mapFingerprint"), bc.get("mapFingerprint")],
                      mapFpPin=MAP_FP_LOSS)
            if not sp_ok or ev["turn"] != [1, 1]:
                raise Blocked(f"loss entry: {sp_detail}; turn {ev['turn']}")
            in_battle = hash_ok(host, client)
            kill_all(host, client, 0, ev, "kills")
            end_and_debrief(host, client)
            battle_end_cells("loss", host, client, TITLE_LOSS, site2, ev, LOSS_WINDOWS, dead2, soldiers0=soldiers0)
            common("loss", host, client, crash0, in_battle, ctx)
        except Blocked as e:
            block([n for n in names if n not in {x[0] for x in RESULTS}], str(e))
        evidence("loss", ev)
    row_verdict("loss", names)


def main():
    host = GameClient("host", None, make_user_dir("campaign_battle_gm2_host", mods=(MEDAL_MOD,)))
    client = GameClient("client", None, make_user_dir("campaign_battle_gm2_client", mods=(MEDAL_MOD,)))
    all_cells = ["entry-gamemode", "entry-reached", "entry-seats", "entry-role", "entry-walk", "entry-common",
                 "win-host", "win-client", "win-return", "win-alien", "win-no994", "win-hostok", "win-xcom-windows",
                 "win-alien-windows", "win-earned", "win-common",
                 "days-frozen", "days-common",
                 "loss-host", "loss-client", "loss-no994", "loss-alien", "loss-hostok", "loss-xcom-windows",
                 "loss-alien-windows", "loss-common"]
    t0 = time.time()
    try:
        run(host, client)
    except FixtureMiss as e:
        block([n for n in all_cells if n not in {x[0] for x in RESULTS}], f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block([n for n in all_cells if n not in {x[0] for x in RESULTS}], f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        host.shutdown(); client.shutdown()
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== test_campaign_battle_gm2: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(all_cells) else 2)


if __name__ == "__main__":
    main()
