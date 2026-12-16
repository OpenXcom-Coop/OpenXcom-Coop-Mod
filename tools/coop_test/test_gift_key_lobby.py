"""test_gift_key_lobby.py: the give-unit key does nothing on a machine that has no game loaded.

A client that joins a co-op lobby from the main menu has no game loaded until the host starts one, while its
connection already counts as live. The give-unit key handler in Game::run must check that a game is loaded before it
reads the battle from it: a read with no game loaded is an access violation that closes the game.

One boot: the host opens New Game (co-op) and its lobby, the client joins from the main menu, both dismiss the join
popup. Then one key batch on the client, in one frame: the give-unit key (258), then the chat key. Both go through
Game::run's real event loop in order, so the chat opening proves the give-unit key was handled first. Cells:
  no_game_loaded  the client has no game loaded (ending_state hasSave false), its connection is live
      (get_coop onConnect 1) and the lobby is its top screen.
  key_ignored     after the key batch, within STEP_S: the client's chat is open, the client is still running, the
      lobby is still on its stack, no GiftSoldierMenu opened, no new crash file in this lane's crash folder.
A cell whose precondition failed FAILs "not reached". No skip path; exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_gift_key_lobby.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402

KEY = "48631"     # lobby rendezvous key
GIVE_KEY = 258    # Options::giveUnit, default SDLK_KP2
STEP_S = 30       # every bounded wait
CELLS = ("no_game_loaded", "key_ignored")


def bring_up(host, client):
    """Host lobby with a fresh co-op world, client joined from the main menu, join popups dismissed."""
    host.spawn(); client.spawn()
    host.connect(); client.connect()
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState"), timeout=STEP_S)
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"), timeout=STEP_S)
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": KEY, "player": "HostPlayer", "campaign": True})
    host.wait_for("host listener", lambda: (host.cmd({"cmd": "get_coop"}).get("onConnect") == 1) or None,
                  timeout=STEP_S, interval=0.25)
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=STEP_S)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEY, "player": "ClientPlayer", "campaign": True})
    client.wait_for("client lobby", lambda: session.has_state(client, "LobbyMenu"), timeout=120)
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile"), timeout=STEP_S)
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("start eligible", lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None,
                  timeout=STEP_S)


def cell_no_game_loaded(client):
    has_save = client.ok({"cmd": "ending_state"}).get("hasSave")
    coop = client.ok({"cmd": "get_coop"})
    stack = session.states(client)
    top = stack[-1] if stack else ""
    ok = has_save is False and coop.get("onConnect") == 1 and "LobbyMenu" in top
    return ok, (f"hasSave {has_save} (want False), onConnect {coop.get('onConnect')} (want 1), "
                f"top {top!r} (want LobbyMenu), keyChat {coop.get('keyChat')}")


def cell_key_ignored(client, crash0):
    chat_key = client.ok({"cmd": "get_coop"}).get("keyChat")
    client.cmd_together({"cmd": "inject_input", "kind": "key", "key": GIVE_KEY},
                        {"cmd": "inject_input", "kind": "key", "key": chat_key, "unicode": chat_key})
    chat_open, end = False, time.time() + STEP_S
    while time.time() < end and client.proc.poll() is None:
        try:
            if client.cmd({"cmd": "get_coop"}).get("chatActive") is True:
                chat_open = True
                break
        except Exception:  # noqa: BLE001 - a dead game answers nothing; the poll above reports it
            time.sleep(0.05)
            continue
        time.sleep(0.02)
    time.sleep(0.2)   # a fault on the give-unit key ends the process within a frame of the key
    rc = client.proc.poll()
    crash = sorted(session._crash_log_snapshot() - crash0)
    stack = session.states(client) if rc is None else []
    lobby = any("LobbyMenu" in s for s in stack)
    gift_menu = any("GiftSoldierMenu" in s for s in stack)
    ok = chat_open and rc is None and lobby and not gift_menu and not crash
    return ok, (f"chat open {chat_open} (want True), exit code {rc} (want None: still running), lobby on stack {lobby} "
                f"(want True), gift menu {gift_menu} (want False), new crash files {crash} (want none)")


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("gift_key_lobby_host"))
    client = GameClient("client", None, make_user_dir("gift_key_lobby_client"))
    cells = {}
    try:
        crash0 = session._crash_log_snapshot()
        try:
            bring_up(host, client)
        except Exception as e:  # noqa: BLE001 - every cell fails on a boot miss, with the reason
            why = f"boot: {type(e).__name__}: {str(e)[:400]}"
            cells = {n: (False, why) for n in CELLS}
        else:
            cells["no_game_loaded"] = cell_no_game_loaded(client)
            if cells["no_game_loaded"][0]:
                cells["key_ignored"] = cell_key_ignored(client, crash0)
            else:
                cells["key_ignored"] = (False, "not reached (no_game_loaded failed)")
    finally:
        for gc in (host, client):
            try:
                if gc.proc is not None and gc.proc.poll() is None:
                    gc.shutdown()
            except Exception as e:  # noqa: BLE001
                print(f"[test_gift_key_lobby] shutdown {gc.name}: {type(e).__name__}: {str(e)[:200]}", flush=True)
    fails = 0
    for name in CELLS:
        ok, ev = cells[name]
        fails += 0 if ok else 1
        print(f"{'PASS' if ok else 'FAIL'} {name}: {ev}", flush=True)
    print(f"test_gift_key_lobby: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
