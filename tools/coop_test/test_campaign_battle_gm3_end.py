"""test_campaign_battle_gm3_end.py: a gm3 PvP campaign battle's end (host = the aliens, client = X-COM). In ONE
gm3 campaign on the host's one world a won, an aborted and a lost battle each end with both debriefings; the world
carries the battle's results (missions, deaths, the craft's fate) on both machines, the X-COM player's page 3 is live
and the alien host's hidden, the alien host goes back to its globe with none of X-COM's after-battle screens, and the
battle's mission site is gone from both globes.

The pinned values below (SEED, the debriefing titles in TITLE, the row points) were each measured on two boots. The
host makes the battle map, so SEED is set on the host too (the map's fingerprint is EVIDENCE).

The boot: gm3, lobby key 48013, user dirs campaign_battle_gm3_end_host / campaign_battle_gm3_end_client. Bring-up:
PF.start_pvp_campaign(alien_player="host"); HOST0 / CLIENT0; geo.slow_clock. gamemode 3 on both,
coop_sides.playsAliens host true / client false and coop_sides.oneWorld true on both are bring-up preconditions. A
bring-up, staging, entry or row-action miss is a setup failure: ONE "CAPTURE boot:" line (both stacks, battle_state
phase / side / turn, coop_dialog_info, get_coop, coop_sides, the last 40 engine log lines) and every remaining cell
FAILs "boot".
Each row stages: the squad SQ (the two lowest-id client soldiers in its base with recovery 0, re-seated each row), then
PF.stage_landing_host at X + the row's point (X = the client's XcomBase): the host's mission site and the client's copy
of it, the host's craft_force of the Skyranger, the landing prompt on the client; then both set_seed SEED and
confirm_landing, both inBattle, session.briefings_to_battlescape, the hash.
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row; every row runs after a failure unless its
precondition was never reached, then each of its cells FAILs "blocked: <why>"):
  win, X-COM wins (host kill_unit_real every live alien; client END TURN; the host's DebriefingState):
     win-host, win-client, win-page3, win-return, win-alien, win-site, win-common.
  abort (client ABORT, its AbortMissionState OK, no vote, the alien host is told; the host's DebriefingState):
     abort-host, abort-client, abort-alien, abort-site, abort-return, abort-common.
  loss, X-COM loses (client END TURN; host kill_unit_real every live X-COM unit; host END TURN if needed; the host's
     DebriefingState): loss-host, loss-client, loss-alien, loss-site, loss-return, loss-common.
  <row>-host: host DebriefingState <= 60 s, the row's title, displayOnly false; on page 3 Sell and Transfer hidden.
  <row>-client: the client's display-only DebriefingState <= 20 s; BES.debrief_view equal on BES.DEBRIEF_FIELDS.
  win-page3: the client's battleEnd.worldAdopted 1 <= 30 s; on page 3 the client's Sell shown.
  <row>-return: the client's OK first -> geo_clean <= 10 s; between its OK and its globe at most one CoopState push,
     and only the campaign-return dialog (code 74; allowed, never required). win: battleEnd.worldAdopted 1 and
     shared_checksum equal on both <= 20 s once both are back on the globe after both OKs, every SQ soldier in its base
     with missions + 1, the Skyranger returning or at base, coop_sides.playsAliens false on the client. abort: every SQ
     soldier in its base, the Skyranger returning or at base. loss: every SQ soldier dead, the Skyranger gone, the
     host's records for the SQ ids == the client's.
  <row>-alien: the host's OK -> top GeoscapeState <= 60 s; coop_sides.playsAliens true; pvp_funds_shown.fundsShown
     FUNDS_SHOWN; the host's bases (name, coopBaseId) == the client's; no push of CommendationLateState,
     CommendationState, PromotionsState, CannotReequipState, ManageAlienContainmentState, ErrorMessageState or SellState
     on the host since its OK.
  <row>-site: the site gone from the host's globe and the client's copy (same id) from the client's <= 10 s.
  <row>-common: event_state.desyncSeen false on both, 0 new crash files in the row, assert_hash_clean(full=True) EQUAL
     before the row's action.
"Returning" = status STR_OUT with the craft's own base as its destination (TestServer destKind "base"; the engine has no
STR_RETURNING status); "at base" = STR_READY, STR_REFUELLING, STR_REARMING or STR_REPAIRS.
A failure looks like this: win-client, win-site and win-common PASS; win-host FAILs (the alien host's Sell shown),
win-page3 FAILs (the client's Sell hidden) and win-alien FAILs (X-COM's after-battle screens pushed on the alien host).

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_battle_gm3_end.py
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
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_shared_page3 as P3  # noqa: E402

# ----- pinned values, each measured on two boots -----
KEY = "48013"
SEED = 1                                     # set on the X-COM CLIENT right before each confirm_landing
TITLE = {"win": "Aliens defeated", "abort": "Terror continues", "loss": "Craft is lost"}   # TITLE_WIN / TITLE_ABORT / TITLE_LOSS
POINT = {"win": (0.35, 0.10), "abort": (-0.35, 0.10), "loss": (0.10, 0.35)}     # the row's site: X + point
SQUAD = 2
AT_BASE = ("STR_READY", "STR_REFUELLING", "STR_REARMING", "STR_REPAIRS")        # the statuses of a craft at its base
REC4 = ("where", "baseIndex", "name", "dead")                                   # soldier_record fields, host vs client
FUNDS_SHOWN = 1000                                                              # the alien player's shown funds
RETURN_CODE = 74                                                                # the client's campaign-return dialog
XCOM_SCREENS = ("CommendationLateState", "CommendationState", "PromotionsState", "CannotReequipState",
                "ManageAlienContainmentState", "ErrorMessageState", "SellState")
# ----- bounds -----
BOTH_IN_S = 60
ABORT_S = 30
DEBRIEF_S = 60
CLIENT_DEBRIEF_S = 20
ADOPT_S = 30
OK_S = 10
HOST_OK_S = 60
STEADY_S = 1.0
CHECKSUM_S = 20
SITE_S = 10
STEP_S = 60
ROWS = {"win": ["win-host", "win-client", "win-page3", "win-return", "win-alien", "win-site", "win-common"],
        "abort": ["abort-host", "abort-client", "abort-alien", "abort-site", "abort-return", "abort-common"],
        "loss": ["loss-host", "loss-client", "loss-alien", "loss-site", "loss-return", "loss-common"]}
ALL_CELLS = ROWS["win"] + ROWS["abort"] + ROWS["loss"]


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


def world_bases(g):
    """The one world's bases as this machine lists them: (name, coopBaseId), without the other player's icons."""
    return sorted((b.get("name"), b.get("coopBaseId")) for b in g.get("bases", []) if not b.get("coopIcon"))


def deb(gc):
    return gc.cmd({"cmd": "debrief_state"})


def page3(gc):
    d = deb(gc)
    return {k: d.get(k) for k in ("page", "onTop", "sellVisible", "transferVisible")}


def sky_of(gc, sky0):
    """The X-COM Skyranger (CLIENT0's type / id, coop false) in this machine's real bases: {status, destKind} or None."""
    for b in gc.ok({"cmd": "geo_state"}).get("bases", []):
        if b.get("coopBase") or b.get("coopIcon"):
            continue
        for c in b.get("crafts", []):
            if c.get("type") == sky0["type"] and c.get("id") == sky0["id"] and not c.get("coop"):
                return {"base": b.get("name"), "status": c.get("status"), "destKind": c.get("destKind")}
    return None


def returning_or_at_base(sk):
    return bool(sk) and ((sk.get("status") == "STR_OUT" and sk.get("destKind") == "base") or sk.get("status") in AT_BASE)


def srec(gc, sid):
    return BES.soldier_rec(gc, sid=sid)


def rec4(gc, sid):
    recs, _meta = BES.soldier_recs(gc, sid=sid)
    return [{k: r.get(k) for k in REC4} for r in recs]


def probe(gc):
    r = gc.cmd({"cmd": "research_probe", "names": [], "tail": 0})
    return {k: r.get(k) for k in ("ids", "daysPassed", "monthsPassed")}


def has_site(gc, site_id=None, point=None):
    """A site with `site_id` and coop false, or a coop-flagged site within 0.01 of `point`."""
    for m in gc.ok({"cmd": "geo_state"}).get("missionSites", []):
        if site_id is not None and not m.get("coop") and m.get("id") == site_id:
            return True
        if point is not None and m.get("coop") and abs(m.get("lon", 9.0) - point[0]) < 0.01 \
                and abs(m.get("lat", 9.0) - point[1]) < 0.01:
            return True
    return False


def checksum(gc):
    r = gc.cmd({"cmd": "shared_checksum"})
    return {k: v for k, v in r.items() if k.startswith("chk")}


def log_mark(gc):
    try:
        return os.path.getsize(os.path.join(gc.user_dir, "openxcom.log"))
    except OSError:
        return 0


def ui_events(gc, cur):
    """The [coop-ui] push / pop events and co-op dialog opens in this machine's log after cur, in order: (op, type,
    depth) with op push / pop, or ("open", code, None)."""
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(cur)
            lines = f.read().splitlines()
    except OSError:
        return []
    out = []
    for ln in lines:
        i = ln.find("[coop-ui] ")
        if i >= 0:
            rest = ln[i + len("[coop-ui] "):]
            op = "push" if rest.startswith("push ") else "pop" if rest.startswith("pop ") else None
            j = rest.rfind(" depth=")
            if op and j > 0:
                body = rest[len(op) + 1:j].strip()
                out.append((op, body.split("::")[-1], rest[j + len(" depth="):].strip()))
            continue
        i = ln.find("[coop-dialog] open code=")
        if i >= 0:
            code = ln[i + len("[coop-dialog] open code="):].split()[0]
            out.append(("open", int(code) if code.lstrip("-").isdigit() else code, None))
    return out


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
    """Spawn, the gm3 campaign (the HOST on the Alien team), HOST0 / CLIENT0, geo.slow_clock."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    ch, cc = coop(host), coop(client)
    sh, sc = side_flags(host), side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    rp = probe(host)
    host0 = {"sides": sh, "funds": hg.get("funds"), "bases": world_bases(hg), "ids": rp.get("ids"),
             "daysPassed": rp.get("daysPassed"), "monthsPassed": rp.get("monthsPassed")}
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    client0 = {"sides": sc, "funds": cg.get("funds"), "bases": world_bases(cg),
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


def stage_row(row, host, client, xb, client0, ev):
    """Stages the row: SQ, then PF.stage_landing_host (the host's site, the client's copy, the host's craft_force, the
    landing prompt), set_seed + confirm, both inBattle, the spine. Returns (site_id, point, sq, missions0). A miss =
    setup failure."""
    geo.slow_clock(host, client)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    recs = {sid: srec(client, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        seen = {s: (recs[s].get("where"), recs[s].get("recovery")) for s in sids}
        capture_boot(f"{row}: fewer than {SQUAD} client soldiers in base with recovery 0: {seen}", host, client)
    pre = {sid: srec(client, sid) for sid in sq}
    missions0 = {sid: pre[sid].get("missions") for sid in sq}
    ev.update(SQ=sq, missions0=missions0, clientIdsBefore=probe(client).get("ids"),
              sqBefore={sid: {k: pre[sid].get(k) for k in ("coop", "owner", "missions")} for sid in sq})
    dx, dy = POINT[row]
    point = [xb["lon"] + dx, xb["lat"] + dy]
    t1 = time.time()
    try:
        st = PF.stage_landing_host(host, client, xb, POINT[row], squad=sq)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"{row}: PF.stage_landing_host: {str(e)[:400]}", host, client)
    ev.update(point=point, siteHost=st["site_id"], promptS=round(time.time() - t1, 2), hostStackAtPrompt=stack(host))
    host.ok({"cmd": "set_seed", "seed": SEED})   # the host makes the battle
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED}), client.cmd({"cmd": "confirm_landing"})
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"{row}: client set_seed {sd} / confirm_landing {cl}", host, client)
    ok, secs = BES.wait_until(lambda: bool(battle_state(host).get("inBattle")) and bool(battle_state(client).get("inBattle")),
                              BOTH_IN_S)
    ev["bothInS"] = secs
    if not ok:
        capture_boot(f"{row}: not both inBattle within {BOTH_IN_S} s of the client's confirm_landing", host, client)
    try:
        session.briefings_to_battlescape(host, client)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"{row}: session.briefings_to_battlescape: {str(e)[:300]}", host, client)
    bh, bc = battle_state(host), battle_state(client)
    ev.update(turn=[bh.get("turn"), bc.get("turn")], mapFingerprint=[bh.get("mapFingerprint"), bc.get("mapFingerprint")])
    return st["site_id"], point, sq, missions0


