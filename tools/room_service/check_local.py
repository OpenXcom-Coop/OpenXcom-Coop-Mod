"""Local check of the room service and its relay (src/): runs them under `wrangler dev`.

Nothing leaves this machine. Each group of rows gets its own service, started with `npx --offline wrangler@4.173.1 dev`
(from the npm cache; --offline makes npx fail rather than download) on 127.0.0.1 with storage in a temporary folder, and
short times given with `--var`. The groups run at the same time. Prints one PASS or FAIL line per row.

    py -3 tools/room_service/check_local.py

With --stub the rows about rooms and joins run against tools/coop_test/room_service_stub.py instead, which stands in for
the service in the game's tests. That takes a few seconds and needs no npx.

Exit status 0 when every row passes, 1 otherwise.
"""
import base64
import hashlib
import http.client
import http.server
import json
import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time

SERVICE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(SERVICE_DIR), "coop_test"))
import sealed_calls  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402

WRANGLER = "wrangler@4.173.1"
VERSION, MODS = "2.0.302.0", "mods-hash-1"
SALT, PROOF = "c2FsdHNhbHRzYWx0", "cHJvb2Y="
HOST_KEY = base64.b64encode(b"H" * 32).decode()
JOINER_KEY = base64.b64encode(b"J" * 32).decode()
HOST_ADDRESS, JOINER_ADDRESS = "203.0.113.7", "198.51.100.9"
OFFER = "a=candidate:1 1 UDP 1 %s 40000 typ host\r\n" % JOINER_ADDRESS
ANSWER = "a=candidate:1 1 UDP 1 %s 50000 typ srflx\r\n" % HOST_ADDRESS
HERE, GONE = '{"partner":true}', '{"partner":false}'  # what the relay says about the other player
ALIVE_S = 1.5
HOLD_S = 1.0
ALONE_S = 1.5
TICKET_S = 4.0
JOIN_LIFE_S = 4.0


class Fail(Exception):
    pass


def until(done, what):
    deadline = time.time() + 5
    while not done():
        expect(time.time() < deadline, what)
        time.sleep(0.1)


def expect(cond, what):
    if not cond:
        raise Fail(what)


def expect_eq(got, want, what):
    if got != want:
        raise Fail("%s: got %r, want %r" % (what, got, want))


_ports, _ports_lock = set(), threading.Lock()


def free_port():
    """A free port that no other group of this run was given: each is opened only a moment later."""
    with _ports_lock:
        while True:
            with socket.socket() as s:
                s.bind(("127.0.0.1", 0))
                port = s.getsockname()[1]
            if port not in _ports:
                _ports.add(port)
                return port


# ---------------------------------------------------------------- a player's WebSocket

class Closed(Fail):
    def __init__(self, code, reason):
        super().__init__("the relay closed the socket: %s %s" % (code, reason))
        self.code, self.reason = code, reason


