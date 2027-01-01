"""A stand-in for the room service (tools/room_service) on 127.0.0.1, so that no test needs the real one.

It answers the same calls the same way. tools/room_service/check_local.py checks both with the same rows:
    py -3 tools/room_service/check_local.py            the real service, run on this machine
    py -3 tools/room_service/check_local.py --stub     this file

events(name) is what the games called, sent and got. delay_s and lose stand for a bad connection to the service,
direct for the one between the players. relay_log has what went over the relay."""

import base64
import hashlib
import heapq
import json
import os
import queue
import random
import re
import secrets
import select
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import sealed_calls

_SETTINGS = {"POLL_MS": 3000, "SLOW_POLL_MS": 10000, "SLOW_POLL_ABOVE_REQUESTS": 90000, "JOIN_POLL_MS": 1000,
            "HOLD_MS": 20000, "ROOM_ALIVE_MS": 30000, "JOIN_LIFE_MS": 60000, "MAX_ROOMS": 500,
            "WRONG_PASSWORDS_PER_MINUTE": 10, "RELAY_ALONE_MS": 60000, "RELAY_MAX_MESSAGE_BYTES": 1048576,
            "RELAY_MAX_MESSAGES_PER_MINUTE": 6000, "RELAY_MAX_BYTES_PER_MINUTE": 67108864, "RELAY_BEGAN_MS": 5000}
MAX_BODY = 20 * 1024
CLOSE_CODES = {"too_large": 1009, "replaced": 4000, "no_partner": 4001, "too_many_messages": 4002, "daily_limit": 4003}


class BadField(Exception):
    pass


def match(pattern, fallback=None):
    regex = re.compile(pattern)

    def check(value):
        if fallback is not None and value in (None, ""):
            return fallback
        if not isinstance(value, str) or not regex.fullmatch(value):
            raise BadField()
        return value
    return check


def exact(limit, fallback=None):
    def check(value):
        if fallback is not None and value in (None, ""):
            return fallback
        if not isinstance(value, str) or not value or len(value) > limit:
            raise BadField()
        return value
    return check


def shown(limit, fallback):
    def check(value):
        if value is None:
            return fallback
        if not isinstance(value, str):
            raise BadField()
        return re.sub(r"[\x00-\x1f\x7f-\x9f]", "", value)[:limit].strip() or fallback
    return check


def flag(fallback):
    def check(value):
        if value is None:
            return fallback
        if not isinstance(value, bool):
            raise BadField()
        return value
    return check


def player_count(value):
    if value is None:
        return 2
    if isinstance(value, bool) or not isinstance(value, int) or not 2 <= value <= 4:
        raise BadField()
    return value


