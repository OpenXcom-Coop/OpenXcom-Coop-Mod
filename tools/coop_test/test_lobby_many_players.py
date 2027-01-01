"""test_lobby_many_players.py: four players in one lobby. Every machine shows the same list, and only the host and the
player concerned get a window about a join or a leave.

Four games, a new Shared campaign. One line per row, in this order, each goes on where the last one ended.

  join      while the fourth player joins, the host and the fourth player get the window "... has joined", the two others a
            chat line and no window
  list      every machine shows the same four rows in the same order, sorted by name as at first, each with READY or
            NOT READY, X-COM and a ping. No text of the window is cut off at 320x200
  ready     nobody has pressed READY: the line under the list says how many players are here, on every machine. Then two of
            four have: no START, and the line names exactly the two others, on the machines that wait. A third READY changes
            the same mark on all four machines. With all four START is there, and the line says that everybody is ready
  leave     the third player presses DISCONNECT: the host gets the window "... has left", the two others a chat line and no
            window. Three rows on every machine, and nobody else loses READY
  back      the same player joins again and is in every list. A window only for the host and that player
  start     START, and every machine is in the campaign: four different players, and four names in the host's save, the host
            first and then the others in the order in which they joined

usage: test_lobby_many_players.py [row ...]  Exit 0 only when every row passes, else 1."""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

GAMES = 4
SAVE = "many.sav"


class Bad(Exception):
    """The game did something else than the row wants."""


def lobby(gc):
    return gc.ok({"cmd": "lobby_state"})


def rows(gc):
    return lobby(gc).get("rows") or []


def names(gc):
    return [row[0].split(" (")[0].strip() for row in rows(gc)]


def marks(gc):
    return dict(zip(names(gc), (row[1] for row in rows(gc))))


def lines(gc):
    """The chat of this machine. There is none before its first session."""
    return ["%s: %s" % (line["player"], line["text"]) for line in gc.cmd({"cmd": "chat_lines"}).get("lines") or []]


def texts(gc):
    return [t for t in gc.ok({"cmd": "top_texts"})["texts"] if t["visible"] and t["text"].strip()]


def wait_text(gc):
    """The line under the list that says whom the game waits for."""
    return " ".join(t["text"] for t in texts(gc) if "Waiting" in t["text"] or "READY" in t["text"])


def expect(p, what, pred, timeout=10):
    try:
        p.wait_all(what, pred, timeout=timeout)
    except TimeoutError as e:
        raise Bad(str(e)) from e


class Watch:
    """Which machines get a window, and which a chat line, while something happens."""

    def __init__(self, p):
        self.p = p
        self.lines = {n: len(lines(p.seat(n))) for n in range(p.players) if p.has_seat(n)}
        self.windows = {}

    def look(self):
        for n in range(self.p.players):
            if self.p.has_seat(n):
                new = [s for s in session.states_stripped(self.p.seat(n)) if s in ("Profile", "CoopState")]
                if new:
                    self.windows.setdefault(n, set()).update(new)
                if "Profile" in new:        # the list under an open window stands still
                    self.p.seat(n).cmd({"cmd": "profile_ok"})
                elif session.top_state(self.p.seat(n)) == "CoopState":
                    self.p.seat(n).cmd({"cmd": "dismiss_popup"})

    def until(self, what, pred, timeout=30):
        end = time.time() + timeout
        while not pred():
            self.look()
            if time.time() > end:
                raise Bad("%s: not after %s s. %s" % (what, timeout, self.p.describe()))
            time.sleep(0.05)
        end = time.time() + 1       # a window that comes late counts too
        while time.time() < end:
            self.look()
            time.sleep(0.05)

    def check(self, name, windows, chat):
        got = sorted(self.windows)
        if got != sorted(windows):
            raise Bad("%s: a window on seats %s, wanted on %s (%s)" % (name, got, sorted(windows), self.windows))
        for n in chat:
            new = lines(self.p.seat(n))[self.lines.get(n, 0):]
            about = [line for line in new if name in line]
            if len(about) != 1:
                raise Bad("seat %d has %d chat lines about %s, wanted one: %s" % (n, len(about), name, new))