class Player:
    """One WebSocket to the relay. A refused one has `refusal` (status, answer) instead of a connection."""

    def __init__(self, service, ticket, headers=None):
        self.sock = socket.create_connection(("127.0.0.1", service.port), timeout=30)
        self.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.data, self.refusal = b"", None
        key = base64.b64encode(os.urandom(16)).decode()
        fields = {"Host": "127.0.0.1:%d" % service.port, "Upgrade": "websocket", "Connection": "Upgrade",
                  "Sec-WebSocket-Key": key, "Sec-WebSocket-Version": "13", "CF-Connecting-IP": service.next_ip()}
        if ticket is not None:
            fields["Authorization"] = "Bearer " + ticket
        fields.update(headers or {})
        lines = ["GET /v1/relay HTTP/1.1"] + ["%s: %s" % f for f in fields.items() if f[1] is not None]
        self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        while b"\r\n\r\n" not in self.data:
            self._more()
        head, self.data = self.data.split(b"\r\n\r\n", 1)
        lines = head.decode().split("\r\n")
        answer = {k.lower(): v.strip() for k, v in (line.split(":", 1) for line in lines[1:])}
        status = int(lines[0].split()[1])
        if status != 101:
            self.refusal = (status, json.loads(self._take(int(answer["content-length"]))))
            self.sock.close()
            return
        want = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        expect_eq(answer["sec-websocket-accept"], want, "Sec-WebSocket-Accept")

    def _more(self):
        got = self.sock.recv(1 << 20)
        if not got:
            raise Closed(None, "without a close message")
        self.data += got

    def _take(self, size):
        while len(self.data) < size:
            self._more()
        out, self.data = self.data[:size], self.data[size:]
        return out

    def _frame(self, opcode, body):
        size, mask = len(body), os.urandom(4)
        head = bytes([0x80 | opcode]) + (bytes([0x80 | size]) if size < 126 else
                                         bytes([0xFE]) + size.to_bytes(2, "big") if size < 65536 else
                                         bytes([0xFF]) + size.to_bytes(8, "big"))
        pad = (mask * (size // 4 + 1))[:size]
        masked = (int.from_bytes(body, "big") ^ int.from_bytes(pad, "big")).to_bytes(size, "big")
        self.sock.sendall(head + mask + masked)

    def send(self, message):
        self._frame(1, message.encode()) if isinstance(message, str) else self._frame(2, message)

    def get(self, timeout=10):
        """The next message: text as str, binary as bytes. Raises Closed when the relay closes the socket."""
        self.sock.settimeout(timeout)
        first, second = self._take(2)
        expect(first & 0x80 and not second & 0x80, "a split or masked frame from the relay")
        size = second & 0x7F
        if size >= 126:
            size = int.from_bytes(self._take(2 if size == 126 else 8), "big")
        body, opcode = self._take(size), first & 0x0F
        if opcode == 8:
            self._frame(8, body[:2])
            self.sock.close()
            raise Closed(int.from_bytes(body[:2], "big") if body else None, body[2:].decode())
        return body.decode() if opcode == 1 else body

    def closed_with(self, code, reason, what):
        try:
            got = self.get()
        except Closed as closed:
            return expect_eq((closed.code, closed.reason), (code, reason), what)
        raise Fail("%s: got %r, want it closed" % (what, got))

    def nothing(self, what, seconds=0.5):
        try:
            got = self.get(seconds)
        except socket.timeout:
            return
        raise Fail("%s: got %r" % (what, got))

    def close(self):
        self._frame(8, (1000).to_bytes(2, "big"))
        self.sock.close()


# ---------------------------------------------------------------- mock Discord

class MockDiscord:
    """Keeps the messages posted to its webhook, and can be told to refuse them."""

    def __init__(self):
        self.posts, self.refuse = [], False
        mock = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
                if not mock.refuse:
                    mock.posts.append(body)
                self.send_response(500 if mock.refuse else 204)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/webhook" % self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()


# ---------------------------------------------------------------- wrangler dev

class Service:
    """The room service under `wrangler dev`. Every answer it gives is kept in `answers`. With `key`, its public key, the
    calls are sealed."""

    def __init__(self, work_dir, label, **variables):
        self.dir, self.label, self.answers, self._ip, self._starts, self.key = work_dir, label, [], 0, 0, None
        self.vars = {"POLL_MS": 300, "SLOW_POLL_MS": 500, "JOIN_POLL_MS": 100, "HOLD_MS": int(HOLD_S * 1000),
                     "ROOM_ALIVE_MS": int(ALIVE_S * 1000),
                     "JOIN_LIFE_MS": int(JOIN_LIFE_S * 1000), "RELAY_ALONE_MS": int(ALONE_S * 1000)}
        self.vars.update(variables)
        self.start()

    def start(self):
        self._starts += 1
        self.port = free_port()
        self.log_path = os.path.join(self.dir, "wrangler-%s-%d.log" % (self.label, self._starts))
        npx = shutil.which("npx.cmd" if os.name == "nt" else "npx") or "npx"
        cmd = [npx, "--offline", WRANGLER, "dev", "--ip", "127.0.0.1", "--port", str(self.port), "--inspector-port",
               str(free_port()), "--show-interactive-dev-session=false", "--persist-to", os.path.join(self.dir, self.label)]
        if "--env" in sys.argv[1:]:
            cmd += ["--env", sys.argv[sys.argv.index("--env") + 1]]
        for key, value in self.vars.items():
            cmd += ["--var", "%s:%s" % (key, value)]
        env = dict(os.environ, WRANGLER_SEND_METRICS="false", WRANGLER_HIDE_BANNER="true")
        self._log = open(self.log_path, "wb")
        self.proc = subprocess.Popen(cmd, cwd=SERVICE_DIR, env=env, stdout=self._log, stderr=subprocess.STDOUT,
                                     stdin=subprocess.DEVNULL, start_new_session=(os.name != "nt"))
        deadline = time.time() + 120
        while time.time() < deadline and self.proc.poll() is None:
            try:
                if self.raw("GET", "/", b"")[0] == 404:
                    return
            except OSError:
                pass
            time.sleep(0.3)
        self.stop()
        with open(self.log_path, "rb") as f:
            raise RuntimeError("wrangler dev did not start: %s" % f.read()[-2000:].decode(errors="replace"))

    def stop(self):
        if self.proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True)
            else:
                os.killpg(self.proc.pid, signal.SIGTERM)
            self.proc.wait(timeout=30)
        self._log.close()

    def next_ip(self):  # one rate-limit bucket per request
        self._ip += 1
        return "10.78.%d.%d" % (self._ip // 250, self._ip % 250 + 1)

    def send(self, method, path, body, ip=None, content_type="application/json"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=body, headers={"CF-Connecting-IP": ip or self.next_ip(), "Content-Type": content_type})
            resp = conn.getresponse()
            return resp.status, resp.getheader("Content-Type"), resp.read()
        finally:
            conn.close()

    def raw(self, method, path, body, ip=None):
        if self.key and method == "POST":
            sealed, unseal = sealed_calls.seal_call(self.key, path, body)
            status, content_type, answer = self.send(method, path, sealed, ip, sealed_calls.TYPE)
            if content_type == sealed_calls.TYPE:
                expect_eq(status, 200, "status of a sealed answer")
                inner = json.loads(unseal(answer).decode())
                return inner["status"], json.dumps(inner["body"], ensure_ascii=False)
            expect(status in (404, 413), "status %d with an answer that is not sealed: %r" % (status, answer[:200]))
        else:
            status, _, answer = self.send(method, path, body, ip)
        return status, answer.decode()

    def call(self, name, /, ip=None, **fields):
        status, text = self.raw("POST", "/v1/" + name, json.dumps(fields).encode(), ip)
        self.answers.append((name, status, text))
        try:
            return status, json.loads(text)
        except ValueError:
            raise Fail("%s: status %d, answer is not JSON: %r" % (name, status, text[:200]))

    def ok(self, name, /, **fields):
        status, body = self.call(name, **fields)
        expect_eq(status, 200, "%s status (answer %r)" % (name, body))
        return body

    def refused(self, status, error, name, /, **fields):
        got, body = self.call(name, **fields)
        expect_eq((got, body.get("error")), (status, error), name)
        return body

    def cron(self):
        status, text = self.raw("GET", "/cdn-cgi/handler/scheduled", b"")
        expect_eq(status, 200, "cron trigger (answer %r)" % text)

    def rows_of_days(self, change=None):
        """The stored days as {day: (totals, posted)}, after running the SQL in `change`. Only while the service is stopped."""
        for folder, _, names in os.walk(os.path.join(self.dir, self.label)):
            for name in names:
                if name.endswith(".sqlite"):
                    db = sqlite3.connect(os.path.join(folder, name))
                    try:
                        if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'days'").fetchone():
                            for sql in change or ():
                                db.execute(*sql)
                            db.commit()
                            return {d: (json.loads(v), p) for d, v, p in db.execute("SELECT day, totals, posted FROM days")}
                    finally:
                        db.close()
        raise Fail("no stored days")

    # the calls most rows make
    def host(self, **fields):
        room = dict(name="Room", hostName="Host player", region="EU", version=VERSION, modHash=MODS, hostKey=HOST_KEY)
        room.update(fields)
        return self.ok("rooms/create", **room)

    def join_fields(self, room, **fields):
        return dict(dict(roomId=room["roomId"], player="Joiner", version=VERSION, modHash=MODS), **fields)

    def tickets(self):
        """A room and a join as far as the offer. Returns the relay tickets of the host and the joiner."""
        room = self.host()
        join = self.ok("joins/create", **self.join_fields(room))
        self.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
        return self.ok("rooms/poll", hostToken=room["hostToken"])["joins"][0]["relay"], join["relay"]

    def pair(self):
        """Both players of a new pair, connected to the relay and told about each other."""
        players = [Player(self, ticket) for ticket in self.tickets()]
        for player in players:
            expect_eq(player.refusal, None, "refusal")
            expect_eq(player.get(), HERE, "first message")
        return players

    def listed(self, **fields):
        return {r["roomId"]: r for r in self.ok("rooms/list", **fields)["rooms"]}


class StubService(Service):
    """The stand-in that the game's tests use."""

    def start(self):
        own = {key: value for key, value in self.vars.items() if key in RoomServiceStub.SETTINGS}
        self.stub = RoomServiceStub(**own).start()
        self.port = self.stub.port

    def stop(self):
        self.stub.stop()


# ---------------------------------------------------------------- rows

def row_list(s):
    """a created room is listed with its public fields only"""
    room = s.host(name="My\x07 room", campaign=True, salt=SALT, passwordProof=PROOF, maxPlayers=3)
    expect_eq(room["pollMs"], 300, "pollMs")
    entry = s.listed()[room["roomId"]]
    expect_eq(entry, {"roomId": room["roomId"], "name": "My room", "hostName": "Host player", "region": "EU",
                      "campaign": True, "players": 1, "maxPlayers": 3, "passwordRequired": True, "salt": SALT,
                      "version": VERSION, "modHash": MODS}, "list entry")
    hidden = s.host(listed=False)
    expect(hidden["roomId"] not in s.listed(), "an unlisted room is in the list")
    s.ok("joins/create", **s.join_fields(hidden))
    expect(room["roomId"] not in s.listed(version="2.0.1"), "the version filter kept another version")
    expect(room["roomId"] not in s.listed(modHash="other"), "the mod filter kept other mods")
    expect(room["roomId"] in s.listed(version=VERSION, modHash=MODS), "the filters dropped a matching room")


def row_join(s):
    """a join passes the offer to the host and the answer to the joiner, and nothing else learns an address"""
    room, other = s.host(salt=SALT, passwordProof=PROOF), s.host()
    join = s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF, player="Bob\n"))
    expect_eq((join["hostKey"], join["hostName"]), (HOST_KEY, "Host player"), "host key and name")
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins before the offer")
    expect_eq(s.ok("joins/poll", joinToken=join["joinToken"]), {"waiting": True, "pollMs": 100}, "poll before the answer")
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.refused(409, "already_offered", "joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    relay = s.ok("rooms/poll", hostToken=room["hostToken"])["joins"][0]["relay"]
    expect(relay and join["relay"] and relay != join["relay"], "relay tickets %r and %r" % (relay, join["relay"]))
    want = [{"joinId": join["joinId"], "player": "Bob", "offer": OFFER, "joinerKey": JOINER_KEY, "relay": relay}]
    for _ in range(2):  # repeated until it is answered
        expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], want, "joins after the offer")
    expect_eq(s.ok("rooms/poll", hostToken=other["hostToken"])["joins"], [], "another host's joins")
    s.refused(404, "join_not_found", "rooms/answer", hostToken=other["hostToken"], joinId=join["joinId"], answer="x")
    of_join = dict(hostToken=room["hostToken"], joinId=join["joinId"])
    s.refused(404, "join_not_found", "rooms/connected", **of_join)
    s.ok("rooms/answer", answer=ANSWER, **of_join)
    s.ok("rooms/connected", **of_join)
    s.refused(404, "join_not_found", "rooms/connected", hostToken=other["hostToken"], joinId=join["joinId"])
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins after the answer")
    for _ in range(2):  # a lost reply can be asked for again
        expect_eq(s.ok("joins/poll", joinToken=join["joinToken"]), {"answer": ANSWER}, "poll after the answer")
    s.listed()
    for name, _, text in s.answers:
        expect(JOINER_ADDRESS not in text or name == "rooms/poll", "%s gave out the joiner's address" % name)
        expect(HOST_ADDRESS not in text or name == "joins/poll", "%s gave out the host's address" % name)


