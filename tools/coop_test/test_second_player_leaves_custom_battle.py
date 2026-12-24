"""test_second_player_leaves_custom_battle.py: the second player leaves a custom battle by DISCONNECT in the CO-OP lobby over
it, or loses its connection.

The battle is the host's. The second player leaves it and stands in the server list as after NEW BATTLE, CO-OP: no battle
is loaded, CANCEL leads back through NEW BATTLE to the main menu, HOST opens a lobby of its own for a new battle, and
joining the host again brings the player back into the battle. The host waits for the player meanwhile.
After "Server error. Connection closed." it stands in the main menu without a world, whatever window lay over the battle.

Boot custom (NEW BATTLE co-op, key 49234):
  custom_join     DISCONNECT, then the player joins again from that server list. Equal battles, its soldier walks.
  custom_cancel   DISCONNECT, CANCEL, CANCEL, then a player's way back from the main menu: NEW BATTLE, CO-OP, join.
  error_battle, error_pause, error_lobby   the player's connection fails with the battle, the pause menu or the lobby on
                  top, OK, then the same way back.
  custom_host     DISCONNECT, HOST, START HOST (key 49237). The old host gives its battle up and joins: the lobby offers
                  BATTLE SETTINGS, not the battle that the player had left.
Boot online (the same battle in a public room, key 49238): online_join, from the room in that server list.
Boot pvp (NEW BATTLE co-op, the second player plays the aliens, key 49239): pvp_join, pvp_error (the lobby on top).
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_second_player_leaves_custom_battle.py [custom|online|pvp ...]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402
import pvp_fixture  # noqa: E402
import session  # noqa: E402
import test_host_again_in_battle as HA  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
from repro_atom_walk import bring_up_lobby, skirmish_client_at_browser  # noqa: E402
from test_campaign_rejoin import Stop, dlg, hash_ok, q, short, stack, top, wait, walk_far  # noqa: E402
from test_leave_waiting_window import BS, MENU, WAIT_PLAYERS, cell, seen  # noqa: E402
from test_room_not_opened_again import CLIENT, Rows, listed  # noqa: E402

KEY_CUSTOM, KEY_OWN, KEY_ONLINE, KEY_PVP = "49234", "49237", "49238", "49239"
NEW, LIST, LOBBY, WINDOW = "NewBattleState", "ServerList", "LobbyMenu", "HostMenu"
SERVER_ERROR = 440


def world(gc):
    w = q(gc, {"cmd": "world_state"})
    return {"stack": stack(gc), "world": w.get("has_save"), "battle": w.get("has_battle"),
            "session": q(gc, {"cmd": "get_coop"}).get("coopSession")}


def leaves(name, host, client):
    """pause menu, CO-OP, DISCONNECT"""
    PB.open_lobby(client)
    session.click_widget_ready(client, "DISCONNECT")
    ok = seen(lambda: stack(client) == [MENU, NEW, LIST], 10.0)
    now = world(client)
    cell(name + " the player is in the server list, no battle is loaded",
         ok and now["battle"] is False and now["session"] is False, now)
    h = LW.host_waits(host)
    cell(name + " the host waits for the player over its battle", h["stack"][-2:] == [BS, LW.CS]
         and "has left the battle" in str(h["dialog"].get("title")) and h["battle"].get("peerAbsent") is True, h)
    if not ok:
        raise Stop("the battle is still under the server list")


def loses_connection(name, host, client, window):
    """the player's own connection fails while `window` lies over the battle"""
    if window == PB.PAUSE:
        LW.key(client, LW.ESC)
        wait("the player's pause menu", lambda: top(client) == window, 10.0)
    elif window == LOBBY:
        PB.open_lobby(client)
    client.ok({"cmd": "force_server_error"})
    wait("the player reads that the connection is closed", lambda: dlg(client).get("code") == SERVER_ERROR, 10.0)
    q(client, {"cmd": "coop_dialog_back"})
    ok = seen(lambda: stack(client) == [MENU], 5.0)
    now = world(client)
    cell(name + " the player is in the main menu without a world", ok and now["world"] is False, now)
    h = LW.host_waits(host)
    cell(name + " the host waits for the player over its battle", h["stack"][-2:] == [BS, LW.CS]
         and h["battle"].get("peerAbsent") is True, h)
    if not ok:
        raise Stop("not in the main menu")


def comes_back(name, host, client, join):
    join()

    def playing():
        LW.popups(host, client)
        d = dlg(host)
        if d.get("code") == WAIT_PLAYERS and d.get("backVisible") is True:
            q(host, {"cmd": "coop_dialog_back"})
        return top(host) == top(client) == BS and q(host, {"cmd": "get_coop"}).get("coopSession") is True
    ok = seen(playing, 45.0, 0.2)
    cell(name + " the player is back in the battle", ok, {"client": world(client), "host": LW.host_view(host)})
    if not ok:
        raise Stop("not back in the battle")
    ok, ev = hash_ok(host, client, name)
    cell(name + " equal battles", ok, ev)


