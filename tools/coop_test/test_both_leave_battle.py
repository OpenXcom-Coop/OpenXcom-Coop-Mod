"""test_both_leave_battle.py: the host leaves in the same moment as the second player.

The host's own leave wins: it gets where its button leads, without the window "Waiting for ... to reconnect" on the way.
The two leaves have to fall into one frame, so the test command connection_end_hold stops the host's game thread until the
connection has ended: "click" in the frame that handles the host's click, behind the network step, "teardown" once the
button has begun to end the session. For SAVE & QUIT battle_save_hold does the same while the save is written. "thread"
stops the host's network thread, which has read the loss, until the host has left: it then speaks last.

Boot custom (NEW BATTLE co-op, key 49281, "traditional" turn mode, left in the second player's turn):
  custom_disconnect  DISCONNECT in the CO-OP lobby over the battle: the server list. The battle keeps its co-op data. The
                     host hosts again, the player joins, CONTINUE BATTLE, and both play on.
  custom_abandon     ABANDON GAME, YES: the main menu.
Boot online (the same battle in a public room, key 49282): online_disconnect, online_abandon. After the second one no room
  is open for a next player.
Boot shared (SHARED campaign, key 49283):
  shared_late_loss   the player leaves the geoscape, the host presses DISCONNECT in the lobby before its network thread has
                     told it: the host window, the campaign still loaded. The host hosts again, both are back.
  shared_save        the player leaves the battle and comes back while the host picks a name after SAVE & QUIT; it leaves
                     again while the save is written: the main menu, and the save holds the battle's co-op data.
Boot ironman (SEPARATE ironman campaign on the geoscape, key 49148):
  ironman_disconnect DISCONNECT in the lobby over the geoscape: the host window. The host hosts again, the player joins,
                     both are back on the geoscape.
  ironman_abandon    SAVE AND ABANDON GAME, YES: the campaign's file is written, then the main menu.
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_both_leave_battle.py [custom|online|shared|ironman ...]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_host_again_in_battle as HA  # noqa: E402
import test_ironman_save_paths as IR  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
import test_skirmish_saved_battle_join as SB  # noqa: E402
from repro_atom_walk import bring_up_lobby  # noqa: E402
from test_battle_copy_connection_end import HELD as SAVE_HELD  # noqa: E402
from test_campaign_rejoin import Stop, auth, q, short, stack, top, wait  # noqa: E402
from test_leave_waiting_window import BS, ESC, GEO, MENU, WAIT_PLAYERS, cell, key, seen  # noqa: E402
from test_room_not_opened_again import Rows  # noqa: E402

SILENT_SKIP = "tests what the host does when its only other player is gone: with more players the game goes on or waits"

KEY_CUSTOM, KEY_ONLINE, KEY_SHARED, KEY_IRONMAN = "49281", "49282", "49283", IR.KEY
HELD = "[coop-test] connection_end_hold: held at"
LINK_S = 15.0      # the hold's own bound; a leave is read within 0.1 s, over UDP within 2 s
OUT_S = 10.0       # the way to the main menu takes a few frames, an ironman save 0.1 s more
STAYS_S = 1.0      # the window came 10 ms after the leave, so nothing else opens after this
NEW_ROOM_S = 3.0   # a host that waits for the next player opens the new room 1 s after the loss


def pause_menu_yes(gc):
    """up to the question of ABANDON GAME; returns the press of YES, the last step"""
    if top(gc) == BS:
        key(gc, ESC)
    else:
        session.click_widget_ready(gc, "OPTIONS")
    wait(gc.name + "'s pause menu", lambda: top(gc) == HA.PAUSE, 10.0)
    session.click_widget_ready(gc, "ABANDON GAME")
    wait(gc.name + "'s question", lambda: top(gc) == "AbandonGameState", 10.0)
    return lambda: session.click_widget_ready(gc, "YES")


def lobby_disconnect(host):
    PB.open_lobby(host)
    return lambda: session.click_widget_ready(host, "DISCONNECT")


def marks(gc, needle):
    return [line for line in SB.log_lines(gc) if needle in line]


def same_moment(name, host, client, press, at):
    """`press` is the host's last click, the player's own YES comes while the host's game thread is held"""
    leave, before = pause_menu_yes(client), len(marks(host, HELD))
    host.ok({"cmd": "connection_end_hold", "at": at, "timeoutMs": int(LINK_S * 1000)})
    press()
    wait("the host's game thread is held", lambda: len(marks(host, HELD)) > before, 10.0)
    leave()
    hold = q(host, {"cmd": "connection_end_hold"}).get("hold")
    if hold != {"armed": False, "held": True, "linkEnded": True}:
        raise Stop("%s: the connection did not end in the moment of the click: %s" % (name, hold))


