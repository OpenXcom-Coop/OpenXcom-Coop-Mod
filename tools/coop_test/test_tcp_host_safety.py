"""test_tcp_host_safety.py: what a connection can do to a game before it has joined, and what a leaving player leaves behind.

Two games and plain sockets that play a stranger, a port scanner, a web browser or a hostile host.

  bad_messages     a message that no game sends (not an object, a field of the wrong type, 300 open brackets) drops that
                   connection, and the host's lobby goes on waiting
  not_a_game       a web browser, a port scan and a connection that breaks off: the lobby stays as it is, with the side the
                   host picked
  no_greeting      a stranger who skips the greeting, or whose password was refused, gets no answer and changes nothing
  seat             a silent connection and one that was asked for the password do not keep the next player out. The player who
                   lost the connection while typing the password stays at the prompt and gets in later
  pvp_side         the host plays the aliens. The friend joins with the password: no "has left the server", and the sides
                   stay, also after the friend left and came back
  late_kick        the host answers "Kick this player?" with YES after the player left: neither the next player nor one who
                   came in meanwhile is kicked. A kick of the player it is about still works
  bad_host         a joiner outlives a hostile TCP host that sends the same messages
  bad_udp_message  a host over UDP outlives such a message from its partner
  bad_list         the server browser outlives a matchmaking server that answers with such messages

ONE run; exit 0 only all PASS, else 2."""

import base64
import json
import os
import socket
import struct
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
from harness import TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from test_join_checks_tcp import host_lobby
import join_checks as jc
import session

TAG = "tcp_safety"
PASSWORD = "right-horse-9"
UDP_KEY = "49391"
SILENT_LIMIT_S = 9.0      # the host gives a connection a few seconds to greet it
DLG_LEFT, DLG_ERROR, DLG_KICK, DLG_KICKED, DLG_CONNECTING = 20, 440, 12345, 123456, 15

NESTED = "[" * 300
BAD = [("not_an_object", "[]"), ("type_not_text", '{"type":[1]}'), ("nested", NESTED)]
BAD_FOR_HOST = BAD + [("state_not_text", '{"state":[1]}'), ("pong_time_not_a_number", '{"type":"PONG","ts":"x"}'),
                      ("not_json", "hello"), ("greeting_name_not_text", '{"state":"INIT_SERVER","playername":[1]}')]


class Stranger:
    """A plain socket at the host's game port."""

    def __init__(self, key):
        self.sock = socket.create_connection(("127.0.0.1", int(harness._EPHEMERAL_COOP_PORTS[key])), 5)
        self.buf, self.closed = b"", False
        self.messages = []  # every message that answers() has read, whole

    def send(self, message):
        """A frame of the game's protocol. bytes go out as they are."""
        if isinstance(message, dict):
            message = json.dumps(message)
        raw = message if isinstance(message, bytes) else struct.pack(">I", len(message)) + message.encode()
        try:
            self.sock.sendall(raw)
        except OSError:
            self.closed = True

    def answers(self, seconds, until_closed=False):
        """The `state` (or `type`) of every message that arrives within that time."""
        got, end = [], time.time() + seconds
        while time.time() < end and not self.closed:
            self.sock.settimeout(max(0.01, end - time.time()))
            try:
                chunk = self.sock.recv(65536)
                self.closed = not chunk
                self.buf += chunk
            except socket.timeout:
                pass
            except OSError:
                self.closed = True
            while len(self.buf) >= 4 and len(self.buf) >= 4 + struct.unpack(">I", self.buf[:4])[0]:
                n = struct.unpack(">I", self.buf[:4])[0]
                one = json.loads(self.buf[4:4 + n])
                self.buf = self.buf[4 + n:]
                self.messages.append(one)
                got.append(one.get("state") or one.get("type"))
            if got and not until_closed and got[-1] == "tcp_password":
                break
        return got

    def close(self):
        self.sock.close()


class Answerer:
    """A server that answers every connection with `frames`, or closes it at once while there are none."""

    def __init__(self, frames=()):
        self.frames, self.sent = frames, 0
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(8)
        self.port = self.listener.getsockname()[1]
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                sock, _ = self.listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock, self.frames), daemon=True).start()

    def _serve(self, sock, frames):
        try:
            sock.settimeout(5)
            for frame in frames:
                time.sleep(0.3)      # so that the command that made the connection is answered first
                sock.sendall(struct.pack(">I", len(frame)) + frame.encode())
                self.sent += 1
            time.sleep(3 if frames else 0)
        except OSError:
            pass
        finally:
            sock.close()

    def config(self, path):
        """A matchmaking server list with this server alone."""
        key = base64.b64encode(b"\x05" * 32).decode()
        with open(path, "w", encoding="ascii", newline="\n") as f:
            json.dump({"servers": [{"name": "Garbled", "host": "127.0.0.1", "tcpPort": self.port, "udpPort": self.port,
                                    "serverBoxPublicKey": key, "serverSignPublicKey": key}]}, f)
        return path

    def stop(self):
        self.listener.close()


