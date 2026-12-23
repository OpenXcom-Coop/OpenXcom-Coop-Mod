"""PvP campaign where the host plays the aliens (game mode 3): the saves of a battle on the host's one world.

The alien host's mid-battle save is the one world with its battle, with no record of a second world. The host loads it
from its load menu, a new X-COM player joins on an empty user dir, both are back in the battle at the saved turn, the
new X-COM player writes nothing, and the battle plays to its end on both machines. In an ironman campaign the battle
start rewrites the host's one campaign file, and the X-COM player's machine writes no save.

Rows and cells (host HostPlayer, client ClientPlayer, X-COM base XcomBase):
  resume (key 53361; user dirs host_aliens_saves_resume_host / _client / _client2): pvp_fixture.start_pvp_campaign(
    alien_player="host"), geo.slow_clock; pvp_fixture.stage_landing_host at XcomBase + (0.35, 0.10), client set_seed 1
    and confirm_landing, both in battle (<= 60 s), both briefings, both idle at turn 1; one walk of the client's
    lowest-id unit (the rejoin test's walk_far); the host's save_game_ui quick_battle (the battle's quick save), the new
    save file <= 30 s, read with PyYAML. Both shut down; a new host process on the host's user dir and a new client on
    an empty one; the host loads the save from its load menu and hosts; the new client joins (join_tcp, profile_ok);
    the host's RESUME in the lobby, then its RESUME on its wait dialog.
    save_one_world    (host file) coop_gamemode 3 (the body holds it; the header holds no other value), no
                      coopPvpBorrowed in the header, no coopClientSaves in the body; the body holds XcomBase and the battle
    resume_in_battle  (both) inBattle <= 60 s after the lobby's RESUME; after the wait dialog's RESUME both tops
                      BattlescapeState; the turn and side of the save; the census equal on both machines and to the
                      save's (faction 0 = the squad on seat 1, faction 1 on seat 0 without AI); hash_now full EQUAL
    resume_zero_disk  (client2) its user dir gained no save file by the end of the row
    resume_win        (both) every alien killed (the host's kill_units_real), the client's END TURN, the host's boxes
                      closed until its DebriefingState; the client's display-only debriefing, its world adopted; the
                      client's OK, then the host's; both on GeoscapeState <= 60 s after the host's OK; shared_checksum
                      equal <= 20 s after that
  ironman_autosave (key 53366; user dirs host_aliens_saves_ironman_autosave_host / _client): an ironman campaign, IRONMAN
    clicked on the difficulty screen, the host on the Alien team, every campaign name prompt answered IronAlien (the
    host's globe counts only once both prompts are answered); the landing as in resume; at turn 1 both user dirs read.
    ironman_turn1      (host) IronAlien.sav rewritten after the client's confirm_landing (mtime), its header ironman
                       true and no coopPvpBorrowed, its body holds the battle at turn 1; no other save file new or changed
                       in the host's user dir
    ironman_client_dir (client) no save file in its user dir

One PASS / FAIL line per cell, one EVIDENCE and one ROW line per row; every row runs after a failure (a cell whose
precondition was never reached FAILs "blocked: <why>"). A failing cell prints one CAPTURE line (stacks, battle_state,
coop_dialog_info, get_coop and the last 60 engine log lines of each machine). A bring-up miss prints one CAPTURE line and
FAILs that row's cells "boot". No skip path. Exit 0 only when every cell passes, else 2. Rows can be named on the
command line (default: both).

Run:  py -3 tools/coop_test/test_pvp_host_aliens_battle_saves.py [row ...]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yaml  # noqa: E402

from harness import GameClient, make_user_dir, cpu_load, LAND_LON, LAND_LAT  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_rejoin as CR  # noqa: E402
from test_pvp_host_aliens_landing import (safe, stack, top, q, in_battle, crash_set, checksum, log_lines,  # noqa: E402
                                          briefings, census, census_bad, x_base, Row, RESULTS)
from test_pvp_host_aliens_after_battle import wait, live_aliens, close_host_boxes, client_settle  # noqa: E402

KEY, KEY_IRON = "53361", "53366"
TAG = "host_aliens_saves"
BASE, HOST, CLIENT = "XcomBase", "HostPlayer", "ClientPlayer"
POINT, SEED = (0.35, 0.10), 1
IRON_NAME = "IronAlien"
IRON_LISTS = 2                        # the ironman campaign name prompts after BEGIN (vanilla asks twice)
IRON_SAVE = IRON_NAME + ".sav"
WAIT_CODES = (60, 62)
LEAVE_ALONE = ("SaveGameState", "LoadGameState", "CoopState", "BattlescapeState")
BOTH_IN_S, IDLE_S, SAVE_S, RESUME_S, PRESS_S, TOPS_S = 60, 30, 30, 60, 60, 60
DEBRIEF_S, CLIENT_DEBRIEF_S, ADOPT_S, GEO_S, CLEAN_S, LIST_S, MENU_S = 60, 20, 30, 60, 20, 120, 30
ROWS = {
    "resume": ["save_one_world", "resume_in_battle", "resume_zero_disk", "resume_win"],
    "ironman_autosave": ["ironman_turn1", "ironman_client_dir"],
}
SHUT_RC = (0, 1, -9, 9, 15, None, 3221226505, -1073740791)


# ---------------------------------------------------------------- reads (never raise)
def snap(gc):
    b = safe(lambda: battle_state(gc), {})
    return {"inBattle": b.get("inBattle"), "phase": b.get("phase"), "turn": b.get("turn"), "side": b.get("side"),
            "battleId": (b.get("authority") or {}).get("battleId"), "mapFingerprint": b.get("mapFingerprint"),
            "missionType": b.get("missionType")}


def idle(gc):
    """Top BattlescapeState, no SaveGameState or CoopState on the stack, the battle not busy."""
    s, b = stack(gc), safe(lambda: battle_state(gc), {})
    return (bool(s) and s[-1] == "BattlescapeState" and not any(x in ("SaveGameState", "CoopState") for x in s)
            and not b.get("isBusy") and b.get("pendingStates") == 0)


def side(gc):
    b = safe(lambda: battle_state(gc), {})
    return (b.get("turn"), b.get("side"))


def files(gc):
    """The save files under the user dir (.sav / .asav / .data): {relative path: (size, mtime)}."""
    out = {}
    for rel in safe(lambda: session.save_files(gc.user_dir), []):
        try:
            st = os.stat(os.path.join(gc.user_dir, rel))
            out[rel] = (st.st_size, st.st_mtime)
        except OSError:
            pass
    return out


def changed(gc, before):
    return sorted(f for f, v in files(gc).items() if before.get(f) != v)


def read_save(path):
    """(header, body) of a save: its first and second YAML documents."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        docs = list(yaml.load_all(f.read(), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)))
    header = docs[0] if docs and isinstance(docs[0], dict) else {}
    body = docs[1] if len(docs) > 1 and isinstance(docs[1], dict) else {}
    return header, body