def row_refusals(s):
    """a refused join gets no key, relay ticket or token, and the host never sees it"""
    room = s.host(salt=SALT, passwordProof=PROOF)
    good = dict(passwordProof=PROOF)
    for status, error, fields in (
            (404, "room_not_found", dict(good, roomId="nosuchroom")),
            (403, "incompatible_version", dict(good, version="2.0.1")),
            (403, "incompatible_mods", dict(good, modHash="other")),
            (403, "wrong_password", dict(passwordProof="d3Jvbmc=")),
            (403, "incompatible_version", dict(version="2.0.1", passwordProof="d3Jvbmc="))):
        body = s.refused(status, error, "joins/create", **s.join_fields(room, **fields))
        expect_eq(body, {"error": error}, "the whole refusal")
    hidden = s.host(listed=False, salt=SALT, passwordProof=PROOF)
    body = s.refused(403, "wrong_password", "joins/create", **s.join_fields(hidden))
    expect_eq(body, {"error": "wrong_password", "salt": SALT}, "the answer without a password")
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins")
    expect_eq(s.listed()[room["roomId"]]["players"], 1, "players")


def row_tries(s):
    """ten wrong passwords in a minute close the room to more tries, and only that room"""
    room, other = s.host(salt=SALT, passwordProof=PROOF), s.host(salt=SALT, passwordProof=PROOF)
    for _ in range(12):  # asking without a password is not a try
        s.refused(403, "wrong_password", "joins/create", **s.join_fields(room))
    for _ in range(10):
        s.refused(403, "wrong_password", "joins/create", **s.join_fields(room, passwordProof="d3Jvbmc="))
    s.refused(429, "too_many_tries", "joins/create", **s.join_fields(room, passwordProof=PROOF))
    s.ok("joins/create", **s.join_fields(other, passwordProof=PROOF))


def row_repeats(s):
    """a create call that is sent again, because its answer got lost, makes no second room or join"""
    room = s.host(attempt="try-1")
    expect_eq(s.host(attempt="try-1"), room, "the repeated room")
    other = s.host(attempt="try-1", hostKey=JOINER_KEY)
    expect(other["roomId"] != room["roomId"], "another host got this host's room")
    join = s.ok("joins/create", **s.join_fields(room, attempt="try-2"))
    expect_eq(s.ok("joins/create", **s.join_fields(room, attempt="try-2")), join, "the repeated join")
    s.refused(409, "room_full", "joins/create", **s.join_fields(room, attempt="try-3"))
    s.refused(409, "room_full", "joins/create", **s.join_fields(room))


def row_places(s):
    """a full room refuses and is not listed, and a joiner who gives up frees the place"""
    room = s.host()
    join = s.ok("joins/create", **s.join_fields(room))
    s.refused(409, "room_full", "joins/create", **s.join_fields(room))
    expect(room["roomId"] not in s.listed(), "a full room is listed")
    s.ok("joins/close", joinToken=join["joinToken"])
    s.refused(404, "join_not_found", "joins/poll", joinToken=join["joinToken"])
    expect(room["roomId"] in s.listed(), "the room is not listed again")
    big = s.host(maxPlayers=4)
    for _ in range(3):
        s.ok("joins/create", **s.join_fields(big))
    s.refused(409, "room_full", "joins/create", **s.join_fields(big))


def arrive(s, room, players, direct=False, **fields):
    """A player joins and gets the host's answer, and the host says that it is there. Returns the join."""
    join = s.ok("joins/create", **s.join_fields(room, **fields))
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.ok("rooms/answer", hostToken=room["hostToken"], joinId=join["joinId"], answer=ANSWER)
    s.ok("rooms/arrived", hostToken=room["hostToken"], joinId=join["joinId"], players=players, direct=direct)
    return join


def row_count(s):
    """a host that counts its players keeps their places for as long as it says so, and nobody is counted twice"""
    room = s.host(maxPlayers=4, players=1)

    def shown():
        entry = s.listed().get(room["roomId"])
        return entry and (entry["players"], entry["maxPlayers"])

    def poll(seconds, **fields):
        end = time.time() + seconds
        while True:
            s.ok("rooms/poll", hostToken=room["hostToken"], **fields)
            if time.time() >= end:
                return
            time.sleep(0.2)
    expect_eq(shown(), (1, 4), "the empty room")
    first = arrive(s, room, 2, direct=True)
    expect_eq(shown(), (2, 4), "after the first player")
    on_the_way = s.ok("joins/create", **s.join_fields(room))
    expect_eq(shown(), (3, 4), "with a second one on the way")
    s.ok("joins/close", joinToken=on_the_way["joinToken"])
    arrive(s, room, 3)
    s.ok("rooms/arrived", hostToken=room["hostToken"], joinId=first["joinId"], players=3)  # again, its answer got lost
    s.refused(404, "room_not_found", "rooms/arrived", hostToken=room["roomId"] + ".wrong", joinId=first["joinId"], players=1)
    poll(JOIN_LIFE_S + 0.5)  # without a number: it stays
    expect_eq(shown(), (3, 4), "after the joins are over")
    arrive(s, room, 4)
    expect_eq(shown(), (4, 4), "the full room")
    s.refused(409, "room_full", "joins/create", **s.join_fields(room))
    poll(0, players=3)
    expect_eq(shown(), (3, 4), "after one player left")
    s.ok("joins/create", **s.join_fields(room))
    s.refused(409, "room_full", "joins/create", **s.join_fields(room))