def alive(gc):
    return gc.proc is not None and gc.proc.poll() is None


def ended(gc, seconds=1.0):
    """The game's exit code if it ends within that time, else None."""
    end = time.time() + seconds
    while alive(gc) and time.time() < end:
        try:
            gc.ok({"cmd": "ping"})
        except OSError:              # its test server is gone: it is ending
            gc.proc.wait(timeout=60)
        time.sleep(0.02)
    return None if alive(gc) else "0x%08X" % (gc.proc.returncode & 0xFFFFFFFF)


def ensure(gc):
    if gc.proc is not None and not alive(gc):   # a dead game was judged where it died
        gc.shutdown(expected_returncodes=(gc.proc.returncode,))
        gc.proc = None
    if gc.proc is None:
        gc.spawn()
        gc.connect()


def coop(gc):
    return gc.cmd({"cmd": "get_coop"})


def seen_dialogs(gc, seconds, until=None, stop=None):
    """The codes of the co-op dialogs a game shows within that time, or until the dialog `until` shows or stop() holds."""
    codes, end, last = [], time.time() + seconds, False
    while not last and until not in codes:
        last = time.time() >= end or bool(stop and stop())   # then one more look, so that nothing falls in between
        code = coop(gc).get("coopDialog")
        if code not in (-1, None) and code not in codes:
            codes.append(code)
        time.sleep(0.02)
    return codes


def lobby_as_before(host, side, seconds=0.6):
    """What is wrong with a lobby that should not have noticed anything."""
    code = ended(host, 0.3)
    if code:
        return ["the host's game ended with %s" % code]
    codes = seen_dialogs(host, seconds)
    now, stack = coop(host), jc.stack(host)
    wrong = []
    if codes:
        wrong.append("dialog %s %r" % (codes, host.cmd({"cmd": "coop_dialog_info"}).get("title")))
    if stack[-1:] != ["LobbyMenu"]:
        wrong.append("the host's screen is %s" % stack[-1:])
    if now.get("onConnect") != 1 or now.get("coopSession") or now.get("gamemode") != side:
        wrong.append("onConnect %s, coopSession %s, game mode %s (was %s)" % (
            now.get("onConnect"), now.get("coopSession"), now.get("gamemode"), side))
    return wrong


def click_row(host, name, button="left"):
    shown = host.wait_for("the row of %s" % name, lambda: [n for n in host.cmd({"cmd": "lobby_state"}).get("players") or []
                                                           if n.strip() == name] or None, timeout=10)
    session.wait_widget_ready(host, "DISCONNECT")
    return host.ok({"cmd": "lobby_row_click", "name": shown[0], "button": button})


def lobby_sides(gc):
    lobby = gc.cmd({"cmd": "lobby_state"})
    return {name.strip(): team for name, team in zip(lobby.get("players") or [], lobby.get("playerTeams") or [])}


def new_lobby(host, password=PASSWORD, alien_host=False):
    """A Custom Battle lobby over TCP. Returns (its key, the game mode)."""
    ensure(host)
    jc.to_menu(host)
    key = host_lobby(host, password)
    host.wait_for("the listener", lambda: coop(host).get("onConnect") == 1 or None, timeout=20)
    if alien_host:
        click_row(host, "HostPlayer")
        host.wait_for("the host's side", lambda: coop(host).get("gamemode") == 3 or None, timeout=10)
    return key, coop(host).get("gamemode")


def join(client, key, password=""):
    """The join of a player who sits in the server browser. With `password` the host asks for one."""
    client.ok({"cmd": "coop_push_connecting"})
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": "ClientPlayer"})
    if password:
        client.wait_for("the password prompt", lambda: jc.stack(client)[-1:] == ["PasswordCheckMenu"] or None, timeout=20)
        client.ok({"cmd": "password_join", "password": password})


