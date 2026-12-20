"""PvP campaign where the host plays the aliens (game mode 3): saves made during the start, on the host's one world.

A save made before the X-COM player's first base reached the host's world (SAVE & QUIT on the base wait dialog, or
the first autosave after a host crash) holds no base at month -1 and resumes as a new start: the X-COM client places
its base again and month zero runs on the host after RESUME. A save made after the base merged and before RESUME
resumes with month zero still to run on the host, once. An ironman host is asked for its campaign name as today.

Each row boots its own campaign through pvp_fixture.start_pvp_campaign_steps(alien_player="host") (ironman_start
through the same steps by hand, with IRONMAN clicked on the difficulty screen). A relaunch starts a new host process
on the same user dir and a new client process on a fresh one; the resume goes through the host's menu load, the host
window, the client's join and the real RESUME button, as session.resume_campaign does.

Rows and cells:
  save_quit_before_placement (key 53319, reload 53320): host SAVE & QUIT on its wait dialog while the client sits in
    BuildNewBaseState
    sq_file           the save (header and body) holds 0 bases, monthsPassed -1, coop_gamemode 3, no_bases false, no
                      coopClientSaves and no AlienHQ
    sq_menu           host on MainMenuState; the client shows a co-op dialog after the host left, then the main menu
    resume_placement_client  after RESUME CAMPAIGN the client's top is BuildNewBaseState with no world loaded first
    resume_placement_host    host top CoopState 60, not ready (RESUME hidden)
    resume_start      the client places its base, the host presses through, both reach the geoscape; host saveID =
                      the file's
    merged, month_zero_once, one_world, running   as in test_pvp_host_aliens_start.py
  crash_before_placement (key 53321, reload 53322): the host process is killed while the client places
    start_file        the host's _autogeo_.asav holds 0 bases at monthsPassed -1
    then the host loads _autogeo_.asav; sq_menu's client half, the resume cells as above
  merged_then_save_quit (key 53323, reload 53324): the client is killed after its base merged; host SAVE & QUIT on the
    dialog the drop shows; relaunch, resume, the client joins, the host presses through
    month_zero_on_host  host monthsPassed 0; funds = the file's funds minus XcomBase's month-zero charge, once
    client_month      client monthsPassed 0, campaignReplica true
    missions_equal    client alien mission ids = the host's
    checksum_equal    world checksums equal within CHECKSUM_S
    no_local_month_zero  client alien mission ids = the host's after the client's adoption (a month zero on the
                      client rolls other missions)
  ironman_start (key 53325): ironman host
    ironman_lists     the host pushed ListSaveState exactly IRONMAN_LISTS times, the client never; the host's save
                      folder holds the campaign's files and _autogeo_.asav only
    month_zero_once   as above
  month_zero_event (only with OXC_ROSIGMA_MOD set; otherwise the row prints NOT RUN and has no cell)
    month_zero_event  ROSIGMA's month-zero choice window shows on the X-COM client only

One PASS / FAIL line per cell, one EVIDENCE line per row; every row runs after a failure, and a cell whose
precondition was not reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_resume.py [row ...]
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import yaml  # noqa: E402

from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
import test_pvp_host_aliens_start as HA  # noqa: E402

KEYS = {"save_quit_before_placement": ("53319", "53320"), "crash_before_placement": ("53321", "53322"),
        "merged_then_save_quit": ("53323", "53324"), "ironman_start": ("53325", "53326"),
        "month_zero_event": ("53327", "53328")}
SAVE = "host_aliens_start"
AUTOSAVE = "_autogeo_.asav"
IRONMAN_NAME, IRONMAN_LISTS = "IronAliens", 2
MENU_S, RESUME_S = 60, 60
CLIENT, BASE = HA.CLIENT, HA.BASE
q, top, stack, geo, wait, side = HA.q, HA.top, HA.stack, HA.geo, HA.wait, HA.side


def save_dir(gc):
    return os.path.join(gc.user_dir, "xcom1")


def read_save(path):
    """(text, fields, bases): the save's text, its header and body keys merged (header wins), its body's base list."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    docs = [d for d in yaml.load_all(text, Loader=loader) if isinstance(d, dict)]
    fields = {}
    for d in reversed(docs):
        fields.update(d)
    body = docs[-1] if docs else {}
    return text, fields, body.get("bases") or []


