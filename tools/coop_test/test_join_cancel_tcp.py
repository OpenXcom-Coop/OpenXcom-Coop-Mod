"""test_join_cancel_tcp.py: a TCP join that the player cancels is over, and a password goes only to the host it was typed for.

One player with the server browser open, who joins through Direct Connect. The hosts it dials are a second game, plain
sockets and ports where nothing listens. hold_join_connect stands for an address that does not answer.

  cancelled_then_host  JOIN to an address that does not answer, CANCEL, then START HOST: the late failure of the join leaves
                       the lobby alone, and the next player gets in
  cancelled_then_join  the same, then JOIN to a real host: the game does not freeze, and the player gets in
  late_connection      an address that answers after CANCEL gets no greeting, and the player stays in the server browser
  next_failure         the join after a cancelled one fails: the player reads why
  cancel_prompt        CANCEL at the password prompt goes back to Direct Connect and frees the seat at the host
  host_gone            the host closes the game while the player types the password: the prompt stays, and JOIN then says that
                       the host cannot be reached
  own_password         a greeting carries neither the password of the player's own last room nor one typed for another host

ONE run; exit 0 only all PASS, else 2."""

import json
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from test_join_checks_tcp import host_lobby
from test_tcp_host_safety import DLG_CONNECTING, Stranger, both_in, coop, lobby_as_before, seen_dialogs
import join_checks as jc
import session

SILENT_SKIP = "tests how one player joins the host's lobby"

TAG = "join_cancel"
DLG_CANNOT_CONNECT = 16
REFUSAL_S = 4.0          # Windows tries a closed port again for about two seconds before it says so
SEATED = "COOP_READY_CLIENT_REQUEST_PROFILE"   # the host's answer to a player it lets in


class Listener:
    """Accepts connections, never answers, and keeps every greeting it gets."""

    def __init__(self):
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port, self.taken, self.greetings = str(self.sock.getsockname()[1]), 0, []
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.taken += 1
            threading.Thread(target=self._read, args=(conn,), daemon=True).start()

    def _read(self, conn):
        buf = b""
        try:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    return
                buf += chunk
                while len(buf) >= 4 and len(buf) >= 4 + struct.unpack(">I", buf[:4])[0]:
                    n = struct.unpack(">I", buf[:4])[0]
                    one, buf = json.loads(buf[4:4 + n]), buf[4 + n:]
                    if one.get("state") == "INIT_SERVER":
                        self.greetings.append(one)
        except OSError:
            pass
        finally:
            conn.close()

    def stop(self):
        self.sock.close()


def closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return str(s.getsockname()[1])


def at_browser(client):
    jc.to_menu(client)
    skirmish_client_at_browser(client)


def join(client, port):
    """Direct Connect over TCP, from the server browser or from Direct Connect itself. Returns when JOIN was pressed."""
    if jc.stack(client)[-1:] != ["DirectConnect"]:
        client.ok({"cmd": "server_list_direct_connect"})
        client.wait_for("direct connect", lambda: jc.stack(client)[-1:] == ["DirectConnect"] or None, timeout=10)
    pressed = time.time()
    client.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": port, "network": "tcp", "player": "ClientPlayer"})
    return pressed


def cancel(client, what, window="CoopState"):
    client.wait_for(what, lambda: jc.stack(client)[-1:] == [window] or None, timeout=20)
    session.click_widget_ready(client, "cancel")
    client.wait_for("%s closed" % what, lambda: window not in jc.stack(client) or None, timeout=5)


def cancelled_join(client, port, hold_ms):
    """JOIN, then CANCEL on "Connecting..." while the connect call still runs. Returns when that call starts for real."""
    client.ok({"cmd": "hold_join_connect", "ms": hold_ms})
    ends = join(client, port) + hold_ms / 1000.0
    cancel(client, "Connecting...")
    return ends


def in_time(ends, what):
    if time.time() > ends:
        raise AssertionError("the machine is too slow: %s only after the first join had ended" % what)


# ------------------------------------------------------------- the rows

