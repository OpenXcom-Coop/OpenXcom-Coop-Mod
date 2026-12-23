"""PvP game-mode bring-up helpers for the co-op test harness.

Skirmish PvP (NEW BATTLE > COOP):
  start_pvp_skirmish(host, client, port, alien_player="client")
    -> gamemode, both machines at the tactical map

Campaign PvP (New Game > Co-op):
  start_pvp_campaign(host, client, port, alien_player="client")
    -> gamemode, both machines on the geoscape
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import LAND_LON, LAND_LAT
import geo
import session
import test_skirmish_flow as SK


def _lobby(gc):
    return gc.cmd({"cmd": "lobby_state"})


def _states(gc):
    return [s.replace("class OpenXcom::", "") for s in session.states(gc)]


def _has(gc, name):
    return any(name in s for s in _states(gc))


def _top(gc):
    return _states(gc)[-1]


def row_for(gc, name_substring):
    """Return the _connectedPlayers index of the player whose name contains
    `name_substring`. The roster is sorted (by name ascending by default);
    this finds the correct row regardless of sort order."""
    names = _lobby(gc).get("players", [])
    for i, n in enumerate(names):
        if name_substring in n:
            return i
    raise AssertionError(f"could not find {name_substring!r} in roster: {names}")


# ---- skirmish PvP -----------------------------------------------------------


def lobby_teams(gc):
    """[the host's team, the client's team] in the lobby this machine shows, None for a player without a row."""
    lobby = gc.ok({"cmd": "lobby_state"})
    rows = list(zip(lobby.get("players") or [], lobby.get("playerTeams") or []))
    return [next((team for name, team in rows if name.startswith(player)), None)
            for player in ("HostPlayer", "ClientPlayer")]


def print_machine(gc, log_lines=60):
    """Prints what one machine shows and holds, for a wait that ran out: its screens, lobby, session and sides, and the
    end of its openxcom.log. A read that fails prints its error."""
    print(f"---- {gc.name} ----")
    print(f"  screens: {session.states_stripped(gc)}")
    for cmd in ("lobby_state", "get_coop", "coop_sides", "coop_dialog_info"):
        try:
            print(f"  {cmd}: {json.dumps(gc.cmd({'cmd': cmd}), default=str)}")
        except Exception as e:  # noqa: BLE001
            print(f"  {cmd}: {type(e).__name__}: {e}")
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
            tail = f.read().splitlines()[-log_lines:]
    except OSError as e:
        tail = [f"{type(e).__name__}: {e}"]
    print(f"  last {len(tail)} lines of openxcom.log:")
    for line in tail:
        print(f"    {line}")
    print(f"---- end of {gc.name} ----", flush=True)


def wait_joined(host, client, what, held, pressed=None):
    """Waits until held() is true for the client that joined. When the wait runs out it prints both machines
    (print_machine), and the error names their screens. pressed: the caption of the host's lobby button at each press."""
    try:
        client.wait_for(what, held, timeout=60, interval=0.2)
    except TimeoutError as e:
        said = "" if pressed is None else f"; the host's lobby button pressed {len(pressed)} times {sorted(set(map(str, pressed)))}"
        for gc in (host, client):
            try:
                said += f"; {gc.name} shows {session.states_stripped(gc)}"
                print_machine(gc)
            except Exception as error:  # noqa: BLE001 - the timeout itself must reach the caller
                said += f"; {gc.name} cannot be read: {type(error).__name__}: {error}"
        raise TimeoutError(f"{e}{said}") from e


def first_teams(client):
    """The teams the joining player's lobby shows first (it draws its rows once the join popup is closed)."""
    def read():
        if session.has_state(client, "Profile"):
            client.cmd({"cmd": "profile_ok", "top": True})
        teams = lobby_teams(client)
        return teams if None not in teams else None
    return client.wait_for("the rows of the client's lobby", read, timeout=30, interval=0.1)