def players_now(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 4:
        raise BadField()
    return value


def needed(check):
    def checked(value):
        if value in (None, ""):
            raise BadField()
        return check(value)
    return checked


KEY = match(r"[A-Za-z0-9+/_-]{43}=?")
SECRET = match(r"[A-Za-z0-9+/_=-]{1,128}", "")
TOKEN = match(r"[A-Za-z0-9_.-]{1,128}")
ID = match(r"[A-Za-z0-9_-]{1,32}")
ATTEMPT = match(r"[A-Za-z0-9_-]{1,32}", "")
DESCRIPTION = exact(8192)

CALLS = {
    "rooms/list": {"version": exact(64, ""), "modHash": exact(8192, "")},
    "rooms/create": {"name": shown(48, "Game"), "hostName": shown(32, "Host"), "region": shown(32, ""),
                     "campaign": flag(False), "listed": flag(True), "maxPlayers": player_count, "players": players_now,
                     "running": flag(False), "version": exact(64),
                     "modHash": exact(8192), "salt": SECRET, "passwordProof": SECRET, "hostKey": KEY, "attempt": ATTEMPT},
    "rooms/poll": {"hostToken": TOKEN, "wait": flag(False), "players": players_now, "running": flag(None)},
    "rooms/answer": {"hostToken": TOKEN, "joinId": ID, "answer": DESCRIPTION},
    "rooms/arrived": {"hostToken": TOKEN, "joinId": ID, "players": needed(players_now), "direct": flag(False)},
    "rooms/refuse": {"hostToken": TOKEN, "joinId": ID, "reason": match(r"[a-z_]{1,32}")},
    "rooms/connected": {"hostToken": TOKEN, "joinId": ID},
    "rooms/drop": {"hostToken": TOKEN, "joinId": ID},
    "rooms/close": {"hostToken": TOKEN},
    "joins/create": {"roomId": ID, "player": shown(32, "Player"), "version": exact(64), "modHash": exact(8192),
                     "passwordProof": SECRET, "attempt": ATTEMPT},
    "joins/offer": {"joinToken": TOKEN, "offer": DESCRIPTION, "joinerKey": KEY},
    "joins/poll": {"joinToken": TOKEN, "wait": flag(False)},
    "joins/close": {"joinToken": TOKEN},
    "key": {},
}


def refuse(status, error, **more):
    return status, dict(error=error, **more)


class Line:
    """A player's own connection to the internet, for everything that player sends and gets. All values may change at any time.
    A packet needs `delay_s` and up to `jitter_s` more, the share `loss` of them is lost, `bytes_per_s` is the speed each way
    (0 = no limit), and what would have to wait longer than `queue_s` for a full line is lost too. cut: nothing passes."""

    def __init__(self, delay_s=0.0, loss=0.0, jitter_s=0.0, bytes_per_s=0, queue_s=1.0, seed=1):
        self.delay_s, self.loss, self.jitter_s, self.bytes_per_s, self.queue_s = delay_s, loss, jitter_s, bytes_per_s, queue_s
        self.cut, self.passed, self.lost, self.sent = False, 0, 0, [0, 0]
        self._random, self._free, self._last, self._lock = random.Random(seed), [0.0, 0.0], [0.0, 0.0], threading.Lock()

    def through(self, size, start, out, tcp=False):
        """When a packet that starts at `start` is through, None when it is lost. out: the player sends it. tcp: a lost one
        is sent again and holds up all that follow, and nothing overtakes."""
        with self._lock:
            begins = max(start, self._free[out])
            unlucky = self._random.random() > (1 - self.loss) ** (size // 1400 + 1 if tcp else 1)
            lost = unlucky if tcp else unlucky or self.cut or begins - start > self.queue_s
            if lost:
                self.lost += 1
                if not tcp:
                    return None
            self._free[out] = begins + (size / self.bytes_per_s if self.bytes_per_s else 0.0)
            self.passed += 1
            self.sent[out] += size
            due = self._free[out] + self.delay_s + self._random.random() * self.jitter_s
            if lost:
                due += 0.2 + 2 * self.delay_s
            if tcp:
                due = self._last[out] = max(due, self._last[out])
            return due


def over(lines, size, tcp=False):
    """The same for a packet that passes several lines, each as (Line, out)."""
    due = time.monotonic()
    for line, out in lines:
        due = line.through(size, due, out, tcp)
        if due is None:
            return None
    return due


class Forwarder:
    """A UDP address on 127.0.0.1 that stands in front of a player's: what arrives there reaches the player `delay_s`
    later, and the share `loss` of it never does. Without a target it swallows everything. lines: the lines of both
    players in place of these two numbers, in the order in which a packet to the target passes them."""

    def __init__(self, target=None, loss=0.0, delay_s=0.0, seed=1, lines=None):
        self.target, self.passed, self.lost = target, 0, 0
        line = Line(delay_s, loss, seed=seed)
        self._there = lines or [(line, 0)]
        self._home = [(one, 1 - out) for one, out in reversed(self._there)]
        self._back, self._waiting, self._count = {}, [], 0
        self._front = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._front.bind(("127.0.0.1", 0))
        self.port = self._front.getsockname()[1]
        self._open = True
        threading.Thread(target=self._run, daemon=True).start()

    def close(self):
        self._open = False

    def _run(self):
        # each sender gets a socket of its own towards the player, so that the answers find the way back
        while self._open:
            wait = max(0.0, min(0.05, self._waiting[0][0] - time.monotonic())) if self._waiting else 0.05
            for sock in select.select([self._front] + list(self._back), [], [], wait)[0]:
                try:
                    data, sender = sock.recvfrom(65536)
                except OSError:
                    continue  # the other side's port is closed
                if self.target is None:
                    continue
                due = over(self._there if sock is self._front else self._home, len(data))
                if due is None:
                    self.lost += 1
                    continue
                self.passed += 1
                if sock is self._front:
                    out = next((s for s, a in self._back.items() if a == sender), None)
                    if out is None:
                        out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                        out.bind(("127.0.0.1", 0))
                        self._back[out] = sender
                    to = self.target
                else:
                    out, to = self._front, self._back[sock]
                self._count += 1
                heapq.heappush(self._waiting, (due, self._count, out, data, to))
            while self._waiting and self._waiting[0][0] <= time.monotonic():
                _, _, out, data, to = heapq.heappop(self._waiting)
                try:
                    out.sendto(data, to)
                except OSError:
                    pass
        for sock in [self._front] + list(self._back):
            sock.close()


class Pipe:
    """Passes things on at their time, in the order in which they came."""

    def __init__(self, deliver):
        self._deliver, self._queue = deliver, queue.Queue()
        threading.Thread(target=self._run, daemon=True).start()

    def put(self, due, *what):
        self._queue.put((due, what))

    def close(self):
        self._queue.put(None)

    def _run(self):
        for due, what in iter(self._queue.get, None):
            time.sleep(max(0.0, due - time.monotonic()))
            self._deliver(*what)


class RelaySocket:
    """One player's WebSocket at the relay, from the relay's side."""

    def __init__(self, conn, rfile):
        self.conn, self.rfile, self.lock, self.open = conn, rfile, threading.Lock(), True

    def send(self, opcode, body):
        head = bytes([0x80 | opcode])
        n = len(body)
        head += bytes([n]) if n < 126 else b"\x7e" + n.to_bytes(2, "big") if n < 65536 else b"\x7f" + n.to_bytes(8, "big")
        with self.lock:
            try:
                self.conn.sendall(head + body)
            except OSError:
                self.open = False

    def close(self, code, reason):
        if self.open:
            self.send(8, code.to_bytes(2, "big") + reason.encode())
        self.open = False

    def read(self):
        """The next message: (opcode, bytes), or None at the end."""
        message, first = b"", None
        while True:
            head = self.rfile.read(2)
            if len(head) < 2:
                return None
            opcode, size = head[0] & 15, head[1] & 127
            if size > 125:
                size = int.from_bytes(self.rfile.read(2 if size == 126 else 8), "big")
            if not head[1] & 128:
                return None  # a client has to mask
            mask, body = self.rfile.read(4), self.rfile.read(size)
            if len(body) < size:
                return None
            key = int.from_bytes((mask * (size // 4 + 1))[:size], "big")
            body = (int.from_bytes(body, "big") ^ key).to_bytes(size, "big") if size else b""
            if opcode >= 8:
                return opcode, body
            first = opcode or first
            message += body
            if head[0] & 128:
                return first, message


class RoomServiceStub:
    SETTINGS = _SETTINGS  # the same names and values as in wrangler.toml

    def __init__(self, log_path=None, port=0, **settings):
        self.settings = dict(self.SETTINGS, **settings)
        self.log_path, self.rooms, self._calls = log_path, {}, []
        self._news = threading.Condition(threading.RLock())
        self._requests, self._closing, self._t0 = 0, False, time.monotonic()
        # for write_config(path, key=stub.key): the games then seal their calls, as they do on Windows XP
        self._private_key = secrets.token_bytes(32)
        self.key = base64.b64encode(sealed_calls.x25519(self._private_key)).decode()
        # a bad connection, read for every call: the answer comes this much later, and `lose(name, n)` is asked
        # whether the n-th call of that name gets lost ("request": it never arrives, "answer": only its answer does)
        self.delay_s = 0.0
        self.lose = lambda name, n: None
        # the way between the players: None = as it is, "blocked" = nothing gets through, or the settings of a Forwarder
        self.direct, self.forwarders = None, []
        self.direct_of = {}  # joiner's name -> the same for this one only
        self.lines = {}  # player's name, the host's too -> the Line of that player, between the players and to the relay
        # the relay: relay_full = its share of the day is used up; relay_log = dicts with t, pair, side, ev
        # ("open", "refused", "message" with size, "close" with reason)
        self.relay_full, self.relay_log, self.relayed, self._pairs = False, [], 0, {}
        # the calls (or "relay") that are answered with 300 open brackets, which is more than a JSON reader takes
        self.garbled = set()
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *args):
                pass

            def reply(self, status, body, seal=None):
                raw = json.dumps({"status": status, "body": body} if seal else body).encode()
                if self.path[4:] in stub.garbled:
                    raw, seal = b"[" * 300, None
                raw = seal(raw) if seal else raw
                self.send_response(200 if seal else status)
                self.send_header("Content-Type", sealed_calls.TYPE if seal else "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/v1/relay":
                    self.close_connection = True
                    try:
                        return stub._relay(self)
                    except (OSError, ValueError):
                        return None
                name = self.path[4:] if self.path.startswith("/v1/") else ""
                self.reply(405 if name in CALLS else 404, {"error": "post_only" if name in CALLS else "not_found"})

            def do_POST(self):
                size = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(size)
                name = self.path[4:] if self.path.startswith("/v1/") else ""
                if name not in CALLS:
                    return self.reply(404, {"error": "not_found"})
                if size > MAX_BODY:
                    return self.reply(413, {"error": "too_large"})
                seal = None
                if self.headers.get("Content-Type") == sealed_calls.TYPE:
                    try:
                        raw, seal = sealed_calls.open_call(stub._private_key, self.path, raw)
                    except sealed_calls.BadSeal:
                        return self.reply(400, {"error": "bad_seal"})
                try:
                    status, body = stub._serve(name, raw, seal is not None)
                    if status:
                        return self.reply(status, body, seal)
                except OSError:
                    pass
                self.close_connection = True  # lost: the game sees the connection end without an answer

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 64
            connections = set()

            def process_request(self, request, client_address):
                self.connections.add(request)
                super().process_request(request, client_address)

            def shutdown_request(self, request):
                self.connections.discard(request)
                super().shutdown_request(request)

            def handle_error(self, request, client_address):
                pass  # a game that was closed in the middle of a call

        self._server = Server(("127.0.0.1", port), Handler)
        self.port = self._server.server_address[1]
        self.url = "http://127.0.0.1:%d" % self.port

    # ------------------------------------------------------------- for the tests

    def start(self):
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()
        return self

    def stop(self):
        with self._news:
            self._closing = True
            self._news.notify_all()
            sockets = [s for pair in self._pairs.values() for s in pair["sockets"].values()]
        for sock in sockets:
            sock.close(1001, "going away")
        for forwarder in self.forwarders:
            forwarder.close()
        self._server.shutdown()
        self._server.server_close()
        for connection in list(self._server.connections):  # the games keep theirs open between calls
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def down(self):
        """The service is gone, and its rooms with it: no call gets an answer."""
        self.lose = lambda name, n: "request"
        self.forget_rooms()

    def up(self):
        self.lose = lambda name, n: None

    def forget_rooms(self):
        with self._news:
            self.rooms.clear()
            self._news.notify_all()

    def write_config(self, path, **entry):
        """A rendezvous.json with this service as its only server."""
        server = dict({"name": "HarnessRooms", "kind": "rooms", "url": self.url}, **entry)
        with open(path, "w", encoding="ascii", newline="\n") as f:
            json.dump({"servers": [server]}, f, indent=1)
        return path

    def events(self, name=None):
        """The calls so far: dicts with t, ev (the call's name), sealed, fields (as sent), status, answer and
        lost: "request" or "answer" when that got lost."""
        with self._news:
            return [dict(c) for c in self._calls if name in (None, c["ev"])]

    def open_rooms(self):
        with self._news:
            self._sweep()
            return {i: dict({k: r[k] for k in ("name", "hostName", "listed", "campaign")}, joins=len(r["joins"]))
                    for i, r in self.rooms.items()}

    def wait_room(self, host_name, after=(), timeout=30.0):
        """The id of a room by this host that is not `after` (an id or several), or None."""
        after = (after,) if isinstance(after, str) else after
        deadline = time.monotonic() + timeout
        with self._news:
            while True:
                hits = [i for i, r in self.rooms.items() if r["hostName"] == host_name and i not in after]
                if hits or time.monotonic() >= deadline:
                    return hits[0] if hits else None
                self._news.wait(0.1)

    def vanish(self, room_id, player="Vanished", leave=False):
        """Joins as a player whose game then disappears: the host gets an offer and never hears more. With leave=True
        the player gives the place back, as a game does whose player cancels. Returns False when the join is refused."""
        with self._news:
            room = self.rooms[room_id]
            fields = {"roomId": room_id, "player": player, "version": room["version"], "modHash": room["modHash"],
                      "passwordProof": room["passwordProof"], "attempt": ""}
            status, join = self._joins_create(**fields)
            if status != 200:
                return False
            offer = "a=ice-ufrag:gone\r\na=ice-pwd:%s\r\na=candidate:1 1 UDP 2122317823 127.0.0.1 9 typ host\r\n" \
                    "a=end-of-candidates\r\n" % secrets.token_hex(12)
            key = base64.b64encode(b"\x09" + bytes(31)).decode()
            self._joins_offer(join["joinToken"], offer, key)
            while leave and not self.rooms[room_id]["joins"][join["joinId"]]["answer"]:
                self._news.wait(0.1)
            if leave:
                self._joins_close(join["joinToken"])
            return True

    def relay_messages(self, side=None):
        with self._news:
            return [e["size"] for e in self.relay_log if e["ev"] == "message" and side in (None, e["side"])]

    def end_relays(self, reason):
        """The relay ends the running games, for example with "daily_limit"."""
        with self._news:
            sockets = [s for pair in self._pairs.values() for s in pair["sockets"].values()]
        for sock in sockets:
            sock.close(CLOSE_CODES[reason], reason)

    def _between(self, sender, receiver):
        return [(self.lines[name], out) for name, out in ((sender, 1), (receiver, 0)) if name in self.lines]

    def _on_the_way(self, description, joiner, lines=()):
        """A player's addresses as the other one gets them, with `direct` and the players' lines applied."""
        direct = self.direct_of.get(joiner, self.direct)
        if direct is None and not lines:
            return description

        def replace(match):
            settings = {} if direct == "blocked" else dict(direct or {"lines": lines}, target=(match.group(2), int(match.group(3))))
            self.forwarders.append(Forwarder(**settings))
            return "%s 127.0.0.1 %d " % (match.group(1), self.forwarders[-1].port)
        return re.sub(r"(a=candidate:\S+ \d+ \S+ \d+) (\S+) (\d+) ", replace, description)

    # ------------------------------------------------------------- the relay

    def _relay(self, handler):
        ticket = re.sub(r"^Bearer ", "", handler.headers.get("Authorization") or "")
        with self._news:
            found = [(i, side) for i, p in self._pairs.items() for side in ("host", "joiner") if p[side] == ticket]
            pair = self._pairs[found[0][0]] if found else None
            pair_id, side = found[0] if found else (None, None)
            other = "joiner" if side == "host" else "host"
            partner = pair and pair["sockets"].get(other)

            def note(ev, **more):
                self.relay_log.append(dict(more, t=round(time.monotonic() - self._t0, 3), pair=pair_id, side=side, ev=ev))
            if (handler.headers.get("Upgrade") or "").lower() != "websocket":
                return handler.reply(426, {"error": "websocket_only"})
            if not pair:
                return handler.reply(403, {"error": "bad_ticket"})
            if (self.relay_full or "relay" in self.garbled) and not partner:
                note("refused")
                return handler.reply(503, {"error": "relay_full"})
            accept = base64.b64encode(hashlib.sha1((handler.headers["Sec-WebSocket-Key"]
                                                    + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
            handler.connection.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                                        "Sec-WebSocket-Accept: %s\r\n\r\n" % accept).encode())
            sock = RelaySocket(handler.connection, handler.rfile)
            old, pair["sockets"][side] = pair["sockets"].get(side), sock
            note("open")
            if partner:
                pair["since"] = pair["since"] or self._now()
        if old:
            old.close(CLOSE_CODES["replaced"], "replaced")
        if partner:
            for s in (partner, sock):
                s.send(1, b'{"partner":true}')
        else:
            threading.Timer(self.settings["RELAY_ALONE_MS"] / 1000.0, self._alone, (pair, side, sock)).start()
        reason, s = "gone", self.settings
        lines = self._between(pair["names"][side], pair["names"][other])

        def deliver(to, body):
            while any(line.cut for line, _ in lines) and to.open:
                time.sleep(0.02)
            to.send(2, body)
        pipe = Pipe(deliver)
        while sock.open:
            try:
                got = sock.read()
            except OSError:
                break
            if got is None or got[0] == 8:
                reason = "left" if got else "gone"
                break
            opcode, body = got
            if opcode == 1 and body == b"ping":
                sock.send(1, b"pong")
                continue
            if opcode not in (1, 2):
                continue
            with self._news:
                note("message", size=len(body))
                now, both = self._now(), list(pair["sockets"].values())
                minute = pair["minute"]
                if now - minute[0] > 60000:
                    minute[:] = [now, 0, 0]
                minute[1] += 1
                minute[2] += len(body)
                began = pair["since"] and now - pair["since"] >= s["RELAY_BEGAN_MS"] and not pair["began"]
                if began:
                    pair["began"] = True
                    self.relayed += 1
                to = pair["sockets"].get(other)
            too = "too_large" if len(body) > s["RELAY_MAX_MESSAGE_BYTES"] else "too_many_messages" if \
                minute[1] > s["RELAY_MAX_MESSAGES_PER_MINUTE"] or minute[2] > s["RELAY_MAX_BYTES_PER_MINUTE"] else None
            if too:
                for one in both:
                    one.close(CLOSE_CODES[too], too)
                break
            if opcode == 2 and to:
                pipe.put(over(lines, len(body), tcp=True), to, body)
        pipe.close()
        sock.close(1000, "")
        with self._news:
            note("close", reason=reason)
            here = pair["sockets"].get(side) is sock
            if here:
                del pair["sockets"][side]
                pair["since"] = 0
            partner = here and pair["sockets"].get(other)
        if partner:
            partner.send(1, b'{"partner":false}')
            threading.Timer(s["RELAY_ALONE_MS"] / 1000.0, self._alone, (pair, other, partner)).start()

    def _alone(self, pair, side, sock):
        with self._news:
            alone = pair["sockets"].get(side) is sock and len(pair["sockets"]) == 1
        if alone:
            sock.close(CLOSE_CODES["no_partner"], "no_partner")

    # ------------------------------------------------------------- the service

    def _serve(self, name, raw, sealed=False):
        with self._news:
            n = sum(c["ev"] == name for c in self._calls)
            record = {"t": round(time.monotonic() - self._t0, 3), "ev": name, "sealed": sealed, "fields": None, "status": 0,
                      "answer": None}
            self._calls.append(record)
        lost = record["lost"] = self.lose(name, n)
        if self.delay_s:
            time.sleep(self.delay_s)
        try:
            fields = json.loads(raw.decode("utf-8"))
        except ValueError:
            fields = None
        record["fields"] = fields
        if lost != "request":
            record["status"], record["answer"] = self._answer(name, fields)
        if self.log_path:
            with self._news, open(self.log_path, "a", encoding="ascii", newline="\n") as f:
                f.write(json.dumps(record) + "\n")
        return (0, None) if lost else (record["status"], record["answer"])

    def _answer(self, name, given):
        if not isinstance(given, dict):
            return refuse(400, "bad_json")
        fields = {}
        for field, check in CALLS[name].items():
            try:
                fields[field] = check(given[field] if field in given and given[field] is not None else self._absent(given, field))
            except BadField:
                return refuse(400, "bad_field", field=field)
        with self._news:
            self._requests += 1
            self._sweep()
            return getattr(self, "_" + name.replace("/", "_"))(**fields)

    @staticmethod
    def _absent(given, field):
        if field in given:  # null is not the same as a field that is left out
            raise BadField()
        return None

    def _now(self):
        return time.monotonic() * 1000

    def _host_poll_ms(self):
        s = self.settings
        return s["SLOW_POLL_MS"] if self._requests > s["SLOW_POLL_ABOVE_REQUESTS"] else s["POLL_MS"]

    def _sweep(self):
        now, s = self._now(), self.settings
        alive = max(s["ROOM_ALIVE_MS"], 3 * self._host_poll_ms(), s["HOLD_MS"] + 2 * self._host_poll_ms())
        for room_id, room in list(self.rooms.items()):
            if now - room["lastPoll"] > alive:
                del self.rooms[room_id]
                continue
            for join_id, join in list(room["joins"].items()):
                quiet = not join["answer"] and now - join["lastPoll"] > s["ROOM_ALIVE_MS"]
                if quiet or now - join["created"] > s["JOIN_LIFE_MS"]:
                    del room["joins"][join_id]
        self._news.notify_all()

    def _host_room(self, token):
        room = self.rooms.get(token.split(".")[0])
        return room if room and room["hostToken"] == token else None

    def _join_of(self, token):
        parts = token.split(".")
        room = self.rooms.get(parts[0])
        join = room["joins"].get(parts[1]) if room and len(parts) == 3 else None
        return (room, join) if join and join["token"] == token else (None, None)

    def _hold(self, of, ready):
        """Waits for ready() for as long as a poll is held. A newer poll of the same player ends an older one."""
        turn = of["turn"] = of.get("turn", 0) + 1
        self._news.notify_all()
        end = time.monotonic() + self.settings["HOLD_MS"] / 1000.0
        while not ready() and of["turn"] == turn and not self._closing and time.monotonic() < end:
            self._news.wait(max(0.0, end - time.monotonic()))

    def _key(self):
        return 200, {"key": self.key}

    @staticmethod
    def _players(room):
        return (room["players"] or 1) + sum(not j["refused"] for j in room["joins"].values())

    def _rooms_list(self, version, modHash):
        rooms = []
        for room_id, r in self.rooms.items():
            if not r["listed"] or (r["players"] is None and self._players(r) >= r["maxPlayers"]):
                continue
            if (version and r["version"] != version) or (modHash and r["modHash"] != modHash):
                continue
            rooms.append({"roomId": room_id, "name": r["name"], "hostName": r["hostName"], "region": r["region"],
                          "campaign": r["campaign"], "players": self._players(r), "maxPlayers": r["maxPlayers"],
                          "passwordRequired": r["passwordProof"] != "", "salt": r["salt"], "version": r["version"],
                          "modHash": r["modHash"]})
            if r["running"]:
                rooms[-1]["running"] = True
        return 200, {"rooms": rooms[:128]}

    def _rooms_create(self, **fields):
        if fields["passwordProof"] and not fields["salt"]:
            return refuse(400, "bad_field", field="salt")
        for room_id, r in self.rooms.items():
            if fields["attempt"] and (r["attempt"], r["hostKey"]) == (fields["attempt"], fields["hostKey"]):
                return 200, {"roomId": room_id, "hostToken": r["hostToken"], "pollMs": self._host_poll_ms()}
        if len(self.rooms) >= self.settings["MAX_ROOMS"]:
            return refuse(503, "too_many_rooms")
        room_id = secrets.token_urlsafe(9)
        token = "%s.%s" % (room_id, secrets.token_urlsafe(24))
        self.rooms[room_id] = dict(fields, hostToken=token, lastPoll=self._now(), joins={}, wrong=[0, 0])
        self._news.notify_all()
        return 200, {"roomId": room_id, "hostToken": token, "pollMs": self._host_poll_ms()}

    def _rooms_poll(self, hostToken, wait, players, running):
        room = self._host_room(hostToken)
        if not room:
            return refuse(404, "room_not_found")
        room["lastPoll"] = self._now()
        room.update({k: v for k, v in (("players", players), ("running", running)) if v is not None})

        def offers():
            return [{"joinId": i, "player": j["player"], "offer": j["offer"], "joinerKey": j["joinerKey"], "relay": j["hostRelay"]}
                    for i, j in room["joins"].items() if j["offer"] and not j["answer"] and not j["refused"]]
        if wait:
            self._hold(room, lambda: offers() or self._host_room(hostToken) is not room)
            if self._host_room(hostToken) is not room:
                return refuse(404, "room_not_found")
        poll_ms = self._host_poll_ms()
        return 200, {"joins": offers(), "pollMs": poll_ms if not wait or poll_ms > self.settings["POLL_MS"] else 0}

    def _rooms_answer(self, hostToken, joinId, answer):
        room = self._host_room(hostToken)
        if not room:
            return refuse(404, "room_not_found")
        room["lastPoll"] = self._now()
        join = room["joins"].get(joinId)
        if not join or not join["offer"] or join["refused"]:
            return refuse(404, "join_not_found")
        join["answer"] = self._on_the_way(answer, join["player"], self._between(join["player"], room["hostName"]))
        self._news.notify_all()
        return 200, {}

    def _rooms_arrived(self, hostToken, joinId, players, direct):
        room = self._host_room(hostToken)
        if not room:
            return refuse(404, "room_not_found")
        room.update(lastPoll=self._now(), players=players)
        room["joins"].pop(joinId, None)
        self._news.notify_all()
        return 200, {}

    def _rooms_refuse(self, hostToken, joinId, reason):
        room = self._host_room(hostToken)
        join = room["joins"].get(joinId) if room else None
        if not join or not join["offer"] or join["answer"]:
            return refuse(404, "join_not_found")
        room["lastPoll"], join["refused"] = self._now(), reason
        self._news.notify_all()
        return 200, {}

    def _rooms_connected(self, hostToken, joinId):
        room = self._host_room(hostToken)
        join = room["joins"].get(joinId) if room else None
        return (200, {}) if join and join["answer"] else refuse(404, "join_not_found")

    def _rooms_drop(self, hostToken, joinId):
        room = self._host_room(hostToken)
        if not room or not room["joins"].pop(joinId, None):
            return refuse(404, "join_not_found")
        self._news.notify_all()
        return 200, {}

    def _rooms_close(self, hostToken):
        if not self._host_room(hostToken):
            return refuse(404, "room_not_found")
        del self.rooms[hostToken.split(".")[0]]
        self._news.notify_all()
        return 200, {}

    def _joins_create(self, roomId, player, version, modHash, passwordProof, attempt):
        room = self.rooms.get(roomId)
        if not room:
            return refuse(404, "room_not_found")
        if room["version"] != version:
            return refuse(403, "incompatible_version")
        if room["modHash"] != modHash:
            return refuse(403, "incompatible_mods")
        now = self._now()
        if now - room["wrong"][0] > 60000:
            room["wrong"] = [now, 0]
        if room["wrong"][1] >= self.settings["WRONG_PASSWORDS_PER_MINUTE"]:
            return refuse(429, "too_many_tries")
        if room["passwordProof"] != passwordProof:
            if not passwordProof:
                return refuse(403, "wrong_password", salt=room["salt"])
            room["wrong"][1] += 1
            return refuse(403, "wrong_password")
        for join_id, join in room["joins"].items():
            if attempt and join["attempt"] == attempt:
                return self._joined(room, join_id, join)
        if self._players(room) >= room["maxPlayers"]:
            return refuse(409, "room_full")
        join_id = secrets.token_urlsafe(9)
        join = {"token": "%s.%s.%s" % (roomId, join_id, secrets.token_urlsafe(24)), "player": player, "created": now,
                "lastPoll": now, "offer": "", "joinerKey": "", "answer": "", "refused": "", "attempt": attempt,
                "relay": None, "hostRelay": None}
        if not self.relay_full:
            join.update(relay=secrets.token_urlsafe(24), hostRelay=secrets.token_urlsafe(24))
            self._pairs[join_id] = {"host": join["hostRelay"], "joiner": join["relay"], "sockets": {}, "since": 0,
                                    "began": False, "minute": [0, 0, 0],
                                    "names": {"host": room["hostName"], "joiner": player}}
        room["joins"][join_id] = join
        return self._joined(room, join_id, join)

    def _joined(self, room, join_id, join):
        return 200, {"joinId": join_id, "joinToken": join["token"], "hostKey": room["hostKey"], "hostName": room["hostName"],
                     "pollMs": self.settings["JOIN_POLL_MS"], "relay": join["relay"]}

    def _joins_offer(self, joinToken, offer, joinerKey):
        room, join = self._join_of(joinToken)
        if not join:
            return refuse(404, "join_not_found")
        if join["offer"]:
            return refuse(409, "already_offered")
        join.update(offer=self._on_the_way(offer, join["player"], self._between(room["hostName"], join["player"])),
                    joinerKey=joinerKey, lastPoll=self._now())
        self._news.notify_all()
        return 200, {}

    def _joins_poll(self, joinToken, wait):
        _, join = self._join_of(joinToken)
        if not join:
            return refuse(404, "join_not_found")
        join["lastPoll"] = self._now()
        if wait and not join["answer"] and not join["refused"]:
            self._hold(join, lambda: join["answer"] or join["refused"] or self._join_of(joinToken)[1] is not join)
            if self._join_of(joinToken)[1] is not join:
                return refuse(404, "join_not_found")
        if join["refused"]:
            return refuse(409, "refused", reason=join["refused"])
        if join["answer"]:
            return 200, {"answer": join["answer"]}
        return 200, {"waiting": True, "pollMs": 0 if wait else self.settings["JOIN_POLL_MS"]}

    def _joins_close(self, joinToken):
        room, join = self._join_of(joinToken)
        if not join:
            return refuse(404, "join_not_found")
        del room["joins"][joinToken.split(".")[1]]
        self._news.notify_all()
        return 200, {}
