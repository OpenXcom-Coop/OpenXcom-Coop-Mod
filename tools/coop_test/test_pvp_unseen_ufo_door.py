"""test_pvp_unseen_ufo_door.py: gm2 PvP (the client plays the aliens, the host X-COM). The X-COM player looks at the map
during the aliens' turn, so a UFO door that an unseen alien opens is drawn closed there: it is closed again before the
player's own turn, and an open door would give the alien away.

Boot (key 49091, dirs pvp_unseen_ufo_door_host / _client): the gm2 bring-up with STR_SMALL_SCOUT, X-COM's craft
STR_LIGHTNING (its hull has the map's only UFO door) and map seed 1, every live unit's reactions 0. Staging on both
machines (battle_teleport_*, the hash gate): every X-COM soldier in the corner farthest from the craft's door and
facing that corner, the alien A inside the craft at the door, facing it. Then the host's END TURN -> side 1 turn 1,
which recomputes the sight of every unit.
  door_opens  A opens the door by the client's turn intent to the direction it already faces (vanilla's right click on a
      door). door_opens-open (isUfoDoorOpen False before, True after on both machines), door_opens-unseen (A not in the
      host's spotted), door_opens-alien (the pixels round the door changed on the client: its own alien is there and
      sees it), door_opens-xcom (the same pixels on the host, its camera centred on the door, did not change),
      door_opens-map (the host's hiddenMovementShown True: those pixels are the map).
  door_closed  the client's END TURN -> side 0 turn 2: door_closed-closed (isUfoDoorOpen False on both machines).
Common cell (<row>-common): every hash bucket EQUAL, desyncSeen false on both, no new file in this harness slot's crash
folder.
Without the door rule door_opens-xcom FAILs. One EVIDENCE line per row, one PASS/FAIL line per cell, then the row
verdict; every row runs after a failure. A boot step past its bound prints ONE CAPTURE line and fails every row "boot";
a staging step past its bound fails every row "staging". ONE run is the result, no skip path; exit 0 only when every
cell passes, else 2.

Run:  python tools/coop_test/test_pvp_unseen_ufo_door.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, FACTION_PLAYER, FACTION_HOSTILE  # noqa: E402
import repro_pvp_side_relative as raw  # noqa: E402
from repro_atom_side_begin import row_for  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_pvp_react_mc as RM  # noqa: E402
import test_host_combat as HC  # noqa: E402

KEY = "49091"
A_ID = RM.A_ID                    # 1000000: the only alien, the client's seat 1
CRAFT, MAP_SEED = "STR_LIGHTNING", 1
STEP_S = 30
DOOR_S = 1.5                      # the opening door's frames are over by then
AROUND = (40, 48)                 # half width / half height of the compared rectangle round the door's tile, pixels
ROWS = (("door_opens", ("door_opens-open", "door_opens-unseen", "door_opens-alien", "door_opens-xcom",
                        "door_opens-map", "door_opens-common")),
        ("door_closed", ("door_closed-closed", "door_closed-common")))


def boot(host, client):
    raw.sid.bring_up_lobby(host, client, KEY)
    r = host.ok({"cmd": "lobby_set_team", "row": row_for(host, "ClientPlayer"), "team": "Alien"})
    assert r.get("gamemode") == 2, f"lobby_set_team Alien answered gamemode {r.get('gamemode')} (want 2)"
    time.sleep(1)   # the team change settles on the client
    host.ok({"cmd": "lobby_action"})
    host.wait_for("host at battle settings", lambda: (not session.has_state(host, "LobbyMenu")) or None)
    host.ok({"cmd": "newbattle_mission", "type": raw.MISSION})
    host.ok({"cmd": "newbattle_craft", "type": CRAFT})
    host.ok({"cmd": "set_seed", "seed": MAP_SEED})
    host.ok({"cmd": "newbattle_ok"})
    session.briefings_to_battlescape(host, client)
    session.wait_host_idle(host, client, timeout=STEP_S)


def stage(host, client):
    door, mx, my = session.lightning_door(host)
    a, b = session.door_sides(door)
    inside, outside = (a, b) if session._tile_standable(host, a) else (b, a)
    assert session._tile_standable(host, inside), f"neither side of the craft's door {door} is standable"
    corner = ("S" if door["y"] < my / 2.0 else "N") + ("E" if door["x"] < mx / 2.0 else "W")
    to_door = session.dir_between(inside, outside)
    session.place_deterministic(host, client, [
        {"cmd": "battle_teleport_all", "faction": "player", "corner": corner, "facing": session._CORNER_FACING[corner]},
        {"cmd": "battle_teleport_unit", "unit": A_ID, "x": inside[0], "y": inside[1], "z": inside[2],
         "dir": to_door}], what="the alien at the craft's door")
    side = {}
    RM.side_change(host, client, host, FACTION_HOSTILE, 1, side)
    return {"door": (door["x"], door["y"], door["z"], door["part"]), "inside": inside, "toDoor": to_door,
            "corner": corner, "turnSide": side.get("turnSide")}


def is_open(gc, at):
    d = session.door_lookup(gc, at)
    return None if d is None else d.get("isUfoDoorOpen")


def pixels_round(gc, tile):
    """The palette indices of the rectangle round `tile` as this machine's screen shows it now."""
    s = gc.ok({"cmd": "map_tile_screen_pos", "x": tile[0], "y": tile[1], "z": tile[2]})
    r = gc.ok({"cmd": "screen_pixels", "x": s["screenX"] - AROUND[0], "y": s["screenY"] - AROUND[1],
               "w": 2 * AROUND[0], "h": 2 * AROUND[1]})
    return r.get("pixels")


