"""test_join_over_own_battle.py: a player with a custom battle of its own joins another player's game.

The own battle is the one that the player hosted before DISCONNECT in the CO-OP lobby over it: it is still loaded under the
server list. The game asks before the join, because the own battle ends with it. NO changes nothing. A join that fails
leaves the battle as it is, too. After YES the player stands in the other host's lobby like every player who joins, and no
battle is loaded.

"first" hosts the first battle and joins, "second" is its second player and hosts the game that "first" joins.
Boot tcp (keys 49811 to 49813). The second player of the first battle left and came back once, as the first host then has a
session id from its battle.
  battle     Direct Connect. NO, then a host that hangs up at once, an address without a host (UDP), then the real one. The
             lobby is the other host's. A request for a world from there starts nothing. The other host starts its battle:
             equal battles, the soldier of "first" walks.
  campaign   the other way round: "second" disconnects from that battle and joins the campaign that "first" hosts now.
Boot online (key 49814): online, a public room, from its row in the server list.
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_join_over_own_battle.py [tcp|online ...]
"""

import os
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402
import session  # noqa: E402
import test_host_again_in_battle as HA  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
import test_second_player_leaves_custom_battle as SP  # noqa: E402
from repro_atom_walk import bring_up_lobby, skirmish_host  # noqa: E402
from test_campaign_rejoin import Stop, dlg, hash_ok, q, short, stack, top, wait  # noqa: E402
from test_leave_waiting_window import BS, GEO, cell, seen  # noqa: E402
from test_room_not_opened_again import listed  # noqa: E402

SILENT_SKIP = "tests how one player joins the host's lobby"

KEY_OWN, KEY_OTHER, KEY_CAMPAIGN, KEY_ONLINE, KEY_NOBODY = "49811", "49812", "49813", "49814", "49815"
PAUSE, NEW, LIST, DIRECT, LOBBY, WINDOW = "PauseState", "NewBattleState", "ServerList", "DirectConnect", "LobbyMenu", "HostMenu"
MENU = "MainMenuState"
QUESTION, LOST, SERVER_ERROR = 567, 21, 440
TEXT = "Leave your battle and join?\nUnsaved progress will be lost."


def view(gc):
    lobby = q(gc, {"cmd": "lobby_state"})
    return dict(SP.world(gc), code=dlg(gc).get("code"), button=lobby.get("buttonText") if lobby.get("buttonVisible") else None)


def own_battle(first, second, port):
    bring_up_lobby(first, second, port)
    session.drive_to_battlescape(first, second, {}, seat_count=2)
    session.wait_host_idle(first, second)


def asked(name, gc, join, under):
    """the join opens the question over the window it was pressed in"""
    join()
    ok = seen(lambda: dlg(gc).get("code") == QUESTION, 5.0)
    d = dlg(gc)
    cell(name + " the game asks before the join", ok and d.get("title") == TEXT and stack(gc)[-2:] == [under, "CoopState"],
         dict(view(gc), title=d.get("title")))
    return ok


def joined(name, gc, other, button):
    """OK on "You have joined": both are in the other host's lobby, and the player's own battle is gone"""
    def there():
        LW.popups(gc, other)
        return top(gc) == top(other) == LOBBY and view(other)["button"] == button
    ok = seen(there, 20.0)
    ok = ok and seen(lambda: view(gc)["button"] is None, 2.0)
    now = view(gc)
    cell(name + " the player is in the other host's lobby, no battle is loaded",
         ok and top(gc) == LOBBY and now["battle"] is False and stack(gc)[:2] == [MENU, NEW], {"player": now, "host": view(other)})
    if not ok or now["battle"]:
        raise Stop("not in the other host's lobby")


class HangsUp:
    """a host that ends every connection at once, as one does whose second seat is taken"""

    def __enter__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        threading.Thread(target=self.run, daemon=True).start()
        return str(self.sock.getsockname()[1])

    def run(self):
        try:
            while True:
                self.sock.accept()[0].close()
        except OSError:
            pass

    def __exit__(self, *_):
        self.sock.close()


