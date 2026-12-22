"""Local check of the room service (src/index.js): runs it under `wrangler dev` with a mock relay API.

Nothing leaves this machine. Each group of rows gets its own service, started with `npx --offline wrangler@4.173.1 dev`
(from the npm cache; --offline makes npx fail rather than download) on 127.0.0.1 with storage in a temporary folder, and
short times given with `--var`. The groups run at the same time. Prints one PASS or FAIL line per row.

    py -3 tools/room_service/check_local.py

Exit status 0 when every row passes, 1 otherwise.
"""
import base64
import http.client
import http.server
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time

SERVICE_DIR = os.path.dirname(os.path.abspath(__file__))
WRANGLER = "wrangler@4.173.1"
VERSION, MODS = "2.0.302.0", "mods-hash-1"
SALT, PROOF = "c2FsdHNhbHRzYWx0", "cHJvb2Y="
HOST_KEY = base64.b64encode(b"H" * 32).decode()
JOINER_KEY = base64.b64encode(b"J" * 32).decode()
HOST_ADDRESS, JOINER_ADDRESS = "203.0.113.7", "198.51.100.9"
OFFER = "a=candidate:1 1 UDP 1 %s 40000 typ host\r\n" % JOINER_ADDRESS
ANSWER = "a=candidate:1 1 UDP 1 %s 50000 typ srflx\r\n" % HOST_ADDRESS
TURN_USER, TURN_PASSWORD, TURN_SECRET = "g1:user", "relay-password", "k1-turn-secret"
ALIVE_S = 1.5
JOIN_LIFE_S = 4.0


class Fail(Exception):
    pass


def expect(cond, what):
    if not cond:
        raise Fail(what)


def expect_eq(got, want, what):
    if got != want:
        raise Fail("%s: got %r, want %r" % (what, got, want))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# ---------------------------------------------------------------- mock relay API

