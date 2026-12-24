"""test_host_again_in_battle.py: the host presses DISCONNECT in the CO-OP lobby over a running battle and hosts again.

The player who joins then gets that battle, and both play on where they stopped: the units, the turn mode, the player to
move, the mission and the battle's teams are the same, and so are the hashes of the two machines.

A custom battle leads through the server list (HOST, START HOST) to a lobby with CONTINUE BATTLE, as CO-OP in the pause
menu of a loaded custom battle does. A campaign leads through the HOST window to a lobby with RESUME CAMPAIGN.
The two co-op battles play in the "traditional" turn mode and are left in the second player's turn.

Boot custom (NEW BATTLE co-op, key 49157):
  custom_again   DISCONNECT, HOST, START HOST. The lobby has no button while nobody has joined, then CONTINUE BATTLE.
  custom_menu    DISCONNECT, back to the battle, a save. The save holds the battle's co-op data. The host plays the rest of the
                 turn alone, then CO-OP in the pause menu. The new turn is the host's, the first player's.
Boot online (the same battle in a public room, key 49158): online_again.
Boot pvp (NEW BATTLE co-op, the second player plays the aliens, key 49159): pvp_again. The teams and the map that the
  aliens have explored are kept.
Boot shared (SHARED campaign, key 49160): shared_again, by RESUME CAMPAIGN and RESUME.
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_host_again_in_battle.py [custom|online|pvp|shared ...]
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
import test_skirmish_saved_battle_join as SB  # noqa: E402
from repro_atom_walk import bring_up_lobby, skirmish_client_at_browser  # noqa: E402
from test_campaign_rejoin import Stop, dlg, hash_ok, q, short, stack, top, wait, walk_far  # noqa: E402
from test_leave_waiting_window import BS, ESC, MENU, WAIT_PLAYERS, cell, key, seen  # noqa: E402
from test_room_not_opened_again import Rows  # noqa: E402

KEY_CUSTOM, KEY_ONLINE, KEY_PVP, KEY_SHARED = "49157", "49158", "49159", "49160"
LOBBY, PAUSE, LIST, WINDOW = "LobbyMenu", "PauseState", "ServerList", "HostMenu"
MOVE = "mode, player to move, mission"
TRADITIONAL = {"CoopTurnMode": "traditional"}
JOIN_S = 30.0            # a join takes 1 s, the lobby of the second player opens with it
BATTLE_S = 45.0          # the battle is on both machines 1 to 2 s after the host's button


def lobby(gc):
    return q(gc, {"cmd": "lobby_state"}) if top(gc) == LOBBY else {}


def battle(host, name):
    """what the host's battle has to keep: its save's co-op data, the teams, the turn and the units"""
    path = SB.save_battle(host, name + ".sav")
    if not seen(lambda: os.path.exists(path), 10.0):
        raise Stop("no save %s" % path)
    explored = re.search(r"^\s*coopHostileReveal:\s*\"?m([0-7]+)", open(path, encoding="utf-8", errors="replace").read(), re.M)
    st = session.battle_state(host)
    teams = {2: "PvP", 3: "PvP, the host plays the aliens"}.get(q(host, {"cmd": "get_coop"}).get("gamemode"), "co-op")
    return {MOVE: SB.battle_keys(path), "teams": teams,
            "side, turn": [st.get("side"), st.get("turn")], "units": SB.ptable(st),
            "explored": len(explored.group(1).replace("0", "")) if explored else None}


def short_of(b):
    return dict(b, units=len(b["units"]))


def differences(before, now):
    out = {k: [before[k], now[k]] for k in before if k != "units" and before[k] != now[k]}
    units = {u: [v, now["units"].get(u)] for u, v in before["units"].items() if now["units"].get(u) != v}
    return dict(out, units=units) if units else out


def disconnect(host, client, leads_to):
    PB.open_lobby(host)
    session.click_widget_ready(host, "DISCONNECT")
    wait("the screen after DISCONNECT", lambda: top(host) == leads_to, 15.0)
    wait("the second player reads that the connection is lost", lambda: dlg(client).get("code") == LW.LOST, 15.0)
    q(client, {"cmd": "coop_dialog_back"})
    wait("the second player's main menu", lambda: stack(client) == [MENU], 20.0)


def start_host(host, port):
    """START HOST in the host window"""
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": port, "player": "HostPlayer"})
    wait("the host's lobby", lambda: top(host) == LOBBY, 15.0)


def go_on(name, host, client, before, button, join):
    """from the host's new lobby to the battle on both machines"""
    alone = lobby(host)
    cell(name + " the host's lobby offers nothing while nobody has joined", alone.get("lobbyOpen") is True
         and alone.get("buttonVisible") is False, {k: alone.get(k) for k in ("buttonText", "buttonVisible", "lobbyMode")})
    join()

    def offered():
        LW.popups(host, client)
        return top(client) == LOBBY and lobby(host).get("buttonVisible") is True and lobby(host).get("buttonText") == button
    ok = seen(offered, JOIN_S)
    cell(name + " the player who joins stands in the lobby, the host has " + button, ok,
         {"client": LW.view(client), "host": stack(host), "button": lobby(host).get("buttonText")})
    if not ok:
        raise Stop("no lobby with " + button)
    session.click_widget_ready(host, button)

    def playing():
        d = dlg(host)
        if d.get("code") == WAIT_PLAYERS and d.get("backVisible") is True:
            q(host, {"cmd": "coop_dialog_back"})
        elif top(host) == PAUSE:  # a campaign's RESUME leads back to the menu that the lobby was opened from
            key(host, ESC)
        return top(host) == top(client) == BS and q(host, {"cmd": "get_coop"}).get("coopSession") is True
    ok = seen(playing, BATTLE_S, 0.2)
    cell(name + " both are in the battle", ok, {"client": LW.view(client), "host": LW.host_view(host)})
    if not ok:
        raise Stop("not in the battle")
    ok, ev = hash_ok(host, client, name)
    cell(name + " equal battles", ok, ev)
    now = battle(host, name + "_after")
    cell(name + " the battle goes on where it stopped", not differences(before, now),
         {"before": short_of(before), "now, where it differs": differences(before, now)})
    seats = [q(gc, {"cmd": "event_state"}) for gc in (host, client)]
    cell(name + " both machines have the same turn mode and player to move",
         [[e.get("turnMode"), e.get("coopActiveSeat")] for e in seats] == [SB.kept(host)[:1] + [int(SB.kept(host)[1])]] * 2,
         [[e.get("turnMode"), e.get("coopActiveSeat")] for e in seats])


