"""Client-owned ROSIGMA finale survives its first multi-stage map transfer.

Stage 2 counts once its first turn has started on both machines and their battles are equal in every hash bucket. After a
desync the test waits until both machines have written their report (each holds that machine's copy of the battle) and
names the two files.
"""

import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import session
import shared_fixture
from test_separate_campaign_three_month_factions import (
    MOD_40K, MOD_ROSIGMA, require_mods)
from test_separate_campaign_rosigma_faction_finales import (
    prepare_faction_force, start_finale, top, has,
)

STAGE_2 = "STR_MARS_CYDONIA_ENTRANCE_ADEPTAS"


def reports(gc):
    return sorted(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))


def assert_no_desync(host, client):
    """A desync tears the client's stage down and rejoins it on a second copy."""
    seen = {gc.name: (gc.cmd({"cmd": "event_state"}).get("desyncSeen"), has(gc, "CoopReportState"), reports(gc))
            for gc in (host, client)}
    if any(any(v) for v in seen.values()):
        deadline = time.time() + 60
        while time.time() < deadline and not (reports(host) and reports(client)):
            time.sleep(.25)
        raise AssertionError(("desync", seen, "reports", reports(host), reports(client)))


def stage_two_turn_one(host, client):
    """Turn 1 of stage 2 runs on both machines, and both hold the same battle."""
    deadline = time.time() + 60
    while True:
        assert_no_desync(host, client)
        for gc in (host, client):
            if top(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        seen = [(b.get("missionType"), b.get("turn"), top(gc))
                for gc in (host, client) for b in (gc.cmd({"cmd": "battle_state"}),)]
        if seen == [(STAGE_2, 1, "BattlescapeState")] * 2:
            break
        assert time.time() < deadline, ("stage 2 did not reach turn 1 on both", seen)
        time.sleep(.1)
    # A unit placed in the air falls as turn 1 starts, so the battle needs a moment to come to rest.
    start = time.time()
    while True:
        session.wait_seq_barrier(host, client)
        assert_no_desync(host, client)
        try:
            session.assert_hash_clean(host, client, full=True, what="stage 2, turn 1")
            break
        except AssertionError:
            if time.time() - start > 30:
                raise
        time.sleep(.25)
    print(f"stage 2, turn 1: equal after {time.time() - start:.1f} s")


def main():
    require_mods()
    js = shared_fixture.bring_up(
        "sep_rosigma_client_finale_transition", (49620, 49621, 48920),
        mods=(MOD_40K, MOD_ROSIGMA), campaign_mode="coop",
        host_difficulty=0, client_difficulty=3, transport="tcp")
    host, client = js.host, js.client
    try:
        craft = prepare_faction_force(
            host, client, "ClientPlayer", 1, "ClientBase",
            "STR_LANDRAIDER", "STR_CANONESS")
        start_finale(
            host, client, "ClientPlayer", "ClientBase", craft,
            "STR_FINAL_MISSION_ADEPTAS", "STR_MARS_CYDONIA_LANDING_ADEPTAS")

        before = host.ok({"cmd": "battle_state"})
        assert before["battleOwnerPlayerName"] == "ClientPlayer", before
        assert before["missionType"] == "STR_MARS_CYDONIA_LANDING_ADEPTAS", before
        host.ok({"cmd": "battle_action", "action": "finish_victory"})

        deadline = time.time() + 180
        client_briefing_closed = False
        while time.time() < deadline:
            assert_no_desync(host, client)
            for gc in (host, client):
                if top(gc) == "BriefingState":
                    current = gc.ok({"cmd": "get_state"}).get("states", [])
                    assert sum("BriefingState" in state for state in current) == 1, current
                    gc.ok({"cmd": "close_briefing"})
                    if gc is client:
                        client_briefing_closed = True
                        try:
                            client.wait_for("single client briefing closes",
                                lambda: (lambda current: current if not any(
                                    "BriefingState" in state for state in current) else None)(
                                        client.ok({"cmd": "get_state"}).get("states", [])),
                                timeout=5, interval=.1)
                        except TimeoutError as error:
                            raise AssertionError(client.ok({"cmd": "get_state"})) from error
                        time.sleep(.5)
                        after = client.ok({"cmd": "get_state"}).get("states", [])
                        assert not any("BriefingState" in state for state in after), after
                        # Every stage opens each player's pre-battle equip
                        # screen after its briefing, so the client may be on
                        # it here, but only once.
                        assert sum("InventoryState" in state for state in after) <= 1, after
                if has(gc, "InventoryState"):
                    gc.ok({"cmd": "battle_inventory", "action": "ok"})
                if gc is host and top(gc) == "NextTurnState":
                    gc.cmd({"cmd": "close_nextturn"})
            host_battle = host.cmd({"cmd": "battle_state"})
            client_battle = client.cmd({"cmd": "battle_state"})
            if client_battle.get("missionType") == STAGE_2 and not client_briefing_closed:
                assert top(client) != "BattlescapeState", client.ok({"cmd": "get_state"})
            if (host_battle.get("missionType") == STAGE_2 and client_battle.get("missionType") == STAGE_2
                    and client_briefing_closed):
                assert host_battle["battleOwnerPlayerName"] == "ClientPlayer", host_battle
                assert client_battle["battleOwnerPlayerName"] == "ClientPlayer", client_battle
                stage_two_turn_one(host, client)
                print("PASS client ROSIGMA finale transferred to stage 2, both machines equal at turn 1")
                return
            time.sleep(.25)
        raise AssertionError({"host": host_battle, "client": client_battle})
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