class Rows:
    def __init__(self, p):
        self.p = p
        self.order = list(range(p.players))     # the players as they joined

    def join(self):
        """Runs first: everybody but the last player is in the lobby."""
        p, last = self.p, self.p.players - 1
        watch = Watch(p)
        p.join_start(last)
        watch.until("%s in every lobby" % p.names[last], lambda: all(p.names[last] in names(gc) for gc in p.all))
        watch.check(p.names[last], windows=(0, last), chat=range(1, last))
        p.wait_joined(last)

    def list(self):
        p = self.p
        want = sorted(p.names)
        expect(p, "the rows %s on every machine" % want, lambda gc: names(gc) == want)
        # the host tells the times of its lines every two seconds
        expect(p, "a ping in every row", lambda gc: all(re.fullmatch(r"\d+ ms", row[3]) for row in rows(gc)))
        for gc in p.all:
            for row in rows(gc):
                name, ready, team, ping = row
                if ready not in ("READY", "NOT READY") or team != "XCOM":
                    raise Bad("%s shows the row %s" % (gc.name, row))
            for t in texts(gc):
                if t["textW"] > t["w"] or t["textH"] > t["h"]:
                    raise Bad("%s: a text does not fit: %s" % (gc.name, t))

    def ready(self):
        p = self.p
        for gc in p.all:
            gc.ok({"cmd": "auto_ready", "on": False})
            gc.ok({"cmd": "press_ready", "on": False})
        expect(p, "nobody is READY", lambda gc: set(marks(gc).values()) == {"NOT READY"})
        self.line("%d players are here. Press READY" % p.players)
        for n in (1, p.players - 1):
            p.seat(n).ok({"cmd": "press_ready"})
        rest = [n for n in range(p.players) if n not in (1, p.players - 1)]
        want = {p.names[n]: "NOT READY" if n in rest else "READY" for n in range(p.players)}
        expect(p, "the marks %s on every machine" % want, lambda gc: marks(gc) == want)
        if lobby(p.host)["buttonVisible"]:
            raise Bad("START is offered while %s have not pressed READY" % [p.names[n] for n in rest])
        for n in (1, p.players - 1):
            text = wait_text(p.seat(n))
            named = [name for name in p.names if name in text]
            if named != [p.names[n] for n in rest]:
                raise Bad("seat %d waits for %s, right is %s: %r" % (n, named, [p.names[m] for m in rest], text))
        for n in rest:
            p.seat(n).ok({"cmd": "press_ready"})
            want[p.names[n]] = "READY"
            expect(p, "the marks %s on every machine" % want, lambda gc: marks(gc) == want)
        expect(p, "START is offered", lambda gc: gc is not p.host or lobby(gc)["buttonVisible"])
        self.line("Everybody is ready. ")

    def line(self, want):
        try:
            self.p.wait_all("the line %r" % want, lambda gc: want in lobby(gc)["detailsText"].replace("\n", " "), timeout=5)
        except TimeoutError:
            raise Bad("the line wants %r and reads %s" % (want, [lobby(gc)["detailsText"] for gc in self.p.all])) from None

    def leave(self):
        p, gone = self.p, 2
        watch = Watch(p)
        p.leave(gone)
        watch.until("%s is out of every list" % p.names[gone], lambda: all(p.names[gone] not in names(gc) for gc in p.all))
        watch.check(p.names[gone], windows=(0,), chat=[n for n in range(1, p.players) if n != gone])
        want = {name: "READY" for name in p.names if name != p.names[gone]}
        expect(p, "the rows %s on every machine" % want, lambda gc: marks(gc) == want)

    def back(self):
        p, gone = self.p, 2
        self.order.remove(gone)
        self.order.append(gone)
        watch = Watch(p)
        p.rejoin(gone, wait=False)
        watch.until("%s in every lobby" % p.names[gone], lambda: all(p.names[gone] in names(gc) for gc in p.all))
        watch.check(p.names[gone], windows=(0, gone), chat=[n for n in range(1, p.players) if n != gone])
        want = sorted(p.names)
        expect(p, "the rows %s on every machine" % want, lambda gc: names(gc) == want)

    def start(self):
        p = self.p
        for gc in p.all:
            gc.ok({"cmd": "auto_ready", "on": True})
        p.press_start()
        p.place_bases()
        p.begin()
        seats = {gc.name: gc.ok({"cmd": "get_coop"})["localSeat"] for gc in p.all}
        if sorted(seats.values()) != list(range(p.players)):
            raise Bad("the players have the seats %s" % seats)
        p.host.ok({"cmd": "save_game", "file": SAVE})
        with open(os.path.join(p.dir(0), "xcom1", SAVE), encoding="utf-8", errors="replace") as f:
            block = re.search(r"(?m)^coopPlayers:\r?\n((?:  - .*\r?\n)+)", f.read())
        saved = [line.strip()[2:] for line in block.group(1).splitlines()] if block else []
        names = [p.names[n] for n in self.order]
        if saved != names:
            raise Bad("the save names %s, the players are %s" % (saved, names))
        p.finish()


ORDER = ("join", "list", "ready", "leave", "back", "start")


def main(only):
    wrong = []
    with party.Party("lobbymany", players=GAMES) as p:
        everybody, p.players = p.players, p.players - 1    # the last player joins in the first row
        p.lobby("shared")
        p.players = everybody
        cells = Rows(p)
        for name in ORDER:
            if only and name not in only:
                if name == "join":
                    p.join(p.players - 1)
                continue
            if p.players < 3 and name in ("leave", "back"):
                continue
            t0, why = time.time(), ""
            try:
                getattr(cells, name)()
            except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                wrong.append(name)
            print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", name, time.time() - t0, why and ": " + why), flush=True)
            for gc in p.all:        # the next row starts without a window of this one
                if session.has_state(gc, "Profile"):
                    gc.cmd({"cmd": "profile_ok"})
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