def row_cancelled_then_host(host, client, record):
    at_browser(client)
    ends = cancelled_join(client, closed_port(), 4000)
    session.click_widget_ready(client, "cancel")      # out of Direct Connect
    client.wait_for("the browser", lambda: jc.stack(client)[-1:] == ["ServerList"] or None, timeout=5)
    client.ok({"cmd": "server_list_host"})
    client.wait_for("the host window", lambda: jc.stack(client)[-1:] == ["HostMenu"] or None, timeout=5)
    key = "49401"
    client.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": key, "player": "HostPlayer",
               "password": ""})
    client.wait_for("the lobby", lambda: (jc.stack(client)[-1:] == ["LobbyMenu"] and coop(client).get("onConnect") == 1)
                    or None, timeout=20)
    in_time(ends, "the lobby opened")
    side = coop(client).get("gamemode")
    wrong = lobby_as_before(client, side, ends + REFUSAL_S - time.time())
    record["lobby"] = wrong or "untouched"
    if wrong:
        return wrong
    friend = Stranger(key)
    friend.send({"state": "INIT_SERVER", "playername": "Friend", "tcp_password": ""})
    got = friend.answers(3)
    friend.close()
    record["friend"] = got
    return [] if SEATED in got else ["the next player gets %s" % got]


def row_cancelled_then_join(host, client, record):
    fails, key = [], host_lobby_open(host, "")
    at_browser(client)
    ends = cancelled_join(client, closed_port(), 4000)
    pressed = join(client, key)
    slowest = time.time() - pressed       # JOIN itself, then every answer until the player is in
    while time.time() < ends + REFUSAL_S and not session.has_state(client, "Profile"):
        t0 = time.time()
        client.ok({"cmd": "ping"})
        slowest = max(slowest, time.time() - t0)
        time.sleep(0.02)
    record["joinTook"], record["longestStop"] = round(time.time() - pressed, 2), round(slowest, 2)
    if slowest > 1.0:
        fails.append("the game stood still for %.1f s" % slowest)
    if not session.has_state(client, "Profile"):
        return fails + ["the player does not get in: %s" % jc.stack(client)]
    both_in(host, client)
    time.sleep(max(0.0, ends + REFUSAL_S - time.time()))
    record["after"] = [jc.stack(client)[-1:], coop(client).get("coopDialog"), coop(client).get("onConnect")]
    if record["after"] != [["LobbyMenu"], -1, 1]:
        fails.append("after the first join had ended the player is at %s" % record["after"])
    return fails


def row_late_connection(host, client, record):
    at_browser(client)
    listener = Listener()
    ends = cancelled_join(client, listener.port, 2500)
    in_time(ends, "CANCEL was pressed")
    time.sleep(max(0.0, ends + 1.0 - time.time()))
    record.update(connections=listener.taken, greetings=len(listener.greetings), stack=jc.stack(client)[-1:],
                  onConnect=coop(client).get("onConnect"))
    listener.stop()
    fails = []
    if listener.greetings:
        fails.append("the host of the cancelled join got a greeting")
    if record["onConnect"] != -1 or record["stack"] != ["DirectConnect"]:
        fails.append("the cancelled join left the player at %s, onConnect %s" % (record["stack"], record["onConnect"]))
    return fails


def row_next_failure(host, client, record):
    at_browser(client)
    listener = Listener()
    join(client, listener.port)
    client.wait_for("the connection", lambda: listener.greetings or None, timeout=10)
    cancel(client, "Connecting...")
    codes = []
    for _ in range(2):
        join(client, closed_port())
        codes.append([c for c in seen_dialogs(client, 10, until=DLG_CANNOT_CONNECT,
                                              stop=lambda: jc.stack(client)[-1:] == ["DirectConnect"]) if c != DLG_CONNECTING])
        if DLG_CANNOT_CONNECT in codes[-1]:
            title = client.cmd({"cmd": "coop_dialog_info"}).get("title") or ""
            record["title"] = title
            session.click_widget_ready(client, "ok")
            client.wait_for("the message closed", lambda: "CoopState" not in jc.stack(client) or None, timeout=5)
    listener.stop()
    record["messages"] = codes
    return [] if codes == [[DLG_CANNOT_CONNECT]] * 2 else ["the two failed joins show the dialogs %s" % codes]


def host_lobby_open(host, password):
    jc.to_menu(host)
    key = host_lobby(host, password)
    host.wait_for("the listener", lambda: coop(host).get("onConnect") == 1 or None, timeout=20)
    return key