def start_file_bad(path):
    """Problems with a save made before the X-COM player's first base reached the host's world."""
    if not os.path.exists(path):
        return [f"no file {path}"], {}
    text, f, bl = read_save(path)
    ev = {"bases": [b.get("name") for b in bl], "monthsPassed": f.get("monthsPassed"),
          "coop_gamemode": f.get("coop_gamemode"), "no_bases": f.get("no_bases"), "saveID": f.get("saveID"),
          "coopClientSaves": "coopClientSaves" in text, "AlienHQ": HA.ALIEN_HQ in text}
    bad = [] if not bl else [f"{len(bl)} bases {ev['bases']} (want 0)"]
    bad += [] if f.get("monthsPassed") == -1 else [f"monthsPassed {f.get('monthsPassed')!r} (want -1)"]
    bad += [] if f.get("coop_gamemode") == 3 else [f"coop_gamemode {f.get('coop_gamemode')!r} (want 3)"]
    bad += [] if f.get("no_bases") is False else [f"no_bases {f.get('no_bases')!r} (want false)"]
    bad += ["coopClientSaves present"] if ev["coopClientSaves"] else []
    bad += [f"{HA.ALIEN_HQ} present"] if ev["AlienHQ"] else []
    return bad, ev


def save_quit(host, name):
    """Press SAVE & QUIT on the host's top wait dialog and save as `name`; the host reaches its main menu."""
    r = q(host, "coop_dialog_save_quit")
    if not r.get("ok"):
        raise RuntimeError(f"SAVE & QUIT refused: {r} (dialog {HA.dialog(host)})")
    host.wait_for("save list", lambda: session.has_state(host, "ListSaveState") or None, timeout=30, interval=0.2)
    host.ok({"cmd": "list_save_confirm", "name": name})
    host.wait_for("host main menu after SAVE & QUIT", lambda: top(host) == "MainMenuState" or None, timeout=MENU_S,
                  interval=0.2)


def client_to_menu(client, mark):
    """The client after the host left: wait for its main menu, pressing a shown co-op dialog's button on the way.
    Returns (reached, dialog seen, its pushes since mark)."""
    seen = {"dialog": None}

    def step():
        st = stack(client)
        if st[-1:] == ["CoopState"]:
            d = HA.dialog(client)
            seen["dialog"] = seen["dialog"] or d
            if d.get("backVisible") is True:
                q(client, "coop_dialog_back")
        return st[-1:] == ["MainMenuState"]
    ok, _ = wait(step, MENU_S, 0.3)
    return bool(ok), seen["dialog"], HA.pushes(client, mark)


def relaunch_host(row):
    """A new host process on the old host's user dir (it keeps the saves)."""
    old = row.host
    HA.safe(lambda: old.shutdown(expected_returncodes=(0, 1, -9, 9, 15, None)), 0)
    row.host = GameClient("host", None, old.user_dir)
    row.host.spawn(); row.host.connect()
    return row.host


def relaunch_client(row, label):
    old = row.client
    HA.safe(lambda: old.shutdown(expected_returncodes=(0, 1, -9, 9, 15, None)), 0)
    row.client = GameClient("client", None, make_user_dir(f"pvpha_{row.name}_{label}"))
    row.client.spawn(); row.client.connect()
    return row.client


def resume_lobby(row, save_file, port):
    """session.resume_campaign up to the RESUME button: menu load, host window, resume lobby, the client's join, the
    roster, the real RESUME button. Returns the client's log mark taken before the join."""
    host, client = row.host, row.client
    host.ok({"cmd": "load_save_menu", "file": save_file})
    host.wait_for("host window (resume)", lambda: session.has_state(host, "HostMenu") or None, timeout=30)
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": port, "player": HA.HOST})
    host.wait_for("resume lobby", lambda: session.has_state(host, "LobbyMenu") or None, timeout=30)
    row.ev["resumeLobbyMode"] = q(host, "lobby_state").get("lobbyMode")
    mark = HA.log_mark(client)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": CLIENT})
    client.wait_for("client resume lobby", lambda: session.has_state(client, "LobbyMenu") or None, timeout=60)

    def roster_ready():
        HA.close_profiles(host, client)
        ls = host.cmd({"cmd": "lobby_state"})
        return ls if (ls.get("hostRowName", "").strip() and ls.get("clientRowName", "").strip()) else None
    host.wait_for("resume lobby roster", roster_ready, timeout=30)
    session.resume_campaign_via_button(host, CLIENT)
    return mark


