"""PvP campaign with two X-COM and two alien players: players leave while a UFO attacks the base of one X-COM player.

Seats 0 and 1 play X-COM, seats 2 and 3 play the aliens. A battleship attacks seat 1's base, which has missile defences.

Rows:
  choice   seat 3's game is killed while everybody waits for seat 1's choice. The others read the name, their windows stay
           open, and seat 3 comes back: it has the window again, without a button, and nothing was fired
  shots    seat 1 fires: the same list of shots on every machine, the first one a hit, with the returned player too
  oks      seats 1 and 0 press OK. Then the games of seat 1 (has pressed) and seat 2 (has not) are killed at once. Both come
           back: seat 2 has the window with the shots and its OK, nobody is in the briefing. Seats 2 and 3 press OK, and the
           briefing opens on every machine. Seat 1 is not asked again
  battle   in the battle the games of seat 1 and seat 3 are killed at once, one of each side. Both come back to an equal
           battle and have their units as before. X-COM wins: every world is equal, every base and the other X-COM player's
           wallet are as before
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_leave_defense.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party_leave as L  # noqa: E402
import pvp_party as PP  # noqa: E402
import session  # noqa: E402
import test_pvp_party_base_defense as DEF  # noqa: E402
from test_pvp_base_defense_screen import FIRE, LET_IN, OK, press, shown, view  # noqa: E402

GAMES = 4
ALIENS, OWNER = (2, 3), 1
WINDOW = "BaseDefenseState"


def units(gc):
    """{seat: its living units} in this machine's battle"""
    got = {}
    for u in session.battle_state(gc)["units"]:
        if not u.get("isOut"):
            got.setdefault(u["coop"], []).append(u["id"])
    return {s: sorted(ids) for s, ids in got.items()}


class Leaves(PP.Rows):
    ROWS = (("choice", ("names", "stays_open", "others", "window", "not_fired")),
            ("shots", ("same_rows",)),
            ("oks", ("names", "stays_open", "others", "window", "no_start", "briefing")),
            ("battle", ("sides", "names", "others", "units", "kept")))

    def __init__(self, name, p, aliens):
        super().__init__(name, p, aliens)
        self.attack = None

    def buttons(self, gc):
        return sorted(shown(view(gc)) & {FIRE, LET_IN, OK}) if view(gc).get("top") else None

    def leave(self, row, *gone):
        """The games of @a gone are killed at once, the others read their names, and all of them come back."""
        p = self.p
        before = L.screens(p)
        here = [s for s in before if s not in gone]
        for s in gone:
            p.drop(s)
        want = {s: sorted(gone) for s in here}

        def named():
            return {s: L.names_in(p, L.window(p.seat(s)).get("title", "")) for s in here}
        L.wait(lambda: named() == want, L.SHOWN_S)
        self.equal(row, "names", named(), want, "the missing players that are named, by seat")
        now = L.screens(p)
        if "stays_open" in dict(self.ROWS)[row]:
            self.cell(row, "stays_open", all([x for x in now[s] if x != L.WAIT] == [x for x in before[s] if x != L.WAIT]
                                             for s in here), f"screens before {before}, now {now}")
        for s in gone:
            p.rejoin(s, wait=False)

        def settled():
            L.close_join_windows(p)
            now = L.screens(p)
            return all(now[s] == before[s] for s in here) and all("missing" not in str(L.window(p.seat(s))) for s in gone)
        L.wait(settled, L.BACK_S, 0.2)
        now = L.screens(p)
        self.equal(row, "others", {s: now[s] for s in here}, {s: before[s] for s in here}, "the screens of those who stayed")
        self.evidence(row, before=before, after=now, windows={s: L.window(p.seat(s)) for s in now})

    def row_choice(self):
        p = self.p
        PP.start(p, self.aliens)
        self.attack = DEF.attack(p, OWNER)
        assert PP.wait(lambda: all(view(gc).get("top") for gc in p.all), DEF.SHOTS_S), L.screens(p)
        self.leave("choice", 3)
        want = {s: sorted([FIRE, LET_IN]) if s == OWNER else [] for s in PP.seats(p)}
        PP.wait(lambda: self.by_seat(self.buttons) == want, DEF.PAGE_S)
        self.equal("choice", "window", self.by_seat(self.buttons), want, "the window's buttons by seat")
        self.equal("choice", "not_fired", view(p.host).get("rows") or [], [], "the host's list of shots")

    def row_shots(self):
        DEF.shots(self.p, f"{self.name}.shots", OWNER)

    def row_oks(self):
        p = self.p
        rows = view(p.host).get("rows")
        for s in (OWNER, 0):
            press(p.seat(s), OK)
            time.sleep(1)
        self.leave("oks", OWNER, 2)
        PP.wait(lambda: self.buttons(p.seat(2)) == [OK] and view(p.seat(2)).get("rows") == rows, DEF.PAGE_S)
        self.equal("oks", "window", {s: [self.buttons(p.seat(s)), view(p.seat(s)).get("rows")] for s in (2, 3)},
                   {s: [[OK], rows] for s in (2, 3)}, "the OK and the shots of the two who have not pressed")
        press(p.seat(3), OK)
        time.sleep(DEF.QUIET_S)
        stacks = self.by_seat(session.states_stripped)
        self.cell("oks", "no_start", not any("BriefingState" in st for st in stacks.values()),
                  f"one OK is missing, the screens by seat: {stacks}")
        press(p.seat(2), OK)
        PP.wait(lambda: all("BriefingState" in session.states_stripped(gc) for gc in p.all), DEF.PAGE_S)
        stacks = self.by_seat(session.states_stripped)
        self.cell("oks", "briefing", all("BriefingState" in st for st in stacks.values()), f"screens by seat: {stacks}")

    def row_battle(self):
        DEF.battle(self.p, f"{self.name}.battle", OWNER, end=self.two_leave)

    def two_leave(self, p, owner):
        before = units(p.host)
        self.leave("battle", owner, 3)
        p.assert_battles_equal("after the return")
        self.equal("battle", "units", self.by_seat(units), self.everywhere(before), "the living units of each seat")
        DEF.win(p, owner)


if __name__ == "__main__":
    PP.run_layouts("pvp_leave_defense", GAMES, {"two_two": ALIENS}, [], rows_of=Leaves, transport="tcp")
