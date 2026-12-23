"""A stand-in for the room service (tools/room_service) on 127.0.0.1, so that no test needs the real one.

It answers the same calls the same way. tools/room_service/check_local.py checks both with the same rows:
    py -3 tools/room_service/check_local.py            the real service, run on this machine
    py -3 tools/room_service/check_local.py --stub     this file

events(name) is what the games called, sent and got. hold_back / lose / delay_s stand for a bad connection."""

import base64
import json
import os
import re
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_SETTINGS = {"POLL_MS": 3000, "SLOW_POLL_MS": 10000, "SLOW_POLL_ABOVE_REQUESTS": 90000, "JOIN_POLL_MS": 1000,
            "HOLD_MS": 20000, "ROOM_ALIVE_MS": 30000, "JOIN_LIFE_MS": 60000, "MAX_ROOMS": 500,
            "WRONG_PASSWORDS_PER_MINUTE": 10}
MAX_BODY = 20 * 1024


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


KEY = match(r"[A-Za-z0-9+/_-]{43}=?")
SECRET = match(r"[A-Za-z0-9+/_=-]{1,128}", "")
TOKEN = match(r"[A-Za-z0-9_.-]{1,128}")
ID = match(r"[A-Za-z0-9_-]{1,32}")
ATTEMPT = match(r"[A-Za-z0-9_-]{1,32}", "")
DESCRIPTION = exact(8192)

CALLS = {
    "rooms/list": {"version": exact(64, ""), "modHash": exact(8192, "")},
    "rooms/create": {"name": shown(48, "Game"), "hostName": shown(32, "Host"), "region": shown(32, ""),
                     "campaign": flag(False), "listed": flag(True), "maxPlayers": player_count, "version": exact(64),
                     "modHash": exact(8192), "salt": SECRET, "passwordProof": SECRET, "hostKey": KEY, "attempt": ATTEMPT},
    "rooms/poll": {"hostToken": TOKEN, "wait": flag(False)},
    "rooms/answer": {"hostToken": TOKEN, "joinId": ID, "answer": DESCRIPTION},
    "rooms/connected": {"hostToken": TOKEN, "joinId": ID},
    "rooms/drop": {"hostToken": TOKEN, "joinId": ID},
    "rooms/close": {"hostToken": TOKEN},
    "joins/create": {"roomId": ID, "player": shown(32, "Player"), "version": exact(64), "modHash": exact(8192),
                     "passwordProof": SECRET, "attempt": ATTEMPT},
    "joins/offer": {"joinToken": TOKEN, "offer": DESCRIPTION, "joinerKey": KEY},
    "joins/poll": {"joinToken": TOKEN, "wait": flag(False)},
    "joins/close": {"joinToken": TOKEN},
}


def refuse(status, error, **more):
    return status, dict(error=error, **more)


class RoomServiceStub:
    SETTINGS = _SETTINGS  # the same names and values as in wrangler.toml

    def __init__(self, log_path=None, port=0, **settings):
        self.settings = dict(self.SETTINGS, **settings)
        self.log_path, self.rooms, self._calls = log_path, {}, []
        self._news = threading.Condition(threading.RLock())
        self._requests, self._closing, self._t0 = 0, False, time.monotonic()
        # a bad connection, read for every call: the answer comes this much later, and `lose(name, n)` is asked
        # whether the n-th call of that name gets lost ("request": it never arrives, "answer": only its answer does)
        self.delay_s = 0.0
        self.lose = lambda name, n: None
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def log_message(self, *args):
                pass

            def reply(self, status, body):
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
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
                try:
                    status, body = stub._serve(name, raw)
                    if status:
                        return self.reply(status, body)
                except OSError:
                    pass
                self.close_connection = True  # lost: the game sees the connection end without an answer

        class Server(ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 64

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
        self._server.shutdown()
        self._server.server_close()

    def write_config(self, path, **entry):
        """A rendezvous.json with this service as its only server."""
        server = dict({"name": "HarnessRooms", "kind": "rooms", "url": self.url}, **entry)
        with open(path, "w", encoding="ascii", newline="\n") as f:
            json.dump({"servers": [server]}, f, indent=1)
        return path

    def events(self, name=None):
        """The calls so far: dicts with t, ev (the call's name), fields (as sent), status and answer."""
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

    # ------------------------------------------------------------- the service

    def _serve(self, name, raw):
        with self._news:
            n = sum(c["ev"] == name for c in self._calls)
            record = {"t": round(time.monotonic() - self._t0, 3), "ev": name, "fields": None, "status": 0, "answer": None}
            self._calls.append(record)
        lost = self.lose(name, n)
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
                f.write(json.dumps(dict(record, lost=lost)) + "\n")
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

    def _rooms_list(self, version, modHash):
        rooms = []
        for room_id, r in self.rooms.items():
            if not r["listed"] or len(r["joins"]) >= r["maxPlayers"] - 1:
                continue
            if (version and r["version"] != version) or (modHash and r["modHash"] != modHash):
                continue
            rooms.append({"roomId": room_id, "name": r["name"], "hostName": r["hostName"], "region": r["region"],
                          "campaign": r["campaign"], "players": 1 + len(r["joins"]), "maxPlayers": r["maxPlayers"],
                          "passwordRequired": r["passwordProof"] != "", "salt": r["salt"], "version": r["version"],
                          "modHash": r["modHash"]})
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

    def _rooms_poll(self, hostToken, wait):
        room = self._host_room(hostToken)
        if not room:
            return refuse(404, "room_not_found")
        room["lastPoll"] = self._now()

        def offers():
            return [{"joinId": i, "player": j["player"], "offer": j["offer"], "joinerKey": j["joinerKey"], "relay": j["hostRelay"]}
                    for i, j in room["joins"].items() if j["offer"] and not j["answer"]]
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
        if not join or not join["offer"]:
            return refuse(404, "join_not_found")
        join["answer"] = answer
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
        if len(room["joins"]) >= room["maxPlayers"] - 1:
            return refuse(409, "room_full")
        join_id = secrets.token_urlsafe(9)
        join = {"token": "%s.%s.%s" % (roomId, join_id, secrets.token_urlsafe(24)), "player": player, "created": now,
                "lastPoll": now, "offer": "", "joinerKey": "", "answer": "", "attempt": attempt,
                "relay": secrets.token_urlsafe(24), "hostRelay": secrets.token_urlsafe(24)}
        room["joins"][join_id] = join
        return self._joined(room, join_id, join)

    def _joined(self, room, join_id, join):
        return 200, {"joinId": join_id, "joinToken": join["token"], "hostKey": room["hostKey"], "hostName": room["hostName"],
                     "pollMs": self.settings["JOIN_POLL_MS"], "relay": join["relay"]}

    def _joins_offer(self, joinToken, offer, joinerKey):
        _, join = self._join_of(joinToken)
        if not join:
            return refuse(404, "join_not_found")
        if join["offer"]:
            return refuse(409, "already_offered")
        join.update(offer=offer, joinerKey=joinerKey, lastPoll=self._now())
        self._news.notify_all()
        return 200, {}

    def _joins_poll(self, joinToken, wait):
        _, join = self._join_of(joinToken)
        if not join:
            return refuse(404, "join_not_found")
        join["lastPoll"] = self._now()
        if wait and not join["answer"]:
            self._hold(join, lambda: join["answer"] or self._join_of(joinToken)[1] is not join)
            if self._join_of(joinToken)[1] is not join:
                return refuse(404, "join_not_found")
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