def changed(a, b):
    """How many bytes of two screen_pixels replies differ (-1: not the same rectangle)."""
    return -1 if not a or not b or len(a) != len(b) else sum(x != y for x, y in zip(a, b))


def row_door_opens(host, client, crash0, st):
    ev, cells, at, tile = {}, {}, st["door"], st["door"][:3]
    for gc in (client, host):
        HC.stage_camera(gc, tile)
    time.sleep(DOOR_S)
    before = [is_open(gc, at) for gc in (host, client)]
    px = [pixels_round(gc, tile) for gc in (host, client)]
    ev["still"] = [changed(p, pixels_round(gc, tile)) for p, gc in zip(px, (host, client))]
    ev["resp"] = session.send_turn(client, A_ID, st["toDoor"])
    ok, ev["openS"] = RM.wait_until(lambda: is_open(host, at) and is_open(client, at), STEP_S, 0.1)
    session.wait_host_idle(host, client, timeout=STEP_S)
    for gc in (client, host):
        HC.stage_camera(gc, tile)
    time.sleep(DOOR_S)
    after = [is_open(gc, at) for gc in (host, client)]
    diff = [changed(p, pixels_round(gc, tile)) for p, gc in zip(px, (host, client))]
    b = battle_state(host)
    ev.update(before=before, after=after, diff=diff, spotted=b.get("spotted"), at=G3F.pos(host, A_ID),
              facing=G3F.units(host)[A_ID].get("direction"))
    cells["door_opens-open"] = (before == [False, False] and after == [True, True],
                                f"isUfoDoorOpen host/client {before} -> {after} (want False -> True on both)")
    cells["door_opens-unseen"] = (A_ID not in (b.get("spotted") or []), f"the host's spotted {b.get('spotted')} (want "
                                                                        f"{A_ID} not in it)")
    cells["door_opens-alien"] = (diff[1] > 0, f"client: {diff[1]} pixel(s) round the door changed (want > 0)")
    cells["door_opens-xcom"] = (diff[0] == 0, f"host: {diff[0]} pixel(s) round the door changed (want 0)")
    cells["door_opens-map"] = (b.get("hiddenMovementShown") is True, f"host hiddenMovementShown "
                                                                     f"{b.get('hiddenMovementShown')} (want True)")
    cells["door_opens-common"] = G3F.common(host, client, crash0)
    return cells, ev


def row_door_closed(host, client, crash0, st):
    ev, cells = {}, {}
    RM.side_change(host, client, client, FACTION_PLAYER, 2, ev)
    got = [is_open(gc, st["door"]) for gc in (host, client)]
    cells["door_closed-closed"] = (got == [False, False], f"isUfoDoorOpen host/client {got} on X-COM's next turn (want "
                                                          f"False on both)")
    cells["door_closed-common"] = G3F.common(host, client, crash0)
    return cells, ev


def run_boot():
    host = GameClient("host", None, make_user_dir("pvp_unseen_ufo_door_host"))
    client = GameClient("client", None, make_user_dir("pvp_unseen_ufo_door_client"))
    m = (host, client)
    try:
        try:
            G3F.guarded("boot", lambda: boot(host, client), m)
            crash0 = session._crash_log_snapshot()
            G3F.guarded("boot", lambda: G3F.reactions_zero(host, client), m)
        except G3F.Miss:
            return G3F.fail_all(ROWS, "boot (setup failure, see the CAPTURE boot line)")
        try:
            st = G3F.guarded("staging", lambda: stage(host, client), m)
        except G3F.Miss:
            return G3F.fail_all(ROWS, "staging (see the CAPTURE staging line)")
        print(f"EVIDENCE staging: {json.dumps(st, sort_keys=True, default=str)}", flush=True)
        rows = dict(ROWS)
        fails = G3F.run_row("door_opens", rows["door_opens"], lambda: row_door_opens(host, client, crash0, st))
        fails += G3F.run_row("door_closed", rows["door_closed"], lambda: row_door_closed(host, client, crash0, st))
        return fails
    finally:
        G3F.shut(host, client)


def main():
    t0 = time.time()
    fails = run_boot()
    print("ALL ROWS PASS" if not fails else f"FAILED: {fails} cell(s)", flush=True)
    print(f"test_pvp_unseen_ufo_door: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
