"""test_room_service_lan.py: rooms of the room service on the local network, found and joined without its room list.

The service is room_service_stub.py on 127.0.0.1. A game on the same network finds a host's room by itself, over the LAN
discovery port, and shows it in the server browser. Direct Connect asks the typed address there for the room.

  private_room   HOST > PRIVATE (UDP) with a password: the service does not list it, the joiner's own search finds it.
                 Direct Connect to 127.0.0.1 over UDP brings the password prompt. A click on the found room brings it
                 too, and with the password the joiner gets in
  public_room    HOST > PUBLIC (UDP) without a password: Direct Connect gets in
  bad_messages   messages on the discovery port that no game sends (not an object, a field of the wrong type, 300 open
                 brackets) end neither the host's game nor the one that searches

Only one game can hold that port, so each lane of the harness has its own (harness.LAN_PORT). A row begins when the port is
free, and goes on when this test's own room answers there.

ONE run; exit 0 only all PASS, else 2."""

import json
import os
import socket
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import LAN_PORT, TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from room_service_stub import RoomServiceStub
from test_join_checks_udp import rows
from test_lost_room import PORT_WAIT_S, lan_answer, wait_lan_port
from test_tcp_host_safety import BAD, ended, ensure
import join_checks as jc
import session

SILENT_SKIP = {2: "checks who gets into a game and when, and here the silent player would be the first who joins"}

TAG = "rooms_lan"
KEYS = iter(range(49671, 49680))   # one lobby key per hosted lobby (in-process only)
PASSWORD = "lan-pw-5513"
JOIN_WAIT_S = 45.0
TRIES = 3                          # another game can take the port in the moment in which this one opens its room


def direct_connect(client, port):
    """Returns (outcome, last stack, the dialog's code and title): "joined", "password" for the prompt, or "dialog"."""
    client.ok({"cmd": "server_list_direct_connect"})
    client.wait_for("direct connect", lambda: session.has_state(client, "DirectConnect"))
    client.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": port, "network": "udp"})
    return watch(client)


def watch(client):
    last, end = [], time.time() + JOIN_WAIT_S
    while time.time() < end:
        last = jc.stack(client)
        if "LobbyMenu" in last or "Profile" in last:
            return "joined", last, None
        dialog = client.cmd({"cmd": "coop_dialog_info"})
        if dialog.get("present") and dialog.get("code") != 15:   # 15: "Connecting..."
            return "dialog", last, [dialog.get("code"), dialog.get("title")]
        if last[-1:] == ["PasswordCheckMenu"]:
            return "password", last, None
        time.sleep(0.05)
    return "timeout", last, None


def lan_room(name, visibility, password, host, stub):
    """Hosts a room that answers on the local network. Returns (its id, its port)."""
    for _ in range(TRIES):
        jc.to_menu(host)
        wait_lan_port()
        room, port = open_room(name, visibility, password, host, stub)
        end = time.time() + 5
        while time.time() < end:
            if lan_answer() == room:
                return room, port
            time.sleep(0.05)
    raise AssertionError("room %s does not answer on port %d, there is %s" % (room, LAN_PORT, lan_answer()))


def open_room(name, visibility, password, host, stub):
    """HOST through the menus. Returns (the room's id, its port)."""
    port = str(next(KEYS))
    player = "%s %s" % (name.replace("_", " "), port)  # one name per room, so the stub tells them apart
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
    host.ok({"cmd": "server_list_host"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": visibility, "server": "TestSrv", "port": port, "player": player,
             "password": password})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
    room = stub.wait_room(player, timeout=30)
    if not room:
        raise AssertionError("no room by %s within 30 s" % player)
    return room, port


