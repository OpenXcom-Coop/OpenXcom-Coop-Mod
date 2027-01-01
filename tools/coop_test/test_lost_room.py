"""test_lost_room.py: a host waits for a second player and its matchmaking server loses the room.

Two boots, one for each kind of server: rendezvous_stub.py, then room_service_stub.py, both on 127.0.0.1. In every row
the host waits in the lobby of a PUBLIC (UDP) game with nobody else in it.

  restarted          the server ends the host's connection and drops the room: the host stays in its lobby and opens the
                     room again
  unnoticed          only the host's side of the connection ends: the host opens a new room and closes the old one, which
                     the server would go on listing
  silent             the server was restarted without the host hearing of it: the host finds out and opens the room again
  joined             the second player finds the room that the host opened again, and reaches the lobby
  host_leaves        the host presses DISCONNECT while it tries to get the room back: it reads nothing afterwards, and when
                     the server is there again it opens no room behind the host window
  server_gone        the server stays away for longer than the host waits for it (set to LIMIT_MS here): the host's game
                     does not keep a processor core busy, the host is told that the connection was lost, comes back to
                     the host window with its campaign, no longer answers searches on the local network, and can host again
  service_restarted  the room service lost the room: as in restarted
  service_gone       the room service does not answer any more: as in server_gone
  leaves_reopening   the room service lost the room, and the host presses DISCONNECT in the moment in which the next one
                     is opened: it answers no search on the local network afterwards

Only one game can hold the LAN discovery port (harness.LAN_PORT, each lane has its own), so every row that hosts waits until it
is free. Only the answer of a room of this test counts.

ONE run; exit 0 only all PASS, else 2."""

import json
import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import EXE, LAN_PORT, TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir, process_cpu_seconds
from rendezvous_stub import RendezvousStub
from room_service_stub import RoomServiceStub
from test_udp_host_direct_join import direct_join
import join_checks as jc
import session

TAG = "lost_room"
KEYS = iter(range(49701, 49730))   # one lobby key per hosted lobby (in-process only)
HOSTS = iter(range(1, 100))        # one host player name per lobby, so the stub tells the rooms apart
REOPEN_S = 10.0                    # the server is there again at once
SILENT_SKIP = {2: "checks who gets into a game and when, and here the silent player would be the first who joins"}
SILENT_S = 30.0                    # the host speaks to its server every 15 s
PORT_WAIT_S = 60.0                 # for the end of another test's game that holds the port
LEFT_S = 4.0                       # more than two tries of a host that is still after its room
LIMIT_MS = 4000                    # the host's patience in the rows where the server stays away (60 s for players)
TOLD_S = 25.0                      # LIMIT_MS, and a connection attempt that Windows ends after 2 s
HOLD_MS = 20000                    # the longest that an opened room is held for the row that leaves meanwhile
ANSWER_S = 2.0                     # the time in which a game that answers searches does so
CPU_S = 3.0
BUSY = 0.5                         # of one core, over what the same lobby needs with its server
LOST = "The connection to the matchmaking server was lost"


def verdict(name, fails, record):
    jc.evidence(name, record)
    print("%s %s%s" % ("PASS" if not fails else "FAIL", name, "" if not fails else ": " + "; ".join(fails)), flush=True)
    return ["%s: %s" % (name, f) for f in fails]


def log_has(gc, needle):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return needle in f.read()


def cpu_seconds(gc):
    """The processor time that the game has used so far."""
    return process_cpu_seconds(gc.proc)


def cpu_share(gc):
    """How much of one core the game uses, over CPU_S."""
    t0, c0 = time.time(), cpu_seconds(gc)
    time.sleep(CPU_S)
    return round((cpu_seconds(gc) - c0) / (time.time() - t0), 2)


def lan_answer():
    """The id of the room that a search on the local network finds on this machine, or None. It can be another test's."""
    ask = json.dumps({"type": "OPENXCOM_LAN_DISCOVER", "version": 2}).encode()
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        asker.settimeout(0.5)
        for _ in range(3):
            try:
                asker.sendto(ask, ("127.0.0.1", LAN_PORT))
                answer = json.loads(asker.recv(9000))
            except (OSError, ValueError, RecursionError):
                continue
            if isinstance(answer, dict) and answer.get("type") == "OPENXCOM_LAN_ROOM":
                return answer.get("room_id")
    return None


def own_lan_answer(stub):
    """The same, None for a room that is not one of this stub's."""
    if isinstance(stub, RoomServiceStub):
        own = [(e["answer"] or {}).get("roomId") for e in stub.events("rooms/create")]
    else:
        own = [r["room_id"] for r in stub.rooms()]
    answer = lan_answer()
    return answer if answer in own else None


