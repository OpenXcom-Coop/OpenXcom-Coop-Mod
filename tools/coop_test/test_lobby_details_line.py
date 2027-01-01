"""test_lobby_details_line.py: the lobby's line about a player (funds, bases, crafts) is right for every player, and the
same on both machines (issue #490).

The mouse goes over each row, and the DETAILS line is compared with what that player really owns.

  custom_battle     every player has a world of its own: the numbers of each come from that player's game
  shared, separate  the CO-OP lobby over a running campaign. Shared: both rows show the one treasury and all bases. Separate:
                    each row shows that player's own funds, bases and crafts. Then the host spends money: both machines
                    follow
  new_separate      the lobby before START: the same lines on both machines, and the first base belongs to the host

Exit 0 only when every row passes, 2 when a row fails."""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import shared_fixture  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from repro_atom_kneel import skirmish_client_at_browser  # noqa: E402
import join_checks as jc  # noqa: E402
from test_join_checks_tcp import host_lobby  # noqa: E402

SILENT_NO_COMPARE = "sets the money on the host alone"

ROW_Y, ROW_H = 46, 8     # the first row of the list and the height of one, in the 320x200 picture
LINE = re.compile(r"Funds: (-?\d+) Bases: (\d+) Crafts: (\d+)")


def shown(gc):
    """{player: (funds, bases, crafts) or the text} from the DETAILS line, with the mouse over each row."""
    lines = {}
    for row, player in enumerate(gc.cmd({"cmd": "lobby_state"}).get("players") or []):
        gc.cmd({"cmd": "inject_input", "kind": "motion", "x": 320, "y": 60})
        gc.cmd({"cmd": "inject_input", "kind": "motion", "x": 320, "y": (ROW_Y + ROW_H * row) * 2})
        text = ""
        end = time.time() + 1.5
        while time.time() < end and not LINE.search(text):
            text = str(gc.cmd({"cmd": "lobby_state"}).get("detailsText"))
            time.sleep(0.02)
        found = LINE.search(text)
        lines[player.strip()] = tuple(int(n) for n in found.groups()) if found else text
    return lines


def judge(what, machines, want, record, fails, timeout=6):
    """Every machine shows `want` ({player: (funds, bases, crafts)}, None = any number)."""
    def right(got):
        return set(got) == set(want) and all(isinstance(got[p], tuple) and all(w is None or w == g for w, g in zip(want[p], got[p]))
                                             for p in want)
    end = time.time() + timeout
    while True:
        got = {gc.name: shown(gc) for gc in machines}
        if all(right(lines) for lines in got.values()) and got[machines[0].name] == got[machines[1].name]:
            break
        if time.time() > end:
            fails.append("%s: shown %s, right is %s" % (what, got, want))
            break
        time.sleep(0.3)
    record[what] = got


def worlds(gc):
    """What the campaign's world on this machine holds: {owner: [bases, crafts]} and all of it under None."""
    owned = {None: [0, 0]}
    for base in gc.ok({"cmd": "geo_state"})["bases"]:
        for owner in (None, base.get("ownerPlayerName")):
            count = owned.setdefault(owner, [0, 0])
            count[0] += 1
            count[1] += len(base.get("crafts") or [])
    return owned


def custom_battle(record, fails):
    host = GameClient("host", None, make_user_dir("details_cb_host"))
    client = GameClient("client", None, make_user_dir("details_cb_client"))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        key = host_lobby(host, "")
        jc.to_menu(client)
        skirmish_client_at_browser(client)
        client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": "ClientPlayer"})
        for gc in (host, client):
            gc.wait_for("the join window", lambda gc=gc: session.has_state(gc, "Profile") or None, timeout=20)
            gc.ok({"cmd": "profile_ok"})
        judge("lobby", (host, client), {"HostPlayer": (None, 1, 1), "ClientPlayer": (None, 1, 1)}, record, fails)
    finally:
        shutdown_clients(host, client)


def coop_lobby(gc):
    gc.ok({"cmd": "open_coop_menu"})
    gc.wait_for("the lobby", lambda: gc.cmd({"cmd": "lobby_state"}).get("lobbyOpen") or None, timeout=20)


def running(kind, record, fails):
    js = shared_fixture.bring_up("details_" + kind, (None, None, 47971), campaign_mode="shared" if kind == "shared" else "coop")
    host, client = js.host, js.client
    try:
        def want():
            owned = worlds(host)
            funds = {gc.name: gc.ok({"cmd": "geo_state"})["funds"] for gc in (host, client)}
            record["funds"] = funds
            owner = (lambda player: None) if kind == "shared" else (lambda player: player)
            return {"HostPlayer": (funds["host"],) + tuple(owned[owner("HostPlayer")]),
                    "ClientPlayer": (funds["client"],) + tuple(owned[owner("ClientPlayer")])}

        for gc in (host, client):
            coop_lobby(gc)
        judge("start", (host, client), want(), record, fails)
        before = record["funds"]["host"]
        host.ok({"cmd": "set_funds", "value": before - 123000})
        right = want()
        if kind == "shared":  # one treasury, also before the client's own copy of it has caught up
            right["ClientPlayer"] = right["HostPlayer"]
        if right["HostPlayer"][0] != before - 123000:
            fails.append("the host's funds are %s, not %s" % (right["HostPlayer"][0], before - 123000))
        judge("after spending", (host, client), right, record, fails)
    finally:
        js.shutdown()


def new_separate(record, fails):
    host = GameClient("host", None, make_user_dir("details_new_host"))
    client = GameClient("client", None, make_user_dir("details_new_client"))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        host.ok({"cmd": "open_new_game", "mode": "coop"})
        host.wait_for("the difficulty window", lambda: session.has_state(host, "NewGameState"))
        host.ok({"cmd": "newgame_ok"})
        host.wait_for("the host window", lambda: session.has_state(host, "HostMenu"), timeout=60)
        host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": "47972", "player": "HostPlayer", "campaign": True})
        host.wait_for("the lobby", lambda: session.has_state(host, "LobbyMenu"))
        client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": "47972", "player": "ClientPlayer", "campaign": True})
        for gc in (host, client):
            gc.wait_for("the join window", lambda gc=gc: session.has_state(gc, "Profile") or None, timeout=20)
            gc.ok({"cmd": "profile_ok"})
        judge("lobby", (host, client), {"HostPlayer": (None, 1, None), "ClientPlayer": (None, 0, 0)}, record, fails)
    finally:
        shutdown_clients(host, client)


ROWS = [("custom_battle", custom_battle), ("shared", lambda r, f: running("shared", r, f)),
        ("separate", lambda r, f: running("separate", r, f)), ("new_separate", new_separate)]


def main():
    wrong, only = [], sys.argv[1:]
    for name, row in ROWS:
        if only and name not in only:
            continue
        record, fails, t0 = {}, [], time.time()
        try:
            row(record, fails)
        except Exception as e:  # noqa: BLE001 - one row must not hide the others
            fails.append("%s: %s" % (type(e).__name__, e))
        print("EVIDENCE %s %s" % (name, json.dumps(record)), flush=True)
        print("%s %s (%.1f s)%s" % ("FAIL" if fails else "PASS", name, time.time() - t0, "".join("\n     " + f for f in fails)),
              flush=True)
        wrong += [name] * bool(fails)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"))
    return 2 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
