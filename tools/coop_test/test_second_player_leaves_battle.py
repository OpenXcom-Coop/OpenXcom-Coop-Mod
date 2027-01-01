"""test_second_player_leaves_battle.py: a second player who leaves a running battle on purpose. The host's waiting window
says "... has left the battle", not only that it waits for a lost player, and the second player gets out as before.

Boot custom (NEW BATTLE co-op over TCP, key 49441):
  custom_abandon   the pause menu, ABANDON GAME, YES: the main menu, no world, no save written on the player's machine.
  custom_close     it comes back, the host presses RESUME, the player closes its game: the game ends at once with code 0.
  custom_killed    the control: it comes back and its process is killed. The host only waits for it to reconnect.
  custom_late      it comes back and leaves by ABANDON GAME while the host's network thread is late, as on a busy computer: the
                   connection ends before the host has read the player's last message, unless the player's game waits for it.
  custom_ended     it comes back and leaves by ABANDON GAME, and the connection has ended before the host's game thread gets to
                   that message.
  custom_silent    it comes back and leaves by ABANDON GAME, and the host's network thread stands still: the player is on the
                   main menu all the same, without a long wait for the host's answer.
  custom_no_link   it comes back and leaves by ABANDON GAME in the moment in which the host's process ends: the main menu,
                   without a wait for a message that nobody takes.
Boot shared (SHARED campaign over TCP, key 49442):
  shared_lobby     CO-OP in the pause menu, DISCONNECT in the lobby: the server list, CANCEL leads to the main menu.
  shared_wait      it comes back and leaves the window "Waiting for host to resume the game." by Escape, YES.
Boot online (the custom battle in a public room):
  online_abandon   ABANDON GAME.
  online_ended     as custom_ended.
  online_close     the player closes its game.
Host cell of every row: dialog 62, SAVE & QUIT and ABANDON GAME offered, the title, authority.peerLeftByChoice.
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_second_player_leaves_battle.py [custom|shared|online ...]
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
import test_both_leave_battle as TB  # noqa: E402
import test_host_again_in_battle as HA  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
from repro_atom_walk import bring_up_lobby  # noqa: E402
from test_campaign_rejoin import Stop, dlg, q, short, stack, top, wait  # noqa: E402
from test_leave_waiting_window import BS, CS, ESC, MENU, WAIT_PLAYERS, cell, key, seen  # noqa: E402
from test_room_not_opened_again import Rows  # noqa: E402

KEY_CUSTOM, KEY_SHARED = "49441", "49442"
LEFT = "ClientPlayer has left the battle.\nWaiting for them to reconnect..."
TITLE_S = 2.0
LOST = "Waiting for ClientPlayer to reconnect..."
CLOSE_S = 5.0  # the game writes its options and ends the connection, both take well under a second
LATE_MS = 25  # the host's network thread is this late: longer than a leaving game needs to close, well under its wait of 100 ms
STILL_MS = 3000  # ... and stands still this long: far longer than the wait
ANSWER = "[coop-net] this player leaves the battle: "


def host_reads(name, host, title):
    v = LW.host_waits(host)
    end = time.time() + TITLE_S     # a window that is open already takes the new words at its next look
    while v["dialog"].get("title") != title and time.time() < end:
        time.sleep(0.1)
        v = LW.host_waits(host)
    d = v["dialog"]
    cell(name + " the host reads %r" % title.split("\n")[0], [d["title"], v["battle"].get("peerLeftByChoice")] == [title, title == LEFT]
         and d["saveQuitVisible"] is True and d["abandonVisible"] is True and v["stack"][-2:] == [BS, CS], v)


def saves(gc):
    d = os.path.join(gc.user_dir, "xcom1")
    return {n: os.path.getmtime(os.path.join(d, n)) for n in os.listdir(d) if n.endswith((".sav", ".asav"))} if os.path.isdir(d) else {}


def abandon(name, host, client):
    before = saves(client)
    LW.pause_menu_leave(client)
    LW.out(client, name)
    cell(name + " the player's machine writes no save", saves(client) == before, sorted(saves(client)))
    host_reads(name, host, LEFT)


def close(name, host, client):
    t0 = time.time()
    q(client, {"cmd": "quit"})
    try:
        rc = client.proc.wait(timeout=CLOSE_S)
    except Exception:  # noqa: BLE001 - subprocess.TimeoutExpired
        rc = "still running"
    cell(name + " the player's game ends", rc == 0, {"rc": rc, "seconds": round(time.time() - t0, 2)})
    host_reads(name, host, LEFT)


def forced(name, host, client, at, ms, title=LEFT):
    """the player leaves by ABANDON GAME while connection_end_hold holds the host at the moment `at`"""
    press, n = TB.pause_menu_yes(client), len(TB.marks(client, ANSWER))
    host.ok({"cmd": "connection_end_hold", "at": at, "timeoutMs": ms})
    t0 = time.time()
    press()
    LW.out(client, name)
    took = int((time.time() - t0) * 1000)
    said = [m.split(ANSWER)[1] for m in TB.marks(client, ANSWER)[n:]]
    if title:
        host_reads(name, host, title)
    held = q(host, {"cmd": "connection_end_hold"}).get("hold")
    q(host, {"cmd": "connection_end_hold", "at": "read", "timeoutMs": 0})
    cell(name + " the moment came", held.get("held") is True, held)
    return said, took


def back(host, client, join, resume=True):
    """the player comes back: it waits over the battle, then the host presses RESUME"""
    LW.host_waits(host)
    session.keep_waiting(host)
    if client.proc.poll() is None:
        LW.to_menu(client)
    else:
        client.spawn()
        client.connect()
    join()

    def held():
        LW.popups(host, client)
        return stack(client)[-2:] == [BS, CS] and LW.waits(client) and session.everybody_is_back(host) and dlg(host).get("code") == WAIT_PLAYERS
    wait("the player waits over the battle for the host's RESUME", held, 90.0)
    if resume:
        LW.resume(host)
        wait("both are in the battle", lambda: top(host) == top(client) == BS and LW.count(client, -1) == 0, 20.0)


def boot_custom():
    host, client = HA.pair("leaves_battle_custom", (1, 2))

    def join():
        HA.join_from_list(host, client, KEY_CUSTOM)
    try:
        bring_up_lobby(host, client, KEY_CUSTOM)  # starts both games
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        session.wait_host_idle(host, client)

        def custom_close():
            back(host, client, join)
            close("custom_close", host, client)

        def custom_killed():
            back(host, client, join)
            client.kill()
            host_reads("custom_killed", host, LOST)

        def custom_late():
            for _ in range(3):  # a computer too busy for an answer within the 100 ms gets another try
                back(host, client, join)
                said, _ = forced("custom_late", host, client, "read", LATE_MS, title=None)
                if len(said) != 1 or "no answer" not in said[0]:
                    break
                LW.host_waits(host)
            cell("custom_late the player's game waited until the host had the message", len(said) == 1 and "the host has" in said[0], said)
            host_reads("custom_late", host, LEFT)

        def custom_ended():
            back(host, client, join)
            forced("custom_ended", host, client, "leave", 15000)

        def custom_silent():
            back(host, client, join)
            said, ms = forced("custom_silent", host, client, "read", STILL_MS, title=None)
            cell("custom_silent the player does not wait long", len(said) == 1 and "no answer" in said[0] and ms < 2000, {"said": said, "ms": ms})
            LW.host_waits(host)

        def custom_no_link():
            back(host, client, join)
            press, n = TB.pause_menu_yes(client), len(TB.marks(client, TB.HELD))
            client.ok({"cmd": "connection_end_hold", "at": "teardown", "timeoutMs": 15000})
            press()
            wait("the player's game thread is held", lambda: len(TB.marks(client, TB.HELD)) > n, 10.0)
            host.kill()
            hold = q(client, {"cmd": "connection_end_hold"}).get("hold")
            t0 = time.time()
            LW.out(client, "custom_no_link")
            ms = int((time.time() - t0) * 1000)
            cell("custom_no_link the connection was gone and nothing waited", hold == {"armed": False, "held": True, "linkEnded": True}
                 and ms < 2000, {"hold": hold, "ms": ms})

        PB.run_rows((("custom_abandon", lambda: abandon("custom_abandon", host, client)), ("custom_close", custom_close),
                     ("custom_killed", custom_killed), ("custom_late", custom_late), ("custom_ended", custom_ended),
                     ("custom_silent", custom_silent), ("custom_no_link", custom_no_link)))
    finally:
        shutdown_clients(host, client)


def boot_shared():
    js = shared_fixture.bring_up("leaves_battle_shared", (3, 4, int(KEY_SHARED)))
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
        session.wait_host_idle(host, client)

        def shared_lobby():
            key(client, ESC)
            wait("the player's pause menu", lambda: top(client) == HA.PAUSE, 10.0)
            session.click_widget_ready(client, "CO-OP")
            wait("the player's lobby", lambda: top(client) == HA.LOBBY, 10.0)
            session.click_widget_ready(client, "DISCONNECT")
            wait("the player's server list", lambda: top(client) == HA.LIST, 10.0)
            host_reads("shared_lobby", host, LEFT)
            session.click_widget_ready(client, "CANCEL")
            LW.out(client, "shared_lobby")

        def shared_wait():
            back(host, client, lambda: LW.join(host, client, KEY_SHARED), resume=False)
            key(client, ESC)
            wait("the question", lambda: LW.asked(client), 10.0)
            session.click_widget_ready(client, "YES")
            LW.out(client, "shared_wait")
            host_reads("shared_wait", host, LEFT)

        PB.run_rows((("shared_lobby", shared_lobby), ("shared_wait", shared_wait)))
    finally:
        js.shutdown()


def boot_online():
    hdir = make_user_dir("leaves_battle_online_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host, client = GameClient("host", 5, hdir), GameClient("client", 6, make_user_dir("leaves_battle_online_client"))
    rooms = Rows(stub, host, client)

    def join():
        if not rooms.next_room(20):
            raise Stop("the host opened no room for the player who comes back")
        rooms.join()
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        host.ok({"cmd": "open_new_battle"})
        host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
        host.ok({"cmd": "newbattle_coop"})
        host.wait_for("host browser", lambda: session.has_state(host, HA.LIST))
        host.ok({"cmd": "server_list_host"})
        host.wait_for("host window", lambda: session.has_state(host, HA.WINDOW))
        rooms.connect(host, client)
        rooms.both_in_lobby()
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        session.wait_host_idle(host, client)

        def online_ended():
            back(host, client, join)
            forced("online_ended", host, client, "leave", 15000)

        def online_close():
            back(host, client, join)
            close("online_close", host, client)

        PB.run_rows((("online_abandon", lambda: abandon("online_abandon", host, client)), ("online_ended", online_ended),
                     ("online_close", online_close)))
    finally:
        shutdown_clients(host, client)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("custom", boot_custom), ("shared", boot_shared), ("online", boot_online)):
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
    print("test_second_player_leaves_battle: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0, LW.fails or ""),
          flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