def snapshot(tag, *machines):
    """One CAPTURE line: stack, battle_state, coop_dialog_info, get_coop and the last 60 engine log lines of each."""
    cap = {}
    for gc in machines:
        if gc is None:
            continue
        bs = safe(lambda gc=gc: battle_state(gc), {})
        cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn",
                                                                             "isBusy", "pendingStates")},
                        "coop_dialog_info": q(gc, "coop_dialog_info"), "get_coop": q(gc, "get_coop"),
                        "log_tail": log_lines(gc)[-60:]}
    print(f"CAPTURE {tag}: {json.dumps(cap, sort_keys=True, default=str)}", flush=True)


def check(row, name, bad, good, *machines):
    row.check(name, bad, good)
    if bad:
        snapshot(f"{row.name}.{name}", *machines)


# ---------------------------------------------------------------- shared steps
def land(row, host, client, ctx):
    """stage_landing_host, the client's set_seed + confirm_landing, both in battle, both briefings, both idle at turn
    1. Returns True or why the battle did not start."""
    st = PF.stage_landing_host(host, client, ctx["x"], POINT)
    ctx["squad"] = st["squad"]
    row.ev["landing"] = st
    q(host, "set_seed", seed=SEED)
    q(client, "set_seed", seed=SEED)
    ctx["tConfirm"] = time.time()
    row.ev["confirm"] = q(client, "confirm_landing")
    ok, secs = wait(lambda: in_battle(host) and in_battle(client), BOTH_IN_S)
    spine = briefings(host, client) if ok else "not both inBattle"
    calm = wait(lambda: idle(host) and idle(client) and side(host) == (1, 0), IDLE_S, 0.2)[0] if spine is True else False
    row.ev["entry"] = {"bothIn": ok, "secs": secs, "spine": spine, "idle": calm, "side": [side(host), side(client)]}
    if spine is not True:
        return spine
    return True if calm else f"not both idle at (1, 0) within {IDLE_S} s ({side(host)}, {stack(host)}, {stack(client)})"


