"""test_resume_many_players.py: a campaign of three players goes on only with these three.

Three games, a Shared and then a Separate campaign, each started, saved by the host and left by everybody. Then the host
loads the save and the players come back. One line per row and campaign.

  saved      the host's save names the three players in the order of the lobby
  missing    only the second player is back: no RESUME, the line under the list names exactly the third player, and the
             list shows that name too, as missing. The second player's lobby says the same
  stranger   the third game joins under another name: refused with "You are not a player in this campaign." in a window of
             that game. The host and the second player get no window and their lists stay as they were
  taken      the third game joins under the second player's name: "That player name is already in use."
  resumed    the third player joins: everybody READY, RESUME, all three on the globe in one world, and everybody has the
             same bases and soldiers as before

usage: test_resume_many_players.py [shared|separate]  Exit 0 only when every row passes, else 1."""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

GAMES = 3
SAVE = "resume.sav"
STRANGER = "Stranger"


class Bad(Exception):
    """The game did something else than the row wants."""


def lobby(gc):
    return gc.ok({"cmd": "lobby_state"})


def rows(gc):
    return lobby(gc).get("rows") or []


def wait_text(gc):
    shown = [t["text"] for t in gc.ok({"cmd": "top_texts"})["texts"] if t["visible"]]
    return " ".join(t for t in shown if "Waiting" in t)


def windows(gc):
    return [s for s in session.states_stripped(gc) if s in ("CoopState", "Profile", "ErrorMessageState")]


def owned(p):
    """{seat: what this player calls its own}: the bases by name and the soldiers by number."""
    out = {}
    for gc in p.all:
        seat = gc.ok({"cmd": "get_coop"})["localSeat"]
        bases = gc.ok({"cmd": "get_soldiers"})["bases"]
        out[seat] = {b["name"]: sorted(s["id"] for s in b["soldiers"] if s.get("owner", s.get("coopOwner")) == seat)
                     for b in bases}
    return out


class Campaign:
    def __init__(self, p, kind):
        self.p, self.kind, self.last = p, kind, p.players - 1
        self.before = None

    def saved(self):
        p = self.p
        p.start_campaign(self.kind)
        p.slow_clock()
        self.before = owned(p)
        p.host.ok({"cmd": "save_game", "file": SAVE})
        with open(os.path.join(p.dir(0), "xcom1", SAVE), encoding="utf-8", errors="replace") as f:
            block = re.search(r"(?m)^coopPlayers:\r?\n((?:  - .*\r?\n)+)", f.read())
        named = [line.strip()[2:] for line in block.group(1).splitlines()] if block else []
        self.leave_all()
        if named != list(p.names):
            raise Bad("the save names %s, the players are %s" % (named, list(p.names)))

    def leave_all(self):
        games = self.p.clients + [self.p.host]
        for gc in games:
            gc.ok({"cmd": "disconnect_to_menu"})
        for gc in games:
            gc.wait_for("the main menu", lambda gc=gc: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
                {"cmd": "get_state"}).get("mainMenuInitPending")) or None)

    def missing(self):
        p, gone = self.p, self.p.names[self.last]
        p.host.ok({"cmd": "load_save_menu", "file": SAVE})
        p.host.wait_for("the host window", lambda: session.has_state(p.host, "HostMenu"))
        p._host_lobby(True)
        for n in range(1, self.last):
            p.join(n)
        here = [p.seat(n) for n in range(self.last)]
        end = time.time() + 3       # longer than one refresh of the window
        while time.time() < end:
            if lobby(p.host)["buttonVisible"]:
                raise Bad("%s is offered though %s is missing" % (lobby(p.host)["buttonText"], gone))
            time.sleep(0.1)
        for gc in here:
            named = [name for name in p.names if name in wait_text(gc)]
            if named != [gone]:
                raise Bad("%s waits for %s, right is %s: %r" % (gc.name, named, [gone], wait_text(gc)))
            row = [r for r in rows(gc) if gone in r[0]]
            if len(row) != 1 or "MISSING" not in " ".join(row[0]).upper():
                raise Bad("%s does not show %s as missing: %s" % (gc.name, gone, rows(gc)))

    def refused(self, name, text):
        """The last game joins under a name that does not fit."""
        p, gc = self.p, self.p.seat(self.last)
        here = [p.seat(n) for n in range(self.last)]
        before = [[r[0] for r in rows(g)] for g in here]
        names, p.names = p.names, p.names[:self.last] + (name,)
        try:
            p.join_start(self.last)
        finally:
            p.names = names
        shown, seen, end = "", set(), time.time() + 20
        while text not in shown and time.time() < end:
            seen.update((g.name, w) for g in here for w in windows(g))
            info = gc.cmd({"cmd": "coop_dialog_info"})
            shown = str(info.get("title"))
            time.sleep(0.05)
        if text not in shown:
            raise Bad("%s as %s: no window %r, the last one was %r on %s" % (gc.name, name, text, shown, session.states_stripped(gc)))
        time.sleep(1)
        seen.update((g.name, w) for g in here for w in windows(g))
        after = [[r[0] for r in rows(g)] for g in here]
        for _ in range(4):
            if session.top_state(gc) == "MainMenuState":
                break
            gc.cmd({"cmd": "dismiss_popup"})
            time.sleep(0.3)
        if seen:
            raise Bad("windows on the other machines: %s" % sorted(seen))
        if after != before:
            raise Bad("the lists changed from %s to %s" % (before, after))

    def stranger(self):
        self.refused(STRANGER, "You are not a player in this campaign.")

    def taken(self):
        if self.last < 2:
            return      # with two players there is no second name to take
        self.refused(self.p.names[1], "That player name is already in use.")

    def resumed(self):
        p = self.p
        p.join(self.last)
        p.host.wait_for("RESUME is possible", lambda: lobby(p.host).get("startEligible") or None)
        p.host.ok({"cmd": "lobby_action"})
        p._come_in(p.clients)
        p.slow_clock()
        after = owned(p)
        if after != self.before:
            raise Bad("bases and soldiers by seat before %s, after %s" % (self.before, after))
        p.finish()
        self.leave_all()


def main(kinds):
    wrong = []
    with party.Party("resumemany", players=GAMES) as p:
        for kind in kinds or ("shared", "separate"):
            campaign = Campaign(p, kind)
            for name in ("saved", "missing", "stranger", "taken", "resumed"):
                t0, why = time.time(), ""
                try:
                    getattr(campaign, name)()
                except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                    why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                    wrong.append(kind + "." + name)
                print("%s %s %s (%.1f s)%s" % ("FAIL" if why else "PASS", kind, name, time.time() - t0, why and ": " + why),
                      flush=True)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