class MockRelay:
    """Answers the credential call like Cloudflare's TURN service does, records each one, and can be told to fail."""

    def __init__(self):
        self.calls, self.fail = [], False
        mock = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                mock.calls.append((self.path, self.headers.get("Authorization"), json.loads(body)))
                turn = {"urls": ["turn:turn.example:3478?transport=udp", "turn:turn.example:3478?transport=tcp",
                                 "turns:turn.example:5349?transport=tcp", "turn:turn.example:443?transport=udp"],
                        "username": TURN_USER, "credential": TURN_PASSWORD}
                data = json.dumps({"iceServers": [{"urls": ["stun:stun.example:3478"]}, turn]}).encode()
                self.send_response(500 if mock.fail else 201)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self._server.server_address[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def close(self):
        self._server.shutdown()
        self._server.server_close()


# ---------------------------------------------------------------- wrangler dev

class Service:
    """The room service under `wrangler dev`. Every answer it gives is kept in `answers`."""

    def __init__(self, work_dir, label, relay=None, **variables):
        self.dir, self.label, self.answers, self._ip, self._starts = work_dir, label, [], 0, 0
        self.vars = {"POLL_MS": 300, "SLOW_POLL_MS": 500, "JOIN_POLL_MS": 100, "ROOM_ALIVE_MS": int(ALIVE_S * 1000),
                     "JOIN_LIFE_MS": int(JOIN_LIFE_S * 1000), "RELAY_ENABLED": "true" if relay else "false",
                     "TURN_KEY_ID": "key-id", "TURN_KEY_API_TOKEN": TURN_SECRET,
                     "RELAY_API": relay.base if relay else "http://127.0.0.1:9"}
        self.vars.update(variables)
        self.start()

    def start(self):
        self._starts += 1
        self.port = free_port()
        self.log_path = os.path.join(self.dir, "wrangler-%s-%d.log" % (self.label, self._starts))
        npx = shutil.which("npx.cmd" if os.name == "nt" else "npx") or "npx"
        cmd = [npx, "--offline", WRANGLER, "dev", "--ip", "127.0.0.1", "--port", str(self.port), "--inspector-port",
               str(free_port()), "--show-interactive-dev-session=false", "--persist-to", os.path.join(self.dir, self.label)]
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

    def raw(self, method, path, body, ip=None):
        if ip is None:  # one rate-limit bucket per request
            self._ip += 1
            ip = "10.78.%d.%d" % (self._ip // 250, self._ip % 250 + 1)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        try:
            conn.request(method, path, body=body, headers={"CF-Connecting-IP": ip, "Content-Type": "application/json"})
            resp = conn.getresponse()
            return resp.status, resp.read().decode()
        finally:
            conn.close()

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

    # the calls most rows make
    def host(self, **fields):
        room = dict(name="Room", hostName="Host player", region="EU", version=VERSION, modHash=MODS, hostKey=HOST_KEY)
        room.update(fields)
        return self.ok("rooms/create", **room)

    def join_fields(self, room, **fields):
        return dict(dict(roomId=room["roomId"], player="Joiner", version=VERSION, modHash=MODS), **fields)

    def listed(self, **fields):
        return {r["roomId"]: r for r in self.ok("rooms/list", **fields)["rooms"]}


# ---------------------------------------------------------------- rows

def row_list(s, mock):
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


def row_join(s, mock):
    """a join passes the offer to the host and the answer to the joiner, and nothing else learns an address"""
    room, other = s.host(salt=SALT, passwordProof=PROOF), s.host()
    mock.calls.clear()
    join = s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF, player="Bob\n"))
    expect_eq((join["hostKey"], join["hostName"]), (HOST_KEY, "Host player"), "host key and name")
    expect_eq(join["relay"], {"servers": [{"host": "turn.example", "port": 3478}, {"host": "turn.example", "port": 443}],
                              "username": TURN_USER, "password": TURN_PASSWORD, "ttlSeconds": 86400}, "relay")
    expect_eq(mock.calls, [("/v1/turn/keys/key-id/credentials/generate-ice-servers", "Bearer " + TURN_SECRET,
                            {"ttl": 86400})], "relay API calls")
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins before the offer")
    expect_eq(s.ok("joins/poll", joinToken=join["joinToken"]), {"waiting": True, "pollMs": 100}, "poll before the answer")
    s.ok("joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    s.refused(409, "already_offered", "joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=JOINER_KEY)
    want = [{"joinId": join["joinId"], "player": "Bob", "offer": OFFER, "joinerKey": JOINER_KEY}]
    for _ in range(2):  # repeated until it is answered
        expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], want, "joins after the offer")
    expect_eq(s.ok("rooms/poll", hostToken=other["hostToken"])["joins"], [], "another host's joins")
    s.refused(404, "join_not_found", "rooms/answer", hostToken=other["hostToken"], joinId=join["joinId"], answer="x")
    s.ok("rooms/answer", hostToken=room["hostToken"], joinId=join["joinId"], answer=ANSWER)
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins after the answer")
    for _ in range(2):  # a lost reply can be asked for again
        expect_eq(s.ok("joins/poll", joinToken=join["joinToken"]), {"answer": ANSWER}, "poll after the answer")
    s.listed()
    for name, _, text in s.answers:
        expect(JOINER_ADDRESS not in text or name == "rooms/poll", "%s gave out the joiner's address" % name)
        expect(HOST_ADDRESS not in text or name == "joins/poll", "%s gave out the host's address" % name)


def row_refusals(s, mock):
    """a refused join gets no key, relay or token, and the host never sees it"""
    room = s.host(salt=SALT, passwordProof=PROOF)
    mock.calls.clear()
    good = dict(passwordProof=PROOF)
    for status, error, fields in (
            (404, "room_not_found", dict(good, roomId="nosuchroom")),
            (403, "incompatible_version", dict(good, version="2.0.1")),
            (403, "incompatible_mods", dict(good, modHash="other")),
            (403, "wrong_password", dict(passwordProof="d3Jvbmc=")),
            (403, "wrong_password", dict()),
            (403, "incompatible_version", dict(version="2.0.1", passwordProof="d3Jvbmc="))):
        body = s.refused(status, error, "joins/create", **s.join_fields(room, **fields))
        expect_eq(body, {"error": error}, "the whole refusal")
    expect_eq(mock.calls, [], "relay API calls")
    expect_eq(s.ok("rooms/poll", hostToken=room["hostToken"])["joins"], [], "joins")
    expect_eq(s.listed()[room["roomId"]]["players"], 1, "players")


