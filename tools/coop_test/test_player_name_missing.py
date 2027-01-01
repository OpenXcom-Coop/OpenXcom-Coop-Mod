"""test_player_name_missing.py: nobody hosts or joins a co-op game without a player name (issue #496).

The name is what says whose base, soldiers and money something is. With an empty one a first base got lost or got no
owner. Two games over TCP, through the real windows. A name of blanks counts as no name.

  host_button     HOST in the server list, with a name of blanks: a window says that the name is missing, and nothing opens
  host_window     START HOST in the host window (a new campaign reaches it without the server list): the same, and nothing
                  is hosted
  host_loaded     the same for a co-op save whose host has no name in the save: the save's list of players stays as it is
  direct_connect  JOIN in the DIRECT CONNECT window: the same, and the host sees nobody
  added_server    a saved server in the list: the same
  then_named      OK closes the window, and with a name the same buttons work
  name_in_use     a joiner with the host's name is refused with a text, and the host stays alone

Exit 0 only when every row passes, 2 when a row fails."""

import json
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from repro_atom_kneel import skirmish_client_at_browser  # noqa: E402
import join_checks as jc  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "tests how one player joins the host's lobby"

TAG = "no_name"
KEY = "47961"
TEXT = "player name"
FIXTURE = "shared_battle.sav"
HERE = os.path.dirname(os.path.abspath(__file__))


def coop(gc):
    return gc.cmd({"cmd": "get_coop"})


def dialog(gc):
    return str(gc.cmd({"cmd": "coop_dialog_info"}).get("title") or "")


def said(gc, before, what, fails, text=TEXT, timeout=5):
    """The window over `before` (a screen stack) names what is wrong. Its OK leads back to that stack."""
    end = time.time() + timeout
    while time.time() < end and jc.stack(gc) == before:
        time.sleep(0.02)
    now, shown = jc.stack(gc), dialog(gc)
    if now != before + ["CoopState"] or text.lower() not in shown.lower():
        fails.append("%s: the screens are %s, the window says %r" % (what, now[-2:], shown))
        return {"stack": now[-2:], "text": shown}
    session.click_widget_ready(gc, "OK")
    end = time.time() + timeout
    while time.time() < end and jc.stack(gc) != before:
        time.sleep(0.02)
    if jc.stack(gc) != before:
        fails.append("%s: OK leads to %s" % (what, jc.stack(gc)[-2:]))
    return shown


def nothing_hosted(host, what, fails):
    if coop(host).get("onConnect") != -1:
        fails.append("%s: the game is hosted (onConnect %s)" % (what, coop(host).get("onConnect")))


def browser(gc, name):
    """The server list with `name` in its PLAYER NAME field, as if it was typed there earlier."""
    jc.to_menu(gc)
    with open(os.path.join(gc.user_dir, "xcom1", "player_name.json"), "w", encoding="ascii") as f:
        json.dump({"name": name}, f)
    skirmish_client_at_browser(gc)


def host_window_new_campaign(host):
    jc.to_menu(host)
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("NewGameState", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("the host window", lambda: session.has_state(host, "HostMenu"), timeout=60)


def row_host_button(host, client, record, fails):
    browser(host, " ")
    before = jc.stack(host)
    host.ok({"cmd": "server_list_host"})
    record["text"] = said(host, before, "HOST", fails)


def row_host_window(host, client, record, fails):
    for name in ("", "  "):
        host_window_new_campaign(host)
        before = jc.stack(host)
        host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": KEY, "player": name})
        record[repr(name)] = said(host, before, "START HOST as %r" % name, fails)
        nothing_hosted(host, "START HOST as %r" % name, fails)


def row_host_loaded(host, client, record, fails):
    path = os.path.join(host.user_dir, "xcom1", FIXTURE)
    with open(os.path.join(HERE, "fixtures", FIXTURE), encoding="utf-8", errors="replace") as f:
        text = f.read()
    head, _, rest = text.partition("coopPlayers:")
    lines = rest.split("\n")
    first = next(i for i, line in enumerate(lines) if line.strip().startswith("- "))
    record["was"] = lines[first].strip()
    lines[first] = lines[first].split("- ")[0] + '- ""'
    with open(path, "w", encoding="utf-8") as f:
        f.write(head + "coopPlayers:" + "\n".join(lines))
    jc.to_menu(host)
    host.ok({"cmd": "load_save_menu", "file": FIXTURE})
    host.wait_for("the host window", lambda: session.has_state(host, "HostMenu"), timeout=60)
    before = jc.stack(host)
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": KEY, "player": ""})
    record["text"] = said(host, before, "START HOST", fails)
    nothing_hosted(host, "START HOST", fails)


def lobby(host):
    """A Custom Battle lobby of HostPlayer with nobody in it."""
    browser(host, "HostPlayer")
    host.ok({"cmd": "server_list_host"})
    host.wait_for("the host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": KEY, "player": "HostPlayer"})
    host.wait_for("the listener", lambda: coop(host).get("onConnect") == 1 or None, timeout=20)