def row_cancel_prompt(host, client, record):
    password, fails = "prompt-horse-5", []
    key = host_lobby_open(host, password)
    at_browser(client)
    join(client, key)
    cancel(client, "the password prompt", "PasswordCheckMenu")
    seen, end = [], time.time() + 1.5
    while time.time() < end:
        for name in jc.stack(client)[-1:]:
            if name not in seen:
                seen.append(name)
        time.sleep(0.02)
    record.update(seen=seen, onConnect=coop(client).get("onConnect"))
    if seen[-1:] != ["DirectConnect"] or "LobbyMenu" in seen or record["onConnect"] != -1:
        fails.append("after CANCEL the player sees %s, onConnect %s" % (seen, record["onConnect"]))
    second, t0 = Stranger(key), time.time()
    second.send({"state": "INIT_SERVER", "playername": "Second", "tcp_password": password})
    got = second.answers(3)
    second.close()
    record["second"] = [got, round(time.time() - t0, 2)]
    if SEATED not in got:
        fails.append("the next player gets %s" % got)
    return fails


def row_host_gone(host, client, record):
    password, fails = "gone-horse-8", []
    key = host_lobby_open(host, password)
    at_browser(client)
    join(client, key)
    client.wait_for("the password prompt", lambda: jc.stack(client)[-1:] == ["PasswordCheckMenu"] or None, timeout=20)
    jc.to_menu(host)
    codes, last = [c for c in seen_dialogs(client, 1.5) if c != DLG_CONNECTING], jc.stack(client)[-1:]
    record["hostGone"] = [codes, last]
    if codes or last != ["PasswordCheckMenu"]:
        fails.append("when the host leaves the player sees %s %s" % (codes, last))
        return fails
    client.ok({"cmd": "password_join", "password": password})
    codes = seen_dialogs(client, 10, until=DLG_CANNOT_CONNECT)
    record["title"] = client.cmd({"cmd": "coop_dialog_info"}).get("title")
    session.click_widget_ready(client, "ok")
    client.wait_for("the message closed", lambda: "CoopState" not in jc.stack(client) or None, timeout=5)
    record["after"] = jc.stack(client)[-1:]
    if DLG_CANNOT_CONNECT not in codes or "Cannot connect to the host." not in (record["title"] or ""):
        fails.append("JOIN after that: dialogs %s, %r" % (codes, record["title"]))
    if "PasswordCheckMenu" in jc.stack(client):
        fails.append("the prompt is still there under the message")
    return fails


def row_own_password(host, client, record):
    fails, own, theirs = [], "my-own-room-1", "their-room-2"
    listener = Listener()

    def greeting(after):
        n = len(listener.greetings)
        join(client, listener.port)
        client.wait_for("the greeting", lambda: len(listener.greetings) > n or None, timeout=10)
        sent = listener.greetings[-1].get("tcp_password")
        cancel(client, "Connecting...")
        record[after] = sent
        if sent:
            fails.append("%s the next host gets the password %r" % (after, sent))

    # the player hosts, leaves the lobby and joins somebody else
    host_lobby_open(client, own)
    client.ok({"cmd": "lobby_disconnect"})
    client.wait_for("out of the lobby", lambda: "LobbyMenu" not in jc.stack(client) or None, timeout=10)
    at_browser(client)
    greeting("after hosting")
    # the player joins a host with a password, leaves and joins somebody else
    key = host_lobby_open(host, theirs)
    join(client, key)
    client.wait_for("the password prompt", lambda: jc.stack(client)[-1:] == ["PasswordCheckMenu"] or None, timeout=20)
    client.ok({"cmd": "password_join", "password": theirs})
    both_in(host, client)
    client.ok({"cmd": "lobby_disconnect"})
    client.wait_for("out of the lobby", lambda: jc.stack(client)[-1:] in (["ServerList"], ["DirectConnect"]) or None, timeout=10)
    greeting("after joining")
    listener.stop()
    return fails


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    rows = [("cancelled_then_host", row_cancelled_then_host), ("cancelled_then_join", row_cancelled_then_join),
            ("late_connection", row_late_connection), ("next_failure", row_next_failure),
            ("cancel_prompt", row_cancel_prompt), ("host_gone", row_host_gone), ("own_password", row_own_password)]
    only = sys.argv[1:]
    fails = []
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name, row in rows:
            if only and name not in only:
                continue
            record, began = {}, time.time()
            try:
                wrong = row(host, client, record)
            except Exception as e:  # a row that cannot run fails, and the others still run
                wrong = ["%s: %s" % (type(e).__name__, str(e)[:600])]
            jc.evidence(name, dict(record, seconds=round(time.time() - began, 1)))
            print("%s %s%s" % ("PASS" if not wrong else "FAIL", name, "".join("\n     " + w for w in wrong)), flush=True)
            fails += wrong
    finally:
        fails += jc.shutdown(host, (client,))
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