def row_running(s):
    """a room says whether its game already runs, and says nothing when the host did not"""
    plain, running = s.host(), s.host(campaign=True, running=True, players=2, maxPlayers=3)
    rooms = s.listed()
    expect_eq((rooms[plain["roomId"]].get("running"), rooms[running["roomId"]].get("running")), (None, True), "the marks")
    expect_eq((rooms[running["roomId"]]["players"], rooms[running["roomId"]]["maxPlayers"]), (2, 3), "its players")
    for told, want in (({"running": True}, True), ({}, True), ({"running": False}, None)):
        s.ok("rooms/poll", hostToken=plain["hostToken"], **told)
        expect_eq(s.listed()[plain["roomId"]].get("running"), want, "the mark after %r" % told)


def row_refuse(s):
    """a player whom the host refuses learns the reason and no address, and its place is free"""
    room, other = s.host(), s.host()
    join = s.ok("joins/create", **s.join_fields(room, player="Bob"))
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    of_join = dict(hostToken=room["hostToken"], joinId=join["joinId"])
    s.refused(404, "join_not_found", "rooms/refuse", hostToken=other["hostToken"], joinId=join["joinId"], reason="name_in_use")
    for bad in ("", "Name in use", "x" * 33, 5, None):
        body = s.refused(400, "bad_field", "rooms/refuse", **dict(of_join, reason=bad))
        expect_eq(body.get("field"), "reason", "field")
    told = []
    waiting = threading.Thread(target=lambda: told.append(s.call("joins/poll", joinToken=join["joinToken"], wait=True)))
    waiting.start()
    time.sleep(0.2)
    begun = time.time()
    s.ok("rooms/refuse", reason="name_in_use", **of_join)
    waiting.join()
    expect(time.time() - begun < 0.5, "the poll that waited was answered after %.1f s" % (time.time() - begun))
    want = (409, {"error": "refused", "reason": "name_in_use"})
    expect_eq(told, [want], "the poll that waited")
    for wait in (False, True):  # a lost reply can be asked for again
        expect_eq(s.call("joins/poll", joinToken=join["joinToken"], wait=wait), want, "the next poll")
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins after the refusal")
    s.refused(404, "join_not_found", "rooms/answer", answer=ANSWER, **of_join)
    expect_eq(s.listed().get(room["roomId"], {}).get("players"), 1, "players after the refusal")
    s.ok("joins/create", **s.join_fields(room))


def row_close(s):
    """only the host's token closes a room, and its joiner is told"""
    room = s.host()
    join = s.ok("joins/create", **s.join_fields(room))
    changed = room["hostToken"][:-1] + ("A" if room["hostToken"][-1] != "A" else "B")
    for bad in (room["roomId"] + ".wrong", room["hostToken"] + "A", changed, join["joinToken"], room["roomId"]):
        s.refused(404, "room_not_found", "rooms/close", hostToken=bad)
    s.refused(404, "join_not_found", "joins/poll", joinToken=room["hostToken"])
    s.ok("rooms/close", hostToken=room["hostToken"])
    s.refused(404, "room_not_found", "rooms/poll", hostToken=room["hostToken"])
    s.refused(404, "join_not_found", "joins/poll", joinToken=join["joinToken"])
    s.refused(404, "room_not_found", "joins/create", **s.join_fields(room))


def row_bad_input(s):
    """malformed requests are refused, and names are cut instead"""
    for path, method, status, error in (("/", "POST", 404, "not_found"), ("/v1/rooms", "POST", 404, "not_found"),
                                        ("/v1/rooms/list", "GET", 405, "post_only")):
        got, text = s.raw(method, path, b"{}")
        expect_eq((got, json.loads(text)["error"]), (status, error), "%s %s" % (method, path))
    for body in (b"", b"not json", b"[1]", b"null", b'"x"', b'{"version":"\xff"}'):
        got, text = s.raw("POST", "/v1/rooms/list", body)
        expect_eq((got, json.loads(text)["error"]), (400, "bad_json"), "body %r" % body)
    got, text = s.raw("POST", "/v1/rooms/list", b" " * 21000)
    expect_eq((got, json.loads(text)["error"]), (413, "too_large"), "21000 bytes")
    good = dict(version=VERSION, modHash=MODS, hostKey=HOST_KEY)
    for field, value in (("version", None), ("version", "v" * 65), ("version", 2), ("modHash", ""), ("modHash", "m" * 8193), ("attempt", "no spaces"), ("hostKey", "short"),
                         ("maxPlayers", 1), ("maxPlayers", 5), ("maxPlayers", "2"), ("name", 7), ("listed", "yes"),
                         ("players", 0), ("players", 5), ("players", 1.5), ("players", "2"), ("running", 1),
                         ("salt", "sp ace"), ("salt", None)):
        fields = dict(good, passwordProof=PROOF, salt=SALT)
        fields[field] = value
        if value is None:
            del fields[field]
        expect_eq(s.refused(400, "bad_field", "rooms/create", **fields)["field"], field, "field for %r" % (value,))
    mods = "".join("mod-%d:1.%d;" % (i, i) for i in range(400))
    room = s.host(name="\U0001F47D" * 60, hostName="\x00\n", modHash=mods)
    entry = s.listed(modHash=mods)[room["roomId"]]
    expect_eq((entry["name"], entry["hostName"]), ("\U0001F47D" * 48, "Host"), "cut name and empty host name")
    join = s.ok("joins/create", **s.join_fields(room, modHash=mods))
    s.refused(400, "bad_field", "joins/offer", joinToken=join["joinToken"], offer="x" * 8193, joinerKey=JOINER_KEY)
    for name, fields in (("rooms/poll", dict(players=0)), ("rooms/poll", dict(players="2")), ("rooms/arrived", dict(joinId=join["joinId"])),
                         ("rooms/arrived", dict(joinId=join["joinId"], players=5))):
        expect_eq(s.refused(400, "bad_field", name, hostToken=room["hostToken"], **fields)["field"], "players", "field of %s" % name)