def both_in(host, client, timeout=20):
    """Both see the join popup. Closes it."""
    for gc in (client, host):
        gc.wait_for("%s: the join popup" % gc.name, lambda gc=gc: session.has_state(gc, "Profile") or None, timeout=timeout)
        gc.ok({"cmd": "profile_ok"})
    for gc in (client, host):
        gc.wait_for("%s: the lobby" % gc.name, lambda gc=gc: jc.stack(gc)[-1:] == ["LobbyMenu"] or None, timeout=10)
        gc.wait_for("%s: the session" % gc.name, lambda gc=gc: coop(gc).get("coopSession") or None, timeout=10)


def leaves(host, client):
    """The player leaves the lobby; the host closes the message about it. Returns the dialogs the host saw."""
    client.ok({"cmd": "lobby_disconnect"})
    codes = seen_dialogs(host, 10, until=DLG_LEFT)
    if DLG_LEFT in codes:
        host.wait_for("the message", lambda: host.cmd({"cmd": "coop_dialog_info"}).get("backVisible") or None, timeout=5)
        host.ok({"cmd": "coop_dialog_back"})
    return codes


# ------------------------------------------------------------- the rows

def row_bad_messages(host, client, record):
    fails, key = [], None
    for name, payload in BAD_FOR_HOST:
        if key is None or fails:
            key, side = new_lobby(host)
        stranger = Stranger(key)
        stranger.send(payload)
        got = stranger.answers(3, until_closed=True)
        wrong = lobby_as_before(host, side)
        if not wrong and (got or not stranger.closed):
            wrong.append("the connection got %s and stayed %s" % (got, "closed" if stranger.closed else "open"))
        record[name] = wrong or "dropped"
        fails += ["%s: %s" % (name, w) for w in wrong]
        stranger.close()
    if alive(host):
        ensure(client)
        jc.to_menu(client)
        skirmish_client_at_browser(client)
        join(client, key, PASSWORD)
        both_in(host, client)
        record["thenJoined"] = True
    return fails


def row_not_a_game(host, client, record):
    fails = []
    for name, raw in (("web_browser", b"GET / HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n"), ("port_scan", b""),
                      ("breaks_off", struct.pack(">I", 900) + b'{"state":')):
        key, side = new_lobby(host, alien_host=True)
        stranger = Stranger(key)
        if raw:
            stranger.send(raw)
            time.sleep(0.2)
        stranger.close()
        wrong = lobby_as_before(host, side)
        record[name] = wrong or "unnoticed"
        fails += ["%s: %s" % (name, w) for w in wrong]
    return fails


def row_no_greeting(host, client, record):
    messages = [{"state": "COOP_READY_CLIENT"}, {"state": "request_load_progress"}, {"state": "change_team", "gamemode": 4},
                {"state": "kick_player"}, {"type": "PING", "ts": 1}]
    fails = []
    for name, greeting in (("skipped", None),
                           ("wrong_password", {"state": "INIT_SERVER", "playername": "Eve", "tcp_password": "wrong"}),
                           ("name_in_use", {"state": "INIT_SERVER", "playername": "HostPlayer", "tcp_password": PASSWORD})):
        for message in messages:
            key, side = new_lobby(host) if not record or fails else (key, side)
            what = "%s, then %s" % (name, message.get("state") or message.get("type"))
            stranger = Stranger(key)
            expected = []
            if greeting:
                expected = ["tcp_password" if name == "wrong_password" else "lobby_join_refused"]
                stranger.send(greeting)
                first = stranger.answers(3 if name == "wrong_password" else 0.4)
                if first != expected:
                    fails.append("%s: the greeting is answered with %s" % (what, first))
            stranger.send(message)
            got = [m for m in stranger.answers(0.5)]
            stranger.close()
            wrong = lobby_as_before(host, side, 0.3)
            if got:
                wrong.append("the host answers with %s" % got)
            record[what] = wrong or "ignored"
            fails += ["%s: %s" % (what, w) for w in wrong]
    if coop(host).get("clientName") == "Eve":
        fails.append("the host took the name of a player it refused")
    return fails