def row_tries(s, mock):
    """ten wrong passwords in a minute close the room to more tries, and only that room"""
    room, other = s.host(salt=SALT, passwordProof=PROOF), s.host(salt=SALT, passwordProof=PROOF)
    for _ in range(12):  # asking without a password is not a try
        s.refused(403, "wrong_password", "joins/create", **s.join_fields(room))
    for _ in range(10):
        s.refused(403, "wrong_password", "joins/create", **s.join_fields(room, passwordProof="d3Jvbmc="))
    s.refused(429, "too_many_tries", "joins/create", **s.join_fields(room, passwordProof=PROOF))
    s.ok("joins/create", **s.join_fields(other, passwordProof=PROOF))


def row_places(s, mock):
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


def row_close(s, mock):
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


def row_bad_input(s, mock):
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
    for field, value in (("version", None), ("version", "v" * 65), ("version", 2), ("modHash", ""), ("hostKey", "short"),
                         ("maxPlayers", 1), ("maxPlayers", 5), ("maxPlayers", "2"), ("name", 7), ("listed", "yes"),
                         ("salt", "sp ace"), ("salt", None)):
        fields = dict(good, passwordProof=PROOF, salt=SALT)
        fields[field] = value
        if value is None:
            del fields[field]
        expect_eq(s.refused(400, "bad_field", "rooms/create", **fields)["field"], field, "field for %r" % (value,))
    room = s.host(name="\U0001F47D" * 60, hostName="\x00\n")
    entry = s.listed()[room["roomId"]]
    expect_eq((entry["name"], entry["hostName"]), ("\U0001F47D" * 48, "Host"), "cut name and empty host name")
    join = s.ok("joins/create", **s.join_fields(room))
    s.refused(400, "bad_field", "joins/offer", joinToken=join["joinToken"], offer="x" * 8193, joinerKey=JOINER_KEY)


def row_expiry(s, mock):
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


def row_relay_limits(s, mock):
    """the relay is given to two joins a day here, and a failing relay API does not stop a join"""
    mock.fail = True
    expect_eq(s.ok("joins/create", **s.join_fields(s.host()))["relay"], None, "relay while its API fails")
    mock.fail = False
    expect(s.ok("joins/create", **s.join_fields(s.host()))["relay"], "no relay for the second join")
    expect_eq(s.ok("joins/create", **s.join_fields(s.host()))["relay"], None, "relay for the third join")
    expect_eq(len(mock.calls), 2, "relay API calls")
    s.stop()
    s.start()
    expect_eq(s.ok("joins/create", **s.join_fields(s.host()))["relay"], None, "relay after a restart on the same day")


def row_rate(s, mock):
    """one address is slowed down and others are not"""
    seen = [s.call("joins/create", ip="10.99.0.1", roomId="nosuchroom", version=VERSION, modHash=MODS)[0] for _ in range(25)]
    expect_eq((seen[:20], seen[20:]), ([404] * 20, [429] * 5), "create calls from one address")
    expect_eq(s.call("rooms/list", ip="10.99.0.1")[0], 200, "list call from that address")
    expect_eq(s.call("joins/create", ip="10.99.0.2", roomId="nosuchroom", version=VERSION, modHash=MODS)[0], 404, "another address")


