"""PvP campaign: the host keeps its game mode when the client leaves.

A PvP campaign (game mode 2, the host plays X-COM) is stored with the
Separate campaign type and plays on the host's one world, with one wallet and
no per-player economy. coop_sides tells it apart from a co-op Separate
campaign by the game mode: separateCampaign true (one world), separateEconomy
false. A client that leaves through its menu on the geoscape reaches the
host's disconnectTCP drop path. If that path zeroed the game mode outside a
battle, the host would wait for the rejoin with a co-op Separate campaign's
per-player economy applied to its PvP world, and a save in that wait would
record game mode 0.

Expected: while the host waits for the player, game mode stays 2, the host
still plays X-COM on one world, and the world has no per-player economy.

Run:  python tools/coop_test/test_pvp_campaign_peer_leave_gamemode.py
Exit 0 = pass; 2 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import pvp_fixture

SILENT_SKIP = "expects the one world of a PvP campaign with one X-COM player"


def main():
    fails = []
    host = GameClient("host", 48934, make_user_dir("pvp_leave_gm_h"))
    client = GameClient("client", 48935, make_user_dir("pvp_leave_gm_c"))
    try:
        host.spawn(); client.spawn()
        host.connect(); client.connect()
        gm = pvp_fixture.start_pvp_campaign(host, client, "47995", alien_player="client")
        before = host.ok({"cmd": "get_coop"})
        assert gm == 2 and before.get("gamemode") == 2 and not before.get("separateWorld"), \
            f"setup: expected a gamemode-2 PvP world, got fixture={gm} coop={before}"

        # The client leaves through its menu: a clean leave, not a lost socket.
        client.ok({"cmd": "disconnect_to_menu"})
        host.wait_for(
            "host waits for the player",
            lambda: (not host.cmd({"cmd": "get_coop"}).get("clientName")
                     or any("CoopState" in s for s in host.cmd({"cmd": "get_state"}).get("states", [])))
                    or None,
            timeout=30, interval=0.25)
        # Read across the whole wait window, not once.
        deadline = time.time() + 5
        while time.time() < deadline:
            coop = host.cmd({"cmd": "get_coop"})
            sides = host.cmd({"cmd": "coop_sides"})
            if coop.get("gamemode") != 2 or coop.get("separateWorld") or sides.get("separateCampaign") is not True                     or sides.get("separateEconomy") is not False or sides.get("oneWorld") is not True                     or sides.get("playsAliens") is not False:
                fails.append(f"host lost its PvP game mode after the client left: "
                             f"gamemode={coop.get('gamemode')} separateWorld={coop.get('separateWorld')} "
                             f"separateCampaign={sides.get('separateCampaign')} (want True) "
                             f"separateEconomy={sides.get('separateEconomy')} (want False) "
                             f"oneWorld={sides.get('oneWorld')} (want True) "
                             f"playsAliens={sides.get('playsAliens')} (want False)")
                break
            time.sleep(0.25)
        if not fails:
            print("PASS: host keeps gamemode 2, X-COM on one world and no per-player economy while it waits")
    finally:
        host.shutdown(); client.shutdown()

    print("\n==== PvP peer-leave game mode summary ====")
    for f in fails:
        print(f"  FAIL {f}")
    if fails:
        sys.exit(2)
    print("  host game mode and one-world PvP rules survived the client's leave")
    sys.exit(0)


if __name__ == "__main__":
    main()
