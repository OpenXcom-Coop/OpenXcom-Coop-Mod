"""test_party_rooms.py: one public room brings in up to three players, and stays open until the game starts.

The service is room_service_stub.py on 127.0.0.1. One host and up to three guests. The first guest is connected directly,
the second one through the relay, because its direct way is blocked.

  open          the host's new room has four places, and nobody else can use the host's name
  address       the same for a guest who types the host's address. The guest reads why
  one_room      every guest comes in through the same room. After each one the room list and the answer on the local
                network say how many players are there. A game with all its players is still in the list and takes nobody
  same_name     somebody who uses a guest's name is refused before any address is passed on
  leave         a guest leaves the lobby: the others stay connected, the room is the same one with a free place, and the
                guest comes back into it
  vanish        the same for a guest whose game is killed: 15 seconds later its place is free, and its next game takes it
  start         the room stays open while the host is in the battle settings: a guest leaves and comes back through it. The
                start of the battle closes it
  battle        a guest's game disappears in the battle. The others stay connected, the host opens a room for the missing
                player, a stranger is refused, and the missing player comes back over it
  save          a room of a saved game has as many places as the save has players, and refuses every other name
  lan           a PRIVATE (UDP) room, which the service does not list: every guest finds it on the local network, by its row
                in the list or by the host's address. With the last place taken, the next one reads that the game is full

Only one game can hold the port for the local network, so each lane of the harness has its own (harness.LAN_PORT).

ONE run; exit 0 only all PASS, else 1."""

import json
import os
import socket
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import HARNESS_SLOT, LAN_PORT, TEST_ROOT
from repro_atom_kneel import skirmish_client_at_browser
from room_service_stub import RoomServiceStub
from test_join_checks_udp import listed
from test_room_service_battle import joined_ms
from test_room_service_lan import watch
import party
import session

GAMES = 4
PLACES = 4
SAVE = "rooms.sav"
OFFER = "a=ice-ufrag:gone\r\na=ice-pwd:%s\r\na=candidate:1 1 UDP 2122317823 127.0.0.1 9 typ host\r\na=end-of-candidates\r\n" % ("p" * 24)
GUEST_KEY = "CQAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="


class RoomParty(party.Party):
    """A party whose guests come through the host's public room. stub: the room service."""

    def __init__(self, tag, stub, players=3, **kw):
        self.stub, self.rooms, self.private = stub, [], False
        super().__init__(tag, players=players, transport="room", **kw)

    def _host_lobby(self, campaign):
        self.key = str(next(party.KEYS))
        self.host.ok({"cmd": "host_menu_host", "visibility": 1 if self.private else 2, "server": "TestSrv", "port": self.key,
                      "player": self.names[0], "password": ""})
        self.host.wait_for("the host's lobby", lambda: session.has_state(self.host, "LobbyMenu"), timeout=60)
        self.new_room()

    def new_room(self, timeout=30):
        room = self.stub.wait_room(self.names[0], after=self.rooms, timeout=timeout)
        if not room:
            raise AssertionError("the host opened no room within %d s" % timeout)
        self.rooms.append(room)
        return room

    def join_start(self, n):
        gc = self.seat(n)
        if not session.has_state(gc, "ServerList"):
            skirmish_client_at_browser(gc)
        if not listed(gc, self.rooms[-1], 20.0):
            raise AssertionError("the room is not in the list of %s" % self.names[n])
        if self.private and n % 2:
            return self.by_address(gc, self.names[n])
        gc.ok({"cmd": "server_list_join", "room": self.rooms[-1], "player": self.names[n]})

    def by_address(self, gc, name):
        gc.ok({"cmd": "server_list_direct_connect"})
        gc.wait_for("the window for the address", lambda: session.has_state(gc, "DirectConnect"))
        gc.ok({"cmd": "direct_connect_join", "ip": "127.0.0.1", "port": self.key, "network": "udp", "player": name})

    def to_menu(self, *games):
        for gc in games or self.all[1:] + [self.host]:
            gc.ok({"cmd": "disconnect_to_menu"})
            gc.wait_for("the main menu", lambda gc=gc: session.states_stripped(gc) == ["MainMenuState"] or None, timeout=60)

    def host_battle(self):
        self.kind = "battle"
        for gc in self.all:
            skirmish_client_at_browser(gc)
        self.host.ok({"cmd": "server_list_host"})
        self.host.wait_for("the host window", lambda: session.has_state(self.host, "HostMenu"))
        self._host_lobby(False)