def kill_aliens(host, client):
    aliens = live_aliens(host)
    r = q(host, "battle_action", action="kill_units_real", units=aliens)
    boxes = close_host_boxes(host, 10)
    ok, secs, _s = safe(lambda: BES.chain_settled(host, client, want_live=0, timeout=30), (False, None, None))
    return {"aliens": aliens, "resp": {k: r.get(k) for k in ("ok", "error")}, "boxes": boxes, "settled": ok,
            "live": live_aliens(host)}


def to_debriefing(host, client):
    """The client's END TURN, then the host's next-turn and info boxes closed until its DebriefingState."""
    q(client, "battle_action", action="end_turn_button")
    t0 = time.time()
    while time.time() - t0 < DEBRIEF_S and "DebriefingState" not in stack(host):
        if top(host) in ("NextTurnState", "InfoboxOKState"):
            q(host, "dismiss_popup")
        time.sleep(0.2)
    return "DebriefingState" in stack(host)


def both_to_globe(host, client, secs):
    """Plain popups dismissed on both machines (CoopState, SaveGameState, LoadGameState and the battle left alone)
    until both tops are GeoscapeState (<= secs). Returns (reached, seconds, the screens dismissed)."""
    seen, t0 = [], time.time()
    while time.time() - t0 < secs:
        tops = {gc.name: top(gc) for gc in (host, client)}
        if all(t == "GeoscapeState" for t in tops.values()):
            break
        for gc in (host, client):
            t = tops[gc.name]
            if t and t != "GeoscapeState" and t not in LEAVE_ALONE:
                seen.append((gc.name, t))
                q(gc, "dismiss_popup")
        time.sleep(0.3)
    reached = top(host) == "GeoscapeState" and top(client) == "GeoscapeState"
    return reached, round(time.time() - t0, 2), seen[:24]


# ---------------------------------------------------------------- resume
def save_battle(row, host, client, ctx):
    """One walk of the client's lowest-id unit, then the host's quick save of the battle. Returns the save's path or
    raises."""
    units = sorted(u["id"] for u in battle_state(host).get("units") or [] if u.get("faction") == 0 and not u.get("isOut"))
    wev = row.ev.setdefault("walk", {"unit": units[0] if units else None})
    if units:
        wev["last"] = safe(lambda: CR.walk_far(host, client, units[0], wev), {})
    wev["idle"] = wait(lambda: idle(host) and idle(client), IDLE_S, 0.2)[0]
    ctx["saved"] = {"host": snap(host), "client": snap(client), "census": census(host)}
    before = files(host)
    row.ev["saveReply"] = q(host, "save_game_ui", type="quick_battle")
    ok, secs = wait(lambda: changed(host, before), SAVE_S, 0.2)
    new = changed(host, before)
    done = wait(lambda: idle(host), SAVE_S, 0.2)[0]
    row.ev["save"] = {"new": new, "secs": secs, "hostIdle": done, "saved": ctx["saved"]}
    if not ok or len(new) != 1:
        raise RuntimeError(f"the host's quick save: files new or changed {new} within {SAVE_S} s (want one)")
    return os.path.join(host.user_dir, new[0])