def row_seal(s):
    """a sealed call works, and one that was changed, sent elsewhere or made for another key is refused"""
    key = base64.b64decode(s.ok("key")["key"])
    expect_eq((len(key), base64.b64decode(s.ok("key")["key"]) == key), (32, True), "key length and the same key again")
    path = "/v1/rooms/list"

    def post(body, to=path):
        return s.send("POST", to, body, content_type=sealed_calls.TYPE)

    room = s.host()
    call, unseal = sealed_calls.seal_call(key, path, b"{}")
    answers = [post(call)[2] for _ in range(2)]
    for answer in answers:
        inner = json.loads(unseal(answer))
        expect_eq((inner["status"], [r["roomId"] for r in inner["body"]["rooms"]]), (200, [room["roomId"]]), "the sealed list")
    expect(answers[0][:12] != answers[1][:12], "the same nonce twice")
    expect(room["roomId"].encode() not in answers[0], "a sealed answer can be read")
    bad = [("byte %d changed" % at, call[:at] + bytes([call[at] ^ 1]) + call[at + 1:], path) for at in (0, 31, 32, 43, 44, len(call) - 1)]
    bad += [("cut to %d bytes" % size, call[:size], path) for size in (0, 31, 59, 60, len(call) - 1)]
    bad += [("sent to another path", call, "/v1/rooms/close"),
            ("for another key", sealed_calls.seal_call(sealed_calls.x25519(b"k" * 32), path, b"{}")[0], path),
            ("an unusable public key", bytes(32) + call[32:], path), ("not sealed at all", b'{"version":"2"}' * 9, path)]
    for what, body, to in bad * 20:  # many, because the first ones may only damage the service
        status, content_type, answer = post(body, to)
        expect_eq((status, answer), (400, b'{"error": "bad_seal"}' if isinstance(s, StubService) else b'{"error":"bad_seal"}'), what)
    expect_eq(json.loads(unseal(post(call)[2]))["status"], 200, "status after the bad calls")


def use_seal(s):
    """from here on every call of the group is sealed"""
    s.key = base64.b64decode(s.ok("key")["key"])