def row_seat(host, client, record):
    fails, password = [], "seat-horse-7"
    key, side = new_lobby(host, password)
    ensure(client)
    jc.to_menu(client)
    skirmish_client_at_browser(client)
    # a silent one is there while a player joins
    silent, t0 = Stranger(key), time.time()
    time.sleep(0.3)
    client.ok({"cmd": "coop_push_connecting"})
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": "ClientPlayer"})
    outcome, _, last = jc.watch(client, timeout=SILENT_LIMIT_S + 6)
    record["behindASilentOne"] = [outcome, round(time.time() - t0, 1), last]
    if outcome != "password":
        fails.append("behind a silent connection the player gets %s, not the password prompt" % [outcome, last])
        silent.close()
        return fails
    silent.answers(max(1.0, t0 + SILENT_LIMIT_S - time.time()), until_closed=True)
    if not silent.closed:
        fails.append("the silent connection is still open")
    # the player types for a while, and another one wants to join: nobody is kept out, and the typing goes on
    second, t0 = Stranger(key), time.time()
    second.send({"state": "INIT_SERVER", "playername": "Second", "tcp_password": password})
    got = second.answers(SILENT_LIMIT_S + 3)
    record["behindAPrompt"] = [got, round(time.time() - t0, 1)]
    if "COOP_READY_CLIENT_REQUEST_PROFILE" not in got:
        fails.append("behind a player at the password prompt the next one gets %s" % got)
    codes, last = seen_dialogs(client, 1.5), jc.stack(client)
    record["atThePrompt"] = [codes, last]
    if last[-1:] != ["PasswordCheckMenu"] or set(codes) - {DLG_CONNECTING}:
        fails.append("the player who types the password sees %s %s" % (codes, last))
    second.close()
    leave = seen_dialogs(host, 10, until=DLG_LEFT)
    if DLG_LEFT not in leave:
        fails.append("the host is not told that the joined player left: %s" % leave)
        return fails
    host.wait_for("the message", lambda: host.cmd({"cmd": "coop_dialog_info"}).get("backVisible") or None, timeout=5)
    host.ok({"cmd": "coop_dialog_back"})
    host.ok({"cmd": "profile_ok"})
    if last[-1:] == ["PasswordCheckMenu"]:
        client.ok({"cmd": "password_join", "password": password})
        both_in(host, client)
        record["thenJoined"] = True
    return fails


def row_pvp_side(host, client, record):
    password = "alien-horse-3"
    key, side = new_lobby(host, password, alien_host=True)
    ensure(client)
    jc.to_menu(client)
    skirmish_client_at_browser(client)
    fails = []
    for name in ("first_join", "after_leaving"):
        join(client, key, password)
        codes = seen_dialogs(host, 20, stop=lambda: session.has_state(host, "Profile") and session.has_state(client, "Profile"))
        if DLG_LEFT in codes:
            fails.append("%s: the host reads %r" % (name, host.cmd({"cmd": "coop_dialog_info"}).get("title")))
            host.ok({"cmd": "profile_ok"})
            host.ok({"cmd": "coop_dialog_back"})
            client.ok({"cmd": "profile_ok"})
        else:
            both_in(host, client)
        want, end = {"HostPlayer": "Alien", "ClientPlayer": "XCOM"}, time.time() + 5
        teams = [lobby_sides(gc) for gc in (host, client)]
        while teams != [want, want] and time.time() < end:   # the lobby fills its list a moment later
            time.sleep(0.1)
            teams = [lobby_sides(gc) for gc in (host, client)]
        record[name] = {"dialogs": codes, "gamemode": [coop(host).get("gamemode"), coop(client).get("gamemode")], "teams": teams}
        if record[name]["gamemode"] != [side, side] or teams != [want, want]:
            fails.append("%s: the sides are %s" % (name, record[name]))
        if name == "first_join":
            codes = leaves(host, client)
            record["leaves"] = [codes, coop(host).get("gamemode")]
            if codes != [DLG_LEFT] or coop(host).get("gamemode") != side:
                fails.append("the friend leaves: dialogs %s, game mode %s" % (codes, coop(host).get("gamemode")))
            client.wait_for("the browser again", lambda: jc.stack(client)[-1:] == ["ServerList"] or None, timeout=10)
    return fails


def row_late_kick(host, client, record):
    ensure(client)
    fails = []
    for name in ("next_player", "came_in_meanwhile", "still_there"):
        key, _ = new_lobby(host, password="")
        jc.to_menu(client)
        skirmish_client_at_browser(client)
        join(client, key)
        both_in(host, client)
        click_row(host, "ClientPlayer", "right")
        host.wait_for("the kick question", lambda: coop(host).get("coopDialog") == DLG_KICK or None, timeout=5)
        if name != "still_there":
            leaves(host, client)
            client.wait_for("the browser again", lambda: jc.stack(client)[-1:] == ["ServerList"] or None, timeout=10)
        if name == "came_in_meanwhile":
            join(client, key)
            for gc in (client, host):
                gc.wait_for("%s: the join popup" % gc.name, lambda gc=gc: session.has_state(gc, "Profile") or None, timeout=20)
                gc.ok({"cmd": "profile_ok"})
        question = jc.stack(host)[-1:] == ["CoopState"] and coop(host).get("coopDialog") == DLG_KICK
        if question:
            host.ok({"cmd": "coop_dialog_yes"})
        if name == "next_player":
            join(client, key)
        codes = seen_dialogs(client, 3, until=DLG_KICKED)
        record[name] = {"question": question, "client": codes, "stack": jc.stack(client)[-2:]}
        if (DLG_KICKED in codes) != (name == "still_there"):
            fails.append("%s: the player %s kicked (%s)" % (name, "is" if DLG_KICKED in codes else "is not", record[name]))
        if name != "still_there" and not coop(client).get("coopSession"):
            fails.append("%s: the player is not in the lobby: %s" % (name, record[name]))
    return fails