def start_pvp_skirmish_lobby(host, client, port, alien_player="client"):
    """Skirmish lobby with one player on the Alien team.

    alien_player: 'client' (gamemode 2) or 'host' (gamemode 3).

    Returns (gamemode, host_lobby_state, client_lobby_state).
    The host's BATTLE SETTINGS button is visible.  No battle has started.
    """
    SK.skirmish_host(host, port)
    SK.skirmish_client_at_browser(client)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port,
               "player": "ClientPlayer"})
    host.wait_for("host join popup",
                  lambda: _has(host, "Profile"))
    client.wait_for("client join popup",
                    lambda: _has(client, "Profile"))
    host.ok({"cmd": "profile_ok"})
    client.ok({"cmd": "profile_ok"})
    host.wait_for("start offered",
                  lambda: _lobby(host).get("buttonVisible") or None)


    if alien_player == "client":
        row = row_for(host, "ClientPlayer")
    else:
        row = row_for(host, "HostPlayer")
    r = host.ok({"cmd": "lobby_set_team", "row": row, "team": "Alien"})
    gamemode = r["gamemode"]
    assert gamemode in (2, 3), \
        f"expected a PvP mode (2 or 3), got gamemode {gamemode}"
    # until the host's roster shows the row Alien and the client's teams equal the host's (the
    # change has reached it), at most the old fixed 1 s; the lobby views refresh on their own timer, so both are re-read
    end = time.time() + 1.0
    while True:
        host_ls, client_ls = _lobby(host), _lobby(client)
        ht = host_ls.get("playerTeams") or []
        if (row < len(ht) and ht[row] == "Alien" and client_ls.get("playerTeams") == ht) or time.time() >= end:
            break
        time.sleep(0.02)
    return gamemode, host_ls, client_ls


def start_pvp_skirmish_battle(host, client, port, alien_player="client"):
    """Full PvP skirmish: lobby -> BATTLE SETTINGS -> OK -> tactical map.

    Returns gamemode.  Both machines are on the BattlescapeState tactical map.
    """
    gamemode, _host_ls, _client_ls = \
        start_pvp_skirmish_lobby(host, client, port, alien_player)

    host.ok({"cmd": "lobby_action"})
    host.wait_for("host at battle settings",
                  lambda: (not _has(host, "LobbyMenu")) or None)
    host.ok({"cmd": "newbattle_ok"})

    for gc, tag in ((host, "host"), (client, "client")):
        gc.wait_for(
            f"{tag} in battle",
            lambda gc=gc: (
                _has(gc, "BriefingState") or _has(gc, "InventoryState")
                or _has(gc, "BattlescapeState")
            ) or None,
            timeout=180, interval=0.5)

    for gc in (host, client):
        if _has(gc, "BriefingState"):
            gc.ok({"cmd": "close_briefing"})

    for gc in (host, client):
        deadline = time.time() + 120
        while time.time() < deadline:
            if _has(gc, "InventoryState"):
                gc.ok({"cmd": "battle_inventory", "action": "ok"})
            if _top(gc) == "BattlescapeState":
                break
            gc.cmd({"cmd": "dismiss_popup"})
            time.sleep(0.5)

    for gc, tag in ((host, "host"), (client, "client")):
        gc.wait_for(
            f"{tag} tactical map",
            lambda gc=gc: _has(gc, "BattlescapeState"),
            timeout=120, interval=0.5)

    for gc in (host, client):
        for _ in range(20):
            if _top(gc) == "BattlescapeState":
                break
            gc.cmd({"cmd": "dismiss_popup"})
            time.sleep(0.5)

    return gamemode


# ---- campaign PvP -----------------------------------------------------------


def start_pvp_campaign(host, client, port, alien_player="client"):
    """New PvP campaign through the real flow.

    alien_player: 'client' (gamemode 2) or 'host' (gamemode 3).

    Returns gamemode.  Both machines land on the geoscape.
    The alien-controlling player gets no base placement: it has no base of its own.
    Runs start_pvp_campaign_steps to its end.
    """
    steps = start_pvp_campaign_steps(host, client, port, alien_player)
    while True:
        try:
            next(steps)
        except StopIteration as done:
            return done.value