def save_cell(row, path, host):
    try:
        header, body = read_save(path)
    except Exception as e:  # noqa: BLE001
        return check(row, "save_one_world", [f"the save could not be read: {type(e).__name__}: {str(e)[:200]}"], "", host)
    bases = [b.get("name") for b in body.get("bases") or []]
    bg = body.get("battleGame")
    row.ev["file"] = {"name": os.path.basename(path), "header": {k: v for k, v in header.items() if k != "mods"},
                      "body": {"coop_gamemode": body.get("coop_gamemode"), "no_bases": body.get("no_bases"),
                               "bases": bases, "battleGame": isinstance(bg, dict),
                               "battleTurn": bg.get("turn") if isinstance(bg, dict) else None,
                               "coopClientSaves": "coopClientSaves" in body}}
    bad = [] if body.get("coop_gamemode") == 3 else [f"body coop_gamemode {body.get('coop_gamemode')!r} (want 3)"]
    bad += [f"header coop_gamemode {header.get('coop_gamemode')!r}"] if header.get("coop_gamemode") not in (None, 3) else []
    bad += [f"header coopPvpBorrowed {header.get('coopPvpBorrowed')!r}"] if "coopPvpBorrowed" in header else []
    bad += [f"body coopClientSaves ({len(body.get('coopClientSaves') or [])} entries)"] if "coopClientSaves" in body else []
    bad += [] if BASE in bases else [f"body bases {bases} (want {BASE})"]
    bad += [] if isinstance(bg, dict) else ["no battleGame in the body"]
    check(row, "save_one_world", bad, f"{os.path.basename(path)}: coop_gamemode 3, no coopPvpBorrowed, no coopClientSaves, "
                                      f"bases {bases}, the battle at turn {bg.get('turn') if isinstance(bg, dict) else None}",
          host)


def relaunch(row, ctx):
    """Both shut down; a new host process on the host's user dir, a new client on an empty user dir."""
    host, client = ctx["host"], ctx["client"]
    for gc in (client, host):
        safe(lambda gc=gc: gc.shutdown(expected_returncodes=SHUT_RC), 0)
    host = ctx["host"] = GameClient("host", None, host.user_dir)
    c2 = ctx["client"] = GameClient("client2", None, make_user_dir(f"{TAG}_resume_client2"))
    for gc in (host, c2):
        gc.spawn()
        gc.connect()
    ctx["c2Files0"] = files(c2)
    return host, c2


