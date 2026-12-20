"""ROSIGMA Separate: identical factions receive identical starting trees."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture
from test_separate_campaign_three_month_factions import MOD_40K, MOD_ROSIGMA, snapshot


def main():
    for path in (MOD_40K, MOD_ROSIGMA):
        if not os.path.isdir(path):
            raise SystemExit(f"required mod directory not found: {path}")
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
        host_result = js.host.ok({"cmd": "available_research", "base": "HostBase",
                                  "considerDebugMode": True})
        client_result = js.client.ok({"cmd": "available_research", "base": "ClientBase",
                                      "considerDebugMode": True})
        assert not host_result["debugMode"] and not client_result["debugMode"], {
            "host": host_result["debugMode"], "client": client_result["debugMode"]}
        host = set(host_result["topics"])
        client = set(client_result["topics"])
        assert host, "host research menu unexpectedly empty"
        assert client == host, {"host": sorted(host), "client": sorted(client)}
        # ROSIGMA locks the strategy topics out of the research menu (they
        # depend on STR_GENERALLOCK, which is never researched) and grants the
        # strategy through a month-0 arc script instead. Its one starting topic
        # for a non-Chaos faction is The Emperor Protects, gated on
        # STR_NOT_CHAOSCULT: seeing it on both machines proves each menu is
        # the faction's real starting tree.
        assert "STR_THE_EMPEROR_PROTECTS_RESEARCH" in client, sorted(client)
        forbidden = ("MONTHLY_SCORE", "SEARCHED_THE_GAME", "IMPOSSIBLE")
        assert not any(any(marker in topic for marker in forbidden) for topic in client), sorted(client)
        print("PASS same-faction ROSIGMA Separate profiles start with identical research trees")
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
