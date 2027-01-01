"""bad_line.py: a party in a public room whose players all have a bad line of their own: delay, loss, cuts.

The lines are in room_service_stub.py (Line) and hold for the direct way and for the relay. Every guest has one, and the
host has one that all its guests share, as at home.

    with bad_line.party_on("tag", players=4) as p:
        p.lobby("battle")
        with p.dropouts(5):          # every few seconds one guest is cut off for 5 seconds, which everybody survives
            ...
        p.lose(1); p.back(1)         # cut off until the host gives the player up, then back through the new room
        p.host_out(); p.back(1, 2, 3)
"""

import contextlib
import os
import random
import sys
import threading
import time

from harness import HARNESS_SLOT, TEST_ROOT
from room_service_stub import Line, RoomServiceStub
from test_party_rooms import RoomParty
import geo
import party
import session

# fast enough that a test does not spend its time on sending battles, test_party_slow_line.py has a line with little speed
GUEST = dict(delay_s=0.12, loss=0.04, jitter_s=0.04, bytes_per_s=150000)
HOST = dict(delay_s=0.03, loss=0.01, jitter_s=0.01, bytes_per_s=300000)
SERVICE_S = 0.24        # every answer of the room service takes this long
LOST_S = 40             # a player whose line is cut is given up after 15 seconds
OVER = ("lost", "losed", "could not", "ended")


def title(gc):
    return gc.cmd({"cmd": "coop_dialog_info"}).get("title") or ""


class BadLineParty(RoomParty):
    """relay: seats that are connected through the relay. The others are connected directly."""

    def __init__(self, tag, stub, players, relay=(), **kw):
        stub.delay_s = SERVICE_S
        stub.direct_of = {party.NAMES[n]: "blocked" for n in relay}
        stub.lines = {party.NAMES[n]: Line(seed=n + 1, **(GUEST if n else HOST)) for n in range(players)}
        super().__init__(tag, stub, players=players, **kw)
        self._left = {}

    def line(self, n):
        return self.stub.lines[self.names[n]]

    @contextlib.contextmanager
    def dropouts(self, seconds):
        """Every few seconds one guest is cut off, always shorter than the 15 seconds after which a player is lost. Gives
        the list of those who were cut off so far."""
        stop, order, cut = threading.Event(), random.Random(7), []

        def run():
            pause = 0.5
            while not stop.wait(pause):
                n = order.randrange(1, self.players)
                cut.append(self.names[n])
                self.line(n).cut = True
                stop.wait(seconds)
                self.line(n).cut = False
                pause = 5 + 5 * order.random()
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        try:
            yield cut
        finally:
            stop.set()
            worker.join()

    def all_connected(self):
        return all(s.get("connected") for s in self.seats()["seats"] if s["name"])

    def wait_on_its_way(self, n, size, timeout=60):
        """Until this many more bytes have gone to the player."""
        line = self.line(n)
        start = line.sent[0]
        self.host.wait_for("%d bytes for %s" % (size, self.names[n]), lambda: line.sent[0] - start > size or None,
                           timeout=timeout, interval=0.02)

    def missed(self, seats):
        """The host gives up these players, and no other."""
        want = sorted(self.names[n] for n in seats)

        def gone():
            return sorted(s["name"] for s in self.seats()["seats"]
                          if s["name"] and not s["host"] and not s.get("connected")) == want or None
        self.host.wait_for("the host misses %s" % ", ".join(want), gone, timeout=LOST_S)

    def home(self, n):
        """The player reads that the game is over and goes to the main menu. Returns what it read."""
        gc = self.seat(n)
        gc.wait_for("%s is told" % self.names[n], lambda: any(w in title(gc) for w in OVER) or None, timeout=60)
        text = title(gc)
        self.to_menu(gc)
        self._left[n] = gc
        self._games[n] = None
        return text

    def lose(self, n):
        """The player's line is cut until the host gives the player up. Returns what the player reads."""
        self.line(n).cut = True
        try:
            self.missed([n])
        finally:
            self.line(n).cut = False
        return self.home(n)

    def host_out(self):
        """The host's own line is down until every guest is lost, and nobody reaches the service. Returns what each guest
        reads."""
        guests = range(1, self.players)
        self.line(0).cut, self.stub.lose = True, lambda name, n: "request"
        try:
            self.missed(guests)
        finally:
            self.line(0).cut, self.stub.lose = False, lambda name, n: None
        return [self.home(n) for n in guests]

    def _come_in(self, waiting, timeout=120):
        """Time goes on as soon as everybody is back, so a window of the globe can open before all screens were seen."""
        end = time.monotonic() + timeout
        while True:
            try:
                return super()._come_in(waiting, timeout=5)
            except TimeoutError:
                if time.monotonic() > end:
                    raise
                for gc in self.all:
                    if session.has_state(gc, "GeoscapeState") and not session.has_state(gc, "CoopState"):
                        geo.drain_popups(gc)

    def back(self, *seats):
        """All these players come back at the same moment through the room that the host opened for them."""
        self.new_room(timeout=60)
        for n in seats:
            self.rejoin(n, wait=False)
        self._come_in([self.seat(n) for n in seats], timeout=120)

    def back_before_start(self, n, screens):
        """The player comes back while the game has not begun: the host presses RESUME as soon as it may, and goes on."""
        self.new_room(timeout=60)
        self.rejoin(n, wait=False)
        h = self.host

        def goes_on():
            for gc in self.all:
                if session.has_state(gc, "Profile"):
                    gc.cmd({"cmd": "profile_ok", "top": True})
            if session.top_state(h) == "CoopState" and h.cmd({"cmd": "coop_dialog_info"}).get("backVisible"):
                h.cmd({"cmd": "coop_dialog_back"})
            return session.top_state(h) in screens or None
        h.wait_for("the host goes on", goes_on, timeout=90, interval=0.3)


def run_rows(c, p, always, more, equal):
    """Runs the rows in `always`, and with --long on the command line all of `more` too, in the order of `more`. After each
    one equal(p, name) compares the copies. Ends at the first row that fails, the later ones build on it."""
    for row in more if "--long" in sys.argv[1:] else always:
        name, t0, wrong = row.__name__[4:], time.time(), len(c.wrong)

        def run():
            row(p, c)
            equal(p, name)
            p.assert_no_desync(name)
        c.step(name, run)
        print("%s %s (%.1f s)" % ("PASS" if len(c.wrong) == wrong else "FAIL", name, time.time() - t0), flush=True)
        if len(c.wrong) != wrong:
            print(p.describe(), flush=True)
            return


@contextlib.contextmanager
def party_on(tag, players, relay=(), **kw):
    stub = RoomServiceStub().start()
    folder = os.path.join(TEST_ROOT, "s%d_%s" % (HARNESS_SLOT, tag))
    os.makedirs(folder, exist_ok=True)
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(folder, "rooms.json"))
    try:
        with BadLineParty(tag, stub, players, relay=relay, **kw) as p:
            yield p
    finally:
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        stub.stop()
