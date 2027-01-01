"""test_strafe_step_facing.py: a soldier's one-tile strafe (Ctrl + click with the "Alternate movement methods" option
on) leaves the soldier facing the same way on both machines.

In a strafe, vanilla moves the unit one tile without turning it: the unit walks in the step's direction and, when the
step ends, it faces the way it faced before. The second player's machine (the client) replays each step of a host walk
from its `walk_step` event. If the replay turns the unit toward the step and never turns it back, the two machines
disagree on the unit's facing, the client's hash check fails and the battle is repaired as a desync, which is what a
player reported after a Ctrl move.

The boot: test_ownerless_units.bring_up (lobby key 48688, a Small Scout; soldier H on seat 0, the host's), the host
with the strafe option on, dirs strafe_step_host / strafe_step_client. H goes to TILE facing FACING0 on both machines
(a hash-gated teleport). The host TAB-selects H, sets its Ctrl touch flag, left-clicks DEST (one tile east, one octant
off H's facing, so vanilla makes it a strafe), clears the flag, and waits until both machines have H on DEST and the
host is idle.
  strafe_step   on both machines H stands on DEST, and on the host H still faces FACING0 (the host took the click as a
                strafe)
  same_facing   on the client H's facing and turret facing (a serialized field every unit has) equal the host's
  common        every hash bucket EQUAL, desyncSeen false on both, no new crash file

One EVIDENCE line, then one PASS / FAIL line per cell. A cell whose precondition failed FAILs "not reached". One run is
the result, no skip path. Exit 0 only when every cell passes, else 2. Run it in the foreground to completion.

Run:  python tools/coop_test/test_strafe_step_facing.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_ownerless_units as OWN  # noqa: E402
from test_seat_pacing import tab_select, real_click_walk  # noqa: E402
from test_battle_end_rules import wait_until  # noqa: E402

SILENT_SKIP = "puts a tank in the places of its craft that the soldiers of a third player take"

H = OWN.H                        # the boot's soldier on seat 0 (the host's)
TILE = OWN.STAGE_H               # open ground with open tiles east of it (that file's own staging tile for H); any
                                 # tile on open ground whose east neighbour is open
FACING0 = 1                      # north-east: one octant off the step east, so vanilla takes the Ctrl click as a
                                 # strafe (it does for a step at most two octants off the facing); any facing one or
                                 # two octants off the step
DEST = (TILE[0] + 1, TILE[1], TILE[2])   # the strafe's one tile, due east of TILE
HOST_OPTIONS = {"strafe": True}  # vanilla strafes on a Ctrl click only with "Alternate movement methods" on
STEP_S = 30                      # bound for the walk and the host going idle (the step takes well under 1 s)
CELLS = ("strafe_step", "same_facing", "common")


def soldier(gc):
    u = G3F.units(gc).get(H) or {}
    return {k: u.get(k) for k in ("x", "y", "z", "direction", "directionTurret", "tu", "energy")}


def desync_lines(gc):
    return [ln.split("\t")[-1][:300] for ln in G3F.log_lines(gc) if "DESYNC" in ln or "bt_desync" in ln][:3]


def strafe_row(host, client, crash0):
    cells, ev = {}, {}
    ev["teleport"] = OWN.tele(host, client, H, TILE, FACING0, "H onto open ground").get("to")
    ev["before"] = {"host": soldier(host), "client": soldier(client)}
    ev["selected"] = tab_select(host, H)
    if not ev["selected"]:
        for n in ("strafe_step", "same_facing"):
            cells[n] = (False, f"not reached (tab_select(host, {H}) did not select H; selectedId "
                               f"{battle_state(host).get('selectedId')})")
    else:
        mods = [host.cmd({"cmd": "set_touch_modifiers", "ctrl": True})]
        try:
            real_click_walk(host, DEST)
        finally:
            mods.append(host.cmd({"cmd": "set_touch_modifiers", "ctrl": False}))
        ev["mods"] = [{k: m.get(k) for k in ("ok", "ctrl")} for m in mods]
        _, ev["walkS"] = wait_until(lambda: G3F.pos(host, H) == DEST and G3F.pos(client, H) == DEST
                                    and G3F.es(client, "inFlight") is None, STEP_S, 0.1)
        try:
            session.wait_host_idle(host, client, timeout=STEP_S)
        except Exception as e:
            ev["idleError"] = str(e)[:200]
        h, c = soldier(host), soldier(client)
        ev["after"] = {"host": h, "client": c}
        at = [(h["x"], h["y"], h["z"]), (c["x"], c["y"], c["z"])]
        cells["strafe_step"] = (at == [DEST, DEST] and h["direction"] == FACING0,
                                f"H host/client at {at} (want {DEST} on both); host facing {h['direction']} "
                                f"(want {FACING0}: a strafe keeps the facing); Ctrl on / off {ev['mods']}")
        if not cells["strafe_step"][0]:
            cells["same_facing"] = (False, "not reached (strafe_step failed)")
        else:
            hf, cf = (h["direction"], h["directionTurret"]), (c["direction"], c["directionTurret"])
            cells["same_facing"] = (cf == hf, f"H facing / turret facing host {hf}, client {cf} (want equal)")
    ev["desyncLog"] = {"host": desync_lines(host), "client": desync_lines(client)}
    cells["common"] = G3F.common(host, client, crash0)
    return cells, ev


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("strafe_step_host", options=HOST_OPTIONS))
    client = GameClient("client", None, make_user_dir("strafe_step_client"))
    rows, fails = (("strafe", CELLS),), 0
    try:
        try:
            boot, crash0 = OWN.bring_up(host, client)
            print(f"[strafe_step_facing] boot: {json.dumps(boot, default=str)}", flush=True)
        except G3F.Miss:
            fails = G3F.fail_all(rows, "boot (setup failure, see the CAPTURE boot line)")
        else:
            fails += G3F.run_row("strafe", CELLS, lambda: strafe_row(host, client, crash0))
    finally:
        G3F.shut(host, client)
    print(f"test_strafe_step_facing: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