def arrives(name, host, under):
    """the host is where its button leads, and stays there: no waiting window anywhere"""
    def there():
        return stack(host) == under and LW.count(host, WAIT_PLAYERS) == 0
    ok = seen(there, OUT_S)
    if ok:
        time.sleep(STAYS_S)
    d = q(host, {"cmd": "coop_dialog_info"})
    cell(name + " the host is on %s, no waiting window" % under[-1], ok and there(),
         {"stack": stack(host), "code": d.get("code"), "title": d.get("title")})
    if not (ok and there()):
        raise Stop("the host is on %s" % stack(host))


def main_menu(name, host):
    arrives(name, host, [MENU])
    world, coop = q(host, {"cmd": "world_state"}), q(host, {"cmd": "get_coop"})
    cell(name + " no world and no session left", [world.get("has_save"), coop.get("coopSession"), coop.get("onConnect")]
         == [False, False, -1], {"world": world.get("has_save"), "session": coop.get("coopSession"), "onConnect": coop.get("onConnect")})


def kept(name, host, before):
    now = HA.battle(host, name)
    cell(name + " the battle keeps its co-op data", not HA.differences(before, now),
         {"before": HA.short_of(before), "now, where it differs": HA.differences(before, now)})


def late_loss(name, host, client, press):
    """the player leaves first. The host's network thread has read it, and says so only after the host's own click"""
    before = len(marks(host, HELD))
    host.ok({"cmd": "connection_end_hold", "at": "thread", "timeoutMs": int(LINK_S * 1000)})
    LW.pause_menu_leave(client)
    wait("the host's network thread is held", lambda: len(marks(host, HELD)) > before, 10.0)
    press()
    ok = seen(lambda: q(host, {"cmd": "connection_end_hold"}).get("hold") == {"armed": False, "held": True, "linkEnded": True}, 10.0)
    if not ok:
        raise Stop("%s: the host's network thread did not speak last: %s" % (name, q(host, {"cmd": "connection_end_hold"}).get("hold")))


def campaign_again(name, host, client, port):
    """from the host window of a loaded campaign back to the geoscape on both machines"""
    LW.to_menu(client)
    HA.start_host(host, port)
    LW.join(host, client, port)

    def offered():
        LW.popups(host, client)
        return HA.lobby(host).get("buttonVisible") is True and HA.lobby(host).get("buttonText") == "RESUME CAMPAIGN"
    wait("RESUME CAMPAIGN", offered, HA.JOIN_S)
    session.click_widget_ready(host, "RESUME CAMPAIGN")

    def playing():
        d = q(host, {"cmd": "coop_dialog_info"})
        if d.get("code") == WAIT_PLAYERS and d.get("backVisible") is True:
            q(host, {"cmd": "coop_dialog_back"})
        elif top(host) == HA.PAUSE:
            key(host, ESC)
        return top(host) == top(client) == GEO and q(host, {"cmd": "get_coop"}).get("coopSession") is True
    cell(name + " both are back on the geoscape", seen(playing, HA.BATTLE_S, 0.2),
         {"host": LW.host_view(host), "client": LW.view(client)})


def boot_custom():
    host, client = HA.pair("both_leave_custom", (1, 2), HA.TRADITIONAL)
    try:
        bring_up_lobby(host, client, KEY_CUSTOM)  # starts both games
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        HA.second_players_turn(host, client)

        def custom_disconnect():
            before = HA.battle(host, "custom_before")
            same_moment("custom_disconnect", host, client, lobby_disconnect(host), "click")
            arrives("custom_disconnect", host, [BS, HA.PAUSE, HA.LIST])
            kept("custom_disconnect", host, before)
            LW.to_menu(client)
            host.ok({"cmd": "server_list_host"})
            wait("the host window", lambda: top(host) == HA.WINDOW, 15.0)
            HA.start_host(host, KEY_CUSTOM)
            HA.go_on("custom_disconnect", host, client, before, "CONTINUE BATTLE",
                     lambda: HA.join_from_list(host, client, KEY_CUSTOM))

        def custom_abandon():
            same_moment("custom_abandon", host, client, pause_menu_yes(host), "teardown")
            main_menu("custom_abandon", host)

        PB.run_rows((("custom_disconnect", custom_disconnect), ("custom_abandon", custom_abandon)))
    finally:
        shutdown_clients(host, client)