def join_from_list(host, client, port):
    """a player's way into a custom battle: NEW BATTLE, CO-OP, the server list"""
    skirmish_client_at_browser(client)
    LW.join(host, client, port)


def walks(name, host, client, actor):
    ev = {}
    walk = walk_far(host, client, actor, ev)
    cell(name + " the second player's soldier walks", bool(walk) and hash_ok(host, client, name + " walk")[0], ev)


def second_players_turn(host, client):
    """the host ends its turn; the actor is a soldier of the second player"""
    session.wait_host_idle(host, client)
    session.pin_ai_neutral(host, client, "host again")
    host.ok({"cmd": "battle_action", "action": "end_turn_button"})
    wait("the second player's turn", lambda: SB.holder(host)[0] == SB.holder(client)[0] == 1, 30.0)
    session.wait_host_idle(host, client)
    return next(u["id"] for u in session.battle_state(host)["units"]
                if u.get("coop") == 1 and u.get("isPlayerSoldier") and not u.get("isOut"))


def pair(tag, slots, options=None):
    return (GameClient("host", slots[0], make_user_dir(tag + "_host", options=options)),
            GameClient("client", slots[1], make_user_dir(tag + "_client")))


def boot_custom():
    host, client = pair("host_again_custom", (1, 2), TRADITIONAL)
    try:
        bring_up_lobby(host, client, KEY_CUSTOM)  # starts both games
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        actor = second_players_turn(host, client)

        def custom_again():
            before = battle(host, "custom_again_before")
            disconnect(host, client, LIST)
            host.ok({"cmd": "server_list_host"})
            wait("the host window", lambda: top(host) == WINDOW, 15.0)
            start_host(host, KEY_CUSTOM)
            go_on("custom_again", host, client, before, "CONTINUE BATTLE", lambda: join_from_list(host, client, KEY_CUSTOM))
            walks("custom_again", host, client, actor)

        def custom_menu():
            before = battle(host, "custom_menu_before")
            disconnect(host, client, LIST)
            session.click_widget_ready(host, "CANCEL")
            wait("the pause menu", lambda: top(host) == PAUSE, 10.0)
            key(host, ESC)
            wait("the battle", lambda: top(host) == BS, 10.0)
            alone = battle(host, "custom_menu_alone")
            cell("custom_menu a save made meanwhile holds the battle's co-op data", not differences(before, alone),
                 {"before": short_of(before), "now, where it differs": differences(before, alone)})
            host.ok({"cmd": "battle_action", "action": "end_turn_button"})

            def next_turn():
                if top(host) != BS:
                    q(host, {"cmd": "dismiss_popup"})
                st = session.battle_state(host)
                return top(host) == BS and [st.get("side"), st.get("turn"), st.get("isBusy")] == [0, 2, False]
            wait("the host's next turn, played alone", next_turn, 60.0)
            before = battle(host, "custom_menu_next_turn")
            before[MOVE] = ["traditional", "0", before[MOVE][2]]
            key(host, ESC)
            wait("the pause menu", lambda: top(host) == PAUSE, 10.0)
            session.click_widget_ready(host, "CO-OP")
            wait("the host window", lambda: top(host) == WINDOW, 15.0)
            start_host(host, KEY_CUSTOM)
            go_on("custom_menu", host, client, before, "CONTINUE BATTLE", lambda: join_from_list(host, client, KEY_CUSTOM))

        PB.run_rows((("custom_again", custom_again), ("custom_menu", custom_menu)))
    finally:
        shutdown_clients(host, client)