def resume_cells(row, save_id, port, save_file):
    """After a save made before the first base: resume, place, press through; the resume cells."""
    host = relaunch_host(row)
    client = relaunch_client(row, "reload")
    mark = resume_lobby(row, save_file, port)

    def settled():
        HA.close_profiles(host, client)
        t = top(client)
        return t if t in ("BuildNewBaseState", "GeoscapeState") or (t == "CoopState" and HA.dialog(client).get("code")
                                                                     == HA.CLIENT_HOLD) else None
    t, s = wait(settled, RESUME_S, 0.25)
    cp = HA.pushes(client, mark)
    hs, cs = side(host), side(client)
    row.ev.update(afterResumeButton={"clientTop": t, "s": s, "clientPushes": cp[-20:], "host": hs, "client": cs})
    before = cp[:cp.index("BuildNewBaseState")] if "BuildNewBaseState" in cp else cp
    row.check("resume_placement_client", ([] if t == "BuildNewBaseState" else
                                          [f"client top {t!r} within {RESUME_S} s ({cs['stack']})"]) +
              (["the client loaded a world first (LoadGameState)"] if "LoadGameState" in before else []),
              f"client on BuildNewBaseState after {s} s, no world loaded first")
    d = hs["dialog"]
    row.check("resume_placement_host", [] if hs["stack"][-1:] == ["CoopState"] and d.get("code") == HA.WAIT_BASES
              and d.get("backVisible") is False else [f"host top {hs['stack'][-1:]} dialog {d} (want the "
                                                       f"{HA.WAIT_BASES}, RESUME hidden)"],
              f"host waits in the {HA.WAIT_BASES}, not ready")
    if t != "BuildNewBaseState":
        raise RuntimeError(f"the resumed client is not placing a base (top {t!r})")
    HA.place_base(client)
    naming = HA.at_naming(client)
    mbad, merged, ms = HA.wait_merged(host, naming)
    codes, done, ps = HA.press_through(host, client)
    up, us = wait(lambda: top(client) == "GeoscapeState", HA.GEO_S)
    sid = q(host, "get_coop").get("saveID")
    row.ev.update(naming=naming, merged=merged, mergedS=ms, pressed=codes, pressS=ps, clientGeoS=us, saveID=sid)
    row.check("resume_start", ([] if done and up else [f"press through {codes} done {done}, client top {top(client)!r}"])
              + ([] if sid == save_id and sid else [f"host saveID {sid!r} (file {save_id!r})"]),
              f"placed, host pressed {codes}, both on the geoscape, saveID {sid}")
    row.check("merged", mbad, f"host {BASE} owned by {CLIENT}, the client's point, soldiers and crafts, month -1, the "
              f"{HA.WAIT_BASES} ready after {ms} s")
    if not (done and up):
        raise RuntimeError("the resumed campaign never reached the geoscape on both machines")
    HA.after_resume_cells(row, merged, naming)
    bad, ev = HA.running_bad(host, client)
    row.ev["running"] = ev
    row.check("running", bad, f"both on the geoscape; host date moved after {ev['movedS']} s; client within the host "
              "reads")


def row_save_quit_before_placement(row):
    key, reload_port = KEYS[row.name]
    host, client = HA.boot(row)
    HA.start_steps(row, key)
    sid = q(host, "get_coop").get("saveID")
    cmark = HA.log_mark(client)
    save_quit(host, SAVE)
    path = os.path.join(save_dir(host), SAVE + ".sav")
    bad, ev = start_file_bad(path)
    row.ev["file"] = ev
    row.check("sq_file", bad, f"{SAVE}.sav: 0 bases, month -1, game mode 3, no_bases false, no coopClientSaves, no "
              f"{HA.ALIEN_HQ}")
    ok, d, cp = client_to_menu(client, cmark)
    row.ev.update(clientLeft={"menu": ok, "dialog": d, "pushes": cp[-12:]})
    row.check("sq_menu", ([] if top(host) == "MainMenuState" else [f"host top {top(host)!r}"]) +
              ([] if d else ["no co-op dialog on the client after the host left"]) +
              ([] if ok else [f"client top {top(client)!r} after {MENU_S} s"]),
              f"host on its main menu; client dialog {d and d.get('code')} then its main menu")
    resume_cells(row, sid, reload_port, SAVE + ".sav")


def row_crash_before_placement(row):
    key, reload_port = KEYS[row.name]
    host, client = HA.boot(row)
    HA.start_steps(row, key)
    sid = q(host, "get_coop").get("saveID")
    cmark = HA.log_mark(client)
    host.kill()
    path = os.path.join(save_dir(host), AUTOSAVE)
    bad, ev = start_file_bad(path)
    row.ev["file"] = ev
    fb = [b for b in bad if b.startswith(("no file", "monthsPassed")) or "bases" in b]
    row.check("start_file", fb, f"{AUTOSAVE}: 0 bases at month -1 ({ev})")
    ok, d, cp = client_to_menu(client, cmark)
    row.ev.update(clientLeft={"menu": ok, "dialog": d, "pushes": cp[-12:]})
    if not ok:
        raise RuntimeError(f"the client never reached its main menu after the host crashed ({stack(client)})")
    resume_cells(row, sid, reload_port, AUTOSAVE)