def start_pvp_campaign_steps(host, client, port, alien_player="client"):
    """start_pvp_campaign as a generator, so a test can read or interrupt the start between its steps.

    Yields, in order:
      "started"  the host pressed START CAMPAIGN and the X-COM player's machine shows the base placement screen
      "named"    the X-COM player placed and named its first base
      "resumed"  the host pressed BEGIN / RESUME on its wait dialog
    then waits for both machines on the geoscape and returns gamemode (StopIteration.value).
    """
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: _has(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: _has(host, "HostMenu"))

    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": port,
             "player": "HostPlayer"})
    host.wait_for("host lobby", lambda: _has(host, "LobbyMenu"))

    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port,
               "player": "ClientPlayer"})
    client.wait_for("client lobby", lambda: _has(client, "LobbyMenu"),
                    timeout=120)
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: _has(gc, "Profile"))
        gc.ok({"cmd": "profile_ok"})

    host.wait_for("start eligible",
                  lambda: _lobby(host).get("startEligible") or None)
    host.wait_for("START CAMPAIGN shown", lambda: host.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None, timeout=10)

    if alien_player == "client":
        row = row_for(host, "ClientPlayer")
    else:
        row = row_for(host, "HostPlayer")
    r = host.ok({"cmd": "lobby_set_team", "row": row, "team": "Alien"})
    gamemode = r["gamemode"]
    assert gamemode in (2, 3), \
        f"expected a PvP mode (2 or 3), got gamemode {gamemode}"

    session.start_campaign_via_button(host)

    # gamemode 2: host=XCOM (places base), client=Alien (no base)
    # gamemode 3: host=Alien (no base), client=XCOM (places base)
    xcom_gc = host if alien_player == "client" else client
    alien_gc = client if alien_player == "client" else host

    # XCOM player places base via BuildNewBaseState.
    # The alien player (if host) enters COOP_DLG_WAIT_PLAYERS instead.
    xcom_gc.wait_for("XCOM base placement screen", lambda: _has(xcom_gc, "BuildNewBaseState") or None, timeout=60)
    yield "started"
    if _has(xcom_gc, "BuildNewBaseState"):
        xcom_gc.wait_for(f"{alien_player} XCOM base placement",
                         lambda gc_=xcom_gc: _has(gc_, "BuildNewBaseState"))
        r = xcom_gc.ok({"cmd": "place_first_base",
                        "lon": LAND_LON, "lat": LAND_LAT,
                        "name": "XcomBase"})
        if not r.get("ok"):
            r = xcom_gc.ok({"cmd": "place_first_base",
                            "lon": 0.706, "lat": -0.507,
                            "name": "XcomBase"})
    else:
        # No base placement on this machine. Fall through to session-up.
        pass
    yield "named"

    # ---- host clicks BEGIN to release both machines to the geoscape ----
    # Press BEGIN only once a player could (the 60 / 62 dialog shows its button): a press while it is hidden is refused.
    session.press_back_when_shown(host, "host BEGIN", codes=(60, 62))
    yield "resumed"

    time.sleep(2)
    if _has(alien_gc if alien_player == "client" else host, "BuildNewBaseState"):
        print(f"WARNING: {alien_player} (alien player) was prompted to place "
              f"a base")

    for gc in (host, client):
        # Session is up when the player sees the geoscape globe with
        # no dialogs on top — the top state IS GeoscapeState.
        gc.wait_for("session up (geoscape)",
                    lambda gc_=gc: (
                        _states(gc_) and "GeoscapeState" in _states(gc_)[-1]
                    ) or None,
                    timeout=120)
    print("PvP campaign session up")
    return gamemode


# ---- battles where the host plays the aliens --------------------------------

LANDING_SITE = {"mission": "STR_ALIEN_RESEARCH", "deployment": "STR_MEDIUM_SCOUT", "race": "STR_SECTOID", "hours": 240}


def _soldiers_in(gc, base_name):
    for b in gc.ok({"cmd": "get_soldiers"}).get("bases", []):
        if b.get("name") == base_name:
            return b.get("soldiers") or []
    return []


def _wait(pred, timeout, interval=0.1):
    t0 = time.time()
    while True:
        try:
            v = pred()
        except Exception:  # noqa: BLE001
            v = None
        if v or time.time() - t0 >= timeout:
            return v
        time.sleep(interval)


