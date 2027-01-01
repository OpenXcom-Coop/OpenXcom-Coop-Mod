"""PvP campaign: a soldier of the X-COM player cannot be given to the alien player.

For either player as the aliens: the give-unit key opens no window on Soldier Info and on the soldiers list, the host
refuses the order itself, and the soldier stays the X-COM player's on both machines.

Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pvp_fixture
import screen_clicks as ui
from harness import GameClient, make_user_dir, shutdown_clients

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

BASE = "XcomBase"

failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"))
    if not ok:
        failures.append(row)


def owners(gc):
    return {s["id"]: s["owner"] for s in gc.ok({"cmd": "roster_record", "base": BASE})["soldiers"]}


def no_window(xcom, row):
    opened = ui.poll(lambda: ui.top(xcom) == "GiftSoldierMenu", 1.5)
    check(f"{row}: the give-unit key opens no window", not opened, ui.stack(xcom))
    if opened:
        ui.click(xcom, ui.button("CANCEL"))


def run(alien_player, ports):
    row = f"aliens: {alien_player}"
    host = GameClient("host", ports[0], make_user_dir(f"pvp_gift_{alien_player}_host"))
    client = GameClient("client", ports[1], make_user_dir(f"pvp_gift_{alien_player}_client"))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        pvp_fixture.start_pvp_campaign(host, client, ports[2], alien_player=alien_player)
        xcom, alien_seat = (host, 1) if alien_player == "client" else (client, 0)
        before = [owners(host), owners(client)]
        assert before[0] and before[0] == before[1] and set(before[0].values()) == {1 - alien_seat}, (
            "premise: every soldier is the X-COM player's", before)
        sid = next(iter(before[0]))
        ui.close_to_geoscape(xcom)
        xcom.ok({"cmd": "open_soldier_info", "base": BASE, "soldierId": sid})
        ui.wait_top(xcom, "SoldierInfoState")
        ui.press(xcom, ui.KEY_GIVE_UNIT)
        no_window(xcom, f"{row}, Soldier Info")
        ui.close_to_geoscape(xcom)
        xcom.ok({"cmd": "open_soldiers", "base": BASE})
        ui.wait_top(xcom, "SoldiersState")
        rows = ui.shown(xcom, ui.kind("TextList"))
        xcom.ok({"cmd": "inject_input", "kind": "motion", "x": (rows["x"] + 40) * ui.SCALE,
                 "y": (rows["y"] + 4) * ui.SCALE})   # the key names the soldier under the mouse
        time.sleep(0.25)
        ui.press(xcom, ui.KEY_GIVE_UNIT)
        no_window(xcom, f"{row}, soldiers list")
        ui.close_to_geoscape(xcom)
        base = next(i for i, b in enumerate(xcom.ok({"cmd": "geo_state"})["bases"]) if b["name"] == BASE)
        xcom.ok({"cmd": "shared_cmd", "jcmd": "soldier_gift", "baseId": base,
                 "payload": {"soldierId": sid, "newOwner": alien_seat}})
        ui.poll(lambda: ui.top(xcom) == "CoopState", 3)
        now = [owners(host), owners(client)]
        check(f"{row}: the host refuses the order", now == before, f"owner of {sid}: {[o[sid] for o in now]}")
    finally:
        shutdown_clients(host, client)


def main():
    run("client", (49778, 49779, "49078"))
    run("host", (49778, 49779, "49079"))
    if failures:
        print(f"FAIL {len(failures)} row(s): {failures}")
        sys.exit(2)
    print("PASS no gift to the opponent")


if __name__ == "__main__":
    main()