def resume(row, host, c2, save_name):
    """The host's menu load, its host window, the new client's join, the lobby's RESUME; both inBattle (<= RESUME_S);
    the wait dialog's RESUME; both tops BattlescapeState. Returns (in battle, seconds after the lobby's RESUME)."""
    ev = row.ev.setdefault("resume", {})
    host.ok({"cmd": "load_save_menu", "file": save_name})
    host.wait_for("host window (battle resume)", lambda: session.has_state(host, "HostMenu") or None, timeout=MENU_S)
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": KEY, "player": HOST})
    host.wait_for("resume lobby", lambda: session.has_state(host, "LobbyMenu") or None, timeout=MENU_S)
    ev["lobbyMode"] = q(host, "lobby_state").get("lobbyMode")
    c2.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEY, "player": CLIENT})
    c2.wait_for("client resume lobby", lambda: session.has_state(c2, "LobbyMenu") or None, timeout=MENU_S)

    def roster():
        for gc in (host, c2):
            if session.has_state(gc, "Profile"):
                q(gc, "profile_ok")
        ls = q(host, "lobby_state")
        return ls if (ls.get("hostRowName") or "").strip() and (ls.get("clientRowName") or "").strip() else None
    host.wait_for("resume lobby roster", roster, timeout=MENU_S)
    ev["roster"] = {k: q(host, "lobby_state").get(k) for k in ("hostRowName", "clientRowName", "startEligible")}
    session.resume_campaign_via_button(host, CLIENT)
    both, secs = wait(lambda: in_battle(host) and in_battle(c2), RESUME_S, 0.25)
    ev.update(inBattle=both, inBattleS=secs, resumeAck=q(host, "get_coop").get("resumeAck"),
              afterLobby={"host": stack(host), "client2": stack(c2)})
    if not both:
        return False, secs
    d = q(host, "coop_dialog_info")
    ev["dialog"] = {k: d.get(k) for k in ("code", "title", "backVisible")}
    ev["press"] = safe(lambda: session.press_back_when_shown(host, "host RESUME", codes=WAIT_CODES, timeout=PRESS_S))
    tops, ts = wait(lambda: top(host) == "BattlescapeState" and top(c2) == "BattlescapeState", TOPS_S, 0.25)
    ev.update(tops=tops, topsS=ts, idle=wait(lambda: idle(host) and idle(c2), IDLE_S, 0.2)[0],
              reopened=[s for gc in (host, c2) for s in stack(gc) if s in ("BriefingState", "InventoryState")])
    return True, secs


def resume_cell(row, host, c2, ctx, both, secs):
    saved, ev = ctx["saved"], row.ev["resume"]
    if not both:
        return check(row, "resume_in_battle", [f"not both inBattle {RESUME_S} s after the lobby's RESUME (host {stack(host)}, "
                                               f"client2 {stack(c2)})"], "", host, c2)
    now = {"host": snap(host), "client2": snap(c2)}
    ev["battle"] = now
    bad = [] if ev.get("tops") else [f"tops host {top(host)} client2 {top(c2)} {TOPS_S} s after the wait dialog's RESUME"]
    bad += [f"{nm} turn / side {(s['turn'], s['side'])} (want the save's {(saved['host']['turn'], saved['host']['side'])})"
            for nm, s in now.items() if (s["turn"], s["side"]) != (saved["host"]["turn"], saved["host"]["side"])]
    bad += census_bad(host, c2, ctx["squad"])
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop")) for u in cen)  # noqa: E731
    bad += [f"census {key(census(host))} != the save's {key(saved['census'])}"] if key(census(host)) != key(saved["census"]) else []
    try:
        session.assert_hash_clean(host, c2, full=True)
        ev["hash"] = "EQUAL"
    except Exception as e:  # noqa: BLE001
        ev["hash"] = str(e)[:300]
        bad.append(f"hash_now full: {str(e)[:300]}")
    check(row, "resume_in_battle", bad, f"both inBattle {secs} s after the lobby's RESUME, tops BattlescapeState, turn / side "
                                        f"{(now['host']['turn'], now['host']['side'])} as saved, census equal, hash EQUAL",
          host, c2)