def row_held(s):
    """a poll that waits is answered the moment there is news, and after its full time without any"""
    room = s.host()
    host, joiner = dict(hostToken=room["hostToken"], wait=True), {}

    def held(name, fields, news):
        """The answer to a poll that waits, and how long after `news` it came. The poll is 0.4 s old by then."""
        got = []
        thread = threading.Thread(target=lambda: got.append((s.call(name, **fields), time.time())))
        thread.start()
        time.sleep(0.4)
        expect(not got, "%s did not wait: %r" % (name, got))
        started = time.time()
        news()
        thread.join(10)
        expect(got, "%s was not answered" % name)
        late = got[0][1] - started
        expect(late < 0.4, "%s was answered %.2f s after the news" % (name, late))
        return got[0][0]

    began = time.time()
    expect_eq(s.ok("rooms/poll", **host), {"joins": [], "pollMs": 0}, "a poll without news")
    expect(HOLD_S - 0.1 < time.time() - began < HOLD_S + 0.4, "held for %.2f s" % (time.time() - began))
    join = s.ok("joins/create", **s.join_fields(room))
    joiner.update(joinToken=join["joinToken"], wait=True)
    offer = dict(joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    status, body = held("rooms/poll", host, lambda: s.ok("joins/offer", **offer))
    expect_eq((status, [j["joinId"] for j in body["joins"]]), (200, [join["joinId"]]), "the host's news")
    began = time.time()
    s.ok("rooms/poll", **host)
    expect(time.time() - began < 0.4, "an offer without an answer was held back")
    answer = dict(hostToken=room["hostToken"], joinId=join["joinId"], answer=ANSWER)
    expect_eq(held("joins/poll", joiner, lambda: s.ok("rooms/answer", **answer)), (200, {"answer": ANSWER}), "the joiner's news")
    first = held("rooms/poll", host, lambda: threading.Thread(target=s.call, args=("rooms/poll",), kwargs=host).start())
    expect_eq(first, (200, {"joins": [], "pollMs": 0}), "the older of two polls")
    status, body = held("rooms/poll", host, lambda: s.ok("rooms/close", hostToken=room["hostToken"]))
    expect_eq((status, body), (404, {"error": "room_not_found"}), "a poll of a closed room")
    room = s.host()
    join = s.ok("joins/create", **s.join_fields(room))
    joiner.update(joinToken=join["joinToken"])
    status, body = held("joins/poll", joiner, lambda: s.ok("rooms/close", hostToken=room["hostToken"]))
    expect_eq((status, body), (404, {"error": "join_not_found"}), "a joiner's poll of a closed room")


def row_drop(s):
    """a host that gives up on a joiner has its place free again, and the joiner is told"""
    room, other = s.host(), s.host()
    join = s.ok("joins/create", **s.join_fields(room))
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.ok("rooms/answer", hostToken=room["hostToken"], joinId=join["joinId"], answer=ANSWER)
    expect(room["roomId"] not in s.listed(), "a full room is listed")
    s.refused(404, "join_not_found", "rooms/drop", hostToken=other["hostToken"], joinId=join["joinId"])
    s.ok("rooms/drop", hostToken=room["hostToken"], joinId=join["joinId"])
    s.refused(404, "join_not_found", "rooms/drop", hostToken=room["hostToken"], joinId=join["joinId"])
    s.refused(404, "join_not_found", "joins/poll", joinToken=join["joinToken"], wait=True)
    expect(room["roomId"] in s.listed(), "the room is not listed again")
    s.ok("joins/create", **s.join_fields(room))


def row_expiry(s):
    """a room lives while its host polls, and a joiner while it polls or until its join is too old"""
    kept, left, answered = s.host(), s.host(), s.host()
    silent = s.ok("joins/create", **s.join_fields(kept))
    done = s.ok("joins/create", **s.join_fields(answered))
    s.ok("joins/offer", joinToken=done["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.ok("rooms/answer", hostToken=answered["hostToken"], joinId=done["joinId"], answer=ANSWER)

    def poll(seconds):
        end = time.time() + seconds
        while time.time() < end:
            for r in (kept, answered):
                s.ok("rooms/poll", hostToken=r["hostToken"])
            time.sleep(0.2)
    poll(ALIVE_S + 0.6)
    rooms = s.listed()
    expect(left["roomId"] not in rooms, "a room without a host is listed")
    s.refused(404, "room_not_found", "joins/create", **s.join_fields(left))
    expect_eq(rooms.get(kept["roomId"], {}).get("players"), 1, "players after the joiner went silent")
    s.refused(404, "join_not_found", "joins/poll", joinToken=silent["joinToken"])
    expect(answered["roomId"] not in rooms, "an answered join gave its place back early")
    poll(JOIN_LIFE_S - ALIVE_S)
    expect(answered["roomId"] in s.listed(), "an old answered join still holds its place")


def row_relay_passes(s):
    """the relay passes binary messages both ways, unchanged, in order and to nobody else"""
    (host, joiner), (other, _) = s.pair(), s.pair()
    for size in (0, 1, 125, 126, 65535, 65536, 1 << 20):
        sent = os.urandom(size)
        for a, b in ((host, joiner), (joiner, host)):
            a.send(sent)
            expect(b.get() == sent, "%d bytes arrived changed" % size)
    for n in range(500):  # both at once
        host.send(b"h%d" % n)
        joiner.send(b"j%d" % n)
    for player, mark in ((joiner, b"h%d"), (host, b"j%d")):
        expect_eq([player.get() for _ in range(500)], [mark % n for n in range(500)], "500 messages")
    host.send("text is for the relay")
    joiner.nothing("a text message")
    host.send("ping")
    expect_eq(host.get(), "pong", "answer to ping")
    other.nothing("another pair")


def row_relay_tickets(s):
    """only a ticket from the room service opens the relay, for its own side and pair"""
    host_ticket, joiner_ticket = s.tickets()
    text, _, signature = joiner_ticket.rpartition(".")
    pair_id, _, valid = text.split(".")
    for bad in (None, "", "x", joiner_ticket + "A", signature, "." + signature, joiner_ticket[:-1],
                "%s.host.%s.%s" % (pair_id, valid, signature), "%s.joiner.%d.%s" % (pair_id, int(valid) + 1, signature),
                "%s.joiner.%s.%s" % (s.tickets()[1].split(".")[0], valid, signature)):
        expect_eq(Player(s, bad).refusal, (403, {"error": "bad_ticket"}), "ticket %r" % bad)
    expect_eq(Player(s, joiner_ticket, {"Upgrade": None, "Connection": None}).refusal, (426, {"error": "websocket_only"}),
              "a plain request")
    host, joiner = Player(s, host_ticket), Player(s, joiner_ticket)
    expect_eq((host.get(), joiner.get()), (HERE, HERE), "the pair with the good tickets")


def row_relay_leave(s):
    """a player learns that the other one left and came back, and a second connection replaces the first"""
    tickets = s.tickets()
    host, joiner = Player(s, tickets[0]), Player(s, tickets[1])
    expect_eq((host.get(), joiner.get()), (HERE, HERE), "first messages")
    joiner.close()
    expect_eq(host.get(), GONE, "after the joiner left")
    host.send(b"to nobody")
    host.send("ping")  # answered in order, so the message before it is gone by then
    expect_eq(host.get(), "pong", "answer to ping")
    joiner = Player(s, tickets[1])
    expect_eq((host.get(), joiner.get()), (HERE, HERE), "after the joiner came back")
    joiner.sock.close()  # without a goodbye
    expect_eq(host.get(), GONE, "after the joiner's connection broke")
    joiner = Player(s, tickets[1])
    expect_eq((host.get(), joiner.get()), (HERE, HERE), "after the joiner came back again")
    second = Player(s, tickets[1])
    joiner.closed_with(4000, "replaced", "the joiner's first connection")
    expect_eq((host.get(), second.get()), (HERE, HERE), "after the joiner connected twice")
    host.nothing("after the first connection was closed")
    second.send(b"still here")
    expect_eq(host.get(), b"still here", "message from the second connection")


def row_relay_alone(s):
    """a player whose partner does not come, or does not come back, is disconnected"""
    host_ticket, _ = s.tickets()
    begun = time.time()
    Player(s, host_ticket).closed_with(4001, "no_partner", "nobody came")
    expect(time.time() - begun > ALONE_S - 0.2, "disconnected after %.1f s" % (time.time() - begun))
    host, joiner = s.pair()
    host.nothing("a pair that says nothing", ALONE_S + 0.7)
    joiner.close()
    expect_eq(host.get(), GONE, "after the joiner left")
    host.closed_with(4001, "no_partner", "the joiner did not come back")


def row_relay_not_stored(s):
    """no relayed message and no player's address is in the service's storage"""
    marks = [os.urandom(16).hex().encode() for _ in range(2)]
    host, joiner = s.pair()
    host.send(marks[0])
    joiner.send(marks[1])
    expect_eq([joiner.get(), host.get()], marks, "messages")
    s.host(name="stored-room-name")
    s.stop()
    stored = b""
    for folder, _, names in os.walk(os.path.join(s.dir, s.label)):
        for name in names:
            with open(os.path.join(folder, name), "rb") as f:
                stored += f.read()
    expect(b"stored-room-name" in stored, "the room was not found, so this row looks in the wrong place")
    for mark in marks + [HOST_ADDRESS.encode(), JOINER_ADDRESS.encode()]:
        expect(mark not in stored, "%r is in the storage" % mark)


def play(a, b, count):
    for n in range(count):
        a.send(b"%d" % n)
        expect_eq(b.get(), b"%d" % n, "message %d" % n)


def row_relay_share(s):
    """when the relay's share of the day is used up it takes no new pair, and a running game goes on"""
    waiting = s.tickets()
    tickets = s.tickets()
    host, joiner = Player(s, tickets[0]), Player(s, tickets[1])
    expect_eq((host.get(), joiner.get()), (HERE, HERE), "first messages")
    play(host, joiner, 19)  # a share of 20, reported every 10
    expect(s.ok("joins/create", **s.join_fields(s.host()))["relay"], "no ticket before the share is used up")
    play(host, joiner, 1)
    until(lambda: s.ok("joins/create", **s.join_fields(s.host()))["relay"] is None, "a ticket after the share is used up")
    expect_eq(Player(s, waiting[0]).refusal, (503, {"error": "relay_full"}), "a pair that had not begun")
    play(joiner, host, 25)
    joiner.close()
    expect_eq(host.get(), GONE, "after the joiner left")
    joiner = Player(s, tickets[1])
    expect_eq((host.get(), joiner.get()), (HERE, HERE), "after the joiner came back")
    play(joiner, host, 5)
    s.stop()
    s.start()
    expect_eq(s.ok("joins/create", **s.join_fields(s.host()))["relay"], None, "ticket after a restart on the same day")


def row_relay_stop(s):
    """when the day's requests are nearly gone running games are ended and rooms go on"""
    host, joiner = s.pair()
    host.send(b"x" * 10)
    for _ in range(100):
        host.send(b"y")
    try:
        while True:
            joiner.get()
    except Closed as closed:
        expect_eq((closed.code, closed.reason), (4003, "daily_limit"), "the joiner's socket")
    host.closed_with(4003, "daily_limit", "the host's socket")
    room = s.host()
    expect(room["roomId"] in s.listed(), "a new room is not listed")
    expect_eq(room["pollMs"], 500, "pollMs when the relay used up most of the day")
    expect_eq(s.ok("joins/create", **s.join_fields(room))["relay"], None, "ticket")


def row_relay_abuse(s):
    """a pair that sends too much, too often or too large messages is disconnected"""
    for sent, code, reason in (([b"x" * 1001], 1009, "too_large"), ([b"x"] * 51, 4002, "too_many_messages"),
                               ([b"x" * 1000] * 21, 4002, "too_many_messages")):
        host, joiner = s.pair()
        for message in sent[:-1]:
            host.send(message)
            expect_eq(joiner.get(), message, "a message within the limit")
        host.send(sent[-1])
        for player in (host, joiner):
            player.closed_with(code, reason, "%d messages, the last with %d bytes" % (len(sent), len(sent[-1])))


def row_relay_expired(s):
    """a ticket stops working some time after the join"""
    host_ticket, _ = s.tickets()
    expect_eq(Player(s, host_ticket).refusal, None, "a fresh ticket")
    time.sleep(TICKET_S + 0.2)
    expect_eq(Player(s, host_ticket).refusal, (403, {"error": "bad_ticket"}), "an old ticket")


def row_relay_sleep(s):
    """a pair that is quiet for 12 seconds stays connected, and what it used is not forgotten"""
    host, joiner = s.pair()
    play(host, joiner, 2)
    time.sleep(12)  # the runtime puts an object to sleep after 10
    play(host, joiner, 1)  # the third message is reported
    until(lambda: s.ok("joins/create", **s.join_fields(s.host()))["relay"] is None, "the messages before the sleep")
    play(joiner, host, 3)


def days_ago(count):
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400 * count))


def row_totals(s):
    """a day's totals are counted, kept, and posted to Discord once after the day is over"""
    # Two campaign rooms and one single battle, all open at once. One join connects directly.
    room = s.host(campaign=True, salt=SALT, passwordProof=PROOF)
    s.host(campaign=True, version="2.0.301.0")
    odd = s.host(version="@everyone")
    for error, fields in (("wrong_password", {}), ("wrong_password", dict(passwordProof="d3Jvbmc=")),
                          ("wrong_password", dict(passwordProof="d3Jvbmc=")), ("incompatible_version", dict(version="2.0.1")),
                          ("incompatible_mods", dict(modHash="other"))):
        s.refused(403, error, "joins/create", **s.join_fields(room, **fields))
    join = s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF))
    s.refused(409, "room_full", "joins/create", **s.join_fields(room, passwordProof=PROOF))
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.ok("rooms/answer", hostToken=room["hostToken"], joinId=join["joinId"], answer=ANSWER)
    for _ in range(2):  # counted once
        s.ok("rooms/connected", hostToken=room["hostToken"], joinId=join["joinId"])
    for r in (room, odd):
        s.ok("rooms/close", hostToken=r["hostToken"])
    # Two players who opened the relay and then found a direct way are no game over the relay.
    for player in s.pair():
        player.close()
    # One game over the relay, for 2 seconds, then 3 seconds alone, then 1 second after both connected again.
    tickets = s.tickets()
    for seconds in (2, 1):
        host, joiner = Player(s, tickets[0]), Player(s, tickets[1])
        expect_eq((host.get(), joiner.get()), (HERE, HERE), "first messages")
        play(host, joiner, 5)
        time.sleep(seconds)
        play(host, joiner, 5)
        joiner.close()
        expect_eq(host.get(), GONE, "after the joiner left")
        time.sleep(seconds + 0.5)
        host.close()
    time.sleep(0.5)

    s.stop()
    (today, (totals, posted)), = s.rows_of_days().items()
    seconds, requests = totals.pop("relaySeconds"), totals.pop("requests")
    expect(3 <= seconds < 4.5, "%.1f seconds on the relay" % seconds)
    expect_eq((totals, posted), ({
        "relayMessages": 20, "campaignRooms": 2, "battleRooms": 3, "mostOpen": 3, "joins": 3, "direct": 1, "relayed": 1,
        "refused": {"wrong_password": 2, "incompatible_version": 1, "incompatible_mods": 1, "room_full": 1},
        "versions": {VERSION: 3, "2.0.301.0": 1, "other": 1}, "warned": False}, 0), "stored totals")
    totals.update(requests=1200, relayMessages=78000, relaySeconds=12600)
    old, quiet = dict(totals, joins=99), {"requests": 7}
    s.rows_of_days([("DELETE FROM days",)] + [("INSERT INTO days (day, totals) VALUES (?, ?)", (day, json.dumps(row))) for day, row in (
        (days_ago(30), old), (days_ago(2), quiet), (days_ago(1), totals), (days_ago(0), dict(totals, joins=55)))])
    s.start()
    s.discord.refuse = True
    s.cron()
    s.discord.refuse = False
    for _ in range(2):  # posted at the second try, and not again
        s.cron()
    expect_eq(s.discord.posts, [{"allowed_mentions": {"parse": []}, "content": "\n".join((
        "**Public rooms on %s**" % days_ago(1),
        "Rooms opened: 5 (campaign 2, single battle 3), most open at once: 3",
        "Joins accepted: 3, refused: 5 (wrong password 2, other game version 1, other mods 1, room full 1)",
        "Connected directly: 1, over the relay: 1 (3.5 hours played)",
        "Game versions: %s 3, 2.0.301.0 1, other 1" % VERSION,
        "Free requests used: 5,100 of 100,000 (5%)"))}], "Discord posts")
    s.stop()
    days = s.rows_of_days()
    expect_eq({day: posted for day, (_, posted) in days.items()}, {days_ago(30): 0, days_ago(2): 1, days_ago(1): 1, days_ago(0): 0},
              "posted days")
    expect_eq(days[days_ago(1)][0]["joins"], 3, "joins kept for the finished day")


