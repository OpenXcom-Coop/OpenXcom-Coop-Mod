"""A new SHARED campaign starts with the same funds on both machines.

The host charges the first base's month-zero maintenance (craft rent and
facility upkeep, no salaries) once, in GeoscapeState::init, before it streams the
world to the client. The client adopts that world and must never charge it again.

A double charge leaves the client short by exactly that amount (1,869,000 in
stock X-COM) until the world checksum mismatch asks for a resync, and the resync
repairs it. A test that only polls for world equality therefore never sees it.

The host types its base name and clicks OK, as a player does, and the client
joins through NEW BATTLE > CO-OP > DIRECT CONNECT. The click is what matters:
it closes the naming screens inside the event loop, so the geoscape runs one
think() before its init() and sends a time heartbeat that still carries
monthsPassed -1. The client must not copy that -1 onto the world it adopts.
place_first_base's own confirm runs outside the event loop and sends no such
heartbeat.

This test reads both machines straight after the session comes up, before the
3 s mismatch debounce can start a repair:

  FUNDS     the client's funds, expenditure tail and month counter equal the
            host's for the whole sampling window.
  NO REPAIR the client saw no world checksum mismatch and asked for no resync.

Run:  python tools/coop_test/test_shared_start_funds.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
import session
import shared_fixture

PORT = "48166"
BASE_NAME = "HostBase"
# Longer than the client's 3 s mismatch debounce (RESYNC_DEBOUNCE_MS), so a
# double charge is both sampled here and counted as a resync request.
WINDOW_S = 6.0


def _money(gc):
    g = gc.ok({"cmd": "geo_state"})
    return {"funds": g["funds"], "expenditureTail": g["expenditureTail"],
            "incomeTail": g["incomeTail"], "monthsPassed": g["monthsPassed"]}


def bring_up(host, client):
    """session.new_campaign's SHARED flow, with the client joining through the
    custom battle menu's server browser instead of join_tcp."""
    host.ok({"cmd": "open_new_game", "mode": "shared"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": PORT,
             "player": "HostPlayer", "campaign": True})
    host.wait_for("host TCP listener",
                  lambda: (host.cmd({"cmd": "get_coop"}).get("onConnect") == 1) or None,
                  timeout=30, interval=0.25)
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"))
    time.sleep(2)

    client.ok({"cmd": "open_new_battle"})
    client.wait_for("client new battle", lambda: session.has_state(client, "NewBattleState"))
    client.ok({"cmd": "newbattle_coop"})
    client.wait_for("client browser", lambda: session.has_state(client, "ServerList"))
    client.ok({"cmd": "server_list_direct_connect"})
    client.wait_for("client direct connect", lambda: session.has_state(client, "DirectConnect"))
    client.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": PORT,
               "network": "tcp", "player": "ClientPlayer"})
    client.wait_for("client lobby", lambda: session.has_state(client, "LobbyMenu"), timeout=60)
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile"))
        gc.ok({"cmd": "profile_ok"})

    host.wait_for("start eligible",
                  lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    session.start_campaign_via_button(host)
    host.wait_for("host base placement", lambda: session.has_state(host, "BuildNewBaseState"))
    # The player types the base name and clicks OK. The click closes the naming screens inside the
    # event loop, so the geoscape under them runs one think() before its init().
    r = host.cmd({"cmd": "place_first_base", "lon": session.HOST_LON, "lat": session.HOST_LAT,
                  "name": BASE_NAME, "confirm": False})
    if not r.get("ok"):
        host.ok({"cmd": "place_first_base", "lon": session.LAND_LON, "lat": session.LAND_LAT,
                 "name": BASE_NAME, "confirm": False})
    host.wait_for("base naming", lambda: session.top_state(host) == "BaseNameState" or None)
    # the window's popup animation hides the name field, and a hidden field drops the keys
    host.wait_for("name field shown", lambda: any(
        str(w.get("type", "")).endswith("::TextEdit") and w.get("hidden") is False
        for w in host.cmd({"cmd": "list_widgets"}).get("widgets", [])) or None)
    for ch in BASE_NAME:
        host.ok({"cmd": "inject_input", "kind": "key", "key": ord(ch.lower()), "unicode": ord(ch)})
    clicked = session.click_widget_ready(host, "OK")
    assert clicked.get("ok"), f"base naming OK click failed: {clicked}"
    host.wait_for("client world ack",
                  lambda: host.cmd({"cmd": "get_coop"}).get("resumeAck") or None, timeout=120)
    session.press_back_when_shown(host, "host BEGIN", codes=(60, 62))
    client.wait_for("session up",
                    lambda: session.top_state(client) == "GeoscapeState" or None, timeout=120)
    print("session up (client joined through the server browser)")


def main():
    host_dir = make_user_dir("sfund_host")
    client_dir = make_user_dir("sfund_client")
    host = GameClient("host", 48766, host_dir)
    client = GameClient("client", 48767, client_dir)
    try:
        host.spawn()
        client.spawn()
        host.connect()
        client.connect()
        bring_up(host, client)

        samples = []
        end = time.monotonic() + WINDOW_S
        while time.monotonic() < end:
            samples.append((round(WINDOW_S - (end - time.monotonic()), 2), _money(host), _money(client)))
            time.sleep(0.2)

        first = samples[0]
        print(f"first sample t={first[0]}s host={first[1]} client={first[2]}")
        diverged = [(t, h, c) for t, h, c in samples if h != c]
        rs = client.ok({"cmd": "shared_resync_stats"})
        print(f"client resync stats: {rs}")

        assert not diverged, (
            f"client money differs from the host's in {len(diverged)} of {len(samples)} samples "
            f"after the campaign began. First: t={diverged[0][0]}s host={diverged[0][1]} "
            f"client={diverged[0][2]}")
        print(f"PASS FUNDS: host and client money equal in all {len(samples)} samples "
              f"({first[1]['funds']}, expenditure {first[1]['expenditureTail']})")

        assert rs["mismatches"] == 0 and rs["requests"] == 0, (
            f"client saw a world checksum mismatch after the campaign began: {rs}")
        print("PASS NO REPAIR: no world checksum mismatch and no resync request")

        shared_fixture.assert_world_equal(host, client, "final state")
        session.assert_client_zero_disk(client_dir)
        print("ALL SHARED START FUNDS TESTS PASSED")
    finally:
        shutdown_clients(host, client)


if __name__ == "__main__":
    main()
