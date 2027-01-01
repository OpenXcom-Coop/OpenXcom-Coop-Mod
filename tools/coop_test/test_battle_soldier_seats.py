"""Every battle start gives a soldier the seat of its owner, whatever that seat's number is.

A craft landing has done so from the start. A base defence, a base defence that starts again after the other player
returned, and the final mission wrote seat 1 for every owner that is not the host, so the soldiers of a third and a
fourth player obeyed the second one.

Two machines are enough to see it: the test gives soldiers to seats 0, 1, 2 and 3 on both machines and starts the battle.
  * the geoscape soldier's battle seat equals its owner's number, on the host, which builds the battle;
  * on both machines the second player commands its own soldiers and none of seats 2 and 3. Those seats have no player
    here, so their soldiers fall to the host, as they do after a landing.

Rows: base_defense, final_mission (SHARED), base_defense_again (SEPARATE: the client's game dies while the base defence
starts, it comes back, and the host presses RESUME).

Run:  python tools/coop_test/test_battle_soldier_seats.py
Exit 0 = pass; 2 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session
import shared_fixture
import test_failed_base_defense as drop_flow

SILENT_SKIP = "a start that one player cannot finish is undone with two players, with more players the battle waits for the one who is missing"

UFO = {"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
       "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"}


def roster(gc, base):
    """{soldier id: soldier} of one base"""
    return {s["id"]: s for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == base for s in b["soldiers"]}


def deal_owners(machines, base, ids):
    """Gives the soldiers `ids` to seats 0, 1, 2, 3, 0, ... on every machine -> {id: owner}"""
    owners = {sid: i % 4 for i, sid in enumerate(ids)}
    for gc in machines:
        for sid, owner in owners.items():
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": owner, "base": base})
    return owners


def unit_seats(gc):
    """{soldier id: seat} of the player-side units in the battle"""
    return {u["soldierId"]: u["coop"] for u in gc.ok({"cmd": "battle_state"}).get("units") or []
            if u["soldierId"] != -1 and u["faction"] == 0}


def wait_battle(gc, who):
    gc.wait_for(f"{who} is in the battle", lambda: gc.cmd({"cmd": "battle_state"}).get("inBattle") or None,
                timeout=120, interval=0.5)


def check(row, host, client, base, owners):
    """The two statements of this file -> list of what is wrong"""
    wrong = []
    soldiers = roster(host, base)
    seats = {sid: soldiers[sid]["coop"] for sid in owners if sid in soldiers}
    print(f"{row}: owner -> battle seat on the host: {sorted((owners[s], seats[s]) for s in seats)}", flush=True)
    if len(seats) != len(owners):
        wrong.append(f"{row}: soldiers {sorted(set(owners) - set(seats))} are no longer in {base}")
    for sid, seat in seats.items():
        if seat != owners[sid]:
            wrong.append(f"{row}: soldier {sid} of seat {owners[sid]} has battle seat {seat}")
    for who, gc in (("host", host), ("client", client)):
        units = unit_seats(gc)
        print(f"{row}: owner -> unit seat on the {who}: "
              f"{sorted((owners[s], units[s]) for s in units if s in owners)}", flush=True)
        if len({owners[s] for s in units if s in owners}) != 4:
            wrong.append(f"{row}: the battle on the {who} does not hold soldiers of all four seats: {units}")
        for sid, seat in units.items():
            if sid in owners and (seat == 1) != (owners[sid] == 1):
                wrong.append(f"{row}: on the {who} soldier {sid} of seat {owners[sid]} obeys seat {seat}")
    return wrong


def row_base_defense():
    js = shared_fixture.bring_up("seats_basedef", (48934, 48935, 48134))
    try:
        base = js.host.ok({"cmd": "base_report"})["name"]
        owners = deal_owners((js.host, js.client), base, sorted(roster(js.host, base)))
        ufo = js.host.ok(UFO)
        js.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
        wait_battle(js.host, "host")
        wait_battle(js.client, "client")
        return check("base_defense", js.host, js.client, base, owners)
    finally:
        js.shutdown()


def row_final_mission():
    js = shared_fixture.bring_up("seats_final", (48936, 48937, 48136))
    host, client = js.host, js.client
    try:
        base = host.ok({"cmd": "base_report"})["name"]
        craft = next(c["id"] for b in host.ok({"cmd": "geo_state"})["bases"] if b["name"] == base
                     for c in b["crafts"] if "SKYRANGER" in c["type"])
        ids = sorted(roster(host, base))
        for sid in ids:
            if roster(host, base)[sid]["craftId"] != craft:
                host.ok({"cmd": "craft_assign", "craft_id": craft, "base": base, "soldier_id": sid, "on": True})
        host.wait_for("everybody aboard",
                      lambda: all(s["craftId"] == craft for s in roster(host, base).values()) or None, timeout=30)
        owners = deal_owners((host, client), base, ids)
        host.ok({"cmd": "open_cydonia", "craft_id": craft, "craft_type": "STR_SKYRANGER"})
        host.wait_for("the question", lambda: session.has_state(host, "ConfirmCydoniaState") or None)
        host.ok({"cmd": "confirm_cydonia"})
        client.wait_for("the second player is asked", lambda: session.has_state(client, "VoteMenu") or None)
        session.click_widget_ready(client, "YES")
        wait_battle(host, "host")
        wait_battle(client, "client")
        return check("final_mission", host, client, base, owners)
    finally:
        js.shutdown()


def row_base_defense_again():
    x = drop_flow.boot("seats_again", drop_flow.KEY_DROP)
    try:
        if x.err:
            raise AssertionError(f"bring-up: {x.err}")
        ids = sorted(roster(x.host, x.hbase))
        owners = deal_owners((x.host, x.client), x.hbase, ids)
        x.client.ok({"cmd": "hold_battle_ready", "on": True})
        ufo = x.host.ok(UFO)
        x.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
        x.client.wait_for("the client has loaded the battle",
                          lambda: x.client.ok({"cmd": "hold_battle_ready"}).get("held") or None, timeout=120)
        x.client.kill()
        x.host.wait_for("the start is undone",
                        lambda: not x.host.cmd({"cmd": "battle_state"}).get("inBattle") or None, timeout=60)
        time.sleep(1.0)
        ev = {}
        if not drop_flow.rejoin(x, len(drop_flow.log(x.host)), ev):
            raise AssertionError(f"the client did not come back: {ev}")
        wait_battle(x.host, "host")
        wait_battle(x.client2, "client")
        return check("base_defense_again", x.host, x.client2, x.hbase, owners)
    finally:
        for gc in (x.client2, x.client, x.host):
            if gc is not None and gc.proc is not None:
                gc.shutdown()


def main():
    wrong = []
    for row in (row_base_defense, row_final_mission, row_base_defense_again):
        t0 = time.time()
        try:
            found = row()
        except Exception as e:
            found = [f"{row.__name__} did not finish: {e}"]
        print(f"{'FAIL' if found else 'PASS'} {row.__name__[4:]} in {time.time() - t0:.1f}s", flush=True)
        for line in found:
            print("  " + line, flush=True)
        wrong += found
    print(f"\ntest_battle_soldier_seats: {'FAILED, ' + str(len(wrong)) + ' wrong' if wrong else 'PASSED'}")
    return 2 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