def bad_messages(host, client, stub):
    fails, record = [], {}
    jc.to_menu(host, client)
    room, port = lan_room("bad_messages", 1, "", host, stub)
    bad = [text for _, text in BAD] + ['{"type":"OPENXCOM_LAN_DISCOVER","version":"x"}', '{"type":"OPENXCOM_LAN_DISCOVER","version":2,"mod_hash":{}}']
    good = json.dumps({"type": "OPENXCOM_LAN_DISCOVER", "version": 2})
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        asker.settimeout(2)

        def answered():
            try:
                asker.sendto(good.encode(), ("127.0.0.1", LAN_PORT))
                return json.loads(asker.recv(2000)).get("room_id")
            except OSError:
                return None
        host.wait_for("the first answer", lambda: answered() == room or None, timeout=20)
        for text in bad:
            asker.sendto(text.encode(), ("127.0.0.1", LAN_PORT))
        record["answer"] = answered()
    record["host"] = ended(host, 1.0) or "alive"
    if record != {"answer": room, "host": "alive"}:
        fails.append("the host after bad messages: %s" % record)
    # the search: a stranger answers it
    ensure(host)
    jc.to_menu(host)
    stranger, sent = socket.socket(socket.AF_INET, socket.SOCK_DGRAM), []
    stranger.settimeout(20)
    client.wait_for("the port", lambda: free_port(stranger), timeout=PORT_WAIT_S)

    def answer():
        try:
            while True:
                _, asker = stranger.recvfrom(2000)
                for text in [text for _, text in BAD] + ['{"type":"OPENXCOM_LAN_ROOM","version":"x"}', '{"type":"OPENXCOM_LAN_ROOM","version":2,"room_id":"a","udp_port":"x"}']:
                    stranger.sendto(text.encode(), asker)
                sent.append(asker[0])
        except OSError:
            pass
    threading.Thread(target=answer, daemon=True).start()
    try:
        skirmish_client_at_browser(client)
        outcome = direct_connect(client, port)
    except OSError as e:
        outcome = [type(e).__name__]
    record["client"] = ended(client, 1.0) or "alive"
    stranger.close()
    record.update(answers=len(sent), search=outcome)
    if record["client"] != "alive" or not sent or outcome[0] != "dialog":
        fails.append("the search after bad answers: %s" % record)
    jc.evidence("bad_messages", record)
    print("%s bad_messages%s" % ("PASS" if not fails else "FAIL", "" if not fails else ": " + "; ".join(fails)), flush=True)
    return fails


def free_port(sock):
    try:
        sock.bind(("127.0.0.1", LAN_PORT))
        return True
    except OSError:
        return None


def lan_row(name, visibility, password, host, client, stub):
    jc.to_menu(host, client)
    room, port = lan_room(name, visibility, password, host, stub)
    skirmish_client_at_browser(client)
    client.ok({"cmd": "server_list_refresh"})
    asked = len(stub.events("rooms/list"))
    client.wait_for("a list", lambda: len(stub.events("rooms/list")) > asked or client.ok({"cmd": "server_list_refresh"}) and None,
                    timeout=20, interval=0.5)
    # The browser shows what it found when its local search ends, 505 to 530 ms after the refresh. 5 s is about ten times that.
    end = time.time() + 5
    while time.time() < end and not (any(r["id"] == room for r in rows(client)) and stub.events("rooms/list")[-1]["answer"]):
        time.sleep(0.05)
    given = [r["roomId"] for r in stub.events("rooms/list")[-1]["answer"]["rooms"]]
    fails, record = [], {"room": room, "found": [r["id"] for r in rows(client)], "listedByService": given}
    if (visibility == 2) != (room in given) or room not in record["found"]:
        fails.append("the joiner sees %s and the service lists %s" % (record["found"], given))
    n = len(stub.events("joins/create"))
    outcome, last, dialog = direct_connect(client, port)
    record["first"] = [outcome, last, dialog]
    if password:
        if outcome != "password":
            fails.append("Direct Connect does not ask for the password: %s" % record["first"])
        jc.to_menu(client)
        skirmish_client_at_browser(client)
        client.wait_for("the found room", lambda: any(r["id"] == room for r in rows(client)) or None, timeout=20)
        client.ok({"cmd": "server_list_join", "room": room, "player": "ClientPlayer"})
        prompt = watch(client)
        client.ok({"cmd": "password_join", "password": password})
        client.wait_for("the prompt answered", lambda: jc.stack(client)[-1:] != ["PasswordCheckMenu"] or None, timeout=20)
        outcome, last, dialog = watch(client)
        record.update(prompt=prompt, second=[outcome, last, dialog])
    record["calls"] = [[e["status"], sorted(e["answer"])] for e in stub.events("joins/create")[n:]]
    if outcome != "joined":
        fails.append("the joiner did not get in: %s" % [outcome, last, dialog])
    jc.evidence(name, record)
    print("%s %s%s" % ("PASS" if not fails else "FAIL", name, "" if not fails else ": " + "; ".join(fails)), flush=True)
    return fails


def main():
    t0 = time.time()
    hdir = os.path.join(TEST_ROOT, "s%d_%s_stub" % (HARNESS_SLOT, TAG))
    os.makedirs(hdir, exist_ok=True)
    log = os.path.join(hdir, "stub_events.jsonl")
    if os.path.exists(log):
        os.remove(log)
    stub = RoomServiceStub(log_path=log).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    fails = []
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name, visibility, password in (("private_room", 1, PASSWORD), ("public_room", 2, "")):
            try:
                fails += lan_row(name, visibility, password, host, client, stub)
            except Exception as e:  # a row that cannot run fails, and the other still runs
                print("FAIL %s: %s: %s" % (name, type(e).__name__, str(e)[:600]), flush=True)
                fails.append(name)
        fails += bad_messages(host, client, stub)
        ensure(host)
        ensure(client)
    except Exception as e:  # a staging step that could not run is a failure of the whole run
        fails.append("setup: %s" % e)
        print("FAIL setup: %s" % e, flush=True)
    finally:
        fails += jc.shutdown(host, (client,))
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