def row_merged_then_save_quit(row):
    key, reload_port = KEYS[row.name]
    host, client = HA.boot(row)
    steps = HA.start_steps(row, key)
    if next(steps) != "named":
        raise RuntimeError("second step is not named")
    naming = HA.at_naming(client)
    mbad, merged, ms = HA.wait_merged(host, naming)
    row.ev.update(naming=naming, merged=merged, mergedS=ms, mergedProblems=mbad)
    client.kill()
    row.ev["drop"] = HA.wait_drop(host)
    row.ev["afterDrop"] = side(host)
    save_quit(host, SAVE)
    path = os.path.join(save_dir(host), SAVE + ".sav")
    _, f, bl = read_save(path)
    funds = f.get("funds")
    file_funds = funds[-1] if isinstance(funds, list) and funds else funds
    row.ev["file"] = {"bases": [b.get("name") for b in bl], "monthsPassed": f.get("monthsPassed"), "funds": file_funds}
    host = relaunch_host(row)
    client = relaunch_client(row, "reload")
    resume_lobby(row, SAVE + ".sav", reload_port)

    def acked():
        HA.close_profiles(host, client)
        return q(host, "get_coop").get("resumeAck") or top(client) == "BuildNewBaseState"
    wait(acked, RESUME_S, 0.25)
    codes, done, ps = HA.press_through(host, client)
    up, us = wait(lambda: top(client) == "GeoscapeState", HA.GEO_S)
    hs, cs = side(host), side(client)
    row.ev.update(pressed=codes, pressDone=done, pressS=ps, clientGeoS=us, host=hs, client=cs)
    if not (done and up):
        raise RuntimeError(f"press through {codes} done {done}; client top {top(client)!r}")
    m, p = merged.get("monthly"), merged.get("personnel")
    bad = [] if hs["monthsPassed"] == 0 else [f"host monthsPassed {hs['monthsPassed']!r} (want 0)"]
    if isinstance(m, int) and isinstance(p, int) and isinstance(file_funds, int) and m - p > 0:
        bad += [] if hs["funds"] == file_funds - (m - p) else [f"host funds {hs['funds']} (want {file_funds} - "
                                                               f"{m - p} = {file_funds - (m - p)})"]
    else:
        bad.append(f"no month-zero charge to compare (file funds {file_funds}, maintenance {m} / {p})")
    row.check("month_zero_on_host", bad, f"host month 0, funds {hs['funds']} = {file_funds} - ({m} - {p})")
    row.check("client_month", ([] if cs["monthsPassed"] == 0 else [f"client monthsPassed {cs['monthsPassed']!r}"]) +
              ([] if cs["campaignReplica"] is True else [f"client campaignReplica {cs['campaignReplica']!r}"]),
              "client month 0, a replica")
    hm, cm = HA.missions(host), HA.missions(client)
    row.check("missions_equal", [] if hm and hm == cm else [f"client missions {cm} != host missions {hm}"],
              f"alien missions {hm} on both")
    same, s = wait(lambda: HA.checksum(host) == HA.checksum(client) and HA.checksum(host) != {}, HA.CHECKSUM_S, 0.5)
    row.check("checksum_equal", [] if same else [f"world checksums differ after {HA.CHECKSUM_S} s"],
              f"world checksums equal after {s} s")
    cm2 = HA.missions(client)
    row.check("no_local_month_zero", [] if hm and hm == cm2 else [f"client missions {cm2} != host missions {hm}"],
              "no month zero of the client's own")