def wait_lan_port():
    end = time.time() + PORT_WAIT_S
    while True:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            try:
                return s.bind(("0.0.0.0", LAN_PORT))
            except OSError:
                if time.time() > end:
                    raise AssertionError("another program holds UDP port %d" % LAN_PORT)
        time.sleep(0.5)


def press_host(host, stub):
    """HOST in the open host window, for a PUBLIC room. Returns (the room's id, the lobby's port, the host's name)."""
    wait_lan_port()
    player, port = "HostPlayer%d" % next(HOSTS), str(next(KEYS))
    host.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": port, "player": player, "password": ""})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
    room = stub.wait_room(player, timeout=30)
    if not room:
        raise AssertionError("no room by %s within 30 s" % player)
    host.wait_for("the room on the local network", lambda: lan_answer() == room or None, timeout=20)
    return room, port, player


def skirmish_lobby(host, stub):
    jc.to_menu(host)
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
    host.ok({"cmd": "server_list_host"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    return press_host(host, stub)


def campaign_lobby(host, stub):
    jc.to_menu(host)
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("host difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    return press_host(host, stub)


def reopened(host, stub, lose, within_s, ctx):
    """The room is lost by lose(room): the host must open another and stay in its lobby."""
    if not ctx.get("room"):
        ctx["room"], ctx["port"], ctx["player"] = skirmish_lobby(host, stub)
    old, before = ctx["room"], jc.stack(host)
    lose(old)
    t0 = time.time()
    new = ctx["room"] = stub.wait_room(ctx["player"], after=old, timeout=within_s)
    after = round(time.time() - t0, 1)
    found = new and host.wait_for("the new room on the local network", lambda: lan_answer() == new or None, timeout=10)
    now, dialog = jc.stack(host), host.cmd({"cmd": "get_coop"}).get("coopDialog")
    fails = [] if new else ["the host opened no new room within %d s" % within_s]
    if now != before or dialog != -1:
        fails.append("the host left its lobby: %s, co-op dialog %s" % (now, dialog))
    return fails, {"lost": old, "new": new, "afterS": after, "foundOnTheNetwork": bool(found), "stack": now, "dialog": dialog}


def leaves(host, stub):
    room, _, player = campaign_lobby(host, stub)
    stub.down()
    host.wait_for("the first try to get the room back", lambda: log_has(host, "no room: ") or None, timeout=10)
    t0 = time.time()
    host.ok({"cmd": "lobby_disconnect"})
    record = {"room": room, "disconnectS": round(time.time() - t0, 1)}
    stub.up()
    fails, want, end = [], ["GeoscapeState", "HostMenu"], time.time() + LEFT_S
    while time.time() < end and not fails:
        now, dialog = jc.stack(host), host.cmd({"cmd": "get_coop"}).get("coopDialog")
        if now != want or dialog != -1:
            fails.append("after DISCONNECT the host is on %s, co-op dialog %s" % (now, dialog))
        time.sleep(0.05)
    record.update(newRoom=stub.wait_room(player, after=room, timeout=0), lanAnswer=own_lan_answer(stub))
    if record["newRoom"] or record["lanAnswer"]:
        fails.append("the host that left opened the room again: %s" % record)
    return fails, record


def told(host, stub):
    """The server goes away for good while the host waits in a campaign lobby."""
    room, _, _ = campaign_lobby(host, stub)
    host.ok({"cmd": "host_offline_limit", "ms": LIMIT_MS})
    record = {"room": room, "coreWithServer": cpu_share(host)}
    stub.down()
    t0 = time.time()
    record["coreWithout"] = cpu_share(host)
    title = None
    while time.time() - t0 < TOLD_S and not title:
        dialog = host.cmd({"cmd": "coop_dialog_info"})
        title = dialog.get("title") if dialog.get("present") else None
        time.sleep(0.05)
    record.update(title=title, afterS=round(time.time() - t0, 1), stack=jc.stack(host), lanAnswer=own_lan_answer(stub))
    fails = []
    if record["coreWithout"] - record["coreWithServer"] > BUSY:
        fails.append("the host's game keeps %.2f of a core busy, %.2f before" % (record["coreWithout"], record["coreWithServer"]))
    if not title or LOST not in title:
        fails.append("after %.0f s the host is told %r" % (record["afterS"], title))
    if record["lanAnswer"]:
        fails.append("the lost room is still found on the local network")
    host.ok({"cmd": "host_offline_limit", "ms": 0})
    stub.up()
    if title:
        if record["stack"] != ["GeoscapeState", "HostMenu", "CoopState"]:
            fails.append("the host is on %s" % record["stack"])
        host.ok({"cmd": "coop_dialog_back"})
        host.wait_for("the host window", lambda: jc.stack(host) == ["GeoscapeState", "HostMenu"] or None, timeout=10)
        record["again"] = press_host(host, stub)[0]
    return fails, record


def leaves_reopening(host, stub):
    room, _, _ = campaign_lobby(host, stub)
    host.ok({"cmd": "hold_opened_room", "ms": HOLD_MS})
    stub.forget_rooms()
    host.wait_for("the next room", lambda: log_has(host, "the opened room is held") or None, timeout=REOPEN_S)
    host.ok({"cmd": "lobby_disconnect"})
    host.wait_for("the rest of that opening", lambda: log_has(host, "the opened room was held until the cancel") or None,
                  timeout=10)
    answer, end = None, time.time() + ANSWER_S
    while time.time() < end and not answer:
        answer = own_lan_answer(stub)
        time.sleep(0.05)
    record = {"room": room, "lanAnswer": answer, "stack": jc.stack(host)}
    return ["the host that left still answers searches on the local network, with room %s" % answer] if answer else [], record


def boot(names):
    games = [GameClient(n, None, make_user_dir("%s_%s" % (TAG, n))) for n in names]
    for gc in games:
        gc.spawn()
        gc.connect()
    return games


def run(rows):
    fails = []
    for name, fn in rows:
        try:
            fails += verdict(name, *fn())
        except Exception as e:  # a row that cannot run fails, and the next still runs
            print("FAIL %s: %s: %s" % (name, type(e).__name__, str(e)[:600]), flush=True)
            fails.append(name)
    return fails


def matchmaking_server(hdir):
    stub = RendezvousStub(dll_dir=os.path.dirname(EXE), log_path=os.path.join(hdir, "stub.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host, client = boot(("host", "client"))
    ctx = {}

    def lost(how, within_s):
        fails, record = reopened(host, stub, lambda room: stub.drop_host(room, how), within_s, ctx)
        record["old"] = [{k: r[k] for k in ("gone", "closed")} for r in stub.rooms() if r["room_id"] == record["lost"]]
        if how == "unnoticed" and not record["old"][0]["closed"]:
            fails.append("the server still lists the old room")
        return fails, record

    def joined():
        if not ctx.get("room"):
            return ["there is no room"], {}
        e0 = len(stub.events("ERROR"))
        outcome, seen, last, dialog = direct_join(client, ctx["port"])
        errors = [e.get("message") for e in stub.events("ERROR")][e0:]
        fails = [] if outcome == "joined" else ["the second player did not reach the lobby: %s" % [outcome, last, dialog]]
        return fails, {"room": ctx["room"], "outcome": outcome, "dialog": dialog, "stubErrors": errors}
    try:
        return run((("restarted", lambda: lost("closed", REOPEN_S)), ("unnoticed", lambda: lost("unnoticed", REOPEN_S)),
                    ("silent", lambda: lost("silent", SILENT_S)), ("joined", joined),
                    ("host_leaves", lambda: leaves(host, stub)), ("server_gone", lambda: told(host, stub))))
    finally:
        fails = jc.shutdown(host, (client,))
        stub.stop()
        if fails:
            raise AssertionError(fails)


def room_service(hdir):
    stub = RoomServiceStub(log_path=os.path.join(hdir, "rooms.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "rooms.json"))  # before any spawn
    host, = boot(("host",))
    try:
        return run((("service_restarted", lambda: reopened(host, stub, lambda room: stub.forget_rooms(), REOPEN_S, {})),
                    ("service_gone", lambda: told(host, stub)), ("leaves_reopening", lambda: leaves_reopening(host, stub))))
    finally:
        fails = jc.shutdown(host, ())
        stub.stop()
        if fails:
            raise AssertionError(fails)


def main():
    t0, fails = time.time(), []
    hdir = os.path.join(TEST_ROOT, "s%d_%s_stub" % (HARNESS_SLOT, TAG))
    os.makedirs(hdir, exist_ok=True)
    for name in os.listdir(hdir):
        os.remove(os.path.join(hdir, name))
    for part in (matchmaking_server, room_service):
        started = time.time()
        try:
            fails += part(hdir)
        except Exception as e:  # a boot or an end that failed is a failure of the whole run
            fails.append("%s: %s" % (part.__name__, e))
            print("FAIL %s: %s" % (part.__name__, e), flush=True)
        finally:
            os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        print("  %s took %.1f s" % (part.__name__, time.time() - started), flush=True)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
