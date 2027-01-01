"""Two whole months of a PvP campaign with four players: two X-COM players against two alien players. Three
against one is the same campaign in test_pvp_party_campaign_three_one.py.

One campaign per layout, every step after the other in the same world. The clock runs through both months, no day is left
out. The game is hosted over TCP, because a player leaves and comes back.
  two_two    seats 1 and 3 play the aliens, the host and seat 2 play X-COM
  three_one  the host plays the aliens, seats 1, 2 and 3 play X-COM

Month 1
  start      everybody waits for the last first base, every X-COM player has a base, a wallet and a crew
  missions   the UFOs that the game sends in two weeks, and one more that flies far from every radar: each one is on every
             alien player's globe with its details as soon as it flies, and on an X-COM player's globe only after X-COM has
             detected it
  orders     every X-COM player pays from the own wallet, the alien players' orders are refused
  landing    the last X-COM player's Skyranger lands with one soldier of each X-COM player. The aliens are dealt to all
             alien players. One whole round is played: a side's turn ends with its last player's END TURN. Then one
             player's game is killed in the battle and comes back with a new one. X-COM wins, and one player sells
             everything: equal shares for everybody who had a soldier there
  month      the monthly reports: wallets by the formulas, the aliens' report shows X-COM as a whole
Month 2
  research   one player's topic ends: only that player has it
  away       an X-COM player leaves by the menu and comes back: everybody waits and reads the name, seat, wallets and bases
             are as before, and a purchase after the return is paid from the own wallet. A page of the Ufopaedia that the
             aliens have read is not marked as read for an X-COM player
  defence    a battleship attacks the base of an X-COM player: the window on every machine, the choice for the owner only,
             the battle after everybody's OK. All alien players vote to give up, and that is a surrender
  resume     save, everybody quits, everybody comes back: sides, bases, wallets, research
  month_two  as month, in the resumed game
  end        no machine saw a difference or needed a repair, and no client wrote a save
Exit 0 only when every cell passes, else 1. Rows and cells: Campaign.ROWS. The steps come from the tests
test_pvp_party_battle.py, _base_defense.py and _resume.py, where each of them is explained.

Run:  py -3 tools/coop_test/test_pvp_party_campaign.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party_leave as L  # noqa: E402
import pvp_party as PP  # noqa: E402
import session  # noqa: E402
import team_battle as TB  # noqa: E402
import team_campaign as TC  # noqa: E402
import test_pvp_party_base_defense as DEF  # noqa: E402
import test_pvp_party_battle as BAT  # noqa: E402
import test_pvp_party_resume as RES  # noqa: E402

GAMES = 4
LAYOUTS = {"two_two": (1, 3), "three_one": (0,)}
KILLED = {"two_two": 3, "three_one": 2}             # whose game is killed in the battle
LEAVES = {"two_two": 2, "three_one": 3}             # who leaves on the globe
SEED = 1
HIDDEN = {"type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA", "trajectory": "P0",
          "state": "flying", "detected": False, "lon": -2.2, "lat": 0.5}         # over the Pacific
MISSION_DAYS = 15
MONTHS = {1: 31, 2: 28}                             # the last days of January and February 1999
AWAY = ("waits", "seat", "sides", "bases", "wallets")
DAY_SPEED, HOUR_SPEED = 5, 4
PAGE = "STR_MEDI_KIT"
IGNORED = 4                                         # a UFO that is gone and only still in the list


class Campaign(PP.Rows):
    STEPS = dict(PP.Rows.ROWS)                      # the cells of the rows that come from there
    ROWS = (("start", STEPS["start"]),
            ("missions", ("flown", "aliens_see", "xcom_sees", "equal")),
            ("orders", STEPS["orders"]),
            ("landing", ("asked", "sides", "teams", "round", "killed", "returned", "page", "sale", "equal")),
            ("month", STEPS["month"]),
            ("research", STEPS["research"]),
            ("away", AWAY + ("pages", "purchase", "equal")),
            ("defence", ("windows", "others_refused", "same_rows", "waits", "briefing", "sides", "surrender", "kept")),
            ("resume", ("sides", "bases", "wallets", "research", "refused", "equal")),
            ("month_two", STEPS["month"]),
            ("end", ("no_repair", "no_client_save")))

    def __init__(self, name, p, aliens):
        super().__init__(name, p, aliens)
        self.split = "".join("A" if s in self.aliens else "X" for s in PP.seats(p))     # as team_battle.py names it

    def clock(self):
        return self.p.host.ok({"cmd": "geo_clock"})

    def near_month_end(self):
        """The clock runs to the last evening of the month, in days and then in hours."""
        month = self.clock()["month"]
        last = MONTHS[month]

        def reached(day, hour):
            c = self.clock()
            assert c["month"] == month, f"the clock ran past the month: {c}"
            return (c["day"], c["hour"]) >= (day, hour)
        assert self.run(lambda: reached(last - 3, 0), PP.MONTH_S, DAY_SPEED), f"day {last - 3} never came ({self.clock()})"
        assert self.run(lambda: reached(last, 18), PP.DAY_S, HOUR_SPEED), f"the last evening never came ({self.clock()})"

    # ---- month 1 ---------------------------------------------------------------------------------------------------

    def row_missions(self):
        p = self.p
        flown, hidden, late, leaked = {}, [], [], []
        p.host.ok({"cmd": "set_seed", "seed": SEED})
        p.host.ok(dict(HIDDEN, cmd="spawn_ufo"))

        def ufos(gc):
            return {u["uniqueId"]: u for u in gc.ok({"cmd": "globe_view"})["ufos"] if u["status"] != IGNORED}

        def look():
            """Every UFO is checked once, with a standing clock."""
            new = [n for n in ufos(p.host) if n not in flown]
            if not new:
                return self.clock()["day"] >= MISSION_DAYS
            p.slow_clock()
            for gc in p.all:
                PP.close_windows(gc)
            for n in new:
                PP.wait(lambda: all(n in ufos(gc) for gc in p.clients), PP.APPLY_S)
                here = {s: ufos(p.seat(s)).get(n) for s in PP.seats(p)}
                if not here[0]:
                    continue
                flown[n] = here[0]["type"]
                if not here[0]["detected"]:
                    hidden.append(n)
                late.extend([n, s] for s in self.aliens if not here[s] or not here[s]["drawn"] or not here[s]["details"])
                leaked.extend([n, s] for s in self.xcom if not here[s] or here[s]["drawn"] != here[0]["detected"])
            return False
        assert self.run(look, PP.MONTH_S, DAY_SPEED), f"day {MISSION_DAYS} never came ({self.clock()})"
        self.evidence("missions", flown=flown, undetected=hidden)
        self.cell("missions", "flown", len(flown) > 1 and hidden, f"control: {len(flown)} UFOs, {len(hidden)} of them not detected")
        self.cell("missions", "aliens_see", not late, f"UFOs [number, seat] that an alien player does not see: {late}")
        self.cell("missions", "xcom_sees", not leaked, f"UFOs [number, seat] that X-COM sees or misses wrongly: {leaked}")
        self.to_globe()
        p.assert_worlds_equal(f"{self.name} after the UFOs")
        self.cell("missions", "equal", True, "every world equal to the host's")

    def row_landing(self):
        p, owner, row = self.p, self.xcom[-1], f"{self.name}.landing"
        crewed = BAT.crew(p, owner, self.xcom)
        asked = BAT.fly(p, owner)
        PP.cell(row, "asked", [] if asked == [owner] else [f"seats {asked} are asked, want {owner}"], f"only seat {owner}")
        p.host.ok({"cmd": "set_seed", "seed": SEED})
        p.seat(owner).ok({"cmd": "confirm_landing"})
        BAT.fight(p, row, crewed, between=self.round_and_return)
        BAT.page_and_sale(p, row, crewed)
        for s in reversed(PP.seats(p)):
            BAT.BES.press_ok(p.seat(s))
        self.to_globe()
        p.assert_worlds_equal(f"{self.name} after the landing")
        self.cell("landing", "equal", True, "every world equal to the host's")

    def checked(self, row, name, good, *checks):
        """A cell of checks that raise team_battle.Failed or a time-out."""
        bad = []
        for check in checks:
            try:
                check()
            except (TB.Failed, AssertionError, TimeoutError) as e:
                bad.append(f"{type(e).__name__}: {str(e)[:500]}")
        PP.cell(f"{self.name}.{row}", name, bad, good)

    def round_and_return(self):
        p, gone = self.p, KILLED[self.name]
        self.checked("landing", "teams", "the aliens are dealt in turn, allies see the same", lambda: TB.check_sides(p, self.split),
                     lambda: TB.check_units(p, self.split), lambda: TB.check_sight(p, self.split))
        self.checked("landing", "round", "each side's turn ends with its last player", lambda: TB.check_turns(p, self.split),
                     lambda: p.assert_battles_equal("after the round"))
        p.wait_all("the battle without a window", lambda gc: TB.close_turn_window(gc) or PP.top(gc) == "BattlescapeState")
        time.sleep(PP.QUIET_S)
        before = {i: u["coop"] for i, u in TB.units(p.host).items()}
        p.drop(gone)
        self.named("landing", "killed", gone)
        p.rejoin(gone)
        p.wait_battle_idle()
        owners = self.by_seat(lambda gc: {i: u["coop"] for i, u in TB.units(gc).items()})
        seat = p.seat(gone).ok({"cmd": "get_coop"})["localSeat"]
        self.checked("landing", "returned", f"seat {gone} is back with its units, and every battle is equal",
                     lambda: TB.want(seat == gone, f"the player is in seat {seat}, want {gone}"),
                     lambda: TB.want(owners == self.everywhere(before), f"units {owners}, before {before}"),
                     lambda: TB.check_sides(p, self.split), lambda: p.assert_battles_equal("after the return"))

    def named(self, row, name, gone):
        """Everybody who is still here waits, and the window names the one who is gone and nobody else."""
        p = self.p

        def titles():
            return {p.seat_of(gc): L.window(gc).get("title", "") for gc in p.all}
        PP.wait(lambda: all(L.names_in(p, t) == [gone] for t in titles().values()), L.SHOWN_S)
        seen = titles()
        self.cell(row, name, all(L.names_in(p, t) == [gone] for t in seen.values()), f"without {p.names[gone]}: {seen}")

    # ---- month 2 ---------------------------------------------------------------------------------------------------

    def snapshots(self):
        return self.by_seat(RES.snapshot)

    def row_away(self):
        p, gone = self.p, LEAVES[self.name]
        for seat in self.aliens:
            p.seat(seat).ok({"cmd": "separate_ufopedia_status", "rule": PAGE, "status": 1})
        before = self.snapshots()
        p.leave(gone)
        self.named("away", "waits", gone)
        p.rejoin(gone)
        p.slow_clock()
        after = self.snapshots()
        seat = p.seat(gone).ok({"cmd": "get_coop"})["localSeat"]
        self.equal("away", "seat", seat, gone, "the seat after the return")
        expected = RES.expected(p, [])
        RES.compare(p, f"{self.name}.away", before, after, {k: expected[k] for k in ("sides", "bases", "wallets")})
        read = self.by_seat(lambda gc: gc.ok({"cmd": "separate_ufopedia_status", "rule": PAGE})["players"])
        self.cell("away", "pages", not any(1 in marks.values() for marks in read.values()),
                  f"a page that the aliens have read is unread for every X-COM player: {read}")
        want = dict(PP.wallets(p.host))
        p.seat(gone).ok({"cmd": "buy", "item": PP.RIFLE, "count": PP.RIFLES, "base": p.bases[gone]})
        want[p.names[gone]] -= PP.RIFLES * PP.RIFLE_COST
        PP.wait(lambda: PP.wallets(p.host) == want, PP.APPLY_S)
        self.equal("away", "purchase", self.same_wallets(), self.everywhere(want), "wallets after the purchase")
        self.to_globe()
        p.assert_worlds_equal(f"{self.name} after the return")
        self.cell("away", "equal", True, "every world equal to the host's")

    def row_defence(self):
        p, owner, row = self.p, self.xcom[0], f"{self.name}.defence"
        DEF.windows(p, row, owner, DEF.attack(p, owner))
        DEF.shots(p, row, owner)
        DEF.oks(p, row, owner)
        DEF.battle(p, row, owner, end=self.surrender)

    def surrender(self, p, owner):
        self.checked("defence", "surrender", "every alien player votes, nobody else is asked, and X-COM wins",
                     lambda: TB.aliens_turn(p, self.split), lambda: TB.check_giving_up(p, self.split, self.aliens[-1]))
        TC.close_pages(p, self.split)

    def row_resume(self):
        p, row, actor = self.p, f"{self.name}.resume", self.xcom[-1]
        gc, base = p.seat(actor), p.bases[actor]
        topic = gc.ok({"cmd": "available_research", "base": base})["topics"][0]
        gc.ok({"cmd": "research_start", "topic": topic, "scientists": 1, "base": base})
        p.wait_all("the project on every machine",
                   lambda m: any(r["name"] == topic for b in PP.bases(m) if b["name"] == base for r in b["research"]))
        before = self.snapshots()
        self.evidence("resume", before=before)
        RES.quit_and_resume(p, f"pvp_party_campaign_{self.name}.sav")
        RES.compare(p, row, before, self.snapshots(), RES.expected(p, [(base, topic)]))
        RES.refused(p, row)
        self.to_globe()
        p.assert_worlds_equal(f"{self.name} after the resume")
        self.cell("resume", "equal", True, "every world equal to the host's")

    def row_month_two(self):
        self.row_month("month_two")

    def row_end(self):
        p = self.p
        months = self.by_seat(lambda gc: gc.ok({"cmd": "geo_state"})["monthsPassed"])
        assert months == self.everywhere(2), f"months passed: {months}"
        self.equal("end", "no_repair", p.desyncs(), {}, "differences and repairs by seat")
        self.checked("end", "no_client_save", "no client wrote a save",
                     *[lambda gc=gc: session.assert_client_zero_disk(gc.user_dir) for gc in p.clients])


def play(layout):
    PP.run_layouts("pvp_campaign", GAMES, LAYOUTS, [layout], rows_of=Campaign, transport="tcp")


if __name__ == "__main__":
    play("two_two")