def row_bad_host(host, client, record):
    fails = []
    for name, payload in BAD:
        ensure(client)
        jc.to_menu(client)
        skirmish_client_at_browser(client)
        server = Answerer([payload])
        client.ok({"cmd": "coop_push_connecting"})
        client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": str(server.port), "player": "ClientPlayer"})
        code = ended(client, 2.0)
        title = None if code else client.cmd({"cmd": "coop_dialog_info"}).get("title")
        record[name] = code or title
        if code:
            fails.append("%s: the joiner's game ended with %s" % (name, code))
        elif not title or "Connection closed" not in title or not server.sent:
            fails.append("%s: the joiner reads %r" % (name, title))
        server.stop()
    return fails


def row_bad_udp_message(host, client, record):
    ensure(host)
    ensure(client)
    jc.to_menu(host, client)
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host.ok({"cmd": "host_udp", "port": UDP_KEY, "player": "HostPlayer", "password": "lan", "campaign": False})
    client.ok({"cmd": "join_udp", "ip": "127.0.0.1", "port": UDP_KEY, "localport": "49392", "player": "ClientPlayer",
               "password": "lan", "campaign": False})
    host.wait_for("the UDP session", lambda: (coop(host).get("coopSession") and coop(client).get("coopSession")) or None, timeout=40)
    client.ok({"cmd": "send_peer_text", "text": '[{"type":"PING"}]'})
    codes = {"host": ended(host, 2.0), "client": ended(client)}
    record.update({who: code or "alive" for who, code in codes.items()})
    return ["the %s's game ended with %s" % (who, code) for who, code in codes.items() if code]


def row_bad_list(server, client, record):
    ensure(client)
    jc.to_menu(client)
    server.frames, code, end = [payload for _, payload in BAD], None, time.time() + 40
    try:
        skirmish_client_at_browser(client)      # the browser asks for the list by itself
    except OSError:
        code = ended(client)
    while not code and server.sent < len(BAD) and time.time() < end:
        code = ended(client, 0.5)
    code = code or ended(client, 1.0)
    server.frames = ()
    record.update(client=code or "alive", answers=server.sent)
    if code:
        return ["the game ended with %s after %d answers" % (code, server.sent)]
    return [] if server.sent >= len(BAD) else ["the browser took only %d answers" % server.sent]


def main():
    t0 = time.time()
    hdir = os.path.join(TEST_ROOT, "s%d_%s_list" % (HARNESS_SLOT, TAG))
    os.makedirs(hdir, exist_ok=True)
    server = Answerer()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = server.config(os.path.join(hdir, "list.json"))  # before any spawn
    host = GameClient("host", None, make_user_dir(TAG + "_host"))
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    rows = [("bad_messages", row_bad_messages, host), ("not_a_game", row_not_a_game, host),
            ("no_greeting", row_no_greeting, host), ("seat", row_seat, host), ("pvp_side", row_pvp_side, host),
            ("late_kick", row_late_kick, host), ("bad_host", row_bad_host, host),
            ("bad_udp_message", row_bad_udp_message, host), ("bad_list", row_bad_list, server)]
    only = sys.argv[1:]
    fails = []
    try:
        for name, row, first in rows:
            if only and name not in only:
                continue
            record, began = {}, time.time()
            try:
                wrong = row(first, client, record)
            except Exception as e:  # a row that cannot run fails, and the others still run
                wrong = ["%s: %s" % (type(e).__name__, str(e)[:600])]
            jc.evidence(name, dict(record, seconds=round(time.time() - began, 1)))
            print("%s %s%s" % ("PASS" if not wrong else "FAIL", name, "".join("\n     " + w for w in wrong)), flush=True)
            fails += wrong
    finally:
        for gc in (host, client):   # a game that died was judged in its row
            if gc.proc is not None and not alive(gc):
                gc.shutdown(expected_returncodes=(gc.proc.returncode,))
                gc.proc = None
        fails += jc.shutdown(host, (client,))
        server.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
