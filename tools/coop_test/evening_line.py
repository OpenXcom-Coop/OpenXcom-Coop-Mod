"""evening_line.py: the connection of an evening (everybody_evening.py --line ...), and the chat over it.

  tcp      every player joins by address
  udp      the same over UDP, each guest through a slow_link.py
  direct   a public room (room_service_stub.py), every guest gets a direct connection. Who comes back does that through the
           room that the host opens for the missing players
  relay    a public room, and no guest can be reached directly

bad: each player's line has delay and loses packets (bad_line.py; over UDP it has delay and little speed). cuts: from START on
one guest is cut off for that many seconds again and again, always shorter than the 15 seconds after which a player is lost.
"""
import contextlib
import itertools
import os
import random
import threading
import time

from harness import HARNESS_SLOT, TEST_ROOT
from room_service_stub import Line, RoomServiceStub
from repro_atom_kneel import skirmish_client_at_browser
from test_join_checks_udp import listed
import bad_line
import party
import session
import test_lobby_random_actions as lobby

LINES = ("tcp", "udp", "direct", "relay")
ROOM_S = 60         # so long a player looks for the room in the list
SAID = itertools.count(1)


def _with_cuts(base):
    class Table(base):
        cuts, _cutter = 0, None

        def begin(self, *args, **more):
            super().begin(*args, **more)
            if self.cuts and not self._cutter:
                self._stop = threading.Event()
                self._cutter = threading.Thread(target=self._cut_again_and_again, daemon=True)
                self._cutter.start()

        def _cut_again_and_again(self):
            dice = random.Random(7)
            while not self._stop.wait(10 + 20 * dice.random()):
                line = self.guest_line(dice.randrange(1, self.players))
                line.cut = True
                self._stop.wait(self.cuts)
                line.cut = False

        def close(self):
            if self._cutter:
                self._stop.set()
                self._cutter.join()
            super().close()
    return Table


def _udp(base):
    class Table(_with_cuts(base)):
        def guest_line(self, n):
            return self._links[n]

        def join_start(self, n, name=None):
            """A game that died is missed after 15 seconds, and until then its name is in use."""
            mine = name or self.names[n]
            self.host.wait_for("the host misses %s" % mine, lambda: name or not any(
                s["name"] == mine and s.get("connected") for s in self.seats()["seats"]) or None, timeout=40)
            super().join_start(n, name)
    return Table


def _room(base):
    class Table(_with_cuts(base), lobby.Rooms):
        def guest_line(self, n):
            return self.stub.lines[self.names[n]]

        def join_named(self, n, name):
            """As a player does it: the list, REFRESH until the host's room is there, JOIN."""
            gc, end, row = self.seat(n), time.monotonic() + ROOM_S, None
            if not session.has_state(gc, "ServerList"):
                skirmish_client_at_browser(gc)
            while not row:
                mine = [i for i, r in self.stub.open_rooms().items() if r["hostName"] == self.names[0]]
                row = mine and listed(gc, mine[-1], 2.0)
                assert row or time.monotonic() < end, "no room of the host in the list of %s, open are %s" % (
                    self.names[n], self.stub.open_rooms())
            gc.ok({"cmd": "server_list_join", "room": row["id"], "player": name})

        def join_start(self, n, name=None):
            self.join_named(n, name or self.names[n])
    return Table


@contextlib.contextmanager
def table(base, tag, line, bad=False, cuts=0, players=4, **more):
    """A party of the class `base` on this line."""
    if line in ("tcp", "udp"):
        made = base if line == "tcp" else _udp(base)
        guests = tuple(range(1, party.players_of(players))) if line == "udp" else ()
        with made(tag, players=players, transport=line, relay=guests, **more) as p:
            for link in p._links.values():
                link.delay_ms, link.bytes_per_s = (120, 60000) if bad else (0, 0)
            p.cuts = cuts
            yield p
        return
    stub = RoomServiceStub().start()
    names = party.NAMES[:party.players_of(players)]
    stub.lines = {name: Line(seed=n + 1, **({} if not bad else bad_line.GUEST if n else bad_line.HOST)) for n, name in enumerate(names)}
    stub.delay_s = bad_line.SERVICE_S if bad else 0.0
    stub.direct_of = dict.fromkeys(names[1:], "blocked") if line == "relay" else {}
    folder = os.path.join(TEST_ROOT, "s%d_%s" % (HARNESS_SLOT, tag))
    os.makedirs(folder, exist_ok=True)
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(folder, "rooms.json"))
    try:
        with _room(base)(tag, stub, players=players, **more) as p:
            p.cuts = cuts
            yield p
    finally:
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        stub.stop()


def chat(p, timeout=20):
    """On the globe or in a battle everybody says something to all at the same moment. Everybody reads each line once."""
    if any(session.top_state(gc) not in ("GeoscapeState", "BattlescapeState") for gc in p.all):
        return
    number = next(SAID)
    said = {p.names[n]: "line %d of %s" % (number, p.names[n]) for n in range(p.players)}
    for n in range(p.players):
        p.seat(n).ok({"cmd": "chat_say", "text": said[p.names[n]], "to": "all"})

    def read(gc):
        lines = [m["text"] for m in gc.ok({"cmd": "chat_log"})["messages"]]
        return all(sum(text in line for line in lines) == 1 for text in said.values())
    p.wait_all("everybody reads the chat line %d of everybody once" % number, read, timeout=timeout)