def win_cell(row, host, c2, ctx):
    rec = row.ev.setdefault("win", {})
    rec["kill"] = kill_aliens(host, c2)
    reached = to_debriefing(host, c2)
    hd = q(host, "debrief_state")
    rec["hostDebrief"] = {k: hd.get(k) for k in ("shown", "displayOnly", "title")}
    if not reached or not hd.get("shown"):
        return check(row, "resume_win", [f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})"], "", host, c2)
    cok, csecs = wait(lambda: q(c2, "debrief_state").get("shown") is True and q(c2, "debrief_state").get("displayOnly") is True,
                      CLIENT_DEBRIEF_S, 0.25)
    aok, asecs = wait(lambda: (BES.record(c2).get("worldAdopted") or 0) >= 1, ADOPT_S, 0.25)
    rec.update(clientDebrief=cok, clientDebriefS=csecs, adopted=aok, adoptS=asecs)
    rec["clientOk"] = BES.press_ok(c2)
    client_settle(c2, rec)
    rec["hostOk"] = BES.press_ok(host)
    on_globe, gsecs, seen = both_to_globe(host, c2, GEO_S)
    same, csum = wait(lambda: checksum(host) and checksum(host) == checksum(c2), CLEAN_S, 0.5)
    rec.update(globe=on_globe, globeS=gsecs, dismissed=seen, checksumS=csum, stacks=[stack(host), stack(c2)])
    bad = [] if hd.get("displayOnly") is False else [f"host displayOnly {hd.get('displayOnly')!r}"]
    bad += [] if cok else [f"no client2 display-only DebriefingState within {CLIENT_DEBRIEF_S} s (stack {stack(c2)})"]
    bad += [] if aok else [f"client2 battleEnd.worldAdopted {BES.record(c2).get('worldAdopted')!r} after {ADOPT_S} s"]
    bad += [f"{n} OK not pressed: {rec[k].get('note')}" for n, k in (("client2", "clientOk"), ("host", "hostOk"))
            if not rec[k].get("pressed")]
    bad += [] if on_globe else [f"not both on GeoscapeState {GEO_S} s after the host's OK (host {stack(host)}, client2 "
                                f"{stack(c2)})"]
    bad += [] if same else [f"checksums differ host {checksum(host)} client2 {checksum(c2)} {CLEAN_S} s after"]
    check(row, "resume_win", bad, f"both debriefings, client2 OK then host OK, both on GeoscapeState {gsecs} s after the "
                                  f"host's OK, checksums equal {csum} s after", host, c2)


def row_resume(row, host, client, ctx):
    spine = land(row, host, client, ctx)
    if spine is not True:
        snapshot("resume entry", host, client)
        return row.block(ROWS["resume"], f"the battle did not start: {spine}")
    try:
        path = save_battle(row, host, client, ctx)
    except Exception as e:  # noqa: BLE001
        snapshot("resume save", host, client)
        return row.block(ROWS["resume"], f"save: {type(e).__name__}: {str(e)[:300]}")
    save_cell(row, path, host)
    host, c2 = relaunch(row, ctx)
    try:
        both, secs = resume(row, host, c2, os.path.basename(path))
    except Exception as e:  # noqa: BLE001
        snapshot("resume load", host, c2)
        row.block(["resume_in_battle", "resume_win"], f"resume: {type(e).__name__}: {str(e)[:300]}")
        both = None
    if both is not None:
        resume_cell(row, host, c2, ctx, both, secs)
        if both:
            win_cell(row, host, c2, ctx)
        else:
            row.block(["resume_win"], "the resumed battle never started on both machines")
    gained = changed(c2, ctx["c2Files0"])
    row.ev["client2Files"] = sorted(files(c2))
    check(row, "resume_zero_disk", [f"client2's user dir gained {gained}"] if gained else [],
          f"client2's user dir gained no save file (stack {stack(c2)[-1:]})", host, c2)


# ---------------------------------------------------------------- ironman_autosave
def widgets_settled(gc, name, timeout):
    def ok():
        r = q(gc, "list_widgets")
        ws = [w for w in r.get("widgets") or [] if w.get("interactive")]
        return bool(name in (r.get("state") or "") and ws and all(w.get("hidden") is False for w in ws))
    return wait(ok, timeout, 0.1)[0]


