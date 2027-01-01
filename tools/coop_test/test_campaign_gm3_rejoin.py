"""test_campaign_gm3_rejoin.py: battles in a PvP campaign where the host plays the aliens and the client plays X-COM,
on the host's one world: when the alien host is off its globe, when the X-COM player drops mid-battle and rejoins, and
when a battle start is refused.

One boot: game mode 3, lobby key 48015, dirs campaign_gm3_rejoin_host / _client / _client2. Bring-up:
PF.start_pvp_campaign(alien_player="host"); HOST0 / CLIENT0; game mode 3 on both, coop_sides.playsAliens host true /
client false and coop_sides.oneWorld true on both are preconditions; geo.slow_clock. A bring-up or staging miss is a
setup failure: ONE "CAPTURE boot:" line (both stacks, battle_state phase / side / turn when safe, coop_dialog_info,
get_coop, coop_sides, the last 40 engine log lines) and every remaining cell FAILs "boot".
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row; every row runs after a failure unless its
precondition was never reached, then each of its cells FAILs "blocked: <why>"):
  landing_waits: the X-COM player's landing waits while the alien host is off its globe: PF.stage_landing_host; host
     PF.open_graphs; both set_seed 1, client confirm_landing; HOLD_S 3 s of samples; host close_screens; both inBattle;
     the spine; the screen record.
     waits_on_globe (every sample: the client in the wait with CoopState code 3 on top, host top GraphsState, no
     inBattle on either), battle_entry (both inBattle, spine, 0 new [coop-pvp] lines on both since the row start,
     WIN == [push CoopState 3 (the battle download), pop CoopState 2, pop CoopState 1]), landing_waits_clean.
  drop_rejoin: the X-COM player drops and rejoins: CR.baseline; one client move; client.kill(); CR.pause; CR.rejoin +
     CR.resume (client2); CR.walk_far; the win; both debriefings; client2's OK, then the host's.
     craft_target (at_pause on the host, at_resume on the host and client2: the Skyranger heads for the battle's site,
     by the site's id), rejoined_battle (pause, rejoin, RESUME, the same battle, split, hash, client2's walk), win_title
     ("Aliens defeated" on both), client2_return (client2 back on its globe by the return rule, worldAdopted 1,
     shared_checksum equal after both OKs, squad in base with missions + 1, Skyranger home, playsAliens false),
     alien_globe (the host on its globe with no X-COM after-battle screen, playsAliens true, shown funds 1000, bases
     equal on both, the battle's site gone from both), drop_rejoin_clean (desyncSeen false, 0 new crash files, client2
     zero-disk).
  refused_start: a refused battle start: client2's landing at the X-COM base + (-0.35, 0.10); host corrupt_next_blob;
     client2 confirms.
     start_refused (refuse / MISMATCH / UNWIND "(refused)", nobody in battle), host_home (the host on its globe with
     its side, funds shown, bases and the site kept), client2_released (no CoopState 3 on client2's stack <= 10 s
     after the host's UNWIND line, the battle download having closed first; then the prompt again or the Skyranger
     returning: recorded which), refused_start_clean.

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_gm3_rejoin.py
"""

import glob
import json
import os
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import event_state  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_campaign_battle_gm3 as G3B  # noqa: E402
import test_campaign_battle_gm3_end as G3E  # noqa: E402
import test_campaign_rejoin as CR  # noqa: E402
import test_pvp_battle_target as BT  # noqa: E402
import test_pvp_landing_hold as LH  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402

SILENT_SKIP = {1: "the first player who refuses a wrong copy ends the start of the battle, and that can be a silent one"}

# ----- fixture values -----
KEY = "48015"
SEED = 1                                     # set on the X-COM client right before each confirm_landing
WIN_ENTRY = [("push", "CoopState", 3), ("pop", "CoopState", 2), ("pop", "CoopState", 1)]   # client HAND -> battle
TITLE_WIN = "Aliens defeated"                # the win's debriefing title on both (not "Base is saved")
# the mission site: the X-COM base's (lon, lat) plus these offsets (PF.stage_landing_host forces the Skyranger out
# 0.01 rad short of it in longitude)
POINT = {"landing_waits": (0.35, 0.10), "refused_start": (-0.35, 0.10)}
SQUAD = 2
FUNDS_SHOWN = 1000                           # the alien player's shown funds
WAIT_CODE, DOWNLOAD_CODE = 3, 73             # the client's wait box, the battle download over it
REFUSE, MISMATCH, UNWIND = "battle_refuse received (battleId=", "battle blob sha MISMATCH (battleId=", "failed battle start ("
PVP_LOG = "[coop-pvp]"
# ----- bounds -----
HOLD_S, HOLD_POLL = 3.0, 0.25
BOTH_IN_S = 60
ACTIVE_S = 5
STEP_S = 30
TOPS_S = 60
DEBRIEF_S = 60
CLIENT_DEBRIEF_S = 20
OK_S = 10
CHECKSUM_S = 20
SITE_S = 10
REFUSE_S = 30
HOME_S = 10
RELEASE_S = 10
ROWS = {"landing_waits": ["waits_on_globe", "battle_entry", "landing_waits_clean"],
        "drop_rejoin": ["craft_target", "rejoined_battle", "win_title", "client2_return", "alien_globe",
                        "drop_rejoin_clean"],
        "refused_start": ["start_refused", "host_home", "client2_released", "refused_start_clean"]}