def row_totals_of_four(s):
    """players whom the host counted are in the day's totals like the others"""
    room = s.host(campaign=True, maxPlayers=4, players=1)
    arrive(s, room, 2, direct=True)
    arrive(s, room, 3)
    join = s.ok("joins/create", **s.join_fields(room))
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.ok("rooms/refuse", hostToken=room["hostToken"], joinId=join["joinId"], reason="not_in_save")
    s.stop()
    (_, (totals, _)), = s.rows_of_days().items()
    expect_eq({key: totals[key] for key in ("campaignRooms", "joins", "direct", "relayed", "refused")},
              {"campaignRooms": 1, "joins": 3, "direct": 1, "relayed": 0, "refused": {"by_host": 1}}, "stored totals")


def row_warning(s):
    """Discord is told once a day when many of the day's requests are used"""
    for _ in range(10):
        s.listed()
    expect_eq(s.discord.posts, [], "posts at the mark")
    s.listed()
    until(lambda: s.discord.posts, "no warning")
    for _ in range(5):
        s.listed()
    s.stop()
    s.start()
    s.listed()
    time.sleep(0.5)
    expect_eq(len(s.discord.posts), 1, "posts")
    text = s.discord.posts[0]["content"]
    expect("today's free requests are going fast" in text and "11 of 20 (55%) at " in text, "the warning says %r" % text)


def row_relay_off(s):
    """nobody gets a ticket while the relay is switched off"""
    expect_eq(s.tickets(), (None, None), "tickets")


def row_rate(s):
    """one address is slowed down and others are not"""
    seen = [s.call("joins/create", ip="10.99.0.1", roomId="nosuchroom", version=VERSION, modHash=MODS)[0] for _ in range(25)]
    expect_eq((seen[:20], seen[20:]), ([404] * 20, [429] * 5), "create calls from one address")
    expect_eq(s.call("rooms/list", ip="10.99.0.1")[0], 200, "list call from that address")
    expect_eq(s.call("joins/create", ip="10.99.0.2", roomId="nosuchroom", version=VERSION, modHash=MODS)[0], 404, "another address")