def nobody_came(host, what, fails):
    time.sleep(1)
    if coop(host).get("clientInLobby") or session.has_state(host, "Profile"):
        fails.append("%s: the host has a player in the lobby: %s" % (what, jc.stack(host)[-2:]))


def row_direct_connect(host, client, record, fails):
    for name in ("", " "):
        lobby(host)
        browser(client, "ClientPlayer")
        client.ok({"cmd": "server_list_direct_connect"})
        client.wait_for("the window", lambda: session.has_state(client, "DirectConnect"))
        before = jc.stack(client)
        client.ok({"cmd": "direct_connect_join", "port": KEY, "network": "tcp", "player": name})
        record[repr(name)] = said(client, before, "JOIN as %r" % name, fails)
        nobody_came(host, "JOIN as %r" % name, fails)


def row_added_server(host, client, record, fails):
    lobby(host)
    saved = os.path.join(client.user_dir, "xcom1", "servers.json")
    with open(saved, "w", encoding="ascii") as f:
        json.dump({"servers": [{"server": "Saved", "ipAddress": "127.0.0.1",
                                "port": str(harness._EPHEMERAL_COOP_PORTS[KEY]), "region": "EUROPE",
                                "campaign": False, "isUDP": False}]}, f)
    try:
        browser(client, "ClientPlayer")
        before = jc.stack(client)
        client.ok({"cmd": "server_list_join", "room": "0", "player": " "})
        record["text"] = said(client, before, "the saved server", fails)
        nobody_came(host, "the saved server", fails)
    finally:
        os.remove(saved)


def row_then_named(host, client, record, fails):
    row_host_button(host, client, record, fails)
    if fails:
        return
    lobby(host)
    browser(client, "ClientPlayer")
    client.ok({"cmd": "server_list_direct_connect"})
    client.wait_for("the window", lambda: session.has_state(client, "DirectConnect"))
    before = jc.stack(client)
    client.ok({"cmd": "direct_connect_join", "port": KEY, "network": "tcp", "player": ""})
    said(client, before, "JOIN", fails)
    client.ok({"cmd": "direct_connect_join", "port": KEY, "network": "tcp", "player": "ClientPlayer"})
    for gc in (host, client):
        gc.wait_for("%s: the join window" % gc.name, lambda gc=gc: session.has_state(gc, "Profile") or None, timeout=20)
        gc.ok({"cmd": "profile_ok"})
    record["players"] = host.cmd({"cmd": "lobby_state"}).get("players")


def row_name_in_use(host, client, record, fails):
    lobby(host)
    browser(client, "ClientPlayer")
    client.ok({"cmd": "server_list_direct_connect"})
    client.wait_for("the window", lambda: session.has_state(client, "DirectConnect"))
    client.ok({"cmd": "direct_connect_join", "port": KEY, "network": "tcp", "player": "HostPlayer"})
    try:
        record["text"] = client.wait_for("the refusal", lambda: (
            dialog(client) if "already in use" in dialog(client) else None), timeout=15)
    except TimeoutError:
        fails.append("no refusal: %s %r" % (jc.stack(client)[-2:], dialog(client)))
    nobody_came(host, "a second HostPlayer", fails)


ROWS = [("host_button", row_host_button), ("host_window", row_host_window), ("host_loaded", row_host_loaded),
        ("direct_connect", row_direct_connect), ("added_server", row_added_server), ("then_named", row_then_named),
        ("name_in_use", row_name_in_use)]


def main():
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    for gc in (host, client):
        os.makedirs(os.path.join(gc.user_dir, "xcom1"), exist_ok=True)
    wrong, only = [], sys.argv[1:]
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name, row in ROWS:
            if only and name not in only:
                continue
            record, fails, t0 = {}, [], time.time()
            try:
                row(host, client, record, fails)
            except Exception as e:  # noqa: BLE001 - one row must not hide the others
                fails.append("%s: %s" % (type(e).__name__, e))
            print("EVIDENCE %s %s" % (name, json.dumps(record)), flush=True)
            print("%s %s (%.1f s)%s" % ("FAIL" if fails else "PASS", name, time.time() - t0,
                                        "".join("\n     " + f for f in fails)), flush=True)
            wrong += [name] * bool(fails)
    finally:
        shutdown_clients(host, client)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"))
    return 2 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