def boot_online():
    hdir = make_user_dir("host_again_online_host", options=TRADITIONAL)
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host, client = GameClient("host", 3, hdir), GameClient("client", 4, make_user_dir("host_again_online_client"))
    rooms = Rows(stub, host, client)
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()

        def online_again():
            host.ok({"cmd": "open_new_battle"})
            host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
            host.ok({"cmd": "newbattle_coop"})
            host.wait_for("host browser", lambda: session.has_state(host, LIST))
            host.ok({"cmd": "server_list_host"})
            host.wait_for("host window", lambda: session.has_state(host, WINDOW))
            rooms.connect(host, client)
            rooms.both_in_lobby()
            session.drive_to_battlescape(host, client, {}, seat_count=2)
            actor = second_players_turn(host, client)
            before = battle(host, "online_again_before")
            disconnect(host, client, LIST)
            host.ok({"cmd": "server_list_host"})
            wait("the host window", lambda: top(host) == WINDOW, 15.0)
            rooms.press_host()
            go_on("online_again", host, client, before, "CONTINUE BATTLE", rooms.join)
            walks("online_again", host, client, actor)

        PB.run_rows((("online_again", online_again),))
    finally:
        shutdown_clients(host, client)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)


def boot_pvp():
    host, client = pair("host_again_pvp", (5, 6))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()

        def pvp_again():
            pvp_fixture.start_pvp_skirmish_battle(host, client, KEY_PVP, "client")
            session.wait_host_idle(host, client)
            before = battle(host, "pvp_again_before")
            if before["teams"] != "PvP" or not before["explored"]:
                raise Stop("no PvP battle with a map that the aliens have explored: %s" % short_of(before))
            disconnect(host, client, LIST)
            host.ok({"cmd": "server_list_host"})
            wait("the host window", lambda: top(host) == WINDOW, 15.0)
            start_host(host, KEY_PVP)
            go_on("pvp_again", host, client, before, "CONTINUE BATTLE", lambda: join_from_list(host, client, KEY_PVP))

        PB.run_rows((("pvp_again", pvp_again),))
    finally:
        shutdown_clients(host, client)


def boot_shared():
    js = shared_fixture.bring_up("host_again_shared", (7, 8, int(KEY_SHARED)), host_options=TRADITIONAL)
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)

        def shared_again():
            session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
            actor = second_players_turn(host, client)
            before = battle(host, "shared_again_before")
            disconnect(host, client, WINDOW)
            start_host(host, KEY_SHARED)
            go_on("shared_again", host, client, before, "RESUME CAMPAIGN", lambda: LW.join(host, client, KEY_SHARED))
            walks("shared_again", host, client, actor)

        PB.run_rows((("shared_again", shared_again),))
    finally:
        js.shutdown()


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("custom", boot_custom), ("online", boot_online), ("pvp", boot_pvp), ("shared", boot_shared)):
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
    print("test_host_again_in_battle: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0, LW.fails or ""),
          flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
