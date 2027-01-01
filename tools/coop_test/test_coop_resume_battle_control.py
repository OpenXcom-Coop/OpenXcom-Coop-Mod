"""SEPARATE mid-battle save / resume, DRAIN-FIRST, on a craft-roof mid-walk
fixture.

The canonical mid-battle-resume proof: a SEPARATE campaign co-op battle
(host's own squad + a CLIENT guest transferred to the host's base) is saved
WHILE the host's own soldier has a multi-step walk in flight (>=2 steps
pending) - the save must DEFER until the walk drains (mid_walk_save), so the
file holds the POST-walk state, never a mid-tile WALKING snapshot.
Both instances are killed and relaunched from disk; the pair RESUMES through
the disk-resume handshake: the split control is restored (by NAME, because the
host mints the guest's battle soldierId when the battle starts), the
turn mode and the walked unit's exact post-walk state survive untouched (the
client never replays the walk), the resumed `battle_ready` hashes EQUAL, and
after the host's RESUME click both machines land on BattlescapeState with no
HostMenu/LobbyMenu left over (resume_click). The CLIENT then commands its own
guest one step (admitted) and is refused on a host soldier
(session.assert_seat_commands).

Fixture: the rolled campaign map clusters the host squad beside the Skyranger,
so no long HOST real-click walk exists there. The test controls the map
instead - the mission is a landed SMALL-SCOUT UFO (a deterministic
small map), the sole alien is teleported into the UFO at the ACCESS_LIFT tile
(LOS wall-blocked - no spot-halt), and the host walks a long corner-to-corner
run on the Skyranger's roof.

test_shared_resume_battle_control.py and test_old_battle_resume.py import
split_report / assert_split / settle_and_assert from here (`import ... as rc`).
They read phase / hostSim / localSeat / battleId / coopSession plus the
(name, coop) set, identified BY NAME (never battleInit / coopTurn /
selectable: this engine never sets battleInit, and isSelectable is plain
vanilla).

Run:  python tools/coop_test/test_coop_resume_battle_control.py
Exit 0 = pass; 2 = failure (split broken / never resumed / hash mismatch).
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
import test_pause_on_leave as pause_on_leave

SILENT_SKIP = "counts players, votes or messages and expects the numbers of two players"

PORT = "47960"
RESUME_PORT = "47961"
QUICKSAVE = "_quick_.asav"
STATUS_STANDING = 0
STATUS_WALKING = 1


# ---- thin local aliases (kept: still referenced throughout this file) ------

def states(gc):
    return session.states(gc)


def has(gc, name):
    return session.has_state(gc, name)


def top(gc):
    return session.top_state(gc)


def battle(gc):
    return session.battle_state(gc)


# ---- split_report / assert_split / settle_and_assert ------------------------

def split_report(host, client):
    """Per-machine split snapshot: phase, hostSim, localSeat, battleId,
    coopSession, and the (soldierId, name, coop) set of every player-soldier
    unit. NO term on battleInit/coopTurn/selectable (this engine never sets
    battleInit and isSelectable is plain vanilla).

    The split holds when: phase=="Active" both, hostSim True/False, localSeat
    0/1, battleId equal non-zero, coopSession True both, the (name, coop) set
    equal on both machines BY NAME.
    """
    out = {}
    for tag, gc in (("host", host), ("client", client)):
        bs = battle(gc)
        auth = bs.get("authority", {})
        units = [u for u in bs.get("units", []) if u.get("isPlayerSoldier")]
        out[tag] = {
            "phase": bs.get("phase"),
            "hostSim": auth.get("hostSim"),
            "localSeat": auth.get("localSeat"),
            "battleId": auth.get("battleId"),
            "coopSession": bs.get("coopSession"),
            "units": sorted((u["soldierId"], u.get("name"), u["coop"]) for u in units),
        }
    return out


def assert_split(host, client, phase, expected):
    """The split invariant.

    `expected`: {name: coop_seat} - the roster this battle was assembled with
    (built from names known at bring-up time, since the guest's BATTLE
    soldierId is only minted once the battle starts).

    phase=="Active" both; hostSim True (host) / False (client); localSeat 0
    (host) / 1 (client); battleId equal and non-zero; coopSession True both;
    the (name, coop) set == `expected` on BOTH machines.
    """
    r = split_report(host, client)
    h, c = r["host"], r["client"]
    detail = (
        f"\n  [{phase}] observed:"
        f"\n    host  : phase={h['phase']} hostSim={h['hostSim']} localSeat={h['localSeat']} "
        f"battleId={h['battleId']} coopSession={h['coopSession']}"
        f"\n            units(soldierId,name,coop)={h['units']}"
        f"\n    client: phase={c['phase']} hostSim={c['hostSim']} localSeat={c['localSeat']} "
        f"battleId={c['battleId']} coopSession={c['coopSession']}"
        f"\n            units(soldierId,name,coop)={c['units']}"
    )
    errs = []
    if h["phase"] != "Active" or c["phase"] != "Active":
        errs.append(f"phase not 'Active' on both (host={h['phase']!r} client={c['phase']!r})")
    if h["hostSim"] is not True or c["hostSim"] is not False:
        errs.append(f"authority.hostSim wrong (host={h['hostSim']!r} want True, "
                    f"client={c['hostSim']!r} want False)")
    if h["localSeat"] != 0 or c["localSeat"] != 1:
        errs.append(f"authority.localSeat wrong (host={h['localSeat']!r} want 0, "
                    f"client={c['localSeat']!r} want 1)")
    if not h["battleId"] or h["battleId"] != c["battleId"]:
        errs.append(f"battleId not equal/non-zero (host={h['battleId']!r} client={c['battleId']!r})")
    if not (h["coopSession"] and c["coopSession"]):
        errs.append(f"coopSession not true on both (host={h['coopSession']!r} client={c['coopSession']!r})")
    by_name_h = {(name, coop) for _sid, name, coop in h["units"]}
    by_name_c = {(name, coop) for _sid, name, coop in c["units"]}
    want = set(expected.items())
    if by_name_h != want:
        errs.append(f"host (name,coop) set != expected: expected={sorted(want)} got={sorted(by_name_h)}")
    if by_name_c != want:
        errs.append(f"client (name,coop) set != expected: expected={sorted(want)} got={sorted(by_name_c)}")

    if errs:
        raise AssertionError(f"[{phase}] split BROKEN:" + detail + "\n  errors:\n    - "
                             + "\n    - ".join(errs))
    print(f"PASS [{phase}] split intact:" + detail)
    return r


def settle_and_assert(host, client, phase, expected, timeout=60):
    """Bounded settle (re-poll assert_split - the fields it reads,
    battle_state/event_state, are plain getters valid regardless of either
    machine's UI stack) then assert_split.

    Deliberately does NOT call session.drive_both_to_tactical or press
    anything on either machine's stack: a resumed CLIENT sits on
    COOP_DLG_CLIENT_RESUME_HOLD (68) until `campaign_begun` arrives, and
    CoopState::previous() (what the coop_dialog_back test command presses) treats
    ANY press on that specific dialog code as the issue #91 give-up path - it
    calls disconnectTCP() unconditionally, regardless of the button's visibility.
    drive_both_to_tactical's generic "any CoopState top -> coop_dialog_back"
    clause would press it on the client's hold mid-settle and cause an
    immediate onClientDrop/full teardown. The
    caller is responsible for the ONE correct click (the HOST's RESUME on its
    own wait dialog, after every read-only assertion here has passed) and for
    then waiting (never clicking) for the client's hold to clear on its own.

    When a resume does not restore the split this never settles, so the
    bounded wait elapses and the last assert_split failure is raised with the
    observed (broken) state."""
    deadline = time.time() + timeout
    last_err = None
    while time.time() < deadline:
        try:
            return assert_split(host, client, phase, expected)
        except AssertionError as e:
            last_err = e
            time.sleep(1.0)
    raise last_err


# ---- the craft-roof mid-walk fixture ----------------------------

def _sav_unit_block(path, uid):
    """The raw YAML lines for battle unit `uid` in the .sav at `path` - a
    plain text scan (no full YAML parse needed for the two fields this file
    reads: status/position)."""
    if not os.path.exists(path):
        return f"(no file {path})"
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        lines = f.readlines()
    out, grab = [], False
    for ln in lines:
        s = ln.rstrip("\n")
        if s.strip() == f"- id: {uid}":
            grab = True
            out = [s]
            continue
        if grab:
            if s.lstrip().startswith("- id:"):
                break
            out.append(s)
            if len(out) > 45:
                break
    return "\n".join(out) if out else f"(unit id {uid} not found)"


def _sav_status_pos(path, uid):
    blk = _sav_unit_block(path, uid)
    m = re.search(r"^\s*status:\s*(\S+)", blk, re.M)
    status = int(m.group(1)) if m and m.group(1).lstrip("-").isdigit() else None
    mp = re.search(r"^\s*position:\s*\[([^\]]+)\]", blk, re.M)
    pos = tuple(int(v.strip()) for v in mp.group(1).split(",")) if mp else None
    return status, pos, blk


def _soldiers_at(gc, base_name):
    return next(b["soldiers"] for b in gc.ok({"cmd": "get_soldiers"})["bases"]
                if b["name"] == base_name)


def _seat(gc, base_name, craft_id, sid, on):
    """Separate craft_assign is a host command (async on both machines): send it
    from the soldier's owner, then wait for that machine to show the result.
    Craft ids repeat across craft types at one base, so the type is named."""
    r = gc.ok({"cmd": "craft_assign", "base": base_name, "craft_id": craft_id,
               "craft_type": "STR_SKYRANGER", "soldier_id": sid, "on": on})
    gc.wait_for(
        f"soldier {sid} {'seated on' if on else 'off'} craft {craft_id} at {base_name}",
        lambda: any(s["id"] == sid and (s["craftId"] == craft_id and s["craft"] == "STR_SKYRANGER") == on
                    for s in _soldiers_at(gc, base_name)) or None,
        timeout=30, interval=0.3)
    return r


def bring_up_craft_roof_separate(host, client, port=PORT):
    """The craft-roof fixture: a SEPARATE campaign whose host base's Skyranger
    seats 3 host soldiers + the client's guest, flown to a landed STR_SMALL_SCOUT
    UFO and entered live via coop_mission_start.

    Returns (host_squad, guest_local_id, name_by_squad) where `name_by_squad`
    is {name: 0 for the 3 host soldiers} + {"Guest Zzz": 1} - the (name,coop)
    roster this battle was assembled with, for assert_split's `expected`.
    """
    session.new_campaign(host, client, port=port)

    # ---- (i) seat 3 host soldiers on the host base's Skyranger ----
    hb = session._campaign_own_roster_base(host)
    host_base_name = hb["name"]
    craft_id = session._campaign_skyranger(host)["id"]
    name_by_id = {s["id"]: s["name"] for s in hb["soldiers"]}
    rh = sorted(name_by_id)
    for sid in rh:
        _seat(host, host_base_name, craft_id, sid, False)
    host_squad = rh[:3]
    for sid in host_squad:
        _seat(host, host_base_name, craft_id, sid, True)

    # ---- the client's guest: one shared world, so the transfer is a real timed transfer the
    # host delivers, and the client seats its own soldier on the host's Skyranger ----
    cb = session._campaign_own_roster_base(client)
    spare = next(s for s in cb["soldiers"] if s.get("craftId", -1) == -1)
    client.ok({"cmd": "soldier_rename", "soldierId": spare["id"], "name": "Guest Zzz",
               "base": cb["name"]})
    host.wait_for("guest rename reaches the host",
                  lambda: any(s["id"] == spare["id"] and s["name"] == "Guest Zzz"
                              for s in _soldiers_at(host, cb["name"])) or None,
                  timeout=30, interval=0.3)
    tr = client.ok({"cmd": "transfer_to_coop_base", "name": "Guest Zzz", "toBase": host_base_name})
    assert tr.get("transferred"), f"guest transfer failed: {tr}"
    host.wait_for("guest transfer en route",
                  lambda: (host.ok({"cmd": "incoming_transfers",
                                    "base": host_base_name})["soldiers"] == 1) or None,
                  timeout=30, interval=0.3)
    arrived = host.ok({"cmd": "force_transfer_arrivals", "base": host_base_name})
    assert arrived["advanced"] > 0 and arrived["remaining"] == 0, \
        f"guest transfer did not arrive: {arrived}"
    for gc in (host, client):
        gc.wait_for(f"guest at host base on {gc.name}",
                    lambda gc=gc: any(s["name"] == "Guest Zzz"
                                      for s in _soldiers_at(gc, host_base_name)) or None,
                    timeout=30, interval=0.3)
    guest_local_id = next(s for s in _soldiers_at(host, host_base_name) if s["name"] == "Guest Zzz")["id"]
    _seat(client, host_base_name, craft_id, guest_local_id, True)
    host.wait_for("guest seated in the host world",
                  lambda: any(s["id"] == guest_local_id and s["craftId"] == craft_id
                              for s in _soldiers_at(host, host_base_name)) or None,
                  timeout=30, interval=0.3)
    print(f"squad assembled: host soldiers {host_squad} (coop==0) + client guest "
          f"{guest_local_id} 'Guest Zzz' (coop==1), on the Skyranger")

    session.drain_host_coop_notice(host)

    # ---- (ii) a landed SMALL-SCOUT UFO; fly the Skyranger to it ------------
    b0 = session._campaign_base0(host)
    ufo = host.cmd({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                    "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0",
                    "state": "landed", "lon": b0["lon"] + 0.30, "lat": b0["lat"] + 0.10, "hours": 240})
    assert ufo.get("ok") and ufo.get("ufo_id") is not None, f"spawn_ufo failed: {ufo}"
    ufo_id = ufo["ufo_id"]
    host.ok({"cmd": "craft_force", "base": host_base_name, "craft_id": craft_id,
             "craft_type": "STR_SKYRANGER", "status": "STR_OUT",
             "lon": b0["lon"] + 0.29, "lat": b0["lat"] + 0.10, "dest": f"ufo:{ufo_id}",
             "fuel": 999999, "lowFuel": False})

    def landing_prompt():
        if has(host, "ConfirmLandingState"):
            return True
        # Separate time runs only while both players are on the geoscape, so the
        # client's guest-arrival notice is closed too.
        for gc in (host, client):
            t = states(gc)[-1]
            if "CoopState" in t:
                gc.cmd({"cmd": "coop_dialog_back"})
            elif "GeoscapeState" not in t:
                # The prompt can appear between the two looks above: keep it.
                gc.cmd({"cmd": "dismiss_popup", "keep": ["ConfirmLandingState"]})
        host.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None

    host.wait_for("host landing prompt", landing_prompt, timeout=120, interval=0.5)
    ms = host.ok({"cmd": "coop_mission_start"})
    assert ms.get("inBattle"), f"coop_mission_start did not enter battle: {ms}"
    host.wait_for("host briefing", lambda: has(host, "BriefingState"), timeout=60, interval=0.5)
    assert session.drive_both_to_tactical(host, client), (
        f"drive_both_to_tactical timed out host={states(host)[-3:]} client={states(client)[-3:]}")
    print("both machines reached the battlescape (live SEPARATE craft-roof battle)")

    name_by_squad = {name_by_id[sid]: 0 for sid in host_squad}
    name_by_squad["Guest Zzz"] = 1
    return host_squad, guest_local_id, name_by_squad


def _guest_battle_id(gc, name_substr="Guest"):
    bs = battle(gc)
    units = [u for u in bs["units"] if u.get("isPlayerSoldier") and name_substr in (u.get("name") or "")]
    assert len(units) == 1, f"expected exactly one player unit named {name_substr!r}, got {units}"
    return units[0]["soldierId"]


def _host_squad_battle_units(gc, host_squad):
    bs = battle(gc)
    return [u for u in bs["units"] if u.get("soldierId") in host_squad and not u.get("isOut")]


ROOF_ICON_MARGIN = 8   # base px a roof click must sit above the icon panel
ROOF_EDGE_MARGIN = 8   # base px a roof click must sit inside the view's left/right edges
ROOF_FULL_TU = 999     # battle_set_unit_state tu: BattleUnit::setTimeUnits clamps it to the unit's own TU stat
ROOF_MIN_STEPS = 6     # the corner-to-corner walk is at least 6 steps
ROOF_CORNERS = ("NW", "NE", "SW", "SE")
# (start corner, destination corner): the two opposite pairs, both directions
ROOF_PAIRS = (("NW", "SE"), ("SE", "NW"), ("NE", "SW"), ("SW", "NE"))


def _floor_of(r):
    return bool(r.get("ok")) and ((r.get("parts") or {}).get("floor") or {}).get("mapDataID", -1) >= 0


def _craft_roof(host, walker):
    """The roof is the craft's TOP
    surface. The walker starts inside the craft, so the roof level is the
    highest level above the walker's tile whose tile in the walker's column
    has a floor part (read per boot from tile_census, tile_info's getters, never hard-coded).
    Flood-fill (4-neighbour) that level's tiles that have a floor part from
    that column. Returns (z, roof_tiles, bbox): bbox = (minx, miny, maxx,
    maxy). The roof is plane-shaped, so its corners are chosen by
    _roof_corners, not taken from the bbox."""
    col = (walker["x"], walker["y"])
    # every level above the walker in bulk (session.tile_scan), one tile past each map edge and past the
    # top level, so every position the loops below read is in `rows` and an off-map one is the census's own
    # "no tile" ({"ok": False}, tile_info's "no such tile")
    size = host.cmd({"cmd": "find_doors", "limit": 1})
    rows = session.tile_scan(host, -1, size["mapSizeX"], -1, size["mapSizeY"], walker["z"] + 1, size["mapSizeZ"])
    top, z = None, walker["z"] + 1
    while True:
        r = rows[(col[0], col[1], z)]
        if not r.get("ok"):
            break
        if _floor_of(r):
            top = z
        z += 1
    assert top is not None, f"PRECONDITION: no floor above the walker's tile {walker} (no craft roof)"
    seed = (col[0], col[1], top)
    roof, todo, seen = set(), [seed], {seed}
    while todo:
        t = todo.pop()
        if not _floor_of(rows[t]):
            continue
        roof.add(t)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            n = (t[0] + dx, t[1] + dy, top)
            if n not in seen:
                seen.add(n)
                todo.append(n)
    xs = [t[0] for t in roof]
    ys = [t[1] for t in roof]
    bbox = (min(xs), min(ys), max(xs), max(ys))
    above = [(x, y, top + 1) for x in range(bbox[0], bbox[2] + 1) for y in range(bbox[1], bbox[3] + 1)
             if _floor_of(rows[(x, y, top + 1)])]
    assert not above, f"PRECONDITION: level {top} is not the craft's top - floor tiles above its bbox {bbox}: {above}"
    return top, roof, bbox


def _roof_corners(host, client, walker_id, roof, bbox, centre):
    """For each bounding-box corner, the roof tile nearest
    to it (Chebyshev distance, ties by row-major order: y, then x) that the
    host pathfinder can end a walk on. The walker is teleported onto the roof
    centre (both machines), then path_probe (read-only) is asked for each
    candidate in that order; the first reachable one is the corner. Returns
    (anchor, corners): the bbox corner points and the chosen roof tiles."""
    assert centre in roof, f"PRECONDITION: the roof centre {centre} is not a roof tile (bbox={bbox})"
    _walker_to(host, client, walker_id, centre, "walker to the roof centre")
    anchor = {"NW": (bbox[0], bbox[1]), "NE": (bbox[2], bbox[1]),
              "SW": (bbox[0], bbox[3]), "SE": (bbox[2], bbox[3])}
    corners = {}
    for name in ROOF_CORNERS:
        ax, ay = anchor[name]
        for t in sorted(roof, key=lambda q: (max(abs(q[0] - ax), abs(q[1] - ay)), q[1], q[0])):
            pp = host.ok({"cmd": "path_probe", "unit": walker_id, "x": t[0], "y": t[1], "z": t[2]})
            if pp.get("reachable") is True:
                corners[name] = t
                break
            print(f"[stage] corner {name}: roof tile {t} is not standable (path_probe from the centre: "
                  f"reachable={pp.get('reachable')} steps={pp.get('steps')})")
        assert name in corners, f"PRECONDITION: no standable roof tile for the bbox corner {name} {anchor[name]}"
    return anchor, corners


def _roof_camera(host, centre):
    """Centre the host camera on the roof centre tile at
    the roof's view level (TestServer battle_camera_center, camera-only)."""
    cam = host.ok({"cmd": "battle_camera_center", "x": centre[0], "y": centre[1], "z": centre[2]})
    assert cam.get("viewLevel") == centre[2], f"PRECONDITION: camera view level is not the roof's: {cam}"
    return cam


def _roof_probe(host, centre, tile):
    """map_tile_click_pos for `tile` with the camera freshly centred on the
    roof centre (a probe that finds no pixel re-centres the camera itself, so
    every probe starts from the same view). clear = found without
    re-centring, verified, >= ROOF_ICON_MARGIN base px above the icon panel
    and >= ROOF_EDGE_MARGIN base px inside the view's left/right edges."""
    cam = _roof_camera(host, centre)
    pr = host.cmd({"cmd": "map_tile_click_pos", "x": tile[0], "y": tile[1], "z": tile[2]})
    icon_top = cam["baseH"] - cam["iconH"]
    clear = (pr.get("verified") is True and pr.get("centered") is False
             and isinstance(pr.get("baseX"), int) and isinstance(pr.get("baseY"), int)
             and pr["baseY"] + ROOF_ICON_MARGIN <= icon_top
             and ROOF_EDGE_MARGIN <= pr["baseX"] <= cam["baseW"] - 1 - ROOF_EDGE_MARGIN)
    return pr, cam, icon_top, clear


def _walker_to(host, client, walker_id, tile, what):
    """Two-machine battle_teleport_unit of the walker to `tile`, unless it
    already stands there (a unit is never teleported onto its own tile)."""
    w = next(u for u in battle(host)["units"] if u["id"] == walker_id)
    if (w["x"], w["y"], w["z"]) != tile:
        session.place_deterministic(
            host, client, [{"cmd": "battle_teleport_unit", "unit": walker_id,
                            "x": tile[0], "y": tile[1], "z": tile[2]}], what=what)


def stage_alien_and_walk(host, client, walker_id):
    """test_pause_on_leave.py's staging: park the sole
    alien on the UFO's own ACCESS_LIFT column (LOS wall-blocked - no
    spot-halt). Then the walker walks the craft's roof (its top level) from one
    corner (the standable roof tile nearest a bbox corner) to the opposite
    corner with the camera centred on the roof, so the whole walk is
    on-screen and vanilla paces every step at battleXcomSpeed - the
    save request lands mid-walk. Returns (elevator, dest, lw, pending) once
    the walk is observed >=2-pending mid-flight."""
    aliens = pause_on_leave._find_alien(host)
    assert aliens, "PRECONDITION: no living alien on this boot"
    alien = aliens[0]
    walker = next(u for u in battle(host)["units"] if u["id"] == walker_id)

    lx, ly, ds_id, ds_info = pause_on_leave._locate_ufo_lift_column(host)
    assert lx is not None, f"PRECONDITION: no rare UFO lift/hull dataset column found: {ds_info}"
    elevator = (lx, ly, 1)
    away = pause_on_leave._away_direction(walker, (lx, ly))
    session.place_deterministic(
        host, client, [{"cmd": "battle_teleport_unit", "unit": alien["id"],
                        "x": lx, "y": ly, "z": 1, "dir": away}],
        what="park alien in UFO")
    print(f"[stage] alien {alien['id']} parked at UFO lift {elevator} (dir={away})")

    # (1) the roof: the craft's top level, its floor tiles and bbox; the corners
    # are the standable roof tiles nearest the bbox corners
    top, roof, bbox = _craft_roof(host, walker)
    centre = ((bbox[0] + bbox[2]) // 2, (bbox[1] + bbox[3]) // 2, top)
    print(f"[stage] roof: level z={top} tiles={len(roof)} bbox(minx,miny,maxx,maxy)={bbox} centre={centre}")
    print(f"[stage] roof tiles: {sorted(roof)}")
    anchor, corners = _roof_corners(host, client, walker_id, roof, bbox, centre)
    print(f"[stage] roof corners (bbox corner -> nearest standable roof tile): "
          + ", ".join(f"{n} {anchor[n]} -> {corners[n]}" for n in ROOF_CORNERS))

    # (2)(ii) every corner's click pixel with the camera on the roof centre
    clicks = {}
    for name, tile in corners.items():
        pr, cam, icon_top, clear = _roof_probe(host, centre, tile)
        clicks[name] = clear
        print(f"[stage] corner {name} {tile}: centered={pr.get('centered')} "
              f"verified={pr.get('verified')} base=({pr.get('baseX')},{pr.get('baseY')}) "
              f"win=({pr.get('winX')},{pr.get('winY')}) iconTop={icon_top} clear={clear} "
              f"view base={cam['baseW']}x{cam['baseH']} icons={cam['iconW']}x{cam['iconH']}")

    # (2)(i) each opposite pair, both directions: the walker on the start
    # corner, path_probe (read-only) to the opposite corner
    paths = {}
    for a, b in ROOF_PAIRS:
        _walker_to(host, client, walker_id, corners[a], f"walker to roof corner {a}")
        tile = corners[b]
        pp = host.ok({"cmd": "path_probe", "unit": walker_id, "x": tile[0], "y": tile[1], "z": tile[2]})
        paths[(a, b)] = pp
        print(f"[stage] path_probe {a} {corners[a]} -> {b} {tile}: reachable={pp.get('reachable')} "
              f"steps={pp.get('steps')} tuCost={pp.get('tuCost')} "
              f"end=({pp.get('endX')},{pp.get('endY')},{pp.get('endZ')})")

    fit = [(paths[(a, b)]["steps"], a, b) for a, b in ROOF_PAIRS
           if paths[(a, b)].get("reachable") is True
           and paths[(a, b)]["steps"] >= ROOF_MIN_STEPS and clicks[a] and clicks[b]]
    assert fit, (f"PRECONDITION: no reachable opposite-corner roof pair of >= {ROOF_MIN_STEPS} steps "
                 f"clickable without re-centring (level={top} bbox={bbox} corners={corners} "
                 f"clicks={clicks} paths={paths} roof={sorted(roof)})")
    fit.sort(key=lambda f: -f[0])   # the longer path first; ties keep the fixed pair order
    steps, a, b = fit[0]
    start, dest = corners[a], corners[b]
    tu_cost = paths[(a, b)]["tuCost"]
    print(f"[stage] chosen pair {a}->{b}: start={start} dest={dest} steps={steps} tuCost={tu_cost}")

    # (3) the walker on the start corner with its full TU stat, TAB-selected
    _walker_to(host, client, walker_id, start, f"walker to roof corner {a}")
    tus = [gc.ok({"cmd": "battle_set_unit_state", "unit": walker_id, "tu": ROOF_FULL_TU})["tu"]
           for gc in (client, host)][::-1]  # client first; tus stays [host, client]
    session.wait_seq_barrier(host, client)
    assert tus[0] == tus[1], f"PRECONDITION: the walker's full TU differs host/client: {tus}"
    assert tus[0] >= tu_cost, f"PRECONDITION: the walker's full TU {tus[0]} < the path's tuCost {tu_cost}"
    session.assert_hash_clean(host, client, full=True, what="walker full TU")
    assert pause_on_leave._select_by_tab(host, walker_id), "PRECONDITION: could not TAB-select the walker"
    walker = next(u for u in battle(host)["units"] if u["id"] == walker_id)
    assert (walker["x"], walker["y"], walker["z"]) == start, (
        f"PRECONDITION: the walker is not on the start corner {start}: {walker}")
    print(f"[stage] walker {walker_id} at {start} tu={walker.get('tu')} energy={walker.get('energy')}")

    # (4) camera on the roof centre, no HOME; (5) click the opposite corner
    _roof_camera(host, centre)
    prev = session.walk_action_id(host)
    pr = host.cmd({"cmd": "map_tile_click", "x": dest[0], "y": dest[1], "z": dest[2]})
    print(f"[stage] click {dest}: centered={pr.get('centered')} verified={pr.get('verified')} "
          f"clicked={pr.get('clicked')} base=({pr.get('baseX')},{pr.get('baseY')}) "
          f"win=({pr.get('winX')},{pr.get('winY')})")
    assert pr.get("verified") is True and pr.get("clicked") is True and pr.get("centered") is False, (
        f"PRECONDITION: the destination corner {dest} is not clickable on the roof view: {pr}")
    lw, pending = pause_on_leave._poll_walk_until_pending(host, prev, min_pending=2, timeout=25)
    if lw is None:
        # on-timeout diagnostic ONLY. The mid-walk-pending poll
        # gave up (pending stayed < 2 within the window); dump the staging/walk state
        # on BOTH machines before the assertion below fails. Fires ONLY on the failure
        # path; this is NOT a second poll and NOT a masking wait - it records a rare
        # stall (no desync) seen when two tests run at once.
        print("[poll_walk_until_pending TIMEOUT] pending=%s prev_action_id=%s"
              % (pending, prev), flush=True)
        for _nm, _gc in (("host", host), ("client", client)):
            _es = session.event_state(_gc); _lw = _es.get("lastWalk") or {}
            _steps = _lw.get("steps") or []; _planned = _lw.get("plannedLen", 0)
            print("  [%s] ok=%s lastSeqApplied=%s lastSeqEmitted=%s queueDepth=%s "
                  "lastWalk{actionId=%s(prev=%s) active=%s plannedLen=%s steps=%s pending=%s}"
                  % (_nm, _es.get("ok"), _es.get("lastSeqApplied"), _es.get("lastSeqEmitted"),
                     _es.get("queueDepth"), _lw.get("actionId"), prev, _lw.get("active"),
                     _planned, len(_steps), _planned - len(_steps)), flush=True)
    assert lw is not None and pending >= 2, (
        f"PRECONDITION: walk never reached >=2-pending mid-flight (pending={pending})")
    print(f"[walk] pending={pending} plannedLen={lw.get('plannedLen')} dest={dest}")
    return elevator, dest, lw, pending


def main():
    # battlescapeScale 5 (SCALE_SCREEN): the host's battlescape
    # fills the 640x400 harness window. On the 320x200 view no opposite roof
    # corner pair is clickable clear of the icon panel and the view's edges.
    host_dir = make_user_dir("crbc_host", options={"battleXcomSpeed": 200, "battlescapeScale": 5})
    client_dir = make_user_dir("crbc_client")
    host = GameClient("host", 47861, host_dir)
    client = GameClient("client", 47862, client_dir)
    fail = None
    try:
        host.spawn(); client.spawn()
        host.connect(); client.connect()

        host_squad, guest_local_id, expected_names = bring_up_craft_roof_separate(host, client, port=PORT)

        guest_battle_id = _guest_battle_id(host)
        assert _guest_battle_id(client) == guest_battle_id, (
            "guest battle soldierId differs between machines - not a shared live battle")
        expected_seats = {sid: 0 for sid in host_squad}
        expected_seats[guest_battle_id] = 1
        session.assert_control_split(host, client, expected_seats, what="separate_resume pre-save live split")

        walker_id = _host_squad_battle_units(host, host_squad)[0]["id"]
        walker_before = next(u for u in battle(host)["units"] if u["id"] == walker_id)
        pos_before = (walker_before["x"], walker_before["y"], walker_before["z"])

        elevator, dest, lw, pending = stage_alien_and_walk(host, client, walker_id)

        before_files = set(session.save_files(host_dir))
        deferrals_before = battle(host).get("coopSaveDeferrals")
        r = host.ok({"cmd": "save_game_ui", "type": "quick_battle"})
        # DEFERRAL (mid_walk_save), read from the game's own record. Observing
        # the latch armed with no file yet is not reliable: that window closes
        # when the walk drains. A walk whose remaining steps run off-screen
        # (interval 0) and halt on TU drains within ~25-200 ms of the request,
        # and each battle_state reply reaches the test after the game handled
        # it, so the first look can land after the deferred write (seen with
        # two tests at once: deferred -> halt +22 ms -> written +25 ms; the
        # first poll saw the new file with the latch already cleared). The game
        # records every deferral (`coopSaveDeferrals`, bumped at "[coop-save]
        # deferred until quiescent") and the tick of the deferred write
        # (`coopSaveDeferredWrittenAt`, at "[coop-save] written"), and the
        # host's `lastWalk.endTick` is the tick its walk ended. So: wait for
        # the new file (30 s: SaveGameState::think()'s 10-frame warmup runs
        # first and two tests at once slow frames), assert the save was
        # deferred exactly once across the request, and - after the file
        # exists (below) - that the deferred write came no earlier than the
        # walk's end.
        immediate_files = set()
        poll_iters = 0
        t_start = time.time()
        deadline = t_start + 30.0
        while time.time() < deadline:
            poll_iters += 1
            immediate_files = set(session.save_files(host_dir)) - before_files
            if immediate_files:
                break
            time.sleep(0.1)
        elapsed = time.time() - t_start
        deferrals_after = battle(host).get("coopSaveDeferrals")
        assert isinstance(deferrals_before, int) and deferrals_after == deferrals_before + 1, (
            f"mid_walk_save VACUITY: the mid-walk save request (pending={pending}) was not deferred "
            f"exactly once - coopSaveDeferrals {deferrals_before} -> {deferrals_after} "
            f"after {poll_iters} poll(s)/{elapsed:.1f}s: {r}")
        print(f"PASS mid_walk_save deferral: coopSaveDeferrals {deferrals_before} -> {deferrals_after} "
              f"(walk pending={pending}, new file after {poll_iters} poll(s)/{elapsed:.1f}s)")

        # drain the walk to its own natural end
        for _ in range(150):
            if not (session.event_state(host).get("lastWalk") or {}).get("active"):
                break
            time.sleep(0.2)
        time.sleep(0.5)
        walker_after = next(u for u in battle(host)["units"] if u["id"] == walker_id)
        pos_after = (walker_after["x"], walker_after["y"], walker_after["z"])
        assert pos_after != pos_before, (
            f"VACUITY: the walk never changed the walker's tile (still {pos_before}) - "
            f"the deferral proof is vacuous without a real mid-walk save")

        sp_after = None
        new_files = set()
        for _ in range(50):
            sp_after = battle(host).get("coopSavePending")
            new_files = set(session.save_files(host_dir)) - before_files
            if sp_after is False and new_files:
                break
            time.sleep(0.2)
        assert sp_after is False, f"mid_walk_save: coopSavePending never cleared after the walk drained: {sp_after}"
        assert len(new_files) == 1, f"mid_walk_save: expected exactly one new save file, got {sorted(new_files)}"
        savpath = os.path.join(host_dir, next(iter(new_files)))
        print(f"PASS mid_walk_save: coopSavePending cleared, one new save written -> {savpath}")

        # the deferred write came no earlier than the walk's end -
        # both are the host's own SDL_GetTicks(), read once the file exists.
        rec = battle(host)
        walk_end = (session.event_state(host).get("lastWalk") or {}).get("endTick")
        written_at = rec.get("coopSaveDeferredWrittenAt")
        assert (isinstance(walk_end, int) and walk_end > 0 and isinstance(written_at, int)
                and written_at >= walk_end), (
            f"mid_walk_save: the deferred save was not written after the walk ended (deferral broken): "
            f"coopSaveDeferredWrittenAt={written_at} lastWalk.endTick={walk_end} "
            f"coopSaveDeferredAt={rec.get('coopSaveDeferredAt')}")
        print(f"PASS mid_walk_save write-after-walk-end: coopSaveDeferredWrittenAt={written_at} >= "
              f"lastWalk.endTick={walk_end} (deferred at {rec.get('coopSaveDeferredAt')})")

        sav_status, sav_pos, sav_block = _sav_status_pos(savpath, walker_id)
        assert sav_status == STATUS_STANDING, (
            f"mid_walk_save: the written save's walker status={sav_status} (want STANDING={STATUS_STANDING}, "
            f"never WALKING={STATUS_WALKING}) - the file does not hold the post-walk state:\n{sav_block}")
        assert sav_pos == pos_after, (
            f"mid_walk_save: the written save's walker position={sav_pos} != the live post-drain position "
            f"{pos_after} - the file does not hold the post-walk state:\n{sav_block}")
        print(f"PASS mid_walk_save: the .sav holds the walker's exact post-drain state "
              f"(status={sav_status}, pos={sav_pos})")

        # ---- record `post` on BOTH machines, right after the drain ---------
        def _snapshot(gc):
            bs = battle(gc)
            es = session.event_state(gc)
            wu = next(u for u in bs["units"] if u["id"] == walker_id)
            return {
                "walker_pos": (wu["x"], wu["y"], wu["z"]),
                "walker_tu": wu["tu"],
                "walker_status": wu["status"],
                "turn": bs.get("turn"),
                "side": bs.get("side"),
                "mapFingerprint": bs.get("mapFingerprint"),
                "unit_ids": sorted(u["id"] for u in bs["units"]),
                "turnMode": es.get("turnMode"),
                "deployment": bs.get("deployment"),
            }

        post_host = _snapshot(host)
        post_client = _snapshot(client)
        assert post_host == post_client, (
            f"pre-quit snapshots differ between machines:\n  host={post_host}\n  client={post_client}")
        post = post_host
        print(f"post-drain snapshot recorded (both machines agree): {post}")

        session.assert_client_zero_disk(client_dir)
        host.shutdown(); client.shutdown()

        # relaunch: host reuses its dir (save present); client gets an EMPTY dir.
        host = GameClient("host", 47863, host_dir)
        client = GameClient("client", 47864, make_user_dir("crbc_client2"))
        host.spawn(); client.spawn()
        host.connect(); client.connect()

        session.resume_campaign_battle(host, client, os.path.basename(savpath), port=RESUME_PORT,
                                       timeout=180)

        for gc, tag in ((host, "host"), (client, "client")):
            bs = battle(gc)
            assert bs.get("inBattle"), f"{tag}: not inBattle after resume: {bs}"
            assert bs.get("phase") == "Active", f"{tag}: phase={bs.get('phase')!r} after resume"
        auth_h = battle(host).get("authority", {})
        auth_c = battle(client).get("authority", {})
        assert auth_h.get("battleId") and auth_h.get("battleId") == auth_c.get("battleId"), (
            f"battleId not equal/non-zero after resume: host={auth_h.get('battleId')} "
            f"client={auth_c.get('battleId')}")

        # battle_ready saveBlob EQUAL (log) + desyncSeen==false both
        logp = os.path.join(host.user_dir, "openxcom.log")
        lines = []
        if os.path.exists(logp):
            with open(logp, encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        mism = [ln for ln in lines if "battle_ready saveBlob MISMATCH" in ln]
        eq = [ln for ln in lines if "battle_ready saveBlob EQUAL" in ln]
        assert not mism, f"host log carries a battle_ready saveBlob MISMATCH: {mism[-1]}"
        assert eq, "host log never logged 'battle_ready saveBlob EQUAL' after resume"
        for gc, tag in ((host, "host"), (client, "client")):
            assert not session.event_state(gc).get("desyncSeen"), f"{tag}: desyncSeen after resume"
        print(f"PASS resume hash: {eq[-1].strip()}, desyncSeen false both")

        settle_and_assert(host, client, "after resume", expected_names)

        for gc, tag in ((host, "host"), (client, "client")):
            snap = _snapshot(gc)
            assert snap == post, (
                f"{tag}: post-resume snapshot != pre-quit `post`:\n  post={post}\n  {tag}={snap}")
        # "never replay the walk": lastSeqApplied
        # is NOT 0 after a resume - the battle-entry side-begin reveal
        # restate legitimately sends its own bt_ev(kind=reveal) to re-sync FOV
        # on ANY battle entry (fresh join or resume alike), so lastSeqApplied
        # advances for a reason that has nothing to do with the walk. The
        # walker's snapshot equality (asserted above) already proves the
        # client received the post-drain state directly; this checks the
        # narrower, correct claim - no WALK event for this unit was ever
        # applied on the resumed client.
        client_events = session.event_log(client, tail=100)
        walk_replays = [e for e in client_events if e.get("kind") == "walk"]
        assert not walk_replays, (
            f"client applied walk event(s) after resume (a replay, not a direct "
            f"post-drain snapshot): {walk_replays}")
        assert post["walker_status"] != STATUS_WALKING, "post snapshot itself is WALKING - unsound"
        print(f"PASS resumed state == post-drain snapshot on both machines; "
              f"no walk event replayed on the client")

        # PARALLEL mode (this battle's turnMode): coopEndTurnTally has NO end-
        # turn arm/tally concept until the first real END TURN press (parallel
        # emits nothing at entry, as test_end_turn_tally.py also checks) - a
        # PARALLEL battle (fresh entry OR resumed, neither ever pressed END
        # TURN here) reads the reset() default {turn:0,side:'',count:0,
        # needed:0,ready:[]}, not {count:0,needed:2} (that shape is
        # TRADITIONAL mode's two-seat entry tally: test_turn_baton.py and
        # test_end_turn_tally.py check it, test_midbattle_resume.py resumes a
        # TRADITIONAL battle).
        RESET_TALLY = {"turn": 0, "side": "", "count": 0, "needed": 0, "ready": [], "activeSeat": -1}
        for gc, tag in ((host, "host"), (client, "client")):
            tally = session.event_state(gc).get("coopEndTurnTally", {})
            assert tally == RESET_TALLY, (
                f"{tag}: PARALLEL-mode tally after resume is not the reset() "
                f"default {RESET_TALLY}: {tally}")
        print(f"PASS tally after resume (PARALLEL, reset default, no end-turn activity "
              f"yet): {RESET_TALLY}")

        # host's RESUME click - CoopState(62) -> BattlescapeState, no HostMenu/LobbyMenu
        session.press_back_when_shown(host, "host RESUME", codes=(60, 62))
        for gc, tag in ((host, "host"), (client, "client")):
            gc.wait_for(f"{tag} on BattlescapeState after RESUME",
                        lambda gc=gc: (top(gc) == "BattlescapeState") or None, timeout=60, interval=0.5)
            assert not has(gc, "HostMenu") and not has(gc, "LobbyMenu"), (
                f"{tag}: HostMenu/LobbyMenu still on stack after RESUME: {states(gc)}")
        print("PASS resume_click: both machines on BattlescapeState after RESUME, no HostMenu/LobbyMenu")

        # Only the ADMIT + DENY legs of session.assert_seat_commands run here:
        # the CLIENT walks one of its own units one step (action_end on both,
        # then assert_hash_clean) and is refused on a host soldier. The host's
        # click-select refusal leg is covered on a FRESH battle entry, not part
        # of this scenario - host_check=False.
        session.assert_seat_commands(host, client, guest_battle_id, host_squad[0],
                             host_check=False, what="separate_resume after resume")

        session.assert_client_zero_disk(client.user_dir)
        print("PASS zero-disk: resumed client user dir clean")
        print("ALL SEPARATE MID-BATTLE RESUME TESTS PASSED")
    except Exception as e:
        fail = e
        print(f"[FAIL] {e}")
        import traceback
        traceback.print_exc()
    finally:
        host.shutdown(); client.shutdown()

    if fail:
        sys.exit(2)
    sys.exit(0)


if __name__ == "__main__":
    main()