ALL_CELLS = ROWS["landing_waits"] + ROWS["drop_rejoin"] + ROWS["refused_start"]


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


def alive(gc):
    return gc is not None and gc.proc is not None and gc.proc.poll() is None


def stack(gc):
    return session.states_stripped(gc)


def top(gc):
    st = stack(gc)
    return st[-1] if st else None


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def logl(gc):
    p = os.path.join(gc.user_dir, "openxcom.log")
    return open(p, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(p) else []


def since(gc, n0, needle):
    return [ln.split("\t")[-1][:220] for ln in logl(gc)[n0:] if needle in ln]


def icons(gc):
    return [b.get("name") for b in gc.ok({"cmd": "geo_state"}).get("bases", []) if b.get("coopIcon")]


def sides_view(gc):
    """Game mode (get_coop) and coop_sides playsAliens / oneWorld of one machine."""
    s = G3E.side_flags(gc)
    return {"gamemode": G3E.coop(gc).get("gamemode"), "playsAliens": s.get("playsAliens"), "oneWorld": s.get("oneWorld")}


def alien_side_bad(host, other):
    """The alien host's side: playsAliens true, shown funds FUNDS_SHOWN, its bases == the X-COM player's."""
    hs, funds = G3E.side_flags(host), host.cmd({"cmd": "pvp_funds_shown"})
    hb, ob = G3E.world_bases(host.ok({"cmd": "geo_state"})), G3E.world_bases(other.ok({"cmd": "geo_state"}))
    bad = [f"host coop_sides.playsAliens {hs.get('playsAliens')!r} (want true)"] if hs.get("playsAliens") is not True else []
    bad += [f"host pvp_funds_shown.fundsShown {funds.get('fundsShown')!r} (want {FUNDS_SHOWN})"] \
        if funds.get("fundsShown") != FUNDS_SHOWN else []
    bad += [f"host bases {hb} != {other.name} bases {ob}"] if hb != ob or not hb else []
    return bad, {"sides": hs, "fundsShown": funds.get("fundsShown"), "bases": hb, "otherBases": ob}


def capture_boot(err, *machines):
    cap = {}
    for gc in machines:
        if not alive(gc):
            continue
        try:
            bs = CR.bs_raw(gc)
            with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
            cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn")} if bs else
                            "skipped (no BattlescapeState, a battle in the world)", "coop_dialog_info":
                            gc.cmd({"cmd": "coop_dialog_info"}), "get_coop": gc.cmd({"cmd": "get_coop"}),
                            "coop_sides": gc.cmd({"cmd": "coop_sides"}), "log_tail": tail}
        except Exception as e:  # noqa: BLE001
            cap[gc.name] = f"probe failed: {e!r}"[:300]
    print(f"CAPTURE boot: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def common_bad(host, other, crash0):
    eh, eo = event_state(host), event_state(other)
    new = sorted(crash_set() - crash0)
    bad = []
    if eh.get("desyncSeen") is not False or eo.get("desyncSeen") is not False:
        bad.append(f"desyncSeen host {eh.get('desyncSeen')!r} {other.name} {eo.get('desyncSeen')!r} (want false on both)")
    if new:
        bad.append(f"{len(new)} new crash file(s) since the row's start (first {os.path.basename(new[0])})")
    return bad


def bring_up(host, client, key, ev):
    """Spawn, the game-mode-3 campaign (the HOST on the Alien team), HOST0 / CLIENT0, geo.slow_clock."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, key, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    sh, sc = sides_view(host), sides_view(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    host0 = dict(sh, fundsShown=host.cmd({"cmd": "pvp_funds_shown"}).get("fundsShown"), bases=G3E.world_bases(hg))
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    client0 = dict(sc, bases=G3E.world_bases(cg), sky=sky and {"type": sky.get("type"), "id": sky.get("id")}, soldiers=sids)
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0)
    if not (sh["gamemode"] == 3 and sc["gamemode"] == 3 and sh["playsAliens"] is True and sc["playsAliens"] is False
            and sh["oneWorld"] is True and sc["oneWorld"] is True):
        capture_boot(f"bring-up preconditions: host {sh} client {sc} (want game mode 3 on both, playsAliens true / false, "
                     f"oneWorld true on both)", host, client)
    if not xb or not sky or len(sids) < SQUAD:
        capture_boot(f"the client has no real base / Skyranger / {SQUAD} soldiers (base {xb and xb.get('name')}, sky {sky}, "
                     f"soldiers {sids})", host, client)
    geo.slow_clock(host, client)
    return host0, client0, xb


def stage_to_prompt(row, host, client, xb, client0, ev):
    """The squad (the first SQUAD soldiers of `client` in base with recovery 0), then PF.stage_landing_host at X +
    POINT[row]: the host's site, the client's copy, the host's craft_force, the client's landing prompt. Returns
    (site_id, point, sq, missions0)."""
    geo.slow_clock(host, client)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    recs = {sid: G3E.srec(client, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        seen = {s: (recs[s].get("where"), recs[s].get("recovery")) for s in sids}
        capture_boot(f"{row}: fewer than {SQUAD} {client.name} soldiers in base with recovery 0: {seen}", host, client)
    missions0 = {sid: recs[sid].get("missions") for sid in sq}
    dx, dy = POINT[row]
    point = [xb["lon"] + dx, xb["lat"] + dy]
    t0 = time.time()
    try:
        st = PF.stage_landing_host(host, client, xb, POINT[row], squad=sq)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"{row}: PF.stage_landing_host ({client.name}): {str(e)[:400]}", host, client)
    ev.update(SQ=st["squad"], missions0=missions0, point=point, siteHost=st["site_id"], promptS=round(time.time() - t0, 2),
              hostStackAtPrompt=stack(host))
    return st["site_id"], point, sq, missions0


def confirm(row, host, client):
    host.ok({"cmd": "set_seed", "seed": SEED})   # the host makes the battle
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED}), client.cmd({"cmd": "confirm_landing"})
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"{row}: {client.name} set_seed {sd} / confirm_landing {cl}", host, client)


def row_landing_waits(host, client, xb, client0, ctx, ev):
    crash0 = crash_set()
    t_row = time.time()
    n_h0 = len(logl(host))
    n_c0 = len(logl(client))
    staged = stage_to_prompt("landing_waits", host, client, xb, client0, ev)
    try:
        ev["graphsS"] = PF.open_graphs(host)
    except AssertionError as e:
        capture_boot(f"landing_waits: host PF.open_graphs: {str(e)[:300]}", host, client)
    cursor = geo._log_cursor(client)
    confirm("landing_waits", host, client)
    t_c = time.time()
    samples = []
    while time.time() - t_c < HOLD_S:
        s = LH.sample(host, client, t_c)
        s["inBattle"] = [G3B.in_battle(host), G3B.in_battle(client)]
        samples.append(s)
        time.sleep(HOLD_POLL)
    cs = host.cmd({"cmd": "close_screens"})
    t_close = time.time()
    ev["closeScreens"] = cs
    if not cs.get("ok") or (cs.get("popped") or 0) < 1:
        capture_boot(f"landing_waits: host close_screens (want popped >= 1): {cs}", host, client)
    wbad = [] if samples else ["no HOLD sample"]
    for s in samples:
        if s["top"] != "CoopState" or s.get("code") != WAIT_CODE:
            wbad.append(f"t {s['t']}: client top {s['top']} code {s.get('code')!r} (want CoopState {WAIT_CODE})")
        if s["hostTop"] != "GraphsState":
            wbad.append(f"t {s['t']}: host top {s['hostTop']} (want GraphsState)")
        if any(s["inBattle"]):
            wbad.append(f"t {s['t']}: inBattle host/client {s['inBattle']} (want no battle)")
    cell("waits_on_globe", not wbad, "; ".join(wbad[:4]) or f"{len(samples)} HOLD samples: client in the wait (CoopState {WAIT_CODE} on "
         f"top), host on GraphsState, no battle")
    ok, secs = BES.wait_until(lambda: G3B.in_battle(host) and G3B.in_battle(client), BOTH_IN_S)
    sp_ok, sp_detail = False, "not run (not both inBattle)"
    if ok:
        try:
            session.briefings_to_battlescape(host, client)
            sp_ok, sp_detail = True, "spine passed"
        except Exception as e:  # noqa: BLE001
            sp_detail = f"session.briefings_to_battlescape raised: {str(e)[:300]} (stacks {[stack(host), stack(client)]})"
    BES.wait_until(lambda: any(k == "ACTIVE" for _s, k, _e in LH.screen_record(client, cursor)), ACTIVE_S)
    rec = LH.screen_record(client, cursor)
    hand = next((i for i, r in enumerate(rec) if r[1] == "HAND"), None)
    entry = None if hand is None else next((i for i in range(hand + 1, len(rec)) if rec[i][1] == "ui"
                                            and rec[i][2][:2] == ("push", "BattlescapeState")), None)
    win = None if entry is None else [r[2] for r in rec[hand + 1:entry] if r[1] == "ui"]
    pvp_lines = [len(since(host, n_h0, PVP_LOG)), len(since(client, n_c0, PVP_LOG))]
    ebad = [] if ok else [f"inBattle host/client {[G3B.in_battle(host), G3B.in_battle(client)]} {secs} s after close_screens"]
    ebad += [] if sp_ok or not ok else [sp_detail]
    ebad += [f"new {PVP_LOG} lines host/client {pvp_lines} (want [0, 0])"] if pvp_lines != [0, 0] else []
    # the battle-download dialog (CoopState 73) opens over the wait (CoopState 3) when the offer arrives; the battle's
    # load takes both off
    if win != WIN_ENTRY:
        ebad.append(f"WIN {win} (want {WIN_ENTRY}; HAND {hand is not None}, ENTRY {entry is not None})")
    cell("battle_entry", not ebad, "; ".join(ebad) or f"both inBattle {secs} s after close_screens, spine passed, 0 new {PVP_LOG} "
         f"lines on both; WIN {WIN_ENTRY}")
    cbad = common_bad(host, client, crash0)
    if sp_ok:
        try:
            session.assert_hash_clean(host, client, full=True)
        except Exception as e:  # noqa: BLE001
            cbad.append(f"hash_now full: {str(e)[:400]}")
    else:
        cbad.append("hash_now not run (no spine)")
    cell("landing_waits_clean", not cbad, "; ".join(cbad) or "desyncSeen false on both, 0 new crash files, hash_now full EQUAL after the spine")
    bh, bc = session.battle_state(host) if sp_ok else {}, session.battle_state(client) if sp_ok else {}
    ev.update(holdSamples=samples, win=win, pvpLines=pvp_lines, bothInS=secs, entryAfterCloseS=round(time.time() - t_close, 2),
              mapFingerprint=[bh.get("mapFingerprint"), bc.get("mapFingerprint")], turn=[bh.get("turn"), bc.get("turn")],
              wall=round(time.time() - t_row, 1))
    if not (ok and sp_ok):
        ctx["blocked"] = "the battle never started (battle_entry)"
    return staged


def target_bad(nm, s, site):
    """A craft_target sample: the Skyranger heads for the battle's site (by id), and the world holds that site once."""
    if s is None:
        return [f"{nm} not taken"]
    hits = [c for c in s["sites"] if c["id"] == site]
    if s["destKind"] != "site" or s["destId"] != site or len(hits) != 1:
        return [f"{nm}: destKind {s['destKind']!r} destId {s['destId']} sites {s['sites']} (want 'site' heading for site {site}, "
                f"held once)"]
    return []


def row_drop_rejoin(host, client, x, xb, host0, client0, staged, ctx, ev):
    names = ROWS["drop_rejoin"]
    if ctx["blocked"]:
        block(names, ctx["blocked"])
        return
    crash0 = crash_set()
    t_row = time.time()
    wait_site, wait_point, sq, missions0 = staged
    sky = client0["sky"]
    x.host, x.client = host, client
    try:
        CR.baseline(SimpleNamespace(rid="drop_rejoin"), x, client)
        ev["reactions"] = G3F.reactions_zero(host, client)
        sid, tile, dest, seen = G3B.walk_target(host, 0)
        ev.update(S=sid, S_tile=tile, S_DEST=dest)
        if dest is None:
            raise RuntimeError(f"no free neighbour for S {sid} at {tile} by the walk_target rule: {seen}")
        prev = session.walk_action_id(host)
        ev["walk"] = {k: v for k, v in session.send_walk(client, sid, dest).items() if k in ("ok", "error", "iseq")}
        session.wait_walk_settled(host, client, prev, timeout=STEP_S)
        ev["Spos"] = [G3F.pos(host, sid), G3F.pos(client, sid)]
    except FixtureMiss:
        raise
    except Exception as e:  # noqa: BLE001
        capture_boot(f"drop_rejoin staging (CR.baseline / the client move): {str(e)[:300]}", host, client)
    ev["baseline"] = {"B0": x.b0, "T0": x.t0, "SPLIT0": x.split0}
    t_s = time.time()
    ev.update(SITE=wait_site, at_kill=BT.sample(host, xb["name"], sky, t_s), iconsBeforeKill=icons(host))
    client.kill()
    pok, pv = CR.pause(x)
    s1 = BT.sample(host, xb["name"], sky, t_s)
    ev.update(pause=pv, at_pause=s1)
    rev = {}
    acked = CR.rejoin(x, KEY, rev)
    c2 = x.client2
    resumed = acked and CR.resume(x, rev)
    tops, tops_s = BES.wait_until(lambda: top(host) == "BattlescapeState" and top(c2) == "BattlescapeState", TOPS_S) if resumed \
        else (False, 0)
    s2h = BT.sample(host, xb["name"], sky, t_s) if tops else None
    s2c = BT.sample(c2, xb["name"], sky, t_s) if tops else None
    ev.update(rejoin=rev, acked=acked, resumed=resumed, topsS=tops_s, at_resume={"host": s2h, "client2": s2c},
              iconsAfterRejoin=icons(host))
    tbad = target_bad("at_pause host", s1, wait_site)
    if tops:
        tbad += target_bad("at_resume host", s2h, wait_site) + target_bad("at_resume client2", s2c, wait_site)
    else:
        tbad.append("at_resume not taken (no RESUME)")
    cell("craft_target", not tbad, "; ".join(tbad) or f"at_pause (host) and at_resume (host, client2): the Skyranger heads for the "
         f"battle's site {wait_site}")
    bbad = [] if pok else [f"CR.pause not passed within {CR.W_PAUSE:.0f} s ({pv.get('wait')})"]
    bbad += [] if acked else [f"the rejoin never acked ({rev.get('ack wait')})"]
    bbad += [] if resumed else ["RESUME not pressed"]
    walked = False
    if tops:
        ha, ca = CR.auth(host), CR.auth(c2)
        for nm, a in (("host", ha), ("client2", ca)):
            if a.get("phase") != "Active" or a.get("peerAbsent") is not False or a.get("battleId") != x.b0:
                bbad.append(f"{nm} phase {a.get('phase')!r} peerAbsent {a.get('peerAbsent')!r} battleId {a.get('battleId')!r} "
                            f"(want Active / false / B0 {x.b0})")
        if ha.get("turn") != x.t0:
            bbad.append(f"host turn {ha.get('turn')!r} (want T0 {x.t0})")
        sh, sc = CR.split(host), CR.split(c2)
        if not (sh == sc == x.split0):
            bbad.append(f"SPLIT host {sh} client2 {sc} (want SPLIT0 {x.split0})")
        hok, hev = CR.hash_ok(host, c2, "drop_rejoin after RESUME")
        bbad += [] if hok else [f"CR.hash_ok(host, client2): {hev}"]
        wev = {"actor": ev.get("S"), "start": CR.pos(host, ev.get("S"))}
        try:
            hw = CR.walk_far(host, c2, ev.get("S"), wev)
        except Exception as e:  # noqa: BLE001
            hw, wev["error"] = {}, str(e)[:300]
        steps = hw.get("steps") or []
        wev.update(steps=len(steps), host=CR.pos(host, ev.get("S")), client2=CR.pos(c2, ev.get("S")))
        walked = bool(steps) and wev["host"] is not None and wev["host"] == wev["client2"]
        bbad += [] if walked else [f"client2's walk {wev} (want >= 1 step, the final tile equal on both)"]
        ev.update(authAfter=[ha, ca], split=[sh, sc], hash=hev, walkFar=wev)
    elif resumed:
        bbad.append(f"tops host {top(host)} client2 {top(c2)} (want BattlescapeState on both within {TOPS_S} s)")
    cell("rejoined_battle", not bbad, "; ".join(bbad) or f"pause, rejoin ack {rev.get('ack s')} s, RESUME; the same battle B0 {x.b0} at turn "
         f"T0 {x.t0} on both, SPLIT0, hash EQUAL, client2's walk applied")
    rest = ["win_title", "client2_return", "alien_globe"]
    if not tops:
        block(rest, "the rejoin never resumed the battle (rejoined_battle)")
        ctx["blocked"] = "no client2 back in the battle (rejoined_battle)"
    else:
        drop_rejoin_end(host, c2, wait_site, sq, missions0, sky, ctx, ev)
    cbad = common_bad(host, c2, crash0) if alive(c2) else ["client2 not running"]
    try:
        zd = (session.assert_client_zero_disk(c2.user_dir) or "clean") if c2 is not None else "client2 never started"
    except AssertionError as e:
        zd = str(e)[:300]
    cbad += [] if zd == "clean" else [f"client2 zero-disk: {zd}"]
    cell("drop_rejoin_clean", not cbad, "; ".join(cbad) or "desyncSeen false on host and client2, 0 new crash files, client2 zero-disk")
    ev["wall"] = round(time.time() - t_row, 1)


def drop_rejoin_end(host, c2, wait_site, sq, missions0, sky, ctx, ev):
    """The win, both debriefings, client2's OK, then the host's; cells win_title, client2_return, alien_globe."""
    a = {}
    G2F.kill_all(host, c2, 1, a, "kills")
    if "DebriefingState" not in stack(host):
        a["endTurn"] = c2.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        a["closeNext"] = BES.close_host_nextturn(host)
    ev["win"] = a
    ok, secs = BES.wait_until(lambda: "DebriefingState" in stack(host), DEBRIEF_S)
    hd = G3E.deb(host)
    cok, csecs = BES.wait_until(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True
                                         and d.get("displayOnly") is True)(G3E.deb(c2)), CLIENT_DEBRIEF_S) if ok else (False, 0)
    cd = G3E.deb(c2)
    ev.update(hostDebrief={k: hd.get(k) for k in ("title", "displayOnly", "rating", "total")},
              clientDebrief={k: cd.get(k) for k in ("title", "displayOnly", "shown")}, debriefS=[secs, csecs])
    tbad = [] if ok else [f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})"]
    if ok:
        tbad += [f"host title {hd.get('title')!r} (want {TITLE_WIN!r})"] if hd.get("title") != TITLE_WIN else []
        tbad += [f"host displayOnly {hd.get('displayOnly')!r} (want false)"] if hd.get("displayOnly") is not False else []
        tbad += [] if cok else [f"no client2 display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(c2)})"]
        tbad += [f"client2 title {cd.get('title')!r} != host {hd.get('title')!r}"] if cok and cd.get("title") != hd.get("title") else []
    cell("win_title", not tbad, "; ".join(tbad) or f"host DebriefingState {secs} s, title {TITLE_WIN!r}, displayOnly false; client2's "
         f"display-only title equal")
    if not ok:
        block(["client2_return", "alien_globe"], "no host debriefing (win_title)")
        ctx["blocked"] = "the rejoined battle never debriefed (win_title)"
        return
    # client2's OK first: back on its globe by the return rule
    cur_c = G3E.log_mark(c2)
    t_ok = time.time()
    pk = BES.press_ok(c2)
    csteps = G3E.client_back(c2)
    gok, _gs = BES.wait_until(lambda: BES.geo_clean(c2), max(0.0, OK_S - (time.time() - t_ok)))
    cev = G3E.ui_events(c2, cur_c)
    crec, csky, csides = BES.record(c2), G3E.sky_of(c2, sky), G3E.side_flags(c2)
    csq = {sid: G3E.srec(c2, sid) for sid in sq}
    ev["client2Ok"] = {"press": pk, "steps": csteps, "geoClean": gok, "s": round(time.time() - t_ok, 2), "stack": stack(c2),
                       "events": cev[:16], "debriefOkBranch": crec.get("debriefOkBranch"), "worldAdopted": crec.get("worldAdopted"),
                       "sky": csky, "sides": csides, "sq": {s: {k: csq[s].get(k) for k in ("where", "missions")} for s in sq}}
    rbad = [] if gok else [f"client2 not on a clean GeoscapeState {OK_S} s after its OK (stack {stack(c2)})"]
    rbad += G3E.return_rule_bad(cev)
    for sid in sq:
        want = missions0[sid] + 1 if isinstance(missions0[sid], int) else None
        if csq[sid].get("where") != "base" or csq[sid].get("missions") != want:
            rbad.append(f"SQ {sid}: where {csq[sid].get('where')!r} missions {csq[sid].get('missions')!r} (want 'base', {want})")
    rbad += [] if G3E.returning_or_at_base(csky) else [f"client2 Skyranger {csky} (want returning or at base)"]
    rbad += [f"client2 coop_sides.playsAliens {csides.get('playsAliens')!r} (want false)"] if csides.get("playsAliens") is not False else []
    # then the host's OK: nothing dismissed until its globe is steady or an X-COM screen is pushed
    cur_h = G3E.log_mark(host)
    hk = BES.press_ok(host)
    hgok, hgs, pushed = G3E.host_back(host, cur_h)
    cleanup = None
    if not hgok:
        cleanup = G2F.drain_host(host)
    abad, aev = alien_side_bad(host, c2)
    abad = ([] if hgok or pushed else [f"host top {top(host)} {G3E.HOST_OK_S} s after its OK (want GeoscapeState)"]) \
        + ([f"host pushed {pushed} since its OK (want none of X-COM's after-battle screens)"] if pushed else []) + abad
    gone, gone_s = BES.wait_until(lambda: not G3E.has_site(host, site_id=wait_site) and not G3E.has_site(c2, site_id=wait_site), SITE_S)
    abad += [] if gone else [f"after {SITE_S} s: host site {wait_site} present {G3E.has_site(host, site_id=wait_site)}, client2's copy "
                             f"present {G3E.has_site(c2, site_id=wait_site)} (want both gone)"]
    ev["hostOk"] = dict(aev, press=hk, onGlobe=hgok, geoS=hgs, pushed=pushed, cleanup=cleanup, stack=stack(host), siteGoneS=gone_s,
                        events=G3E.ui_events(host, cur_h)[:16], icons=icons(host))
    # once both are back on the globe: the one world equal on both
    cks_ok, cks_s = BES.wait_until(lambda: (lambda h, c: bool(h) and h == c)(G3E.checksum(host), G3E.checksum(c2)), CHECKSUM_S)
    adopted = BES.record(c2).get("worldAdopted")
    ev["checksum"] = {"equal": cks_ok, "s": cks_s, "host": G3E.checksum(host), "client2": G3E.checksum(c2)}
    rbad += [f"client2 battleEnd.worldAdopted {adopted!r} (want 1)"] if adopted != 1 else []
    rbad += [f"shared_checksum host != client2 {CHECKSUM_S} s after both OKs ({ev['checksum']})"] if not cks_ok else []
    cell("client2_return", not rbad, "; ".join(rbad) or f"client2 geo_clean by the return rule; worldAdopted 1; shared_checksum equal "
         f"({cks_s} s); every SQ soldier in base with missions + 1; Skyranger {csky}; playsAliens false")
    cell("alien_globe", not abad, "; ".join(abad) or f"host on its globe ({hgs} s), no X-COM after-battle screen, playsAliens true, "
         f"shown funds {FUNDS_SHOWN}, bases equal on both {aev['bases']}; the battle's site {wait_site} gone from both ({gone_s} s)")
    if gok and hgok:
        ctx["xcom"] = c2
    else:
        ctx["blocked"] = "client2 or the host never reached its geoscape after the battle (client2_return / alien_globe)"


