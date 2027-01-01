"""test_partner_leaves_behind_lobby.py: the second player leaves while the host has the CO-OP lobby open over the running game.

The host opens the pause menu, CO-OP. The second player leaves. The host gets the window "Waiting for ... to reconnect"
over the lobby, with SAVE & QUIT and ABANDON GAME, as over every other screen of a running game. Once the player is back,
RESUME leads to the lobby and RESUME GAME (the button, or Escape) to the game, which goes on for both.

Boot shared (SHARED campaign, key 49241):
  shared_globe     the player leaves through its pause menu, comes back, the game goes on: the clock runs, equal worlds.
  shared_lost      the same after the host's own failed send, which the network code reports in another way.
  shared_battle    the same over a battle. The host's soldier cannot act before the player is back. Equal battles after it,
                   and the player's soldier walks.
  shared_save      the player leaves again, SAVE & QUIT writes a save and leads to the main menu.
Boot separate (SEPARATE campaign, key 49242): separate_globe, then separate_abandon, ABANDON GAME leads to the main menu.
Boot pvp (PvP campaign, the client plays the aliens, key 49243): pvp_globe.
Boot custom (NEW BATTLE co-op, key 49244): custom_battle.
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_partner_leaves_behind_lobby.py [shared|separate|pvp|custom ...]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import separate_campaign_fixture as scf  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
from test_campaign_rejoin import Stop, auth, dlg, hash_ok, q, short, stack, top, wait, walk_far  # noqa: E402
from test_leave_waiting_window import BS, CS, ESC, GEO, LOST, MENU, WAIT_PLAYERS, cell, key, seen  # noqa: E402
from repro_atom_walk import bring_up_lobby  # noqa: E402

SILENT_SKIP = "tests what the host does when its only other player is gone: with more players the game goes on or waits"

KEY_SHARED, KEY_SEPARATE, KEY_PVP, KEY_CUSTOM = 49241, 49242, 49243, 49244
LOBBY, PAUSE = "LobbyMenu", "PauseState"
WINDOW_S = 10.0          # the window comes 0.1 s after a normal leave, a lost connection takes up to 3 s


def open_lobby(host):
    """the player's way: the pause menu, CO-OP"""
    if top(host) == BS:
        key(host, ESC)
    else:
        session.click_widget_ready(host, "OPTIONS")
    wait("the host's pause menu", lambda: top(host) == PAUSE, 10.0)
    session.click_widget_ready(host, "CO-OP")
    wait("the host's lobby offers RESUME GAME", lambda: top(host) == LOBBY
         and q(host, {"cmd": "lobby_state"}).get("buttonText") == "RESUME GAME", 10.0)


def window(name, host):
    """the waiting window over the lobby, with its ways out"""
    def up():
        d = q(host, {"cmd": "coop_dialog_info"})
        return (stack(host)[-2:] == [LOBBY, CS] and d.get("code") == WAIT_PLAYERS and "to reconnect" in str(d.get("title"))
                and d.get("saveQuitVisible") is True and d.get("abandonVisible") is True and d.get("backVisible") is False)
    ok = seen(up, WINDOW_S)
    cell(name + " the host waits for the player over the lobby", ok, LW.host_view(host))
    if not ok:
        raise Stop("no waiting window over the lobby")


def back_in_game(name, host, client, port, screen, way):
    """the player comes back, RESUME, then out of the lobby by `way`"""
    LW.rejoin(host, client, port, screen)
    LW.resume(host)
    ok = seen(lambda: top(host) == LOBBY and q(host, {"cmd": "lobby_state"}).get("buttonText") == "RESUME GAME", 10.0)
    cell(name + " RESUME leads back to the lobby", ok, {"host": stack(host), "lobby": q(host, {"cmd": "lobby_state"})})
    if way == "escape":
        key(host, ESC)
    else:
        session.click_widget_ready(host, "RESUME GAME")
    LW.playing(name, host, client, screen)
    session.wait_coop_session(host)


def globe(name, host, client, port, way, leave=LW.pause_menu_leave):
    open_lobby(host)
    leave(client)
    window(name, host)
    LW.to_menu(client)
    back_in_game(name, host, client, port, GEO, way)
    before = geo.game_minutes(host)
    q(host, {"cmd": "geo_set_speed", "idx": 2})
    ran = seen(lambda: geo.game_minutes(host) > before, 10.0)
    cell(name + " the clock runs", ran, {"before": before, "after": geo.game_minutes(host), "host": stack(host)})
    geo.slow_clock(host, client)
    geo.drain_popups(host)
    geo.drain_popups(client)
    LW.same_world(name, host, client)