def stage_landing_host(host, client, x, point, squad=None):
    """The X-COM player's landing prompt in a campaign where the host plays the aliens on the host's one world.

    x: the X-COM base (a geo_state base of the client: name, lon, lat, crafts); point: (dlon, dlat) from it.
    1. Squad: `squad` (soldier ids), else the two lowest-id soldiers of x, alone on its Skyranger, assigned by the
       client's own craft_assign; both machines' get_soldiers agree within 10 s.
    2. The target: the host's spawn_mission_site at x + point; the client's copy (same id, coop false) within 10 s.
    3. The host's craft_force of the Skyranger: STR_OUT at x + point - (0.01, 0) heading for the host's site.
    4. Both clocks at speed index 2, plain popups drained on both (never the landing prompt) until the client shows
       ConfirmLandingState (<= 60 s), then speed index 0 on both.
    Returns {site_id, craft_id, squad}; raises AssertionError on a miss."""
    sky = next((c for c in x.get("crafts") or [] if "SKYRANGER" in (c.get("type") or "")), None)
    assert sky, f"no Skyranger at {x.get('name')}"
    ids = sorted(s["id"] for s in _soldiers_in(client, x["name"]))
    squad = list(squad) if squad else ids[:2]
    for sid in ids:
        if sid not in squad:
            client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": x["name"],
                        "soldier_id": sid, "on": False})
    for sid in squad:
        r = client.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": x["name"],
                        "soldier_id": sid, "on": True})
        assert r.get("ok"), f"client craft_assign {sid}: {r}"

    def aboard(gc):
        return sorted(s["id"] for s in _soldiers_in(gc, x["name"]) if s.get("craftId") == sky["id"] and s.get("craft"))
    assert _wait(lambda: aboard(host) == sorted(squad) and aboard(client) == sorted(squad), 10), \
        f"squad {squad} not alone on the Skyranger on both (host {aboard(host)}, client {aboard(client)})"
    lon, lat = x["lon"] + point[0], x["lat"] + point[1]
    site = host.cmd(dict(LANDING_SITE, cmd="spawn_mission_site", lon=lon, lat=lat))
    assert site.get("ok"), f"host spawn_mission_site {site}"
    sid = site["site_id"]
    copy = _wait(lambda: next((m for m in client.ok({"cmd": "geo_state"}).get("missionSites") or []
                               if m.get("id") == sid and not m.get("coop")), None), 10)
    assert copy, f"no copy of the host's site {sid} on the client within 10 s"
    cf = host.cmd({"cmd": "craft_force", "craft_id": sky["id"], "craft_type": sky["type"], "status": "STR_OUT",
                   "lon": lon - 0.01, "lat": lat, "dest": f"site:{sid}", "fuel": 999999, "lowFuel": False})
    assert cf.get("ok"), f"host craft_force {cf}"
    t0 = time.time()
    while not _has(client, "ConfirmLandingState"):
        assert time.time() - t0 < 60, f"no ConfirmLandingState on the client within 60 s (client {_states(client)})"
        for gc in (host, client):
            if not _has(gc, "ConfirmLandingState"):
                geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        time.sleep(0.1)
    for gc in (host, client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    return {"site_id": sid, "craft_id": sky["id"], "squad": squad}


def open_graphs(gc):
    """The Geoscape's Graphs through its own key (keyGeoGraphs from this machine's options.cfg); returns the seconds to
    a top GraphsState (<= 5 s), raises AssertionError on a miss."""
    with open(os.path.join(gc.user_dir, "options.cfg"), "r", encoding="utf-8") as f:
        m = re.search(r"^\s*keyGeoGraphs:\s*(-?\d+)\s*$", f.read(), re.M)
    assert m, f"no keyGeoGraphs in {gc.user_dir}/options.cfg"
    time.sleep(0.25)
    gc.cmd({"cmd": "inject_input", "kind": "key", "key": int(m.group(1))})
    t0 = time.time()
    while _top(gc) != "GraphsState":
        assert time.time() - t0 < 5, f"no GraphsState on top within 5 s ({_states(gc)})"
        time.sleep(0.05)
    return round(time.time() - t0, 2)


# ---- base defence on the host's one world -----------------------------------

BASE_DEFENSE_ARRIVAL = ("BaseDefenseState", "CraftErrorState", "BriefingState")


def _base_of(gc, name):
    return next((b for b in gc.ok({"cmd": "geo_state"}).get("bases") or [] if b.get("name") == name), None)


def _base_index(gc, name):
    for i, b in enumerate(gc.ok({"cmd": "geo_state"}).get("bases") or []):
        if b.get("name") == name:
            return i
    return -1


def _facility_index(gc, base, ftype, x, y):
    b = _base_of(gc, base) or {}
    return next((i for i, f in enumerate(b.get("facilities") or [])
                 if f.get("type") == ftype and f.get("x") == x and f.get("y") == y), None)


def stage_base_defense(host, client, alien_player, ufo_type, facilities, base="XcomBase", arrive_s=10):
    """A UFO that reaches the defended X-COM base in a PvP campaign on the host's one world.

    alien_player: 'host' (the client plays X-COM) or 'client' (the host plays X-COM), as in start_pvp_campaign.
    facilities: [(type, x, y), ...], built in order by the X-COM player's machine.
    1. Both clocks at speed index 0 (geo.slow_clock).
    2. Each facility: the X-COM machine's fac_build at (x, y) answers ok and both machines' geo_state list it at (x, y)
       within 8 s; then set_facility_build_time 0 on both (each machine's own base and facility index).
    3. Plain popups drained on both.
    4. The host's spawn_base_assault of ufo_type at the base, then both clocks at speed index 1. As soon as either stack
       shows BaseDefenseState, CraftErrorState or BriefingState, both clocks go to speed index 0 (it works under a
       popup).
    Returns {"xcom", "alien" (the machines), "arrive s" (speed 1 to the first such screen), "ufo" (the UFO's co-op id),
    "host stack", "client stack"}. Raises AssertionError with both stacks when the host shows no BaseDefenseState
    within arrive_s seconds of speed 1."""
    xcom = client if alien_player == "host" else host
    alien = host if alien_player == "host" else client
    geo.slow_clock(host, client)
    for ftype, fx, fy in facilities:
        r = xcom.cmd({"cmd": "fac_build", "facility": ftype, "x": fx, "y": fy, "base": base})
        assert r.get("ok"), f"{xcom.name} fac_build {ftype} at ({fx}, {fy}): {r}"
        assert _wait(lambda: _facility_index(host, base, ftype, fx, fy) is not None
                     and _facility_index(client, base, ftype, fx, fy) is not None, 8), \
            f"{ftype} at ({fx}, {fy}) not on both machines' {base} within 8 s"
        for gc in (client, host):
            r = gc.cmd({"cmd": "set_facility_build_time", "baseId": _base_index(gc, base),
                        "index": _facility_index(gc, base, ftype, fx, fy), "time": 0})
            assert r.get("ok") and r.get("buildTime") == 0, f"{gc.name} set_facility_build_time {ftype}: {r}"
    for gc in (host, client):
        geo.drain_popups(gc)
    r = host.cmd({"cmd": "spawn_base_assault", "base": base, "type": ufo_type})
    assert r.get("ok"), f"host spawn_base_assault {ufo_type}: {r}"
    ufo = next((u for u in host.ok({"cmd": "geo_state"}).get("ufos") or [] if u.get("id") == r.get("ufo_id")), None)
    assert ufo and ufo.get("coopId"), f"no co-op id for the host's UFO {r.get('ufo_id')}: {ufo}"
    for gc in (host, client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 1})
    t0 = time.time()
    arrive = None
    hs, cs = [], []
    while time.time() - t0 < arrive_s:
        hs, cs = _states(host), _states(client)
        if arrive is None and any(n in s for s in hs + cs for n in BASE_DEFENSE_ARRIVAL):
            arrive = round(time.time() - t0, 2)
            for gc in (host, client):
                gc.cmd({"cmd": "geo_set_speed", "idx": 0})
        if any("BaseDefenseState" in s for s in hs):
            break
        time.sleep(0.02)
    if arrive is None:
        for gc in (host, client):
            gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    assert any("BaseDefenseState" in s for s in hs), \
        f"no BaseDefenseState on the host within {arrive_s} s of speed 1 (host {hs}, client {cs})"
    return {"xcom": xcom, "alien": alien, "arrive s": arrive, "ufo": ufo["coopId"], "host stack": hs,
            "client stack": cs}
