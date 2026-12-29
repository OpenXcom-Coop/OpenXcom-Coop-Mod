"""test_server_list_requests.py: the server list shows the answer to its newest request, for the server that is picked.

One game, New Battle > CO-OP, every button a real press. Two room services (room_service_stub.py) on 127.0.0.1, the
first one is picked. A held request is one that the service has answered, but the answer does not get through yet.

  refresh       REFRESH during a held request asks again and shows the new answer, and the older one that comes in later
                changes nothing
  reopened      the same for a list that is closed and opened again
  other_server  the second service is picked during a held request to the first: only its rooms are shown, also after the
                first one's answer has come in
  slow_server   a service is picked whose answer takes its time: the rooms of the one before are gone at once

ONE run; exit 0 only all PASS, else 2."""

import json
import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_server_list_screens import ListeningStub, Rows

ANSWER_S = 5.0  # an answer that is not held is there after a few ms
LATE_S = 1.0    # for an older answer to come in and be shown


class SlowStub(ListeningStub):
    """Holds back the answers to the list calls that arrive while `hold` is set, until let_go()."""

    def __init__(self, **settings):
        super().__init__(**settings)
        self.hold, self.held, self._go = False, 0, threading.Event()

    def _serve(self, name, raw, sealed=False):
        hold, go = self.hold and name == "rooms/list", self._go
        answer = super()._serve(name, raw, sealed)
        if hold:
            self.held += 1
            go.wait(20)
        return answer

    def let_go(self):
        self.hold, self.held = False, 0
        self._go.set()
        self._go = threading.Event()


class Requests(Rows):
    def __init__(self, first, second):
        super().__init__(first)
        self.second = second

    def rooms(self):
        """The rooms of this test. The list also shows a game that another test hosts on this machine."""
        return sorted(r["name"] for r in self.gc.ok({"cmd": "server_list_rows"})["rows"]
                      if r["name"] in ("Older", "Newer", "First", "Second"))

    def only_room(self, stub, name):
        """`name` is the only room of this service."""
        stub.forget_rooms()
        version = self.gc.wait_for("a list call", lambda: self.stub.list_version, timeout=30)
        body = {"name": name, "hostName": "Other", "region": "EUROPE", "campaign": True, "listed": True, "maxPlayers": 2,
                "version": version, "modHash": "none", "salt": "", "passwordProof": "", "hostKey": "A" * 43}
        req = urllib.request.Request(stub.url + "/v1/rooms/create", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()

    def ready(self, picked=0):
        """The server list with both services online and `picked` picked."""
        for stub in (self.stub, self.second):
            stub.let_go()
        self.to_list()
        self.gc.wait_for("both services online", lambda: all(o["enabled"] for o in self.box()["options"]) or None, timeout=20)
        if self.box()["selected"] != picked:
            self.pick(picked)

    def box(self):
        return self.gc.ok({"cmd": "server_combo"})

    def pick(self, nth):
        """The box with the services, opened and picked with the mouse."""
        self.press("REFRESH")  # notes how much the window enlarges the screen
        box = self.widgets("selected")[0]
        for y in (box["y"] + 9, box["y"] + 22 + 10 * nth):
            self.click(box["x"] + 40, y)
            time.sleep(0.3)
        assert self.box()["selected"] == nth, "the box shows row %s" % self.box()["selected"]

    def hold_request(self, stub):
        """A request that this service answers with the rooms of this moment, and the answer is on its way."""
        stub.hold, end = True, time.time() + 10
        while not stub.held:
            assert time.time() < end, "REFRESH asked nothing"
            self.press("REFRESH")
            time.sleep(0.1)
        stub.hold = False

    def shows(self, name, what):
        """`name` is the only row, and it stays so when the held answers come in."""
        found, seen, end = [], [], time.time() + ANSWER_S
        while time.time() < end and seen != [name]:
            seen = self.rooms()
            time.sleep(0.02)
        if seen != [name]:
            found.append("%s: the list shows %s, not %s" % (what, seen, [name]))
        self.stub.let_go()
        end, late = time.time() + LATE_S, []
        while time.time() < end:
            late = self.rooms()
            if late != seen:
                break
            time.sleep(0.02)
        if late != [name]:
            found.append("the older answer came in: the list shows %s" % late)
        return found

    def refresh(self):
        self.ready()
        self.only_room(self.stub, "Older")
        self.hold_request(self.stub)
        self.only_room(self.stub, "Newer")
        self.press("REFRESH")
        return self.shows("Newer", "REFRESH")

    def reopened(self):
        self.ready()
        self.only_room(self.stub, "Older")
        self.hold_request(self.stub)
        self.only_room(self.stub, "Newer")
        self.reopen_list()
        return self.shows("Newer", "opened again")

    def other_server(self):
        self.ready()
        self.only_room(self.stub, "First")
        self.only_room(self.second, "Second")
        self.hold_request(self.stub)
        self.stub.hold = True  # pick() presses REFRESH
        self.pick(1)
        return self.shows("Second", "the second service is picked")

    def slow_server(self):
        self.ready(picked=1)
        self.only_room(self.stub, "First")
        self.only_room(self.second, "Second")
        self.press("REFRESH")
        self.gc.wait_for("the second service's room", lambda: self.rooms() == ["Second"] or None, timeout=10)
        self.stub.hold = True
        self.pick(0)
        self.gc.wait_for("a held request", lambda: self.stub.held or None, timeout=10)
        seen = self.rooms()
        found = [] if not seen else ["before the first service answers, the list shows %s" % seen]
        self.stub.let_go()
        return found + self.shows("First", "the first service is picked")


def main():
    first, second = SlowStub(), SlowStub()
    first.start()
    second.start()
    rows = Requests(first, second)
    config = os.path.join(rows.dir, "rooms.json")
    with open(config, "w", encoding="ascii") as f:
        json.dump({"servers": [{"name": n, "kind": "rooms", "url": s.url} for n, s in (("First", first), ("Second", second))]}, f)
    os.environ["OXC_RENDEZVOUS_CONFIG"] = config
    try:
        for name in ("refresh", "reopened", "other_server", "slow_server"):
            rows.run(name, getattr(rows, name))
    finally:
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        for stub in (first, second):
            stub.let_go()
        if rows.alive():
            rows.gc.shutdown()
        first.stop()
        second.stop()
    print("RESULT: %s" % ("PASS" if not rows.fails else "FAIL (%d)" % len(rows.fails)))
    return 2 if rows.fails else 0


if __name__ == "__main__":
    sys.exit(main())
