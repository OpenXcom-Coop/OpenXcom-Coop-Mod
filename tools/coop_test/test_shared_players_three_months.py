"""Three months of one SHARED campaign with four players, with everything in it that the other test_shared_players_* files
test one by one, and without one repair of anybody's copy.

The rows of the other files are run as they are, their text is there. New here is that they follow each other in one
campaign, that the clock runs through every day, and that after each part all four worlds are equal and no machine has
asked for a repair (`no repair` rows).

  start    everybody watches the host place and name the first base.
  month 1  who owns the starting soldiers and those an event brings, orders of everybody and their answers, a soldier as a
           gift, pointers on the globe, a day with a slow line. Then a battle with a full craft: one player says NO to the
           landing and one says YES, everybody walks a soldier, the last alien falls, everybody reads the page.
           The month ends. The host saves, everybody leaves, a stranger is not let in, and the same four go on.
  month 2  all four equip soldiers from one pile. A battle with aliens that shoot back: player 4's game ends in turn 1,
           player 4 comes back and turns 2 and 3 are played by everybody. Everybody votes to leave. The month ends.
  month 3  player 3 builds a second base. Aliens attack the first one, everybody defends it and it stands. Player 2 gets a
           soldier, player 2's game ends at the same moment on the globe, and player 2 comes back. The month ends.
  the end  aliens attack the first base again, everybody votes to leave, and only the second base is left.

EVIDENCE line per row, then PASS / FAIL. After a red row of a battle or a month the next ones have nothing to build on, so
the test ends there. Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
import test_shared_players_battle as battle  # noqa: E402  (main-guarded, like the next ones)
import test_shared_players_gear as gear  # noqa: E402
import test_shared_players_globe as globe  # noqa: E402
import test_shared_players_month as months  # noqa: E402
import test_shared_players_orders as orders  # noqa: E402
import test_shared_players_owners as own  # noqa: E402
import test_shared_players_start as first  # noqa: E402
from harness import LAND_LAT, LAND_LON, NO_AUTO_EQUIP  # noqa: E402
from shared_players import (Rows, answer_reports, asked, back_again, box_text, end_turn, fighters, fly_to_site, hire,  # noqa: E402
                            in_battle, load, pick_site, seats, skyranger, soldiers, soldiers_of, stack, type_text, until)

GAMES = 4

PRODUCT = "STR_LASER_PISTOL"
SECOND_BASE = "SecondBase"
BATTLE_S, MONTH_S, BACK_S = 60, 900, 90
POINTS = 5000


class Stop(Exception):
    """A row is red that everything after it needs."""


class Run:
    def __init__(self, p, r):
        self.p, self.r = p, r

    def need(self, row, ok, evidence):
        if not self.r.check(row, ok, evidence):
            raise Stop(row)

    def same(self, after):
        """All worlds are equal, and nobody had to ask for the host's world to get there."""
        self.p.assert_worlds_equal(after)
        self.need(f"no repair: {after}", not self.p.desyncs(), {"differences or repairs by seat": self.p.desyncs()})

    # ---- battles ----------------------------------------------------------------------------------------------------

    def board(self, crew):
        craft = skyranger(self.p.host)
        load(self.p, craft, crew)
        return craft, {i: n for n, ids in crew.items() for i in ids}

    def to_battle(self, name, want):
        self.p.wait_all("the battle", lambda gc: in_battle(gc) and not asked(gc), timeout=BATTLE_S)
        ok = until(lambda: all(fighters(gc) == want for gc in self.p.all))
        self.need(f"{name}: everybody is there", ok, {"want": want, "in the battle": [fighters(gc) for gc in self.p.all]})
        self.p.enter_battle()
        self.p.assert_battles_equal(f"{name}, turn 1")

    def won(self, name):
        """The last alien falls, everybody ends the turn, reads the same page and closes it."""
        PB.win(self.p)
        for gc in self.p.all:
            PB.press_end_turn(gc)

        def pages():
            for gc in self.p.all:
                if session.top_state(gc) == "NextTurnState":
                    gc.cmd({"cmd": "close_nextturn"})
            return all(PB.page_open(gc) for gc in self.p.all)
        there = until(pages, 90, 0.2)
        read = {n: [a.get(k) for k in ("title", "rating", "rows", "total", "recovered")]
                for n, a in self.p.each({"cmd": "debrief_state"}).items()}
        for gc in self.p.all:
            gc.wait_for("the globe", lambda gc=gc: session.drain_to_geoscape(gc, _in(60)) or None, timeout=70)
        self.p.wait_globe()
        self.need(f"{name}: one page for all", there and all(v == read[0] for v in read.values()) and bool(read[0][0]), read)
        self.same(name)

    def away(self, name, seat, top):
        """That player's game ends and the player comes back. The host presses RESUME if its window has that button: whether
        the window closes by itself is a row of test_shared_players_drop."""
        p = self.p
        p.drop(seat)
        stay = seats(p)
        named = until(lambda: all(p.names[seat] in (box_text(p.seat(n)) or "") for n in stay), 30)
        texts = {n: box_text(p.seat(n)) for n in stay}
        p.rejoin(seat, wait=False)
        back = until(lambda: back_again(p, seat, press=True) and all(stack(gc)[-1:] == [top] for gc in p.all), BACK_S)
        self.need(f"{name}: player {seat + 1} is back", named and back, {"windows": texts, "stacks": {
            n: stack(p.seat(n)) for n in seats(p)}})

    # ---- months -----------------------------------------------------------------------------------------------------

    def rest_of_the_month(self, name):
        """The clock runs through every day until every machine is in the next month. Nobody shoots down UFOs here: without
        the points of the first line the council closes the project after the second bad month."""
        p, passed = self.p, months.month(self.p.host)[0]
        for gc in reversed(p.all):
            gc.ok({"cmd": "add_research_score", "points": POINTS})
        end = geo.time.time() + MONTH_S
        while months.month(p.host)[0] == passed and geo.time.time() < end:
            p.skip_minutes(12 * 60)
            assert not in_battle(p.host), "a battle that this test did not ask for"
        same = until(lambda: all(months.month(gc) == months.month(p.host) for gc in p.all), 60)
        p.wait_globe()
        self.need(f"{name} ends", same and months.month(p.host)[0] == passed + 1,
                  {"month, money, monthly numbers": [months.month(gc) for gc in p.all]})
        self.same(name)

    def start(self):
        p = self.p
        p.lobby("shared")
        p.ready()
        p.press_start()
        p.host.wait_for("the host's site pick", lambda: session.has_state(p.host, "BuildNewBaseState"))
        watch = until(lambda: all(first.site(gc)["watch"]["open"] for gc in p.clients), first.FAST_S)
        pick_site(p.host)
        type_text(p.host, gear.BASE)
        named = until(lambda: all(first.field(gc) == gear.BASE for gc in p.all), first.FAST_S)
        pins = [first.pin(gc) for gc in p.clients]
        self.need("everybody watches the first base", watch and named and pins[0][0] and all(x == pins[0] for x in pins),
                  {"names": [first.field(gc) for gc in p.all], "pins": pins, "stacks": [stack(gc) for gc in p.all]})
        session.click_widget_ready(p.host, "OK")
        p.begin()
        p.slow_clock()
        self.same("the start")

    def month_1(self):
        p, r = self.p, self.r
        r.run("start_deal", own.row_start_deal, p)
        r.run("event", own.row_event, p)
        for gc in reversed(p.all):      # every "yes" below sells one
            gc.ok({"cmd": "give_items", "item": orders.ITEM, "count": 10, "base": gear.BASE})
        for actor, other in ((2, 1), (3, 2), (1, 3)):
            for row in (orders.row_hire, orders.row_own_soldier, orders.row_no, orders.row_yes_and_no):
                r.run(f"{row.__name__} {actor}", row, p, actor, other)
        r.run("gift", own.row_gift, p)
        r.run("pointers", globe.row_pointers, p)
        r.run("gone", globe.row_gone, p)
        r.run("slow", globe.row_slow, p)
        self.same("the orders of month 1")

        for gc in reversed(p.all):
            gc.ok({"cmd": "discover_research", "topic": PRODUCT})
        topic = p.host.ok({"cmd": "available_research"})["topics"][0]
        p.seat(1).ok({"cmd": "research_start", "topic": topic, "scientists": 2})
        p.seat(2).ok({"cmd": "manufacture_start", "item": PRODUCT, "engineers": 1, "qty": 40})
        hire(p, 1)
        before = battle.owners(p.host)
        craft, want = self.board(battle.full_crew(p))
        fly_to_site(p, craft)
        p.seat(3).ok({"cmd": "decline_landing"})
        ok = until(lambda: not asked(p.seat(3))) and all(asked(p.seat(n)) for n in (0, 1, 2))
        self.need("one NO, the others are still asked", ok, {"stacks": [stack(gc) for gc in p.all]})
        p.seat(2).ok({"cmd": "confirm_landing"})
        self.to_battle("the full craft", want)
        PB.pin_aliens(p)
        PB.everybody_steps(p)
        r.check("the full craft: a turn of everybody", end_turn(p), {"stacks": [stack(gc) for gc in p.all]})
        self.won("the full craft")
        r.check("the soldiers belong to whom they belonged", all(battle.owners(gc) == before for gc in p.all),
                {"before": before, "after": [battle.owners(gc) for gc in p.all]})
        self.rest_of_the_month("month 1")

    def save_and_go_on(self):
        p = self.p
        before = battle.owners(p.host), months.month(p.host)
        p.host.ok({"cmd": "save_game", "file": months.SAVE})
        for gc in p.clients + [p.host]:
            gc.ok({"cmd": "disconnect_to_menu"})
        ok = until(lambda: all(months.at_menu(gc) for gc in p.all), 30)
        self.need("everybody has left", ok, {"stacks": [stack(gc) for gc in p.all]})
        p.transport = "tcp"     # a host on a direct UDP port takes nobody in again, and players come back later on
        months.stranger_stays_out(self.r, p)
        p.join(seats(p)[-1])
        p.ready()
        p.press_resume()
        ok = until(lambda: all((battle.owners(gc), months.month(gc)) == before for gc in p.all))
        self.need("the same four go on", ok, {"before": before, "after": [
            [battle.owners(gc), months.month(gc)] for gc in p.all]})
        self.same("the resume")

    def month_2(self):
        p, r = self.p, self.r
        p.slow_clock()
        for gc in reversed(p.all):
            for item, n in ((gear.PLENTY, 8), (gear.LAST, 1)):
                gc.ok({"cmd": "give_items", "item": item, "count": n, "base": gear.BASE})
        t = gear.Test(p)
        for n in t.on:
            gear.open_screen(p.seat(n), t.own[n])
        for name in ("live_gear", "last_item", "host_joins", "pointers", "host_leaves", "saved"):
            r.run(name, lambda rows, name=name: getattr(t, "row_" + name)(rows))
        p.each({"cmd": "close_screens"})
        p.wait_globe()
        self.same("the gear of month 2")

        craft, want = self.board({n: soldiers_of(p.host, n)[:2] for n in seats(p)})
        fly_to_site(p, craft)
        p.host.ok({"cmd": "confirm_landing"})
        self.to_battle("the aliens shoot", want)
        self.away("the aliens shoot", 3, "BattlescapeState")
        p.assert_battles_equal("everybody is back")
        for turn in (2, 3):
            self.need(f"the aliens shoot: turn {turn}", end_turn(p), {"stacks": [stack(gc) for gc in p.all]})
            p.assert_battles_equal(f"turn {turn}")
        p.leave_battle()
        p.wait_globe()
        self.same("the aliens shoot")
        self.rest_of_the_month("month 2")

    def month_3(self):
        p = self.p
        p.seat(2).ok({"cmd": "build_new_base", "lon": LAND_LON, "lat": LAND_LAT, "name": SECOND_BASE, "liftX": 2, "liftY": 2})
        ok = until(lambda: all(SECOND_BASE in bases(gc) for gc in p.all))
        self.need("player 3 builds a base", ok, {"bases": [bases(gc) for gc in p.all]})

        self.base_attacked("the defence")
        PB.pin_aliens(p)
        PB.everybody_steps(p)
        self.r.check("the defence: a turn of everybody", end_turn(p), {"stacks": [stack(gc) for gc in p.all]})
        self.won("the defence")
        self.need("the base stands", all(len(bases(gc)) == 2 for gc in p.all), {"bases": [bases(gc) for gc in p.all]})

        had, given = soldiers(p.host), soldiers_of(p.host, 3)[-1]
        p.seat(3).ok({"cmd": "gift", "name": had[given][1], "owner": 1})
        self.away("on the globe", 1, "GeoscapeState")
        now = [soldiers(gc) for gc in p.all]
        self.r.check("the gift is done for all or for nobody", all(x == now[0] for x in now) and now[0][given][0] in (1, 3)
                     and {i: x for i, x in now[0].items() if i != given} == {i: x for i, x in had.items() if i != given},
                     {"soldier": given, "owners": [x[given][0] for x in now]})
        p.seat(1).cmd({"cmd": "dismiss_notice"})     # open only if the game ended after the soldier had come
        self.same("everybody is back on the globe")
        hired = months.everybody_hires(p)
        self.r.check("everybody hires again", hired, {})
        self.rest_of_the_month("month 3")

    def the_end(self):
        p = self.p
        self.base_attacked("the lost base")
        p.leave_battle()
        p.wait_globe()
        ok = until(lambda: all(bases(gc) == [SECOND_BASE] for gc in p.all), 60)
        self.need("only the second base is left", ok, {"bases": [bases(gc) for gc in p.all]})
        self.same("the lost base")

    def base_attacked(self, name):
        """Aliens land at the first base: every soldier there is in the battle."""
        p = self.p
        ufo = p.host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                         "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"})
        p.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
        self.to_battle(name, battle.owners(p.host))


def bases(gc):
    return [b["name"] for b in gc.ok({"cmd": "geo_state"})["bases"]]


def _in(seconds):
    return geo.time.time() + seconds


def main():
    options = dict(NO_AUTO_EQUIP, battleAutoEnd=False)
    with party.Party("spmonths", players=GAMES, mods=(own.MOD,), options=options, relay=range(1, GAMES)) as p:
        r = Rows()
        run = Run(p, r)
        try:
            for part in (run.start, run.month_1, run.save_and_go_on, run.month_2, run.month_3, run.the_end):
                t0 = geo.time.time()
                part()
                print(f"PART {part.__name__}: {geo.time.time() - t0:.0f} s", flush=True)
            p.finish()
        except Stop as e:
            print(f"STOP after the red row: {e}", flush=True)
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