def start_ironman(host, client, ev):
    """A new ironman campaign: IRONMAN clicked on the difficulty screen, the host on the Alien team, the client's base,
    the host's BEGIN, every campaign name prompt answered IRON_NAME. The host's globe shows for a few frames between
    the two prompts, so it counts only once IRON_LISTS prompts are answered. Raises on a miss."""
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState") or None)
    if not widgets_settled(host, "NewGameState", 10):
        raise RuntimeError(f"NewGameState widgets never settled ({stack(host)})")
    time.sleep(0.2)
    ev["ironmanClick"] = q(host, "click_widget", match="ironman").get("ok")
    time.sleep(0.3)
    ev["ironmanToggle"] = [(w.get("text"), w.get("visible")) for w in q(host, "list_widgets").get("widgets") or []
                           if "IRONMAN" in (w.get("text") or "").upper()]
    if not ev["ironmanClick"] or not ev["ironmanToggle"]:
        raise RuntimeError(f"IRONMAN click {ev['ironmanClick']} toggle {ev['ironmanToggle']}")
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu") or None)
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": KEY_IRON, "player": HOST})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu") or None)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEY_IRON, "player": CLIENT})
    client.wait_for("client lobby", lambda: session.has_state(client, "LobbyMenu") or None, timeout=120)
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile") or None)
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("start eligible", lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    host.wait_for("START CAMPAIGN shown", lambda: host.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None,
                  timeout=10)
    ev["gamemode"] = host.ok({"cmd": "lobby_set_team", "row": PF.row_for(host, HOST), "team": "Alien"}).get("gamemode")
    session.start_campaign_via_button(host)
    client.wait_for("base placement", lambda: session.has_state(client, "BuildNewBaseState") or None, timeout=60)
    if not client.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": BASE}).get("ok"):
        client.ok({"cmd": "place_first_base", "lon": 0.706, "lat": -0.507, "name": BASE})
    session.press_back_when_shown(host, "host BEGIN", codes=WAIT_CODES)
    answered = [0]

    def geo_top():
        if top(host) == "ListSaveState" and answered[0] < 3:
            widgets_settled(host, "ListSaveState", 5)
            q(host, "list_save_confirm", name=IRON_NAME)
            answered[0] += 1
            time.sleep(0.3)
        return top(host) == "GeoscapeState" and top(client) == "GeoscapeState" and answered[0] >= IRON_LISTS
    ok, secs = wait(geo_top, LIST_S, 0.2)
    ev.update(answered=answered[0], geoS=secs)
    if not ok:
        raise RuntimeError(f"no clean geoscape after BEGIN (host {stack(host)}, client {stack(client)}, "
                           f"{answered[0]} name prompts answered)")
    time.sleep(1.0)
    geo.slow_clock(host, client)


def row_ironman_autosave(row, host, client, ctx):
    files0 = {"host": files(host), "client": files(client)}
    row.ev["files0"] = {n: sorted(v) for n, v in files0.items()}
    spine = land(row, host, client, ctx)
    if spine is not True:
        snapshot("ironman_autosave entry", host, client)
        return row.block(ROWS["ironman_autosave"], f"the battle did not start: {spine}")
    t_c = ctx["tConfirm"]
    fh, fc = files(host), files(client)
    ch = changed(host, files0["host"])
    iron = next((f for f in fh if os.path.basename(f) == IRON_SAVE), None)
    rec = row.ev.setdefault("turn1", {"side": side(host), "hostChanged": ch, "clientFiles": sorted(fc),
                                      "ironSave": iron, "mtimeAfterConfirm": round(fh[iron][1] - t_c, 3) if iron else None})
    bad = []
    if not iron:
        bad.append(f"no {IRON_SAVE} in the host's user dir {sorted(fh)}")
    else:
        bad += [] if fh[iron][1] > t_c else [f"{IRON_SAVE} mtime {round(fh[iron][1] - t_c, 3)} s from the confirm (want newer)"]
        try:
            header, body = read_save(os.path.join(host.user_dir, iron))
            bg = body.get("battleGame")
            rec["header"] = {k: header.get(k) for k in ("name", "ironman", "turn", "mission")}
            rec["coopPvpBorrowed"] = "coopPvpBorrowed" in header
            rec["battleTurn"] = bg.get("turn") if isinstance(bg, dict) else None
            bad += [] if header.get("ironman") is True else [f"header ironman {header.get('ironman')!r} (want true)"]
            bad += [f"header coopPvpBorrowed {header.get('coopPvpBorrowed')!r}"] if "coopPvpBorrowed" in header else []
            bad += [] if isinstance(bg, dict) and bg.get("turn") == 1 else [
                f"body battleGame turn {rec['battleTurn']!r} (want the battle at turn 1)"]
        except Exception as e:  # noqa: BLE001
            bad.append(f"{IRON_SAVE} could not be read: {type(e).__name__}: {str(e)[:200]}")
    others = [f for f in ch if f != iron]
    bad += [f"other save file(s) new or changed in the host's user dir: {others}"] if others else []
    check(row, "ironman_turn1", bad, f"{IRON_SAVE} rewritten {rec['mtimeAfterConfirm']} s after the confirm, ironman true, "
                                     f"no coopPvpBorrowed, the battle at turn 1; no other save file", host, client)
    check(row, "ironman_client_dir", [f"save file(s) in the client's user dir: {sorted(fc)}"] if fc else [],
          f"no save file in the client's user dir at {side(client)}", host, client)


# ---------------------------------------------------------------- boots
def check_sides(host, client):
    hs, x = q(host, "coop_sides"), x_base(client)
    bad = [] if q(host, "get_coop").get("gamemode") == 3 else [f"gamemode {q(host, 'get_coop').get('gamemode')}"]
    bad += [] if hs.get("oneWorld") and hs.get("playsAliens") else [f"host coop_sides {hs}"]
    bad += [] if q(client, "get_coop").get("campaignReplica") else ["client is not a campaign replica"]
    bad += [] if x and any("SKYRANGER" in (c.get("type") or "") for c in x.get("crafts") or []) else [f"no {BASE} Skyranger"]
    if bad:
        raise RuntimeError("; ".join(bad))
    return x


def bring_up_resume(host, client, ev):
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    geo.slow_clock(host, client)
    return check_sides(host, client)


def bring_up_iron(host, client, ev):
    for gc in (host, client):
        gc.spawn()
        gc.connect(timeout=240)
    start_ironman(host, client, ev)
    return check_sides(host, client)


def run_row(name):
    host = GameClient("host", None, make_user_dir(f"{TAG}_{name}_host"))
    client = GameClient("client", None, make_user_dir(f"{TAG}_{name}_client"))
    ctx, row, t_row, err = {"host": host, "client": client}, Row(name, ROWS[name]), time.time(), None
    row.ev["crash0"] = len(crash_set())
    try:
        ctx["x"] = BRING_UP[name](host, client, row.ev)
    except Exception as e:  # noqa: BLE001
        snapshot(f"boot {name}", host, client)
        row.block(ROWS[name], f"boot: {type(e).__name__}: {str(e)[:300]}")
        ctx["x"] = None
    if ctx["x"] is not None:
        try:
            ROW_FNS[name](row, host, client, ctx)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:400]}"
            snapshot(name, ctx["host"], ctx["client"])
    row.ev["newCrash"] = len(crash_set()) - row.ev["crash0"]
    row.ev["wallS"] = round(time.time() - t_row, 1)
    row.finish(err)
    for gc in (ctx["client"], ctx["host"]):
        safe(lambda gc=gc: gc.shutdown(expected_returncodes=SHUT_RC), 0)


BRING_UP = {"resume": bring_up_resume, "ironman_autosave": bring_up_iron}
ROW_FNS = {"resume": row_resume, "ironman_autosave": row_ironman_autosave}


def main():
    wanted = sys.argv[1:] or list(ROWS)
    t0 = time.time()
    for name in ROWS:
        if name in wanted:
            run_row(name)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: battle saves on the host's one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