def boot_custom():
    host, client = HA.pair("leaves_custom", (1, 2))
    try:
        bring_up_lobby(host, client, KEY_CUSTOM)  # starts both games
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        session.wait_host_idle(host, client)
        session.pin_ai_neutral(host, client, "the second player leaves")
        actor = next(u["id"] for u in session.battle_state(host)["units"]
                     if u.get("coop") == 1 and u.get("isPlayerSoldier") and not u.get("isOut"))

        def custom_join():
            leaves("custom_join", host, client)
            comes_back("custom_join", host, client, lambda: LW.join(host, client, KEY_CUSTOM))
            HA.walks("custom_join", host, client, actor)

        def custom_cancel():
            leaves("custom_cancel", host, client)
            session.click_widget_ready(client, "CANCEL")
            ok = seen(lambda: stack(client) == [MENU, NEW], 10.0)
            cell("custom_cancel CANCEL leads to NEW BATTLE", ok, world(client))
            session.click_widget_ready(client, "CANCEL")
            ok = seen(lambda: stack(client) == [MENU], 10.0)
            now = world(client)
            cell("custom_cancel and CANCEL there to the main menu without a world", ok and now["world"] is False, now)
            comes_back("custom_cancel", host, client, lambda: HA.join_from_list(host, client, KEY_CUSTOM))

        def error(name, window):
            def row():
                loses_connection(name, host, client, window)
                comes_back(name, host, client, lambda: HA.join_from_list(host, client, KEY_CUSTOM))
            return name, row

        def custom_host():
            leaves("custom_host", host, client)
            client.ok({"cmd": "server_list_host"})
            wait("the player's host window", lambda: top(client) == WINDOW, 15.0)
            client.ok({"cmd": "host_menu_host", "visibility": 0, "server": "OwnSrv", "port": KEY_OWN, "player": "ClientPlayer"})
            wait("the player's own lobby", lambda: top(client) == LOBBY, 15.0)
            LW.to_menu(host)
            skirmish_client_at_browser(host)
            host.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEY_OWN, "player": "HostPlayer"})

            def offered():
                LW.popups(host, client)
                return top(host) == LOBBY and HA.lobby(client).get("buttonVisible") is True
            ok = seen(offered, HA.JOIN_S)
            text = HA.lobby(client).get("buttonText")
            cell("custom_host the lobby is for a new battle", ok and text == "BATTLE SETTINGS" and world(client)["battle"] is False,
                 {"button": text, "client": world(client), "host": stack(host)})
            if text == "BATTLE SETTINGS":
                session.click_widget_ready(client, text)
                cell("custom_host BATTLE SETTINGS opens NEW BATTLE", seen(lambda: stack(client) == [MENU, NEW], 10.0), world(client))

        PB.run_rows((("custom_join", custom_join), ("custom_cancel", custom_cancel), error("error_battle", BS),
                     error("error_pause", PB.PAUSE), error("error_lobby", LOBBY), ("custom_host", custom_host)))
    finally:
        shutdown_clients(host, client)


def boot_online():
    hdir = make_user_dir("leaves_online_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host, client = GameClient("host", 3, hdir), GameClient("client", 4, make_user_dir("leaves_online_client"))
    rooms = Rows(stub, host, client)
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()

        def online_join():
            host.ok({"cmd": "open_new_battle"})
            host.wait_for("host new battle", lambda: session.has_state(host, NEW))
            host.ok({"cmd": "newbattle_coop"})
            host.wait_for("host browser", lambda: session.has_state(host, LIST))
            host.ok({"cmd": "server_list_host"})
            host.wait_for("host window", lambda: session.has_state(host, WINDOW))
            rooms.connect(host, client)
            rooms.both_in_lobby()
            session.drive_to_battlescape(host, client, {}, seat_count=2)
            session.wait_host_idle(host, client)
            leaves("online_join", host, client)

            def join():
                room = rooms.next_room(20)
                if not room or not listed(client, room, 20.0):
                    raise Stop("the host's battle is not in the server list: room %s" % room)
                client.ok({"cmd": "server_list_join", "room": room, "player": CLIENT})
            comes_back("online_join", host, client, join)

        PB.run_rows((("online_join", online_join),))
    finally:
        shutdown_clients(host, client)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)


def boot_pvp():
    host, client = HA.pair("leaves_pvp", (5, 6))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()

        def pvp_join():
            pvp_fixture.start_pvp_skirmish_battle(host, client, KEY_PVP, "client")
            session.wait_host_idle(host, client)
            leaves("pvp_join", host, client)
            comes_back("pvp_join", host, client, lambda: LW.join(host, client, KEY_PVP))
            modes = [q(gc, {"cmd": "get_coop"}).get("gamemode") for gc in (host, client)]
            cell("pvp_join the second player plays the aliens again", modes == [2, 2], modes)

        PB.run_rows((("pvp_join", pvp_join), ("pvp_error", lambda: loses_connection("pvp_error", host, client, LOBBY))))
    finally:
        shutdown_clients(host, client)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("custom", boot_custom), ("online", boot_online), ("pvp", boot_pvp)):
        if only and name not in only:
            continue
        tb = time.time()
        try:
            boot()
        except Exception as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            cell(name + " boot", False, {"error": short(e, 800)})
        print("boot %s %.1f s" % (name, time.time() - tb), flush=True)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no crash", not new, new)
    print("test_second_player_leaves_custom_battle: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0,
                                                                        LW.fails or ""), flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