def boot_tcp():
    first, second = HA.pair("join_over", (1, 2))
    try:
        own_battle(first, second, KEY_OWN)
        LW.to_menu(second)
        LW.host_waits(first)
        SP.comes_back("tcp", first, second, lambda: HA.join_from_list(first, second, KEY_OWN))

        def battle():
            HA.disconnect(first, second, LIST)
            under = [BS, PAUSE, LIST, DIRECT]
            skirmish_host(second, KEY_OTHER, "ClientPlayer")
            first.ok({"cmd": "server_list_direct_connect"})
            wait("the Direct Connect window", lambda: top(first) == DIRECT, 10.0)

            def press(port, network="tcp"):
                first.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": port, "network": network,
                          "player": "HostPlayer"})

            def fails(name, code, port, network, leads_to):
                press(port, network)
                wait("the question", lambda: dlg(first).get("code") == QUESTION, 5.0)
                session.click_widget_ready(first, "YES")
                ok = seen(lambda: dlg(first).get("code") == code, 15.0)
                read = dlg(first).get("title")
                q(first, {"cmd": "coop_dialog_back"})
                ok = ok and seen(lambda: stack(first) == leads_to, 5.0)
                cell("battle %s: the own battle stays loaded" % name, ok and view(first)["battle"] is True,
                     dict(view(first), read=read))
            if asked("battle", first, lambda: press(KEY_OTHER), DIRECT):
                session.click_widget_ready(first, "NO")
                ok = seen(lambda: stack(first) == under, 5.0)
                time.sleep(1.0)
                cell("battle NO leaves everything as it was", ok and stack(first) == under and view(first)["battle"] is True
                     and q(second, {"cmd": "get_coop"}).get("coopSession") is False, {"player": view(first), "host": view(second)})
                with HangsUp() as port:
                    fails("a host that hangs up", LOST, port, "tcp", under)
                fails("no host at the address", SERVER_ERROR, KEY_NOBODY, "udp", under[:-1])  # as without an own battle
                first.ok({"cmd": "server_list_direct_connect"})
                wait("the Direct Connect window", lambda: top(first) == DIRECT, 10.0)
                press(KEY_OTHER)
                wait("the question", lambda: dlg(first).get("code") == QUESTION, 5.0)
                session.click_widget_ready(first, "YES")
            joined("battle", first, second, "BATTLE SETTINGS")
            first.ok({"cmd": "send_peer_message", "message": {"state": "request_load_progress"}})
            time.sleep(2.0)
            cell("battle a request for a world starts no campaign", top(first) == LOBBY and view(first)["session"] is True, view(first))
            session.drive_to_battlescape(second, first, {}, seat_count=2)
            session.wait_host_idle(second, first)
            session.pin_ai_neutral(second, first, "the player's soldier walks")
            ok, ev = hash_ok(second, first, "battle")
            cell("battle equal battles", ok, ev)
            actor = next(u["id"] for u in session.battle_state(second)["units"]
                         if u.get("coop") == 1 and u.get("isPlayerSoldier") and not u.get("isOut"))
            HA.walks("battle", second, first, actor)

        def campaign():
            HA.disconnect(second, first, LIST)
            first.ok({"cmd": "open_new_game", "mode": "coop"})
            wait("the difficulty", lambda: top(first) == "NewGameState", 15.0)
            first.ok({"cmd": "newgame_ok"})
            wait("the host window", lambda: top(first) == WINDOW, 15.0)
            HA.start_host(first, KEY_CAMPAIGN)
            second.ok({"cmd": "server_list_direct_connect"})
            wait("the Direct Connect window", lambda: top(second) == DIRECT, 10.0)
            if asked("campaign", second, lambda: second.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": KEY_CAMPAIGN,
                                                            "network": "tcp", "player": "ClientPlayer"}), DIRECT):
                session.click_widget_ready(second, "YES")
            joined("campaign", second, first, "START CAMPAIGN")
            session.start_campaign_via_button(first)
            ok = seen(lambda: all(stack(gc) == [GEO, "BuildNewBaseState"] for gc in (first, second)), 30.0)
            cell("campaign START CAMPAIGN: both players place their first base", ok, {"player": view(second), "host": view(first)})

        PB.run_rows((("battle", battle), ("campaign", campaign)))
    finally:
        shutdown_clients(first, second)


def boot_online():
    hdir = make_user_dir("join_over_online_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    first, second = GameClient("host", 3, hdir), GameClient("client", 4, make_user_dir("join_over_online_client"))
    try:
        own_battle(first, second, KEY_ONLINE)

        def online():
            HA.disconnect(first, second, LIST)
            for cmd, state in (("open_new_battle", NEW), ("newbattle_coop", LIST), ("server_list_host", WINDOW)):
                second.ok({"cmd": cmd})
                wait(state, lambda state=state: top(second) == state, 15.0)
            second.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": KEY_ONLINE, "player": "ClientPlayer",
                       "password": ""})
            wait("the other host's lobby", lambda: top(second) == LOBBY, 60.0)
            room = stub.wait_room("ClientPlayer", after=[], timeout=30)
            if not room or not listed(first, room, 20.0):
                raise Stop("the other host's room is not in the server list: %s" % room)
            if asked("online", first, lambda: first.ok({"cmd": "server_list_join", "room": room, "player": "HostPlayer"}), LIST):
                session.click_widget_ready(first, "YES")
            joined("online", first, second, "BATTLE SETTINGS")

        PB.run_rows((("online", online),))
    finally:
        shutdown_clients(first, second)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("tcp", boot_tcp), ("online", boot_online)):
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
    print("test_join_over_own_battle: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0, LW.fails or ""),
          flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