def act(row, host, client, ev):
    """The row's end: win (every live alien killed), abort (the client's ABORT and the alien host's YES), loss (every
    live X-COM unit killed). A step miss = setup failure."""
    a = {}
    ev["action"] = a
    if row == "win":
        G2F.kill_all(host, client, 1, a, "kills")
        if "DebriefingState" not in stack(host):
            a["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
            a["closeNext"] = BES.close_host_nextturn(host)
    elif row == "abort":
        a["abort"] = client.cmd({"cmd": "battle_action", "action": "abort"})
        ok, secs = BES.wait_until(lambda: (stack(client) or [None])[-1] == "AbortMissionState", ABORT_S)
        a["abortStateS"] = secs
        if not ok:
            capture_boot(f"abort: no client AbortMissionState within {ABORT_S} s (stack {stack(client)})", host, client)
        d = client.cmd({"cmd": "dismiss_popup"})
        a["dismiss"] = d.get("handled")
        if d.get("handled") != "AbortMissionState":
            capture_boot(f"abort: client dismiss_popup {d} (want handled AbortMissionState)", host, client)
        try:
            a["retreat"] = session.pvp_retreat(host, host)
        except Exception as e:  # noqa: BLE001
            capture_boot(f"abort: session.pvp_retreat(host, host): {str(e)[:300]}", host, client)
    else:
        a["endTurn"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        try:
            RSB.drive_side_change(host, client, 1, timeout=STEP_S)
        except Exception as e:  # noqa: BLE001
            capture_boot(f"loss: drive_side_change to side 1: {str(e)[:300]}", host, client)
        G2F.kill_all(host, client, 0, a, "kills")
        if "DebriefingState" not in stack(host):
            a["hostEndTurn"] = host.cmd({"cmd": "battle_action", "action": "end_turn_button"})
            a["closeNext"] = BES.close_host_nextturn(host)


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


def client_back(client, timeout=OK_S, interval=0.25):
    """After the client's OK: down to a clean GeoscapeState. The campaign-return dialog (CoopState RETURN_CODE) is left
    to close itself; any other CoopState -> coop_dialog_back; BES.WAIT_TOPS and LoadGameState left alone; any other
    screen -> dismiss_popup. Returns the steps."""
    steps, t0 = [], time.time()
    while time.time() - t0 < timeout:
        st = stack(client)
        t = st[-1] if st else ""
        if BES.geo_clean(client):
            return steps
        if t == "CoopState":
            code = client.cmd({"cmd": "coop_dialog_info"}).get("code")
            if code != RETURN_CODE:
                r = client.cmd({"cmd": "coop_dialog_back"})
                steps.append({"t": round(time.time() - t0, 2), "top": t, "code": code, "resp": r.get("ok")})
            elif not any(s.get("code") == code for s in steps):
                steps.append({"t": round(time.time() - t0, 2), "top": t, "code": code, "resp": "left to close"})
        elif t and t != "GeoscapeState" and t != "LoadGameState" and not any(n in t for n in BES.WAIT_TOPS):
            r = client.cmd({"cmd": "dismiss_popup"})
            steps.append({"t": round(time.time() - t0, 2), "top": t, "resp": r.get("handled") or r.get("error")})
        time.sleep(interval)
    return steps


def return_rule_bad(events):
    """The client's return after its OK: at most one CoopState push, and every co-op dialog opened is RETURN_CODE."""
    pushes = [e for e in events if e[0] == "push" and e[1] == "CoopState"]
    opens = [e[1] for e in events if e[0] == "open"]
    bad = [f"{len(pushes)} CoopState pushes after the OK (want at most one)"] if len(pushes) > 1 else []
    bad += [f"co-op dialog(s) {opens} opened after the OK (want only {RETURN_CODE})"] if any(c != RETURN_CODE for c in opens) else []
    return bad


def host_back(host, cur, timeout=HOST_OK_S):
    """After the host's OK: nothing dismissed until its globe is on top STEADY_S or one of XCOM_SCREENS is pushed.
    Returns (on_globe, seconds, pushed)."""
    t0, since = time.time(), None
    while time.time() - t0 < timeout:
        if [e for e in ui_events(host, cur) if e[0] == "push" and e[1] in XCOM_SCREENS]:
            break
        if (stack(host) or [None])[-1] == "GeoscapeState":
            since = since or time.time()
            if time.time() - since >= STEADY_S:
                break
        else:
            since = None
        time.sleep(0.1)
    pushed = [e[1] for e in ui_events(host, cur) if e[0] == "push" and e[1] in XCOM_SCREENS]
    return (stack(host) or [None])[-1] == "GeoscapeState" and not pushed, round(time.time() - t0, 2), pushed


def return_bad(row, gok, csq, csky, csides, sq, missions0, events):
    """<row>-return's checks on the client after its OK (adoption, checksum and the loss host-record check are added
    after the host's OK)."""
    bad = [] if gok else [f"client not on a clean GeoscapeState {OK_S} s after its OK"]
    bad += return_rule_bad(events)
    for sid in sq:
        r = csq[sid]
        if row == "loss":
            if r.get("where") != "dead":
                bad.append(f"SQ {sid}: where {r.get('where')!r} (want 'dead')")
            continue
        want_m = missions0[sid] + 1 if isinstance(missions0[sid], int) else None
        if r.get("where") != "base" or (row == "win" and r.get("missions") != want_m):
            bad.append(f"SQ {sid}: where {r.get('where')!r} missions {r.get('missions')!r} (want 'base'"
                       + (f", missions {want_m}" if row == "win" else "") + ")")
    if row == "loss":
        if csky is not None:
            bad.append(f"client Skyranger still in its base: {csky} (want gone)")
    elif not returning_or_at_base(csky):
        bad.append(f"client Skyranger {csky} (want returning: STR_OUT to its own base, or at base {list(AT_BASE)})")
    if row == "win" and csides.get("playsAliens") is not False:
        bad.append(f"client coop_sides.playsAliens {csides.get('playsAliens')!r} (want false)")
    return bad


def end_row(row, host, client, site_id, point, sq, missions0, host0, client0, ctx, ev):
    """Both debriefings, page 3, the client's OK, the host's OK, the site; the row's cells (not -common)."""
    names = [n for n in ROWS[row] if not n.endswith("-common")]
    title, sky0 = TITLE[row], client0["sky"]
    ok, secs = BES.wait_until(lambda: "DebriefingState" in stack(host), DEBRIEF_S)
    hdeb = deb(host)
    ev["hostDebrief"] = {k: v for k, v in hdeb.items() if k != "widgets"}
    if not ok:
        cell(f"{row}-host", False, f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
        ctx["blocked"] = f"the host's debriefing never opened ({row}-host)"
        block(names, ctx["blocked"])
        return
    hflip = P3.to_page2(host)
    hp3 = page3(host)
    ev["hostPage3"] = dict(hp3, flipped=hflip)
    hbad = [f"debrief_state.{k}={hdeb.get(k)!r} (want {w!r})" for k, w in (("title", title), ("displayOnly", False))
            if hdeb.get(k) != w]
    hbad += [f"page 3 not reached (page {hp3.get('page')}, onTop {hp3.get('onTop')})"] if hp3.get("page") != 2 else []
    hbad += [f"page 3 {k} {hp3.get(k)!r} (want false: the alien host never works the X-COM base's page 3)"
             for k in ("sellVisible", "transferVisible") if hp3.get(k) is not False]
    cell(f"{row}-host", not hbad, "; ".join(hbad) or f"host DebriefingState {secs} s, title {title!r}, displayOnly false; page 3 "
         f"Sell and Transfer hidden")
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                         and d.get("displayOnly") is True)(deb(client)), CLIENT_DEBRIEF_S)
    cdeb = deb(client)
    hv, cv = BES.debrief_view(hdeb), BES.debrief_view(cdeb)
    ev["clientDebrief"] = {k: v for k, v in cdeb.items() if k != "widgets"}
    cbad = [] if cok else [f"no client display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(client)})"]
    cbad += [f"client {k}={cv.get(k)!r} != host {hv.get(k)!r}" for k in BES.DEBRIEF_FIELDS if cok and cv.get(k) != hv.get(k)]
    cell(f"{row}-client", not cbad, "; ".join(cbad) or f"client display-only debriefing {csecs} s, equal on DEBRIEF_FIELDS")
    if row == "win":
        aok, asecs = BES.wait_until(lambda: (BES.record(client).get("worldAdopted") or 0) >= 1, ADOPT_S)
        cflip = P3.to_page2(client)
        cp3 = page3(client)
        ev["clientPage3"] = dict(cp3, flipped=cflip, worldAdopted=BES.record(client).get("worldAdopted"), adoptS=asecs)
        pbad = [] if aok else [f"client battleEnd.worldAdopted {BES.record(client).get('worldAdopted')!r} after {ADOPT_S} s "
                               f"(want 1)"]
        pbad += [f"client page 3 not reached (page {cp3.get('page')})"] if cp3.get("page") != 2 else []
        if cp3.get("sellVisible") is not True:
            pbad.append(f"client page 3 sellVisible {cp3.get('sellVisible')!r} (want true)")
        cell("win-page3", not pbad, "; ".join(pbad) or f"client worldAdopted 1 ({asecs} s); page 3 Sell shown")
    # the client's OK first
    cur_c = log_mark(client)
    t_ok = time.time()
    pk = BES.press_ok(client)
    csteps = client_back(client)
    gok, _gs = BES.wait_until(lambda: BES.geo_clean(client), max(0.0, OK_S - (time.time() - t_ok)))
    cev = ui_events(client, cur_c)
    crec, csky, csides = BES.record(client), sky_of(client, sky0), side_flags(client)
    csq = {sid: srec(client, sid) for sid in sq}
    cg = client.ok({"cmd": "geo_state"})
    ev["clientOk"] = {"press": pk, "steps": csteps, "geoClean": gok, "geoS": round(time.time() - t_ok, 2), "stack": stack(client),
                      "events": cev[:16], "debriefOkBranch": crec.get("debriefOkBranch"), "chain": crec.get("chain"),
                      "worldAdopted": crec.get("worldAdopted"), "sky": csky, "sides": csides,
                      "sq": {sid: {k: csq[sid].get(k) for k in ("where", "coop", "owner", "missions", "dead")} for sid in sq},
                      "ids": probe(client).get("ids"), "time": cg.get("time"), "battleEnd": crec}
    rbad = return_bad(row, gok, csq, csky, csides, sq, missions0, cev)
    # then the host's OK: nothing dismissed until its globe is steady or an X-COM screen is pushed
    cur_h = log_mark(host)
    hk = BES.press_ok(host)
    hgok, hgs, pushed = host_back(host, cur_h)
    cleanup = None
    if not hgok:
        cleanup = G2F.drain_host(host)
    hsides, hg, cg = side_flags(host), host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    funds = host.cmd({"cmd": "pvp_funds_shown"})
    hb, cb = world_bases(hg), world_bases(cg)
    ev["hostOk"] = {"press": hk, "onGlobe": hgok, "geoS": hgs, "pushed": pushed, "cleanup": cleanup, "stack": stack(host),
                    "sides": hsides, "funds": {k: funds.get(k) for k in ("funds", "fundsShown", "alienHere")},
                    "bases": hb, "clientBases": cb, "probe": probe(host), "time": hg.get("time"),
                    "events": ui_events(host, cur_h)[:16], "battleEnd": BES.record(host)}
    abad = [] if hgok or pushed else [f"host top {(stack(host) or [None])[-1]} {HOST_OK_S} s after its OK (want GeoscapeState)"]
    abad += [f"host pushed {pushed} since its OK (want none of X-COM's after-battle screens)"] if pushed else []
    abad += [f"host coop_sides.playsAliens {hsides.get('playsAliens')!r} (want true)"] if hsides.get("playsAliens") is not True else []
    abad += [f"host pvp_funds_shown.fundsShown {funds.get('fundsShown')!r} (want {FUNDS_SHOWN})"] \
        if funds.get("fundsShown") != FUNDS_SHOWN else []
    abad += [f"host bases {hb} != client bases {cb}"] if hb != cb or not hb else []
    cell(f"{row}-alien", not abad, "; ".join(abad) or f"host on its globe ({hgs} s), playsAliens true, fundsShown {FUNDS_SHOWN}, "
         f"bases equal on both {hb}, no X-COM after-battle screen pushed")
    # once both are back on the globe: the one world equal on both
    cks_ok, cks_s = BES.wait_until(lambda: (lambda h, c: bool(h) and h == c)(checksum(host), checksum(client)), CHECKSUM_S)
    hck, cck = checksum(host), checksum(client)
    ev["checksum"] = {"equal": cks_ok, "s": cks_s, "host": hck, "client": cck}
    if row == "win":
        adopted = BES.record(client).get("worldAdopted")
        rbad += [f"client battleEnd.worldAdopted {adopted!r} (want 1)"] if (adopted or 0) < 1 else []
        rbad += [f"shared_checksum host {hck} != client {cck} {CHECKSUM_S} s after both OKs"] if not cks_ok else []
        cell("win-return", not rbad, "; ".join(rbad) or f"client geo_clean; worldAdopted {adopted}; shared_checksum equal "
             f"({cks_s} s); every SQ soldier in base with missions + 1; Skyranger {csky}; playsAliens false")
    gone_ok, gone_s = BES.wait_until(lambda: not has_site(host, site_id=site_id) and not has_site(client, site_id=site_id), SITE_S)
    sbad = [] if gone_ok else [f"after {SITE_S} s: host site {site_id} present {has_site(host, site_id=site_id)}, the client's "
                               f"copy present {has_site(client, site_id=site_id)} (want both gone)"]
    cell(f"{row}-site", not sbad, "; ".join(sbad) or f"site {site_id} gone from both globes ({gone_s} s)")
    if row == "loss":
        hsq, csq4 = {sid: rec4(host, sid) for sid in sq}, {sid: rec4(client, sid) for sid in sq}
        ev["sqRecords"] = {"host": hsq, "client": csq4}
        rbad += [f"host soldier_record {sid}: {hsq[sid]} != client {csq4[sid]}" for sid in sq if hsq[sid] != csq4[sid]]
    if row != "win":
        cell(f"{row}-return", not rbad, "; ".join(rbad) or (f"client geo_clean; every SQ soldier in base; Skyranger {csky}"
             if row == "abort" else "client geo_clean; every SQ soldier dead; Skyranger gone; the host's SQ records == the "
             "client's"))
    ev["times"] = {"host": hg.get("time"), "client": client.ok({"cmd": "geo_state"}).get("time")}
    if not hgok:
        ctx["blocked"] = f"the alien host never went back to its globe ({row}-alien)"
    elif not gok:
        ctx["blocked"] = f"the X-COM client never reached its geoscape ({row}-return)"


def run_row(row, host, client, xb, host0, client0, ctx):
    ev = {}
    if ctx["blocked"]:
        block(ROWS[row], ctx["blocked"])
        evidence(row, {"blocked": ctx["blocked"]})
        row_verdict(row, ROWS[row])
        return
    crash0 = crash_set()
    try:
        site_id, point, sq, missions0 = stage_row(row, host, client, xb, client0, ev)
        try:
            session.assert_hash_clean(host, client, full=True)
            hash_res = (True, "EQUAL")
        except Exception as e:  # noqa: BLE001
            hash_res = (False, str(e)[:400])
        ev["hash"] = hash_res[1]
        act(row, host, client, ev)
        end_row(row, host, client, site_id, point, sq, missions0, host0, client0, ctx, ev)
        common(row, host, client, crash0, hash_res)
    finally:
        evidence(row, ev)
    row_verdict(row, ROWS[row])


def main():
    host = GameClient("host", None, make_user_dir("campaign_battle_gm3_end_host"))
    client = GameClient("client", None, make_user_dir("campaign_battle_gm3_end_client"))
    t0 = time.time()
    try:
        ev0 = {}
        try:
            host0, client0, xb = bring_up(host, client, ev0)
        finally:
            evidence("bring-up", ev0)
        ctx = {"blocked": None}
        for row in ("win", "abort", "loss"):
            run_row(row, host, client, xb, host0, client0, ctx)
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
    print(f"\n==== test_campaign_battle_gm3_end: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