def row_restart_keeps(s):
    """a restart keeps a waiting host's room and token and all relay tickets, and forgets joins"""
    room = s.host(name="Kept", salt=SALT, passwordProof=PROOF)
    join = s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF))
    tickets, key = s.tickets(), s.ok("key")
    s.stop()
    s.start()
    expect_eq(s.listed().get(room["roomId"], {}).get("name"), "Kept", "name after the restart")
    expect_eq(s.ok("key"), key, "key after the restart")
    s.ok("rooms/poll", hostToken=room["hostToken"])
    s.refused(404, "join_not_found", "joins/poll", joinToken=join["joinToken"])
    players = [Player(s, ticket) for ticket in tickets]
    expect_eq([p.get() for p in players], [HERE, HERE], "the relay with tickets from before the restart")
    s.refused(403, "wrong_password", "joins/create", **s.join_fields(room, passwordProof="d3Jvbmc="))
    s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF))


def row_restart_counts(s):
    """a restart forgets no player whom a host counted"""
    room = s.host(maxPlayers=4, players=1, running=True)
    arrive(s, room, 2)
    arrive(s, room, 3)
    s.stop()
    s.start()
    entry = s.listed().get(room["roomId"], {})
    expect_eq((entry.get("players"), entry.get("running")), (3, True), "players and mark after the restart")
    arrive(s, room, 4)
    s.refused(409, "room_full", "joins/create", **s.join_fields(room))


def row_restart_drops(s):
    """a restart does not bring back a room whose host went away before it"""
    room = s.host()
    s.stop()
    time.sleep(ALIVE_S + 0.5)
    s.start()
    expect_eq(s.listed(), {}, "rooms after the restart")
    s.refused(404, "room_not_found", "rooms/poll", hostToken=room["hostToken"])


def row_slow_poll(s):
    """above the day's request mark hosts are told to ask less often"""
    room = s.host()
    seen = [s.ok("rooms/poll", hostToken=room["hostToken"])["pollMs"] for _ in range(10)]
    expect_eq((seen[0], seen[-1]), (300, 500), "pollMs of the first and the last poll")
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"], wait=True)["pollMs"], 500, "pollMs of a poll that waits")


def row_room_cap(s):
    """more rooms than the cap are refused"""
    rooms = [s.host() for _ in range(3 - len(s.listed()))]
    s.refused(503, "too_many_rooms", "rooms/create", version=VERSION, modHash=MODS, hostKey=HOST_KEY)
    s.ok("rooms/close", hostToken=rooms[0]["hostToken"])
    s.host()


# label -> its settings, its rows. The groups run at the same time.
LONG = {"ROOM_ALIVE_MS": 60000, "JOIN_LIFE_MS": 60000}
GROUPS = {
    "calls": (LONG, [row_list, row_join, row_refusals, row_tries, row_repeats, row_places, row_running, row_refuse,
                     row_close, row_bad_input, row_rate]),
    "sealed": (LONG, [row_seal, use_seal, row_list, row_join, row_refusals, row_running, row_refuse, row_bad_input, row_held,
                      row_rate]),
    "held": (LONG, [row_held, row_drop]),
    "times": ({}, [row_expiry]),
    "count": (dict(ROOM_ALIVE_MS=60000), [row_count]),
    "keep": (LONG, [row_restart_keeps, row_restart_counts]),
    "drop": ({"SAVE_SEEN_MS": 100}, [row_restart_drops]),
    "limits": (dict(LONG, SLOW_POLL_ABOVE_REQUESTS=5, MAX_ROOMS=3), [row_slow_poll, row_room_cap]),
    "relay": (LONG, [row_relay_passes, row_relay_tickets, row_relay_leave, row_relay_alone, row_relay_not_stored]),
    "share": (dict(LONG, RELAY_MESSAGES_PER_REQUEST=1, RELAY_REPORT_EVERY_MESSAGES=10, RELAY_REQUESTS_PER_DAY=20),
              [row_relay_share]),
    "stop": (dict(LONG, RELAY_MESSAGES_PER_REQUEST=1, RELAY_REPORT_EVERY_MESSAGES=10, RELAY_STOP_ABOVE_REQUESTS=60,
                  SLOW_POLL_ABOVE_REQUESTS=60), [row_relay_stop]),
    "abuse": (dict(LONG, RELAY_MAX_MESSAGE_BYTES=1000, RELAY_MAX_MESSAGES_PER_MINUTE=50, RELAY_MAX_BYTES_PER_MINUTE=20000,
                   RELAY_TICKET_MS=int(TICKET_S * 1000)), [row_relay_abuse, row_relay_expired]),
    "sleep": (dict(LONG, RELAY_MESSAGES_PER_REQUEST=1, RELAY_REPORT_EVERY_MESSAGES=3, RELAY_REQUESTS_PER_DAY=3,
                   RELAY_ALONE_MS=60000), [row_relay_sleep]),
    "off": (dict(LONG, RELAY_ENABLED="false"), [row_relay_off]),
    "totals": (dict(LONG, RELAY_ALONE_MS=60000, RELAY_BEGAN_MS=1000), [row_totals]),
    "four": (LONG, [row_totals_of_four]),
    "warning": (dict(LONG, DAILY_REQUESTS=20, WARN_ABOVE_REQUESTS=10), [row_warning]),
}
STUB_GROUPS = {label: (GROUPS[label][0], [row for row in GROUPS[label][1] if row is not row_rate])
               for label in ("calls", "sealed", "held", "times", "count", "limits")}
STUB_GROUPS["relay"] = (LONG, [row_relay_passes, row_relay_leave, row_relay_alone])
STUB_GROUPS["abuse"] = (GROUPS["abuse"][0], [row_relay_abuse])


def run_group(kind, work_dir, label, settings, rows, results):
    service, discord = None, MockDiscord()
    try:
        service = kind(work_dir, label, DISCORD_USAGE_WEBHOOK_URL=discord.url, **settings)
        service.discord = discord
        for row in rows:
            title = "%s: %s" % (label, row.__doc__.strip())
            try:
                row(service)
                results.append((True, title))
            except Exception as err:  # a crash in one row must not stop the others
                results.append((False, "%s: %s%s" % (title, "" if isinstance(err, Fail) else type(err).__name__ + ": ", err)))
    except Exception as err:
        results.append((False, "%s: %s: %s" % (label, type(err).__name__, err)))
    finally:
        if service:
            service.stop()


def main():
    sys.stdout.reconfigure(errors="replace")
    kind, groups = (StubService, STUB_GROUPS) if "--stub" in sys.argv[1:] else (Service, GROUPS)
    work_dir = tempfile.mkdtemp(prefix="room-check-")
    if kind is Service:
        print("wrangler logs in %s" % work_dir, flush=True)
    results = []
    threads = [threading.Thread(target=run_group, args=(kind, work_dir, label) + group + (results,))
               for label, group in groups.items()]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for passed, title in sorted(results, key=lambda r: r[1]):
        print("%s %s" % ("PASS" if passed else "FAIL", title), flush=True)
    failed = sum(not passed for passed, _ in results)
    total = sum(len(rows) for _, rows in groups.values())
    print("check_local: %d of %d rows passed" % (len(results) - failed, total), flush=True)
    return 0 if len(results) == total and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