def row_restart_keeps(s, mock):
    """a restart keeps a waiting host's room and token, and forgets joins"""
    room = s.host(name="Kept", salt=SALT, passwordProof=PROOF)
    join = s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF))
    expect_eq(join["relay"], None, "relay while it is switched off")
    s.stop()
    s.start()
    expect_eq(s.listed().get(room["roomId"], {}).get("name"), "Kept", "name after the restart")
    s.ok("rooms/poll", hostToken=room["hostToken"])
    s.refused(404, "join_not_found", "joins/poll", joinToken=join["joinToken"])
    s.refused(403, "wrong_password", "joins/create", **s.join_fields(room, passwordProof="d3Jvbmc="))
    s.ok("joins/create", **s.join_fields(room, passwordProof=PROOF))


def row_restart_drops(s, mock):
    """a restart does not bring back a room whose host went away before it"""
    room = s.host()
    s.stop()
    time.sleep(ALIVE_S + 0.5)
    s.start()
    expect_eq(s.listed(), {}, "rooms after the restart")
    s.refused(404, "room_not_found", "rooms/poll", hostToken=room["hostToken"])


def row_slow_poll(s, mock):
    """above the day's request mark hosts are told to ask less often"""
    room = s.host()
    seen = [s.ok("rooms/poll", hostToken=room["hostToken"])["pollMs"] for _ in range(10)]
    expect_eq((seen[0], seen[-1]), (300, 500), "pollMs of the first and the last poll")


def row_room_cap(s, mock):
    """more rooms than the cap are refused"""
    rooms = [s.host() for _ in range(3 - len(s.listed()))]
    s.refused(503, "too_many_rooms", "rooms/create", version=VERSION, modHash=MODS, hostKey=HOST_KEY)
    s.ok("rooms/close", hostToken=rooms[0]["hostToken"])
    s.host()


# label -> does it use the relay, its settings, its rows. The groups run at the same time.
GROUPS = {
    "calls": (True, {"ROOM_ALIVE_MS": 60000, "JOIN_LIFE_MS": 60000},
              [row_list, row_join, row_refusals, row_tries, row_places, row_close, row_bad_input]),
    "times": (True, {}, [row_expiry]),
    "relay": (True, {"RELAY_PER_DAY": 2, "ROOM_ALIVE_MS": 60000}, [row_relay_limits, row_rate]),
    "keep": (False, {"ROOM_ALIVE_MS": 60000}, [row_restart_keeps]),
    "drop": (False, {"SAVE_SEEN_MS": 100}, [row_restart_drops]),
    "limits": (False, {"SLOW_POLL_ABOVE_REQUESTS": 5, "MAX_ROOMS": 3, "ROOM_ALIVE_MS": 60000}, [row_slow_poll, row_room_cap]),
}


def run_group(work_dir, label, results):
    uses_relay, settings, rows = GROUPS[label]
    mock = MockRelay() if uses_relay else None
    service = None
    try:
        service = Service(work_dir, label, mock, **settings)
        for row in rows:
            title = "%s: %s" % (label, row.__doc__.strip())
            try:
                row(service, mock)
                results.append((True, title))
            except Exception as err:  # a crash in one row must not stop the others
                results.append((False, "%s: %s%s" % (title, "" if isinstance(err, Fail) else type(err).__name__ + ": ", err)))
    except Exception as err:
        results.append((False, "%s: %s: %s" % (label, type(err).__name__, err)))
    finally:
        if service:
            service.stop()
        if mock:
            mock.close()


def main():
    work_dir = tempfile.mkdtemp(prefix="room-check-")
    print("wrangler logs in %s" % work_dir, flush=True)
    results = []
    threads = [threading.Thread(target=run_group, args=(work_dir, label, results)) for label in GROUPS]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for passed, title in sorted(results, key=lambda r: r[1]):
        print("%s %s" % ("PASS" if passed else "FAIL", title), flush=True)
    failed = sum(not passed for passed, _ in results)
    total = sum(len(rows) for _, _, rows in GROUPS.values())
    print("check_local: %d of %d rows passed" % (len(results) - failed, total), flush=True)
    return 0 if len(results) == total and not failed else 1


if __name__ == "__main__":
    sys.exit(main())