def battle(name, host, client, port, actor, way):
    open_lobby(host)
    LW.pause_menu_leave(client)
    window(name, host)
    a = auth(host)
    cell(name + " the battle is paused", a.get("peerAbsent") is True and a.get("inBattle") is True, a)
    back_in_game(name, host, client, port, BS, way)
    ok, ev = hash_ok(host, client, name)
    cell(name + " equal battles", ok, ev)
    walked = {}
    walk = walk_far(host, client, actor, walked)
    cell(name + " the player's soldier walks", bool(walk) and hash_ok(host, client, name + " walk")[0], walked)


def run_rows(rows):
    for i, (name, fn) in enumerate(rows):
        try:
            fn()
        except Exception as e:  # noqa: BLE001 - the rows after it start from this one's end, so they are not run
            for left in [name] + [n for n, _ in rows[i + 1:]]:
                cell(left + " runs", False, {"error": short(e, 800)} if left == name else {"error": "not run, " + name + " failed"})
            return


def boot_shared():
    js = shared_fixture.bring_up("behind_lobby_shared", (1, 2, KEY_SHARED))
    host, client = js.host, js.client
    state = {}
    try:
        geo.slow_clock(host, client)

        def lost(_client):
            q(host, {"cmd": "force_send_failure"})
            wait("the client's message that the connection is lost", lambda: dlg(client).get("code") == LOST, 15.0)

        def shared_battle():
            _h, _c, squad = session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
            session.wait_host_idle(host, client)
            session.pin_ai_neutral(host, client, "behind the lobby")
            state["squad"] = squad
            battle("shared_battle", host, client, KEY_SHARED, squad[1], "button")

        def shared_save():
            before = set(session.save_files(host.user_dir))
            open_lobby(host)
            LW.pause_menu_leave(client)
            window("shared_save", host)
            session.click_widget_ready(host, "SAVE & QUIT")
            wait("the save list", lambda: top(host) == "ListSaveState", 15.0)
            q(host, {"cmd": "list_save_confirm", "name": "behind_lobby"})
            ok = seen(lambda: stack(host) == [MENU], 30.0)
            new = sorted(set(session.save_files(host.user_dir)) - before)
            cell("shared_save SAVE & QUIT writes the save and leaves", ok and any("behind_lobby" in f for f in new),
                 {"host": stack(host), "new": new})

        run_rows((("shared_globe", lambda: globe("shared_globe", host, client, KEY_SHARED, "button")),
                  ("shared_lost", lambda: globe("shared_lost", host, client, KEY_SHARED, "escape", lost)),
                  ("shared_battle", shared_battle), ("shared_save", shared_save)))
    finally:
        js.shutdown()


def boot_separate():
    js = scf.bring_up("behind_lobby_separate", (3, 4, KEY_SEPARATE))
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        geo.drain_popups(host)
        geo.drain_popups(client)

        def separate_abandon():
            open_lobby(host)
            LW.pause_menu_leave(client)
            window("separate_abandon", host)
            time.sleep(1.0)     # the button takes no click in the window's first moment
            session.click_widget_ready(host, "ABANDON GAME")
            seen(lambda: top(host) in ("AbandonGameState", MENU), 10.0)
            if top(host) == "AbandonGameState":
                session.click_widget_ready(host, "YES")
            cell("separate_abandon ABANDON GAME leaves", seen(lambda: stack(host) == [MENU], 20.0), {"host": stack(host)})

        run_rows((("separate_globe", lambda: globe("separate_globe", host, client, KEY_SEPARATE, "escape")),
                  ("separate_abandon", separate_abandon)))
    finally:
        js.shutdown()


def boot_pvp():
    host = GameClient("host", 5, make_user_dir("behind_lobby_pvp_host"))
    client = GameClient("client", 6, make_user_dir("behind_lobby_pvp_client"))
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        pvp_fixture.start_pvp_campaign(host, client, str(KEY_PVP), "client")
        geo.slow_clock(host, client)
        run_rows((("pvp_globe", lambda: globe("pvp_globe", host, client, KEY_PVP, "button")),))
    finally:
        shutdown_clients(host, client)


def boot_custom():
    host = GameClient("host", 7, make_user_dir("behind_lobby_custom_host"))
    client = GameClient("client", 8, make_user_dir("behind_lobby_custom_client"))
    try:
        bring_up_lobby(host, client, str(KEY_CUSTOM))  # starts both games
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        session.wait_host_idle(host, client)
        session.pin_ai_neutral(host, client, "behind the lobby")
        actor = next(u["id"] for u in session.battle_state(host)["units"]
                     if u.get("coop") == 1 and u.get("isPlayerSoldier") and not u.get("isOut"))
        run_rows((("custom_battle", lambda: battle("custom_battle", host, client, KEY_CUSTOM, actor, "escape")),))
    finally:
        shutdown_clients(host, client)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("shared", boot_shared), ("separate", boot_separate), ("pvp", boot_pvp), ("custom", boot_custom)):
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
    print("test_partner_leaves_behind_lobby: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0,
                                                                 LW.fails or ""), flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