def coop_codes(events):
    """The co-op dialog codes on the stack after a run of G3E.ui_events (a dialog logs its open in its constructor,
    before its push): each CoopState push takes the oldest open not yet pushed, each CoopState pop removes the top
    one. Returns (codes on the stack, the opens seen, popped codes in order)."""
    codes, opens, popped, pending = [], [], [], []
    for op, typ, _depth in events:
        if op == "open":
            opens.append(typ)
            pending.append(typ)
        elif typ == "CoopState" and op == "push":
            codes.append(pending.pop(0) if pending else None)
        elif typ == "CoopState" and op == "pop" and codes:
            popped.append(codes.pop())
    return codes, opens, popped


def row_refused_start(host, xb, host0, client0, ctx, ev):
    names = ROWS["refused_start"]
    c2 = ctx.get("xcom")
    if c2 is None:
        block(names, ctx["blocked"] or "no X-COM player on its geoscape (drop_rejoin)")
        return
    crash0 = crash_set()
    t_row = time.time()
    refused_site, refused_point, _sq, _m = stage_to_prompt("refused_start", host, c2, xb, client0, ev)
    n_h, n_c = len(logl(host)), len(logl(c2))
    cur_c = G3E.log_mark(c2)
    cb = host.cmd({"cmd": "corrupt_next_blob"})
    if not cb.get("ok"):
        capture_boot(f"refused_start: host corrupt_next_blob {cb}", host, c2)
    confirm("refused_start", host, c2)
    rok, rs = BES.wait_until(lambda: bool(since(host, n_h, REFUSE)), REFUSE_S)
    uok, us = BES.wait_until(lambda: bool(since(host, n_h, UNWIND)), REFUSE_S)
    t_unw = time.time()
    rel = {}

    def released():
        codes, opens, popped = coop_codes(G3E.ui_events(c2, cur_c))
        rel.update(codes=codes, opens=opens, popped=popped, stack=stack(c2))
        return WAIT_CODE in opens and WAIT_CODE not in codes
    lok, ls = BES.wait_until(released, RELEASE_S) if uok else (False, 0)
    rel_stack = list(rel.get("stack") or [])
    branch, bs = {}, None

    def after():
        if session.has_state(c2, "ConfirmLandingState"):
            branch["v"] = "the prompt again"
            return True
        if G3E.returning_or_at_base(G3E.sky_of(c2, client0["sky"])):
            branch["v"] = "the Skyranger returning"
            return True
        return None
    if lok:
        _b, bs = BES.wait_until(after, HOME_S)
    hok, hs = BES.wait_until(lambda: top(host) == "GeoscapeState", HOME_S)
    ref, mis, unw = since(host, n_h, REFUSE), since(c2, n_c, MISMATCH), since(host, n_h, UNWIND)
    inb = [G3E.coop(host).get("inBattle"), G3E.coop(c2).get("inBattle")]
    fbad = [] if len(ref) == 1 and "reason=corrupt" in ref[0] else [f"host refuse lines {ref} (want 1 reading reason=corrupt)"]
    fbad += [] if len(mis) == 1 else [f"client2 MISMATCH lines {mis} (want 1)"]
    fbad += [] if len(unw) == 1 and "(refused)" in unw[0] else [f"host UNWIND lines {unw} (want 1 reading (refused))"]
    fbad += [f"get_coop.inBattle host/client2 {inb} (want false on both)"] if inb != [False, False] else []
    cell("start_refused", not fbad, "; ".join(fbad) or f"host refuse +1 (reason=corrupt, {rs} s), client2 MISMATCH +1, host UNWIND +1 "
         f"(refused); nobody in battle")
    hst = stack(host)
    hbad = [f"host stack {hst} (want top GeoscapeState)"] if hst[-1:] != ["GeoscapeState"] else []
    sbad, sev = alien_side_bad(host, c2)
    hbad += sbad
    hbad += [] if G3E.has_site(host, site_id=refused_site) else [f"host's refused_start site {refused_site} not in its missionSites"]
    cell("host_home", not hbad, "; ".join(hbad) or f"host on its globe ({hs} s): top GeoscapeState, playsAliens true, shown funds "
         f"{FUNDS_SHOWN}, bases equal on both, its refused_start site kept")
    codes, opens, popped = rel.get("codes") or [], rel.get("opens") or [], rel.get("popped") or []
    rbad = [] if uok else [f"no host UNWIND line within {REFUSE_S} s"]
    if uok and not lok:
        rbad.append(f"CoopState {WAIT_CODE} still on client2's stack {RELEASE_S} s after the host's UNWIND line (codes {codes}, "
                    f"opens {opens}, popped {popped}, stack {rel_stack})")
    if lok:
        rbad += [] if DOWNLOAD_CODE in popped and WAIT_CODE in popped and popped.index(DOWNLOAD_CODE) < popped.index(WAIT_CODE) else [
            f"client2's dialogs popped {popped} (want the battle download {DOWNLOAD_CODE} closed before the wait box {WAIT_CODE})"]
        rbad += [] if branch.get("v") else [f"neither the prompt again nor the Skyranger returning within {HOME_S} s (stack {stack(c2)}, "
                                            f"Skyranger {G3E.sky_of(c2, client0['sky'])})"]
    cell("client2_released", not rbad, "; ".join(rbad) or f"no CoopState {WAIT_CODE} on client2's stack {ls} s after the host's UNWIND "
         f"line, the battle download closed first (popped {popped}); then {branch.get('v')} ({bs} s)")
    cbad = common_bad(host, c2, crash0)
    cell("refused_start_clean", not cbad, "; ".join(cbad) or "desyncSeen false on both, 0 new crash files")
    ev.update(refuse=ref, mismatch=mis, unwind=unw, waits={"refuse": [rok, rs], "unwind": [uok, us], "released": [lok, ls],
              "after": [branch.get("v"), bs], "hostHome": [hok, hs]}, released=rel, client2Branch=branch.get("v"),
              hostStack=hst, client2Stack=stack(c2), client2Dialog=c2.cmd({"cmd": "coop_dialog_info"}), hostSide=sev,
              refusedPoint=refused_point, unwindAt=round(t_unw - t_row, 2), wall=round(time.time() - t_row, 1))