def boot_online():
    hdir = make_user_dir("both_leave_online_host", options=HA.TRADITIONAL)
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host, client = GameClient("host", 3, hdir), GameClient("client", 4, make_user_dir("both_leave_online_client"))
    rooms = Rows(stub, host, client)
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()

        def online_disconnect():
            host.ok({"cmd": "open_new_battle"})
            host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
            host.ok({"cmd": "newbattle_coop"})
            host.wait_for("host browser", lambda: session.has_state(host, HA.LIST))
            host.ok({"cmd": "server_list_host"})
            host.wait_for("host window", lambda: session.has_state(host, HA.WINDOW))
            rooms.connect(host, client)
            rooms.both_in_lobby()
            session.drive_to_battlescape(host, client, {}, seat_count=2)
            HA.second_players_turn(host, client)
            before = HA.battle(host, "online_before")
            same_moment("online_disconnect", host, client, lobby_disconnect(host), "click")
            arrives("online_disconnect", host, [BS, HA.PAUSE, HA.LIST])
            kept("online_disconnect", host, before)
            LW.to_menu(client)
            host.ok({"cmd": "server_list_host"})
            wait("the host window", lambda: top(host) == HA.WINDOW, 15.0)
            rooms.press_host()
            HA.go_on("online_disconnect", host, client, before, "CONTINUE BATTLE", rooms.join)

        def online_abandon():
            same_moment("online_abandon", host, client, pause_menu_yes(host), "teardown")
            main_menu("online_abandon", host)
            room = stub.wait_room("HostPlayer", after=rooms.rooms, timeout=NEW_ROOM_S)
            cell("online_abandon the host opens no room for the next player", room is None, {"left": rooms.rooms, "new": room})

        PB.run_rows((("online_disconnect", online_disconnect), ("online_abandon", online_abandon)))
    finally:
        shutdown_clients(host, client)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)


def boot_shared():
    js = shared_fixture.bring_up("both_leave_shared", (5, 6, int(KEY_SHARED)), host_options=HA.TRADITIONAL)
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)

        def shared_late_loss():
            geo.drain_popups(host)
            geo.drain_popups(client)
            late_loss("shared_late_loss", host, client, lobby_disconnect(host))
            arrives("shared_late_loss", host, [GEO, HA.PAUSE, HA.WINDOW])
            world = q(host, {"cmd": "world_state"})
            cell("shared_late_loss the campaign is still loaded", world.get("has_save") is True, world.get("has_save"))
            campaign_again("shared_late_loss", host, client, KEY_SHARED)
            geo.slow_clock(host, client)

        def shared_save():
            session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
            HA.second_players_turn(host, client)
            before = HA.battle(host, "shared_before")
            LW.pause_menu_leave(client)
            LW.host_waits(host)
            session.click_widget_ready(host, "SAVE & QUIT")
            wait("the host's list of saves", lambda: top(host) == "ListSaveState", 10.0)
            LW.join(host, client, KEY_SHARED)

            def back():
                LW.popups(host, client)
                a = auth(host)
                return top(host) == "ListSaveState" and LW.waits(client) and [a.get("phase"), a.get("peerAbsent")] == ["Active", False]
            wait("the player is back in the battle, the host still in its list", back, 60.0)
            host.ok({"cmd": "battle_save_hold", "unit": 0, "timeoutMs": int(LINK_S * 1000)})
            host.ok({"cmd": "list_save_confirm", "name": "both_leave"})
            wait("the host's save is held", lambda: marks(host, SAVE_HELD), 10.0)
            client.kill()
            hold = q(host, {"cmd": "battle_save_hold"}).get("hold")
            if hold != {"armed": False, "held": True, "linkEnded": True}:
                raise Stop("the connection did not end during the save: %s" % hold)
            main_menu("shared_save", host)
            path = os.path.join(host.user_dir, "xcom1", "both_leave.sav")
            saved = SB.battle_keys(path) if os.path.exists(path) else None
            cell("shared_save the save holds the battle's co-op data", saved == before[HA.MOVE], {"before": before[HA.MOVE], "saved": saved})

        PB.run_rows((("shared_late_loss", shared_late_loss), ("shared_save", shared_save)))
    finally:
        js.shutdown()


def boot_ironman():
    host, client = HA.pair("both_leave_ironman", (7, 8))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        ev = {}
        IR.drive(host, client, ev, IR.start(host, client, "separate", ev), IR.NAMES["separate"])
        geo.slow_clock(host, client)

        def ironman_disconnect():
            same_moment("ironman_disconnect", host, client, lobby_disconnect(host), "click")
            arrives("ironman_disconnect", host, [GEO, HA.PAUSE, HA.WINDOW])
            campaign_again("ironman_disconnect", host, client, KEY_IRONMAN)

        def ironman_abandon():
            press, name = pause_menu_yes(host), IR.NAMES["separate"] + ".sav"
            before = IR.files(host).get(name)
            time.sleep(1.1)  # the file's time has to differ
            same_moment("ironman_abandon", host, client, press, "click")
            main_menu("ironman_abandon", host)
            after = IR.files(host).get(name)
            cell("ironman_abandon the campaign's file is written", bool(before) and after and after["mtime"] > before["mtime"],
                 {"before": before, "after": after})

        PB.run_rows((("ironman_disconnect", ironman_disconnect), ("ironman_abandon", ironman_abandon)))
    finally:
        shutdown_clients(host, client)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("custom", boot_custom), ("online", boot_online), ("shared", boot_shared), ("ironman", boot_ironman)):
        if only and name not in only:
            continue
        tb = time.time()
        try:
            boot()
        except (Exception, SystemExit) as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            cell(name + " boot", False, {"error": short(e, 800)})
        print("boot %s %.1f s" % (name, time.time() - tb), flush=True)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no crash", not new, new)
    print("test_both_leave_battle: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0, LW.fails or ""),
          flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