def ironman_start_steps(row, key):
    """The fixture's start with IRONMAN clicked on the difficulty screen, up to the host's RESUME."""
    host, client = row.host, row.client
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState") or None)
    session.click_widget_ready(host, "ironman")
    time.sleep(0.3)
    toggle = [(w.get("text"), w.get("visible")) for w in host.cmd({"cmd": "list_widgets"}).get("widgets", [])
              if "IRONMAN" in (w.get("text") or "").upper()]
    row.ev["ironmanToggle"] = toggle
    if not toggle:
        raise RuntimeError("no IRONMAN widget on the difficulty screen")
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu") or None)
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": key, "player": HA.HOST})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu") or None)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": CLIENT})
    client.wait_for("client lobby", lambda: session.has_state(client, "LobbyMenu") or None, timeout=120)
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile") or None)
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("start eligible", lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    host.wait_for("START CAMPAIGN shown", lambda: host.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None,
                  timeout=10)
    host.ok({"cmd": "lobby_set_team", "row": PF.row_for(host, HA.HOST), "team": "Alien"})
    session.start_campaign_via_button(host)
    client.wait_for("base placement", lambda: session.has_state(client, "BuildNewBaseState") or None, timeout=60)
    HA.place_base(client)


def row_ironman_start(row):
    key, _ = KEYS[row.name]
    host, client = HA.boot(row)
    hmark, cmark = HA.log_mark(host), HA.log_mark(client)
    ironman_start_steps(row, key)
    naming = HA.at_naming(client)
    mbad, merged, ms = HA.wait_merged(host, naming)
    row.ev.update(naming=naming, merged=merged, mergedS=ms, mergedProblems=mbad)
    session.press_back_when_shown(host, "host RESUME", codes=(HA.WAIT_BASES, HA.WAIT_PLAYERS))
    answered = [0]

    def geo_top():
        HA.close_profiles(host, client)
        t = top(host)
        if t == "ListSaveState" and answered[0] < IRONMAN_LISTS + 1:
            time.sleep(0.3)
            if top(host) == "ListSaveState":
                q(host, "list_save_confirm", name=IRONMAN_NAME)
                answered[0] += 1
                time.sleep(0.3)
        return t == "GeoscapeState" and top(client) == "GeoscapeState"
    up, s = wait(geo_top, HA.GEO_S, 0.2)
    time.sleep(1.0)
    hl = HA.pushes(host, hmark).count("ListSaveState")
    cl = HA.pushes(client, cmark).count("ListSaveState")
    files = sorted(os.listdir(save_dir(host))) if os.path.isdir(save_dir(host)) else []
    row.ev.update(ironmanAnswered=answered[0], geoS=s, hostLists=hl, clientLists=cl, files=files, host=side(host))
    stray = [f for f in files if f != AUTOSAVE and not f.startswith(IRONMAN_NAME)]
    bad = [] if hl == IRONMAN_LISTS and cl == 0 else [f"ListSaveState pushes host {hl} client {cl} (want "
                                                      f"{IRONMAN_LISTS} / 0)"]
    bad += [] if AUTOSAVE in files and any(f.startswith(IRONMAN_NAME) for f in files) and not stray else \
        [f"host save folder {files} (want the {IRONMAN_NAME} files and {AUTOSAVE} only)"]
    row.check("ironman_lists", bad, f"host asked {hl} times, client never; host saves {files}")
    if not up:
        raise RuntimeError(f"no clean geoscape on both after RESUME ({stack(host)} / {stack(client)})")
    bad, ev = HA.month_zero_bad(host, merged, naming)
    row.ev["monthZero"] = ev
    row.check("month_zero_once", bad, f"host month 0, funds {ev['funds']}, {ev['withCraft']} soldiers with a craft, "
              f"missions {ev['missions']}")


def row_month_zero_event(row):
    row.cell("month_zero_event", False, "blocked: the ROSIGMA month-zero window drive is not written in this file")


ROWS = {
    "save_quit_before_placement": (row_save_quit_before_placement,
                                   ["sq_file", "sq_menu", "resume_placement_client", "resume_placement_host",
                                    "resume_start", "merged", "month_zero_once", "one_world", "running"]),
    "crash_before_placement": (row_crash_before_placement,
                               ["start_file", "resume_placement_client", "resume_placement_host", "resume_start",
                                "merged", "month_zero_once", "one_world", "running"]),
    "merged_then_save_quit": (row_merged_then_save_quit,
                              ["month_zero_on_host", "client_month", "missions_equal", "checksum_equal",
                               "no_local_month_zero"]),
    "ironman_start": (row_ironman_start, ["ironman_lists", "month_zero_once"]),
}
if os.environ.get("OXC_ROSIGMA_MOD"):
    ROWS["month_zero_event"] = (row_month_zero_event, ["month_zero_event"])


if __name__ == "__main__":
    wanted = sys.argv[1:] or list(ROWS)
    if not os.environ.get("OXC_ROSIGMA_MOD"):
        print("NOT RUN month_zero_event: OXC_ROSIGMA_MOD unset", flush=True)
        wanted = [w for w in wanted if w != "month_zero_event"]
    HA.run_rows(ROWS, wanted, "host plays the aliens: saves made during the start")
