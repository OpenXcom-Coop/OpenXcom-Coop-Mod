"""test_campaign_battle_resume.py: a gm3 PvP campaign battle (host = the aliens, client = X-COM) that the alien host
saves mid-battle on the host's one world. The save is the host's one campaign with the battle in it, and its resume puts
both players back in the same battle: the X-COM win sends the results to the X-COM player, and the alien host goes back
to its globe, as after an unsaved battle.

The boot (gm3): lobby key 48019, user dirs campaign_battle_resume_host / _client / _client2. Bring-up: gamemode 3 / 3,
coop_sides.playsAliens host true / client false and coop_sides.oneWorld true on both are preconditions; HOST0 / CLIENT0.
The landing: stage_to_prompt (missions0 read for the squad of two, then pvp_fixture.stage_landing_host: the host's site
at X + (0.35, 0.10), the client's copy of it, the host's craft_force of the client's Skyranger, the client's prompt),
client set_seed 1 + confirm_landing, both inBattle <= 60 s, the spine. To turn 2: client END TURN to side 1, host END
TURN to (turn 2, side 0). The save: SAVED from the host, host save_game_ui {type: "quick_battle"}, the new _quick_.asav
<= 30 s and the host still in the battle (the host's save files before and after it print as "EVIDENCE save_count").
The save_shape row reads it (PyYAML) before the shutdown. The relaunch and resume: both shut down, the host respawned
on its dir, client2 on an EMPTY dir; resume_campaign_battle (session's, copied, its host step through the real host
window, host_menu_host), the host's RESUME, both tops BattlescapeState. The win (every live alien killed, with client2;
the host's page 3) and the OKs (client2 first). A bring-up, landing, turn, save or relaunch miss is a setup failure:
ONE "CAPTURE boot:" line and every remaining cell FAILs "boot". A resume that does not reach both inBattle FAILs
resumed with the captured state and blocks resume_one_world .. win_alien_globe.
Rows and cells (one PASS / FAIL line per cell, one EVIDENCE line and one ROW line per row):
  save_shape (the save's shape, read between the save and the shutdown): save_header (no coopPvpBorrowed key;
     saveSchema SCHEMA; turn, mission and coopBattleProtocol 1 as saved), save_body (the battle; coop_gamemode 3; the
     bases == CLIENT0's, none named AlienHQ; no coopClientSaves).
  save_resume_win (save, resume, win): resumed, resume_one_world (both in the battle at SAVED's turn and side, census
     equal on both, shared_checksum equal on both <= 20 s after RESUME, 0 [coop-pvp] log lines on both since the
     relaunch), win_host_debrief, win_client_debrief, win_client_return (at most one CoopState push after client2's OK
     and no co-op dialog but 74; the squad in base with missions + 1; the Skyranger returning or at base; client2
     playsAliens false; worldAdopted 1 and shared_checksum equal on both <= 20 s after both OKs), win_alien_globe (the
     host's top GeoscapeState <= 60 s after its OK with none of X-COM's after-battle screens pushed; playsAliens true;
     fundsShown 1000; the host's bases == client2's; the site gone from both globes <= 10 s), resume_common.

ONE foreground run, no skip path; exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_campaign_battle_resume.py
"""

import base64
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import repro_atom_side_begin as RSB  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_campaign_battle_gm3 as G3B  # noqa: E402
import test_campaign_battle_gm3_end as G3E  # noqa: E402
import test_campaign_resume_roles as RR  # noqa: E402  (pure helpers only)
import test_shared_page3 as P3  # noqa: E402

SILENT_SKIP = "loads a file that was saved for two players, and nobody else may join that campaign"

# ----- setup values -----
KEY = "48019"
TAG = "campaign_battle_resume"
SEED = 1                                     # on the X-COM client right before its confirm_landing
POINT = (0.35, 0.10)                         # the site: X + POINT (the Skyranger is forced out 0.01 short of it)
SQUAD = 2
SAVED_AT = (2, 0)                            # (turn, side) at the save
SCHEMA = 4                                   # the header saveSchema of a game mode 3 save kept as one world
TITLE_WIN = "Aliens defeated"
CLIENT = "ClientPlayer"
# ----- bounds -----
BOTH_IN_S, STEP_S = 60, 60
SAVE_S, GUARD_S = 30, 1.0
RESUME_S, RESUME_PRESS_S, TOPS_S = 180, 60, 60
DEBRIEF_S, CLIENT_DEBRIEF_S, ADOPT_S, OK_S, HOST_OK_S, SITE_S = 60, 20, 30, 10, 60, 10
CHECKSUM_S = 20
ROWS = {"save_shape": ["save_header", "save_body"],
        "save_resume_win": ["resumed", "resume_one_world", "win_host_debrief", "win_client_debrief",
                            "win_client_return", "win_alien_globe", "resume_common"]}