def run(host, client, x):
    ctx = {"blocked": None, "xcom": None}
    ev0 = {}
    try:
        host0, client0, xb = bring_up(host, client, KEY, ev0)
    finally:
        evidence("bring-up", ev0)
    for row, fn in (("landing_waits", lambda ev: row_landing_waits(host, client, xb, client0, ctx, ev)),
                    ("drop_rejoin", lambda ev: row_drop_rejoin(host, client, x, xb, host0, client0, ctx.get("staged"),
                                                               ctx, ev)),
                    ("refused_start", lambda ev: row_refused_start(host, xb, host0, client0, ctx, ev))):
        ev = {}
        try:
            out = fn(ev)
            if row == "landing_waits":
                ctx["staged"] = out
        except FixtureMiss:
            raise
        except Exception as e:  # noqa: BLE001
            ev["error"] = f"{type(e).__name__}: {str(e)[:300]}"
            block(ROWS[row], f"error {ev['error']}")
            ctx["blocked"] = ctx["blocked"] or f"{row} raised ({ev['error'][:120]})"
            ctx["xcom"] = None
        finally:
            evidence(row, ev)
        row_verdict(row, ROWS[row])


def main():
    host = GameClient("host", None, make_user_dir("campaign_gm3_rejoin_host"))
    client = GameClient("client", None, make_user_dir("campaign_gm3_rejoin_client"))
    x = CR.new_x("campaign_gm3_rejoin")  # CR.rejoin's client2 dir: campaign_gm3_rejoin_client2
    t0 = time.time()
    try:
        run(host, client, x)
    except FixtureMiss as e:
        block(ALL_CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {type(e).__name__}: {e}", flush=True)
        block(ALL_CELLS, f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        for gc in (x.client2, client, host):
            try:
                if gc is not None and gc.proc is not None:
                    gc.shutdown()
            except Exception as e:  # noqa: BLE001
                print(f"[ERROR] shutdown {gc.name}: {e}", flush=True)
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== test_campaign_gm3_rejoin: {len(RESULTS) - len(fails)}/{len(ALL_CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