def call(stub, name, **fields):
    """A call to the service as a game makes it. Returns (status, answer)."""
    request = urllib.request.Request(stub.url + "/v1/" + name, json.dumps(fields).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, json.load(answer)
    except urllib.error.HTTPError as e:
        return e.code, json.load(e)


def ask_for_place(stub, room, name):
    made = next(e["fields"] for e in stub.events("rooms/create") if (e["answer"] or {}).get("roomId") == room)
    return call(stub, "joins/create", roomId=room, player=name, version=made["version"], modHash=made["modHash"])


def stranger(stub, room, name):
    """Somebody asks for a place and sends an address. Returns what the host says: "answered", or the refusal."""
    status, join = ask_for_place(stub, room, name)
    if status != 200:
        return join["error"]
    call(stub, "joins/offer", joinToken=join["joinToken"], offer=OFFER, joinerKey=GUEST_KEY)
    status, answer = call(stub, "joins/poll", joinToken=join["joinToken"], wait=True)
    call(stub, "joins/close", joinToken=join["joinToken"])
    return answer.get("reason") or answer.get("error") or ("answered" if answer.get("answer") else "no answer")


def in_list(stub, room):
    """The room's "players/places" in the list of the service, None when it is not listed."""
    found = [r for r in call(stub, "rooms/list")[1]["rooms"] if r["roomId"] == room]
    return "%d/%d" % (found[0]["players"], found[0]["maxPlayers"]) if found else None


def on_lan(room):
    """The same from the host's answer on the local network."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as asker:
        asker.settimeout(0.5)
        for _ in range(6):
            try:
                asker.sendto(b'{"type":"OPENXCOM_LAN_DISCOVER","version":2}', ("127.0.0.1", LAN_PORT))
                answer = json.loads(asker.recv(2000))
                if answer.get("room_id") == room:
                    return "%s/%s" % (answer.get("players"), answer.get("max_players"))
            except OSError:
                pass
    return None


def settles(read, want, seconds=10.0):
    """[] as soon as read() is `want`, else what it was at the end."""
    end = time.monotonic() + seconds
    while True:
        got = read()
        if got == want:
            return []
        if time.monotonic() > end:
            return ["%r (want %r)" % (got, want)]
        time.sleep(0.1)


def said(what, fails):
    return ["%s: %s" % (what, f) for f in fails]


def shown_count(p, players, seconds=10.0):
    """The room is the first one, and list and local network say this many players."""
    room = p.rooms[0]
    want = "%d/%d" % (players, PLACES)
    return said("list with %d players" % players, settles(lambda: in_list(p.stub, room), want, seconds)) \
        + said("local network with %d players" % players, settles(lambda: on_lan(room), want)) \
        + ([] if room in p.stub.open_rooms() else ["with %d players the room is closed" % players])


def connected(p, seats):
    """Every one of these guests still has the lobby, with every name in it."""
    names = [p.names[0]] + [p.names[n] for n in seats]
    return [f for n in seats for f in said("lobby of %s" % p.names[n], settles(
        lambda n=n: [name for name in names if not any(name in str(r) for r in (p.seat(n).cmd({"cmd": "lobby_state"}).get("players") or []))], []))]


def name_in_use(p, name):
    answers = len(p.stub.events("rooms/answer"))
    fails = said("a stranger called %s" % name, settles(lambda: stranger(p.stub, p.rooms[0], name), "name_in_use", 0))
    if len(p.stub.events("rooms/answer")) != answers:
        fails.append("the host's address went to a stranger called %s" % name)
    return fails


def row_open(p):
    p.host_battle()
    return shown_count(p, 1) + name_in_use(p, p.names[0])


def row_address(p):
    gc, answers = p.seat(1), len(p.stub.events("rooms/answer"))
    p.by_address(gc, p.names[0])
    outcome, _, dialog = watch(gc)
    p.to_menu(gc)
    if outcome != "dialog" or "That player name is already in use." not in str(dialog[1]):
        return ["the guest with the host's name: %s %s" % (outcome, dialog)]
    return ["the guest was connected first"] if len(p.stub.events("rooms/answer")) != answers else []


def row_one_room(p):
    fails = []
    for n in range(1, p.players):
        p.join(n)
        fails += shown_count(p, n + 1)
        if fails:
            return fails
    if p.players == PLACES:
        fails += said("a fifth player", settles(lambda: stranger(p.stub, p.rooms[0], "Fifth"), "room_full", 0))
    ways = [(joined_ms(p.seat(n)) or (0, "no line"))[1].split(" ")[0].strip("(,") for n in range(1, p.players)]
    want = ["direct", "relay", "direct"][:p.players - 1]
    return fails + ([] if ways == want else ["the guests' ways are %s (want %s)" % (ways, want)])


def row_same_name(p):
    if p.players == PLACES:   # a place has to be free, a full game refuses everybody
        p.leave(p.players - 1)
    fails = shown_count(p, min(p.players, PLACES - 1)) + name_in_use(p, p.names[1])
    if p.players == PLACES:
        p.rejoin(p.players - 1, wait=False)
        p.wait_joined(p.players - 1)
    return fails


def row_leave(p):
    p.leave(1)
    others = range(2, p.players)
    fails = shown_count(p, p.players - 1) + connected(p, others)
    p.rejoin(1, wait=False)
    p.wait_joined(1)
    return fails + shown_count(p, p.players) + connected(p, range(1, p.players)) \
        + ([] if len(p.stub.events("rooms/create")) == 1 else ["the host opened %d rooms" % len(p.stub.events("rooms/create"))])


def row_vanish(p):
    p.drop(1)
    others = range(2, p.players)
    fails = shown_count(p, p.players - 1, 25.0) + connected(p, others)
    p.rejoin(1, wait=False)
    p.wait_joined(1)
    return fails + shown_count(p, p.players) + connected(p, range(1, p.players))


def row_start(p):
    p.ready()
    h = p.host
    h.wait_for("START is possible", lambda: (lambda ls: ls.get("buttonVisible") and ls.get("startEligible"))(
        h.cmd({"cmd": "lobby_state"})) or None)
    h.ok({"cmd": "lobby_action"})
    h.wait_for("the battle settings", lambda: session.top_state(h) == "NewBattleState" or None)
    time.sleep(2.5)                         # a host who closes the room does it within a second
    fails = said("in the battle settings", shown_count(p, p.players))
    gone = p.players - 1
    p.leave(gone)
    fails += said("in the battle settings", shown_count(p, p.players - 1))
    h.wait_for("the window about the guest", lambda: h.cmd({"cmd": "coop_dialog_info"}).get("present") or None)
    h.ok({"cmd": "coop_dialog_back"})
    if not fails:
        p.rejoin(gone, wait=False)
        for gc in (h, p.seat(gone)):        # each of them gets the window about a player who joins
            gc.wait_for("the join window", lambda: session.top_state(gc) == "Profile" or None, timeout=30)
            gc.ok({"cmd": "profile_ok", "top": True})
        h.wait_for("the battle settings", lambda: session.top_state(h) == "NewBattleState" or None)
        fails += said("in the battle settings", shown_count(p, p.players) + connected(p, range(1, p.players)))
        p.ready()
    for n in range(1, p.players):
        for i in (2 * n - 2, 2 * n - 1):
            h.ok({"cmd": "newbattle_seat_soldier", "seat": n, "index": i})
    h.ok({"cmd": "newbattle_ok"})
    p.enter_battle()
    return fails + said("rooms after the start", settles(lambda: list(p.stub.open_rooms()), [])) \
        + said("the answer on the local network after the start", settles(lambda: on_lan(p.rooms[0]), None))


def row_battle(p):
    gone = p.players - 1
    p.drop(gone)
    room = p.new_room(timeout=45)
    fails = said("the room for the missing player", settles(lambda: in_list(p.stub, room), "%d/%d" % (p.players - 1, p.players)))
    fails += said("a stranger", settles(lambda: stranger(p.stub, room, "Stranger"), "started", 0))
    if p.players > 2:
        fails += said("connected guests", settles(
            lambda: sorted(s["name"] for s in p.seats()["seats"] if s.get("connected") and s["seat"]), sorted(p.names[1:gone]), 0))
        p.assert_battles_equal("while a player is missing")
    p.rejoin(gone)
    p.assert_battles_equal("the player is back")
    return fails + said("rooms after the return", settles(lambda: list(p.stub.open_rooms()), []))


def row_save(p):
    p.to_menu()
    p.start_campaign("shared")
    p.host.ok({"cmd": "save_game", "file": SAVE})
    p.to_menu()
    p.kind = "shared"
    h = p.host
    h.ok({"cmd": "load_save_menu", "file": SAVE})
    h.wait_for("the host window", lambda: session.has_state(h, "HostMenu"))
    p._host_lobby(True)
    room = p.rooms[-1]
    return said("places", settles(lambda: in_list(p.stub, room), "1/%d" % p.players)) \
        + said("a name that is not in the save", settles(lambda: stranger(p.stub, room, "Stranger"), "not_in_campaign", 0)) \
        + said("a name of the save", settles(lambda: stranger(p.stub, room, p.names[-1]), "answered", 0))


def row_lan(p):
    p.to_menu()
    p.private = True
    p.host_battle()
    room, fails = p.rooms[-1], []
    for n in range(1, p.players):
        gc = p.seat(n)
        skirmish_client_at_browser(gc)
        row = listed(gc, room, 20.0) or {}
        if row.get("players") != "%d/%d" % (n, PLACES):
            fails.append("%s sees %r with %d players" % (p.names[n], row.get("players"), n))
        if n == p.players - 1:
            taken = [ask_for_place(p.stub, room, "Other%d" % i)[1]["joinToken"] for i in range(PLACES - n)]
            p.by_address(gc, p.names[n])
            outcome, _, dialog = watch(gc)
            if outcome != "dialog" or "The game is full." not in str(dialog[1]):
                fails.append("one player too many: %s %s" % (outcome, dialog))
            p.to_menu(gc)
            for token in taken:
                call(p.stub, "joins/close", joinToken=token)
        p.join(n)
        fails += said("local network", settles(lambda: on_lan(room), "%d/%d" % (n + 1, PLACES)))
    return fails + ([] if in_list(p.stub, room) is None else ["the service lists a private room"]) + connected(p, range(1, p.players))


def main():
    stub = RoomServiceStub()
    stub.start()
    stub.direct_of = {party.NAMES[2]: "blocked"}
    folder = os.path.join(TEST_ROOT, "s%d_party_rooms" % HARNESS_SLOT)
    os.makedirs(folder, exist_ok=True)
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(folder, "rooms.json"))
    fails = []
    rows = {row.__name__[4:]: row for row in (row_open, row_address, row_one_room, row_same_name, row_leave, row_vanish, row_start,
                                              row_battle, row_save, row_lan)}
    only = [a for a in sys.argv[1:] if not a.startswith("-")]
    if set(only) - set(rows):
        raise SystemExit("the rows are " + " ".join(rows))
    try:
        with RoomParty("rooms4", stub, players=GAMES) as p:
            for name, row in rows.items():
                t0 = time.time()
                if only and name not in only:
                    continue
                try:
                    found = row(p)
                except Exception as e:  # noqa: BLE001 - the later rows build on this one
                    print("FAIL %s: %s: %s\n%s" % (name, type(e).__name__, e, p.describe()), flush=True)
                    fails.append(name)
                    break
                print("%s %s (%.1f s)%s" % ("FAIL" if found else "PASS", name, time.time() - t0,
                                            ": " + "; ".join(found) if found else ""), flush=True)
                fails += [name] if found else []
    finally:
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        stub.stop()
    print("RESULT %s" % ("PASS" if not fails else "FAIL (%s)" % ", ".join(fails)), flush=True)
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