ALL_CELLS = ROWS["save_shape"] + ROWS["save_resume_win"]
stack, top, crash_set, wait, view, census = RR.stack, RR.top, RR.crash_set, RR.wait, RR.view, RR.census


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


def row_verdict(row):
    bad = [n for n, ok, _ in RESULTS if n in ROWS[row] and not ok]
    print(f"ROW {row}: {'PASS' if not bad else 'FAIL'}" + (f" ({len(bad)} failing: {bad})" if bad else ""), flush=True)


def capture_boot(err, *machines):
    print(f"CAPTURE boot: {json.dumps(RR.capture(err, *machines), sort_keys=True, default=str)}", flush=True)
    raise FixtureMiss(err)


def logl(gc):
    p = os.path.join(gc.user_dir, "openxcom.log")
    return open(p, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(p) else []


def pvp_lines(gc, n0=0):
    return [ln.split("\t")[-1][:240] for ln in logl(gc)[n0:] if "[coop-pvp]" in ln or "offerResumedBattle" in ln]


def pvp_log_count(gc):
    """The [coop-pvp] lines in this machine's whole engine log (a process writes a fresh log at its start)."""
    return G3B.log_count_since(gc, G3B.PVP_LOG, 0)


def hash_res(host, other):
    try:
        session.assert_hash_clean(host, other, full=True)
        return "EQUAL"
    except Exception as e:  # noqa: BLE001
        return f"hash_now full: {str(e)[:400]}"


def desync(ev, *machines):
    for gc in machines:
        ev.setdefault("desyncReads", []).append([gc.name, event_state(gc).get("desyncSeen")])


def snap(gc):
    b = battle_state(gc)
    a = b.get("authority") or {}
    return {"inBattle": b.get("inBattle"), "phase": b.get("phase"), "battleId": a.get("battleId"), "turn": b.get("turn"),
            "side": b.get("side"), "mapFingerprint": b.get("mapFingerprint"), "missionType": b.get("missionType"),
            "coopGamemode": b.get("coopGamemode")}


def ckey(cen):
    return sorted((u["id"], u.get("faction"), u.get("coop"), u.get("hasAI")) for u in cen)


def checksums_equal(host, other):
    return (lambda h, c: bool(h) and h == c)(G3E.checksum(host), G3E.checksum(other))


def bring_up(host, client, ev):
    """The gm3 bring-up, the HOST on the Alien team. Returns (HOST0, CLIENT0, xb)."""
    host.spawn(); host.connect(); client.spawn(); client.connect()
    try:
        gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.start_pvp_campaign: {e}", host, client)
    mode = [host.cmd({"cmd": "get_coop"}).get("gamemode"), client.cmd({"cmd": "get_coop"}).get("gamemode")]
    hs, cs = G3E.side_flags(host), G3E.side_flags(client)
    hg, cg = host.ok({"cmd": "geo_state"}), client.ok({"cmd": "geo_state"})
    host0 = {"sides": hs, "fundsShown": host.cmd({"cmd": "pvp_funds_shown"}).get("fundsShown"), "bases": G3E.world_bases(hg)}
    xb = next((b for b in cg.get("bases", []) if not b.get("coopBase") and not b.get("coopIcon")), None)
    sky = next((c for c in (xb or {}).get("crafts", []) if "SKYRANGER" in c.get("type", "") and not c.get("coop")), None)
    client0 = {"sides": cs, "funds": cg.get("funds"), "realBases": G3E.real_bases(cg), "bases": G3E.world_bases(cg),
               "sky": sky and {"type": sky.get("type"), "id": sky.get("id")}}
    ev.update(lobbyGamemode=gm, HOST0=host0, CLIENT0=client0, gamemode=mode)
    plays, one = [hs.get("playsAliens"), cs.get("playsAliens")], [hs.get("oneWorld"), cs.get("oneWorld")]
    if mode != [3, 3] or plays != [True, False] or one != [True, True]:
        capture_boot(f"bring-up preconditions: gamemode host / client {mode} (want [3, 3]), coop_sides.playsAliens {plays} "
                     f"(want [True, False]), coop_sides.oneWorld {one} (want [True, True])", host, client)
    if not xb or not sky:
        capture_boot(f"the client has no real base / Skyranger (base {xb and xb.get('name')}, sky {sky})", host, client)
    geo.slow_clock(host, client)
    return host0, client0, xb


def stage_to_prompt(host, client, xb, client0, ev):
    """The landing staging up to the client's prompt on the host's one world: the squad of two (in base, recovery 0)
    and its missions0, then PF.stage_landing_host at xb + POINT (the host's site, the client's copy of it, the host's
    craft_force of xb's Skyranger, the client's ConfirmLandingState). client0 is read by no step here. Returns (site,
    sq, m0)."""
    geo.slow_clock(host, client)
    sb = next((b for b in client.ok({"cmd": "get_soldiers"}).get("bases", []) if not b.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    recs = {sid: G3E.srec(client, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        capture_boot(f"fewer than {SQUAD} client soldiers in base with recovery 0: {sids}", host, client)
    m0 = {sid: G3E.srec(client, sid).get("missions") for sid in sq}
    t0 = time.time()
    try:
        st = PF.stage_landing_host(host, client, xb, POINT, squad=sq)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"PF.stage_landing_host: {str(e)[:400]}", host, client)
    ev.update(SQ=st["squad"], missions0=m0, point=[xb["lon"] + POINT[0], xb["lat"] + POINT[1]], siteHost=st["site_id"],
              siteClient=st["site_id"], craftId=st["craft_id"], promptS=round(time.time() - t0, 2))
    return st["site_id"], st["squad"], m0


def land_to_saved(host, client, xb, client0, ev):
    """Up to SAVED: the landing, the spine, turn 2 side 0. Returns (site, sq, m0, SAVED)."""
    site, sq, m0 = stage_to_prompt(host, client, xb, client0, ev)
    sd, cl = client.cmd({"cmd": "set_seed", "seed": SEED}), client.cmd({"cmd": "confirm_landing"})
    if not sd.get("ok") or not cl.get("ok"):
        capture_boot(f"client set_seed {sd} / confirm_landing {cl}", host, client)
    both, bs = wait(lambda: G3B.in_battle(host) and G3B.in_battle(client), BOTH_IN_S)
    ev["bothInS"] = bs
    if not both:
        capture_boot(f"not both inBattle within {BOTH_IN_S} s of the client's confirm_landing", host, client)
    try:
        session.briefings_to_battlescape(host, client)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"session.briefings_to_battlescape: {str(e)[:300]}", host, client)
    ev["hashAfterSpine"] = hash_res(host, client)
    try:
        ev["endTurnClient"] = client.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        RSB.drive_side_change(host, client, 1, timeout=STEP_S)
        ev["endTurnHost"] = host.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        RSB.drive_side_change(host, client, 0, want_turn_min=2, timeout=STEP_S)
    except Exception as e:  # noqa: BLE001
        capture_boot(f"to turn 2: {str(e)[:300]}", host, client)
    hs = snap(host)
    saved = {"turn": hs["turn"], "side": hs["side"], "missionType": hs["missionType"], "census": census(host),
             "mapFingerprint": hs["mapFingerprint"], "battleId": hs["battleId"], "site": site, "clientSnap": snap(client)}
    ev["SAVED"] = saved
    if (saved["turn"], saved["side"]) != SAVED_AT:
        capture_boot(f"SAVED turn / side {(saved['turn'], saved['side'])} (want {SAVED_AT})", host, client)
    return site, sq, m0, saved


def save_step(host, client, ev):
    """The save: host save_game_ui quick_battle; the new .asav <= SAVE_S and the host still in the battle GUARD_S later
    (a miss = setup failure); the host's save files before and after as EVIDENCE. Returns the file path."""
    before = set(session.save_files(host.user_dir))
    ev["saveReply"] = host.cmd({"cmd": "save_game_ui", "type": "quick_battle"})
    ok, ss = wait(lambda: set(session.save_files(host.user_dir)) - before, SAVE_S, 0.2)
    new = sorted(set(session.save_files(host.user_dir)) - before)
    if not ok or len(new) != 1 or not new[0].endswith(".asav"):
        capture_boot(f"the quick_battle save: new files {new} within {SAVE_S} s (want one .asav)", host, client)
    time.sleep(GUARD_S)
    inb = G3B.in_battle(host)
    evidence("save_count", {"before": sorted(before), "after": session.save_files(host.user_dir)})
    ev.update(saveFile=new[0], saveS=ss, coopSaveDeferrals=battle_state(host).get("coopSaveDeferrals"))
    if not inb:
        capture_boot(f"host inBattle {inb!r} {GUARD_S} s after the save (want true)", host, client)
    return os.path.join(host.user_dir, new[0])


def read_save(path):
    """PyYAML on the host's file; each coopClientSaves blob base64-decoded, then loaded (test_save_upgrade's reader)."""
    import yaml
    load = lambda t: list(yaml.load_all(t, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)))  # noqa: E731
    with open(path, encoding="utf-8") as fh:
        docs = load(fh.read())
    header = docs[0] if docs and isinstance(docs[0], dict) else {}
    body = docs[1] if len(docs) > 1 and isinstance(docs[1], dict) else {}
    blobs = []
    for e in body.get("coopClientSaves") or []:
        bd = load(base64.b64decode(e.get("blob") or "").decode("utf-8"))
        blobs.append({"key": e.get("key"), "body": next((d for d in bd if isinstance(d, dict) and "bases" in d), {}), "docs": len(bd)})
    return header, body, blobs


CKEYS = ("saveID", "coop_gamemode", "no_bases", "coop_save_owner_player_id")


def save_shape_cells(path, saved, client0, ev):
    """save_header / save_body from the save file (read between the save and the shutdown)."""
    t0 = time.time()
    try:
        header, body, _blobs = read_save(path)
    except Exception as e:  # noqa: BLE001
        block(ROWS["save_shape"], f"the save could not be read: {type(e).__name__}: {str(e)[:200]}")
        return
    ev.update(readS=round(time.time() - t0, 2), header={k: v for k, v in header.items() if k != "mods"},
              body=dict({k: body.get(k) for k in CKEYS}, battleGame="battleGame" in body,
                        bases=[b.get("name") for b in body.get("bases") or []],
                        coopClientSaves="coopClientSaves" in body))
    hbad = [f"header coopPvpBorrowed {header.get('coopPvpBorrowed')!r} (want no such key)"] if "coopPvpBorrowed" in header else []
    hbad += [f"header {k} {header.get(k, 'absent')!r} (want {w!r})" for k, w in (
        ("saveSchema", SCHEMA), ("turn", saved["turn"]), ("mission", saved["missionType"]), ("coopBattleProtocol", 1))
        if header.get(k) != w]
    cell("save_header", not hbad, "; ".join(hbad) or f"header: no coopPvpBorrowed; saveSchema {SCHEMA}; turn {saved['turn']}, "
         f"mission {saved['missionType']}, coopBattleProtocol 1")
    names0 = [b["name"] for b in client0["realBases"]]
    bnames = [b.get("name") for b in body.get("bases") or []]
    bbad = ["body holds no battleGame (want the battle)"] if "battleGame" not in body else []
    bbad += [f"body coop_gamemode {body.get('coop_gamemode', 'absent')!r} (want 3)"] if body.get("coop_gamemode") != 3 else []
    bbad += [f"body bases {bnames} (want CLIENT0's real bases {names0})"] if not names0 or bnames != names0 else []
    bbad += [f"body holds a base named AlienHQ ({bnames})"] if "AlienHQ" in bnames else []
    bbad += [f"body coopClientSaves with {len(body.get('coopClientSaves') or [])} entries (want no such key)"] \
        if "coopClientSaves" in body else []
    cell("save_body", not bbad, "; ".join(bbad) or f"body: the battle (battleGame), coop_gamemode 3, bases {names0}, no AlienHQ, "
         "no coopClientSaves")


def relaunch(x, ev):
    """Both shut down; the host respawned on ITS dir; client2 on an EMPTY dir; spawn, connect."""
    t0 = time.time()
    try:
        x["client"].shutdown()
        x["host"].shutdown()
        host = x["host"] = GameClient("host", None, x["host"].user_dir)
        c2 = x["client2"] = GameClient("client2", None, make_user_dir(TAG + "_client2"))
        host.spawn(); host.connect(); c2.spawn(); c2.connect()
    except Exception as e:  # noqa: BLE001
        capture_boot(f"relaunch: {type(e).__name__}: {str(e)[:300]}", x["host"], x.get("client2"))
    ev["relaunchS"] = round(time.time() - t0, 2)
    return host, c2


def resume_campaign_battle(host, client, save_file, port, host_name="HostPlayer", client_name=CLIENT, timeout=120, interval=2.0):
    """session.resume_campaign_battle copied with ONE change: the host's START HOST goes through the real host
    window (host_menu_host visibility 0 -> HostMenu::hostTCPGame), not the host_tcp test command."""
    host.ok({"cmd": "load_save_menu", "file": save_file})
    host.wait_for("host window (battle resume)", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": port, "player": host_name})
    host.wait_for("resume lobby", lambda: session.has_state(host, "LobbyMenu"))
    ls = host.ok({"cmd": "lobby_state"})
    assert ls["lobbyMode"] == 2, f"expected resume lobby, got {ls}"
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": client_name})
    client.wait_for("client resume lobby", lambda: session.has_state(client, "LobbyMenu"))
    session.resume_campaign_via_button(host, client_name)
    deadline = time.time() + timeout
    while time.time() < deadline:
        if host.cmd({"cmd": "battle_state"}).get("inBattle") and client.cmd({"cmd": "battle_state"}).get("inBattle"):
            return
        time.sleep(interval)
    raise TimeoutError(f"battle resume: both machines did not enter the battle within {timeout}s: host {session.states(host)[-3:]} / "
                       f"client {session.states(client)[-3:]}")


def resume_cells(host, c2, file, saved, sq, ev):
    """The resume, the host's RESUME, both tops; resumed and resume_one_world. Returns True when the battle is up on
    both."""
    t0, res, rbad = time.time(), None, []
    try:
        resume_campaign_battle(host, c2, file, port=KEY, timeout=RESUME_S)
        t1 = time.time()
        ev["press"] = session.press_back_when_shown(host, "host RESUME", codes=(60, 62), timeout=RESUME_PRESS_S)
        tok, ts = wait(lambda: top(host) == "BattlescapeState" and top(c2) == "BattlescapeState", TOPS_S)
        ev.update(resumeS=round(t1 - t0, 2), topsS=ts)
        rbad += [] if tok else [f"tops host/client2 {[top(host), top(c2)]} (want BattlescapeState on both within {TOPS_S} s of RESUME)"]
        res = [snap(host), snap(c2)]
    except Exception as e:  # noqa: BLE001
        ev.update(resumeError=f"{type(e).__name__}: {str(e)[:300]}", resumeCapture=RR.capture("resume", host, c2))
    ev.update(resumedLines=pvp_lines(host, 0), afterResume={"host": view(host), "client2": view(c2), "battle": res})
    desync(ev, host, c2)
    if res is None or not (res[0]["inBattle"] and res[1]["inBattle"]):
        cell("resumed", False, f"the battle resume never reached both inBattle ({ev.get('resumeError')}; {res})")
        return False
    for nm, s in (("host", res[0]), ("client2", res[1])):
        rbad += [f"{nm} phase {s['phase']!r} (want Active)"] if s["phase"] != "Active" else []
        rbad += [f"{nm} turn / side {(s['turn'], s['side'])} (want SAVED's {(saved['turn'], saved['side'])})"] \
            if (s["turn"], s["side"]) != (saved["turn"], saved["side"]) else []
        rbad += [f"{nm} mapFingerprint {s['mapFingerprint']!r} (want SAVED's {saved['mapFingerprint']!r})"] \
            if s["mapFingerprint"] != saved["mapFingerprint"] else []
    rbad += [f"battleId host/client2 {[res[0]['battleId'], res[1]['battleId']]} (want equal, non-zero)"] \
        if not res[0]["battleId"] or res[0]["battleId"] != res[1]["battleId"] else []
    cen = [census(host), census(c2)]
    ev["census"] = cen
    rbad += RR.seats_bad(cen[0], cen[1], 1, 0, sq)
    rbad += [f"census {ckey(cen[0])} != SAVED's {ckey(saved['census'])}"] if ckey(cen[0]) != ckey(saved["census"]) else []
    cell("resumed", not rbad, "; ".join(rbad) or f"both inBattle, phase Active, battleId equal; turn / side {SAVED_AT} and "
         f"mapFingerprint == SAVED's; census == SAVED's (faction 0 seat 1 == SQ, faction 1 seat 0 without AI); tops BattlescapeState")
    ev["hashAfterResume"] = hash_res(host, c2)
    obad = [f"{nm} inBattle {s['inBattle']!r} at turn / side {(s['turn'], s['side'])} (want in the battle at SAVED's "
            f"{(saved['turn'], saved['side'])})" for nm, s in (("host", res[0]), ("client2", res[1]))
            if not s["inBattle"] or (s["turn"], s["side"]) != (saved["turn"], saved["side"])]
    obad += [f"census host {ckey(cen[0])} != client2 {ckey(cen[1])}"] if ckey(cen[0]) != ckey(cen[1]) else []
    cks_ok, cks_s = wait(lambda: checksums_equal(host, c2), CHECKSUM_S)
    hck, cck = G3E.checksum(host), G3E.checksum(c2)
    pvp_n = [pvp_log_count(host), pvp_log_count(c2)]
    ev["oneWorldAfterResume"] = {"checksumEqual": cks_ok, "checksumS": cks_s, "host": hck, "client2": cck, "pvpLines": pvp_n}
    obad += [] if cks_ok else [f"shared_checksum host {hck} != client2 {cck} {CHECKSUM_S} s after RESUME"]
    obad += [f"{G3B.PVP_LOG} lines host/client2 {pvp_n} since the relaunch (want 0 on both)"] if pvp_n != [0, 0] else []
    cell("resume_one_world", not obad, "; ".join(obad) or f"both in the battle at {SAVED_AT}, census equal on both ({len(cen[0])} "
         f"units), shared_checksum equal ({cks_s} s), 0 {G3B.PVP_LOG} lines on both since the relaunch")
    return True


def win_cells(host, c2, site, sq, m0, saved, client0, ev):
    """The win, both debriefings, the host's page 3, client2's OK first, then the host's. win_host_debrief ..
    win_alien_globe."""
    a = ev["win"] = {}
    G2F.kill_all(host, c2, 1, a, "kills")
    if "DebriefingState" not in stack(host):
        a["endTurn"] = c2.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        a["closeNext"] = BES.close_host_nextturn(host)
    ok, secs = wait(lambda: "DebriefingState" in stack(host), DEBRIEF_S)
    hdeb = host.cmd({"cmd": "debrief_state"})
    ev["hostDebrief"] = {k: v for k, v in hdeb.items() if k != "widgets"}
    if not ok:
        cell("win_host_debrief", False, f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
        block(["win_client_debrief", "win_client_return", "win_alien_globe"],
              "the host's debriefing never opened (win_host_debrief)")
        return
    a["flip"] = P3.to_page2(host)
    hp3 = G3E.page3(host)
    ev["hostPage3"] = hp3
    hbad = [f"debrief_state.{k}={hdeb.get(k)!r} (want {w!r})" for k, w in (("title", TITLE_WIN), ("displayOnly", False))
            if hdeb.get(k) != w]
    hbad += [f"page 3 not reached (page {hp3.get('page')}, onTop {hp3.get('onTop')})"] if hp3.get("page") != 2 else []
    hbad += [f"page 3 {k} {hp3.get(k)!r} (want false)" for k in ("sellVisible", "transferVisible") if hp3.get(k) is not False]
    cell("win_host_debrief", not hbad, "; ".join(hbad) or f"host DebriefingState {secs} s, {TITLE_WIN!r}, displayOnly false; page 3 Sell and "
         "Transfer hidden")
    cok, csecs = wait(lambda: (lambda d: d.get("shown") is True and d.get("onTop") is True and d.get("displayOnly") is True)(
        c2.cmd({"cmd": "debrief_state"})), CLIENT_DEBRIEF_S)
    hv, cv = BES.debrief_view(hdeb), BES.debrief_view(c2.cmd({"cmd": "debrief_state"}))
    ev["client2Debrief"] = cv
    cbad = [] if cok else [f"no client2 display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(c2)})"]
    cbad += [f"client2 {k}={cv.get(k)!r} != host {hv.get(k)!r}" for k in BES.DEBRIEF_FIELDS if cok and cv.get(k) != hv.get(k)]
    cell("win_client_debrief", not cbad, "; ".join(cbad) or f"client2 display-only debriefing {csecs} s, equal on DEBRIEF_FIELDS")
    # client2's OK once its world is adopted (the order G3E's win row uses)
    aok, asecs = wait(lambda: (BES.record(c2).get("worldAdopted") or 0) >= 1, ADOPT_S)
    cur_c = G3E.log_mark(c2)
    t_ok = time.time()
    pk = BES.press_ok(c2)
    csteps = G3E.client_back(c2, timeout=OK_S)
    gok, _gs = wait(lambda: BES.geo_clean(c2), max(0.0, OK_S - (time.time() - t_ok)))
    cev = G3E.ui_events(c2, cur_c)
    crec, csky, csides = BES.record(c2), G3E.sky_of(c2, client0["sky"]), G3E.side_flags(c2)
    csq = {sid: G3E.srec(c2, sid) for sid in sq}
    ev["client2Ok"] = {"adoptS": asecs, "adopted": aok, "press": pk, "steps": csteps, "geoClean": gok,
                       "geoS": round(time.time() - t_ok, 2), "stack": stack(c2), "events": cev[:16],
                       "debriefOkBranch": crec.get("debriefOkBranch"), "battleEnd": crec, "sky": csky, "sides": csides,
                       "sq": {sid: {k: csq[sid].get(k) for k in ("where", "missions", "dead")} for sid in sq},
                       "time": c2.ok({"cmd": "geo_state"}).get("time")}
    rbad = G3E.return_bad("win", gok, csq, csky, csides, sq, m0, cev)
    # then the host's OK: nothing dismissed until its globe is steady or an X-COM screen is pushed
    cur_h = G3E.log_mark(host)
    hk = BES.press_ok(host)
    hgok, hgs, pushed = G3E.host_back(host, cur_h, timeout=HOST_OK_S)
    cleanup = None if hgok else G2F.drain_host(host)
    hsides, hg, cg = G3E.side_flags(host), host.ok({"cmd": "geo_state"}), c2.ok({"cmd": "geo_state"})
    funds = host.cmd({"cmd": "pvp_funds_shown"})
    hb, cb = G3E.world_bases(hg), G3E.world_bases(cg)
    ev["hostOk"] = {"press": hk, "onGlobe": hgok, "geoS": hgs, "pushed": pushed, "cleanup": cleanup, "stack": stack(host),
                    "sides": hsides, "funds": {k: funds.get(k) for k in ("funds", "fundsShown", "alienHere")},
                    "bases": hb, "client2Bases": cb, "time": hg.get("time"), "events": G3E.ui_events(host, cur_h)[:16],
                    "battleEnd": BES.record(host)}
    # once both are back on the globe: the one world equal on both
    cks_ok, cks_s = wait(lambda: checksums_equal(host, c2), CHECKSUM_S)
    hck, cck = G3E.checksum(host), G3E.checksum(c2)
    ev["checksumAfterOks"] = {"equal": cks_ok, "s": cks_s, "host": hck, "client2": cck}
    adopted = BES.record(c2).get("worldAdopted")
    rbad += [f"client2 battleEnd.worldAdopted {adopted!r} (want 1)"] if (adopted or 0) < 1 else []
    rbad += [f"shared_checksum host {hck} != client2 {cck} {CHECKSUM_S} s after both OKs"] if not cks_ok else []
    cell("win_client_return", not rbad, "; ".join(rbad) or f"client2 geo_clean, no co-op dialog but {G3E.RETURN_CODE}; worldAdopted "
         f"{adopted}; shared_checksum equal ({cks_s} s); SQ in base with missions + 1; Skyranger {csky}; playsAliens false")
    gone, gone_s = wait(lambda: not G3E.has_site(host, site_id=site) and not G3E.has_site(c2, site_id=site), SITE_S)
    abad = [] if hgok or pushed else [f"host top {(stack(host) or [None])[-1]} {HOST_OK_S} s after its OK (want GeoscapeState)"]
    abad += [f"host pushed {pushed} since its OK (want none of X-COM's after-battle screens)"] if pushed else []
    abad += [f"host coop_sides.playsAliens {hsides.get('playsAliens')!r} (want true)"] if hsides.get("playsAliens") is not True else []
    abad += [f"host pvp_funds_shown.fundsShown {funds.get('fundsShown')!r} (want {G3E.FUNDS_SHOWN})"] \
        if funds.get("fundsShown") != G3E.FUNDS_SHOWN else []
    abad += [f"host bases {hb} != client2 bases {cb}"] if hb != cb or not hb else []
    abad += [] if gone else [f"after {SITE_S} s: host site {site} present {G3E.has_site(host, site_id=site)}, client2's copy "
                             f"present {G3E.has_site(c2, site_id=site)} (want both gone)"]
    cell("win_alien_globe", not abad, "; ".join(abad) or f"host on its globe ({hgs} s), no X-COM after-battle screen pushed, "
         f"playsAliens true, fundsShown {G3E.FUNDS_SHOWN}, bases equal on both {hb}; site {site} gone from both globes ({gone_s} s)")


def common_cell(host, c2, crash0, ev):
    desync(ev, host, c2)
    reads = ev.get("desyncReads", [])
    new = sorted(crash_set() - crash0)
    bad = [f"desyncSeen {nm} {v!r} at a read" for nm, v in reads if v is not False]
    bad += [f"{len(new)} new crash file(s) since the boot's start (first {os.path.basename(new[0])})"] if new else []
    bad += [f"hash after the first spine: {ev.get('hashAfterSpine')}"] if ev.get("hashAfterSpine") != "EQUAL" else []
    bad += [f"hash after RESUME: {ev.get('hashAfterResume', 'not reached')}"] if ev.get("hashAfterResume") != "EQUAL" else []
    bad += [f"client2 zero-disk: {session.save_files(c2.user_dir)}"] if session.save_files(c2.user_dir) else []
    cell("resume_common", not bad, "; ".join(bad) or f"desyncSeen false at {len(reads)} reads (host, client, client2), 0 new crash "
         "files, hash_now full EQUAL after the first spine and after RESUME, client2 zero-disk")


def run_boot(x, ev):
    host, client = x["host"], x["client"]
    crash0 = crash_set()
    _host0, client0, xb = bring_up(host, client, ev)
    site, sq, m0, saved = land_to_saved(host, client, xb, client0, ev)
    path = save_step(host, client, ev)
    p5 = {}
    try:
        save_shape_cells(path, saved, client0, p5)
    finally:
        evidence("save_shape", p5)
        row_verdict("save_shape")
        x["p5"] = True
    desync(ev, host, client)
    host, c2 = relaunch(x, ev)
    if resume_cells(host, c2, os.path.basename(path), saved, sq, ev):
        win_cells(host, c2, site, sq, m0, saved, client0, ev)
    else:
        block(ROWS["save_resume_win"][1:6], "the resumed battle never started (resumed)")
    common_cell(host, c2, crash0, ev)


def run():
    x = {"host": GameClient("host", None, make_user_dir(TAG + "_host")),
         "client": GameClient("client", None, make_user_dir(TAG + "_client")), "client2": None}
    ev, t0 = {}, time.time()
    try:
        run_boot(x, ev)
    except FixtureMiss as e:
        block(ALL_CELLS, f"boot ({str(e)[:200]})")
    except Exception as e:  # noqa: BLE001
        ev["error"] = f"{type(e).__name__}: {str(e)[:300]}"
        print(f"[ERROR] boot: {ev['error']}", flush=True)
        block(ALL_CELLS, f"error {ev['error']}")
    finally:
        ev["wall"] = round(time.time() - t0, 1)
        evidence("save_resume_win", ev)
        if not x.get("p5"):
            row_verdict("save_shape")
        row_verdict("save_resume_win")
        for gc in (x["client2"], x["client"], x["host"]):
            try:
                if gc is not None and gc.proc is not None and gc.proc is not getattr(gc, "_shutdown_proc", None):
                    gc.shutdown()
            except Exception as e:  # noqa: BLE001
                print(f"[ERROR] shutdown {gc.name}: {e}", flush=True)
    return t0


def main():
    t0 = run()
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== test_campaign_battle_resume: {len(RESULTS) - len(fails)}/{len(ALL_CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(ALL_CELLS) else 2)


if __name__ == "__main__":
    main()
