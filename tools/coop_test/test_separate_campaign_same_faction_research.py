"""ROSIGMA Separate: two players of one faction both start with the research of a solo game of that faction.

A solo game of the faction runs first. Its research menu and the strategy topic that a story script gives on the first
day are what both players must have, on the machine of each.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import session
import shared_fixture
from harness import GameClient, LAND_LAT, LAND_LON, make_user_dir
from test_separate_campaign_three_month_factions import MOD_40K, MOD_ROSIGMA, snapshot

STRATEGY = "STR_MARINES_STRATEGY"


def menu(gc, base):
    """The topics this machine's player can start in that base."""
    result = gc.ok({"cmd": "available_research", "base": base, "considerDebugMode": True})
    assert not result["debugMode"], result
    return set(result["topics"])


def solo_start():
    """(menu, finished topics) on the first day of a solo game on the lowest difficulty."""
    gc = GameClient("solo", 1, make_user_dir("sep_40k_same_faction_solo", mods=(MOD_40K, MOD_ROSIGMA)))
    try:
        gc.spawn()
        gc.connect()
        gc.ok({"cmd": "open_new_game", "mode": "solo"})
        gc.wait_for("difficulty", lambda: session.has_state(gc, "NewGameState"))
        gc.ok({"cmd": "newgame_ok", "difficulty": 0})
        gc.wait_for("base placement", lambda: session.has_state(gc, "BuildNewBaseState"), timeout=60)
        gc.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "SoloBase"})
        gc.wait_for("the globe", lambda: (geo.drain_popups(gc) or True) and geo.on_geoscape(gc) or None, timeout=60,
                    interval=0.3)
        return menu(gc, "SoloBase"), set(gc.ok({"cmd": "geo_state"})["discoveredResearch"])
    finally:
        gc.shutdown()


def main():
    for path in (MOD_40K, MOD_ROSIGMA):
        if not os.path.isdir(path):
            raise SystemExit(f"required mod directory not found: {path}")
    solo, solo_finished = solo_start()
    assert solo, "the solo game's research menu is empty"
    assert STRATEGY in solo_finished, sorted(solo_finished)
    js = shared_fixture.bring_up(
        "sep_40k_same_faction_research", (49040, 49041, 48340),
        mods=(MOD_40K, MOD_ROSIGMA), campaign_mode="coop",
        host_difficulty=0, client_difficulty=0, transport="tcp")
    try:
        js.host.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": False})
        state = snapshot(js.host)
        players = {p["name"]: p for p in state["players"]}
        assert players["HostPlayer"]["faction"] == "difficulty:0", players
        assert players["ClientPlayer"]["faction"] == "difficulty:0", players
        host, client = menu(js.host, "HostBase"), menu(js.client, "ClientBase")
        finished = {name: set(p["completedResearch"]) for name, p in players.items()}
        for name, topics in finished.items():
            print(f"{name}: {len(topics)} finished topics, the solo game {len(solo_finished)}; only here "
                  f"{sorted(topics - solo_finished)}, only solo {sorted(solo_finished - topics)}")
        # ROSIGMA keeps the strategy topics out of the menu (they depend on STR_GENERALLOCK, which is never researched).
        # A story script of the first day gives each player the strategy of the faction instead, and the topics behind it
        # are in the menu from then on.
        for name, topics in finished.items():
            assert STRATEGY in topics, {name: sorted(topics)}
        assert finished["HostPlayer"] == finished["ClientPlayer"], sorted(
            finished["HostPlayer"] ^ finished["ClientPlayer"])
        assert host == solo, {"host": sorted(host), "solo": sorted(solo)}
        assert client == solo, {"client": sorted(client), "solo": sorted(solo)}
        forbidden = ("MONTHLY_SCORE", "SEARCHED_THE_GAME", "IMPOSSIBLE")
        assert not any(any(marker in topic for marker in forbidden) for topic in client), sorted(client)
        print("PASS same-faction ROSIGMA Separate profiles start with the research of a solo game")
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
