"""test_lobby_seat_moves.py: the middle one of three players leaves a lobby, and the last one moves to that place. READY and
the DETAILS line go with the player, on every machine.

Three games. One line per row, once in the lobby of a custom battle ("battle ..."), where every player brings a world of
its own, and once in the lobby of a new Shared campaign ("shared ...").

  last_ready    the last player has pressed READY, the middle one has not. The middle one leaves: the last one is still READY
  back          the player who left joins again, as the last one now, and is not READY
  middle_ready  the middle player has pressed READY, the last one has not. The middle one leaves: the last one is not READY
  details       (battle) the line of every player names that player's own funds, after each of the steps above

usage: test_lobby_seat_moves.py [battle|shared]  Exit 0 only when every row passes, else 1."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
from test_lobby_details_line import shown  # noqa: E402

GAMES = 3


class Bad(Exception):
    """The game did something else than the row wants."""


def marks(gc):
    """{player: READY or NOT READY} as the list shows it."""
    return {row[0].strip(): row[1] for row in gc.ok({"cmd": "lobby_state"}).get("rows") or []}


class Lobby:
    def __init__(self, p, kind):
        self.p, self.kind = p, kind
        self.order = list(range(p.players))     # who sits where: the number of the player on each seat

    def everywhere(self, what, want, timeout=8):
        """Every machine shows these marks, and every seat has the player it should."""
        p = self.p
        names = [p.names[n] for n in self.order if p.has_seat(n)]
        try:
            p.wait_all(what, lambda gc: marks(gc) == want, timeout=timeout)
        except TimeoutError:
            raise Bad("%s: the lists are %s, right is %s" % (what, {gc.name: marks(gc) for gc in p.all}, want)) from None
        seats = [s["name"] for s in p.seats()["seats"] if s.get("name")]
        if seats != names:
            raise Bad("%s: the host has the seats %s, right is %s" % (what, seats, names))

    def details(self, what):
        if self.kind != "battle":
            return
        want = {self.p.names[n]: self.funds(n) for n in self.order if self.p.has_seat(n)}
        end = time.time() + 6
        while True:
            got = {gc.name: {name: line[0] if isinstance(line, tuple) else line for name, line in shown(gc).items()}
                   for gc in self.p.all}
            if all(lines == want for lines in got.values()):
                return
            if time.time() > end:
                raise Bad("%s: the funds in the details are %s, right is %s" % (what, got, want))

    @staticmethod
    def funds(n):
        return 1000 * (n + 1)

    def press(self, **on):
        for n in self.order:
            self.p.seat(n).ok({"cmd": "press_ready", "on": n in on.get("ready", ())})

    def leave_with(self, ready):
        """The player on the middle seat leaves while the players `ready` have pressed READY."""
        p, middle = self.p, self.order[1]
        self.press(ready=ready)
        want = {p.names[n]: "READY" if n in ready else "NOT READY" for n in self.order}
        self.everywhere("before %s leaves" % p.names[middle], want)
        self.details("before %s leaves" % p.names[middle])
        p.leave(middle)
        self.order.remove(middle)
        want.pop(p.names[middle])
        p.wait_all("the list without %s" % p.names[middle], lambda gc: p.names[middle] not in marks(gc), timeout=15)
        time.sleep(1.2)     # longer than the lists need to look again
        self.close_windows()
        self.everywhere("after %s has left" % p.names[middle], want)
        self.details("after %s has left" % p.names[middle])

    def close_windows(self):
        for gc in self.p.all:
            if gc.cmd({"cmd": "coop_dialog_info"}).get("present"):
                gc.cmd({"cmd": "coop_dialog_back"})

    def last_ready(self):
        self.leave_with(ready=self.order[2:])

    def back(self):
        p = self.p
        n = next(n for n in range(p.players) if n not in self.order)
        before = marks(p.host)
        if self.kind == "battle":
            self.to_browser(n)
        p.rejoin(n, wait=False)
        p.seat(n).ok({"cmd": "auto_ready", "on": False})
        p.wait_joined(n)
        self.order.append(n)
        if self.kind == "battle":
            p.seat(n).ok({"cmd": "set_funds", "value": self.funds(n)})
        before[p.names[n]] = "NOT READY"
        self.everywhere("after %s is back" % p.names[n], before)
        self.details("after %s is back" % p.names[n])

    def to_browser(self, n):
        """A player of a custom battle joins from the server list over its own battle settings."""
        gc = self.p._left[n]
        gc.ok({"cmd": "open_new_battle"})
        gc.wait_for("the battle settings", lambda: "NewBattleState" in str(gc.cmd({"cmd": "get_state"})["states"]))
        gc.ok({"cmd": "newbattle_coop"})
        gc.wait_for("the server list", lambda: "ServerList" in str(gc.cmd({"cmd": "get_state"})["states"]))

    def middle_ready(self):
        self.leave_with(ready=self.order[1:2])


def main(kinds):
    wrong = []
    for kind in kinds or ("battle", "shared"):
        with party.Party("seatmoves_" + kind, players=GAMES) as p:
            p.lobby(kind)
            for n in range(p.players):
                p.seat(n).ok({"cmd": "auto_ready", "on": False})
                if kind == "battle":
                    p.seat(n).ok({"cmd": "set_funds", "value": Lobby.funds(n)})
            lobby = Lobby(p, kind)
            for name in ("last_ready", "back", "middle_ready"):
                t0, why = time.time(), ""
                try:
                    getattr(lobby, name)()
                except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                    why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                    wrong.append(kind + " " + name)
                print("%s %s %s (%.1f s)%s" % ("FAIL" if why else "PASS", kind, name, time.time() - t0, why and ": " + why), flush=True)
    print("RESULT: %s" % ("FAIL " + ", ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
