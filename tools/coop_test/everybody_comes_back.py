"""Everybody comes back: players leave, crash, hang and come back at random moments while the others go on pressing things.

Not a test of the ordinary run: started by hand, because it runs long and looks for what nobody thought of. It sits on
top of everybody_plays.py, which has the presses, the closing of all windows and the comparison.

  drop     a player's game is killed
  leave    a player presses DISCONNECT, and its game waits in the main menu
  hang     a player's game stands still, for less than the 15 seconds after which a player counts as lost, or for more
  back     somebody who is gone joins again: with a new game after a crash, with the same one otherwise
  spoil    a player's copy of the battle or of the world gets a wrong value, so this player alone has to load it again
  press    everybody who is there presses a few things

These come in any order, also while somebody is still joining or loading. At the end of a round everybody comes back. Then:
everybody is in the game without a window that waits, each player has the same seat and name as before, all battles or all
worlds are equal, nobody asked for a repair except after "spoil", and the game goes on: the turn ends, or the clock runs.

The seed gives the same steps again, the time between the games is not the same in every run.

Run:  python tools/coop_test/everybody_comes_back.py [--players 4] [--mode shared|separate|battle] [--transport tcp|udp]
                                                     [--rounds 10] [--steps 8] [--seed N] [--minutes M]
Exit 0 = every round passed, 1 = a difference, a crash or a game that stands still.
"""
import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import everybody_plays as plays  # noqa: E402
import party  # noqa: E402
import party_leave  # noqa: E402
import session  # noqa: E402

GAMES = 4

IN_THE_GAME = ("GeoscapeState", "BattlescapeState", "InventoryState", "BriefingState")
LOST = 21                       # the window "Server connection lost"
LONG_S = (16.5, 22.0)           # a hang after which the player counts as lost
SHORT_S = (0.5, 9.0)


class Run(plays.Run):
    def __init__(self, p, args, write):
        super().__init__(p, args, write)
        self.presses_of = {player.seat: player for player in self.players}
        self.coming = set()     # joined again and not in the game yet
        self.hangs = {}         # {seat: when it goes on}
        self.spoiled = False
        self.count = {}

    # ---- who is there ---------------------------------------------------------------------------------------------

    def gone(self):
        return [n for n in range(1, self.p.players) if not self.p.has_seat(n)]

    def here(self):
        """Clients whose game answers."""
        return [n for n in range(1, self.p.players) if self.p.has_seat(n) and n not in self.hangs]

    def did(self, what, n):
        self.count[what.split()[0]] = self.count.get(what.split()[0], 0) + 1
        self.write("== %s, seat %d" % (what, n))

    def look(self):
        """Who of those who are coming has arrived, and whose hang is over."""
        for n, end in list(self.hangs.items()):
            if time.monotonic() >= end:
                self.goes_on(n)
        for n in list(self.coming):
            if n not in self.hangs and session.top_state(self.p.seat(n)) in IN_THE_GAME:
                self.coming.discard(n)
                self.did("arrived", n)

    def goes_on(self, n):
        """The game runs again. Was it away for too long, its player reads that, and is in the main menu after OK."""
        del self.hangs[n]
        self.p.thaw(n)
        gc = self.p.seat(n)
        time.sleep(0.5)

        def lost():
            return session.top_state(gc) == "MainMenuState" or party_leave.window(gc).get("code") == LOST
        states = {s["seat"]: s["state"] for s in self.p.seats()["seats"]}
        if states.get(n) == "gone" or lost():
            if not party_leave.wait(lost, 30.0):
                raise AssertionError("seat %d was away for too long and does not read it: %s" % (n, session.states_stripped(gc)))
            self.to_the_menu(n, gc)
            self.did("lost", n)

    def to_the_menu(self, n, gc):
        def menu():
            if session.top_state(gc) == "CoopState":
                gc.cmd({"cmd": "coop_dialog_back"})
            return session.top_state(gc) == "MainMenuState"
        if not party_leave.wait(menu, 20.0, 0.3):
            raise AssertionError("seat %d does not get to the main menu: %s" % (n, session.states_stripped(gc)))
        self.p._games[n] = None
        self.p._left = getattr(self.p, "_left", {})
        self.p._left[n] = gc
        self.coming.discard(n)

    # ---- what happens ---------------------------------------------------------------------------------------------

    def drop(self, choice):
        n = choice.choice(self.here())
        self.p.drop(n)
        self.coming.discard(n)
        self.did("drop", n)

    def leave(self, choice):
        who = [n for n in self.here() if n not in self.coming]
        if who:
            n = choice.choice(who)
            self.p.leave(n)
            self.did("leave", n)

    def hang(self, choice):
        n = choice.choice(self.here())
        seconds = choice.uniform(*(LONG_S if choice.random() < 0.35 else SHORT_S))
        self.p.freeze(n)
        self.hangs[n] = time.monotonic() + seconds
        self.did("hang %.1f s" % seconds, n)

    def back(self, choice):
        gone = self.gone()
        if gone:
            n = choice.choice(gone)
            self.p.rejoin(n, wait=False)
            self.coming.add(n)
            self.did("back", n)

    def spoil(self, choice):
        who = [n for n in self.here() if n not in self.coming]
        if not who:
            return
        n, gc = who[0], self.p.seat(who[0])
        if self.in_battle():
            answer = gc.cmd({"cmd": "corrupt_bucket", "name": "unitsStats"})
        else:
            own = [s["id"] for b in self.p.host.cmd({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"] if s.get("owner") == 0]
            answer = gc.cmd({"cmd": "set_soldier_owner", "soldier_id": own[0], "owner": n}) if own else {}
        if answer.get("ok"):
            self.spoiled = True
            self.did("spoil", n)

    def press(self, choice, number):
        """Everybody who is in the game and is not waiting."""
        players = []
        for n in [0] + [n for n in self.here() if n not in self.coming]:
            player = self.presses_of[n]
            player.gc = self.p.seat(n)
            player.begin(number, choice.randrange(1, 6))
            players.append(player)
        end = time.monotonic() + 20
        while any(player.left for player in players) and time.monotonic() < end:
            for player in players:
                if player.left:
                    player.turn()

    # ---- a round --------------------------------------------------------------------------------------------------

    def round(self, number):
        choice = random.Random("%s/%s" % (self.args.seed, number))
        acts = (self.drop, self.leave, self.hang, self.back, self.back, self.back, self.spoil)
        for step in range(self.args.steps):
            act, wait = choice.choice(acts), choice.choice((0, 0, 0.2, 1.0, 3.0))
            if act == self.back or self.here():
                act(choice)
            self.press(choice, "%d.%d" % (number, step))
            time.sleep(wait)
            self.look()
        where = self.all_back(choice)
        self.same_seats()
        if where == "BattlescapeState":
            self.compare_all(choice, where, number)
            self.end_turn(choice)
            self.compare(self.gather(choice), number)
        elif where == "GeoscapeState":
            self.compare(where, number)
            self.clock_runs()
            if self.args.mode == "shared" and choice.random() < 0.3:
                self.players = [self.presses_of[n] for n in range(self.p.players)]
                self.land(choice)

    def all_back(self, choice):
        while self.hangs:
            time.sleep(0.2)
            self.look()
        for n in self.gone():
            self.p.rejoin(n, wait=False)
            self.coming.add(n)
            self.did("back", n)
        where = self.gather(choice, timeout=150)
        self.coming.clear()
        return where

    def same_seats(self):
        if session.top_state(self.p.host) == "MainMenuState":
            return
        seats = {n: self.p.seat(n).cmd({"cmd": "get_coop"}).get("localSeat") for n in range(self.p.players)}
        assert all(n == seat for n, seat in seats.items()), "the seats have changed: %s" % seats
        want = {i: (name, "playing") for i, name in enumerate(self.p.names)}

        def names(n):
            return {s["seat"]: (s["name"], s["state"]) for s in self.p.seats(n)["seats"] if s["state"] != "free"}
        for n in range(self.p.players):     # a game that hung a moment ago still reads what was sent to it meanwhile
            assert party_leave.wait(lambda n=n: names(n) == want, 15.0), "seat %d's list: %s" % (n, names(n))

    def compare_all(self, choice, where, number):
        """A wrong value that no order has shown yet is not found before the next one: then the turn ends first."""
        if self.spoiled:
            self.end_turn(choice)
            where = self.gather(choice, timeout=150)
        self.compare(where, number)

    def compare(self, where, number):
        if self.spoiled and where != "MainMenuState":
            if where == "BattlescapeState":
                self.p.assert_battles_equal("round %d" % number)
            else:
                self.p.slow_clock()
                self.p.assert_worlds_equal("round %d" % number, timeout=90)
                self.p.repair_was_wanted()
            self.p._reports = self.p.desyncs()
            self.spoiled = False
            return
        super().compare(where, number)

    def clock_runs(self):
        first = party_leave.clocks(self.p)

        def runs():
            for n, gc in enumerate(self.p.all):
                top = session.top_state(gc)
                if top == "CoopReportState":
                    gc.cmd({"cmd": "click_widget", "match": "DON'T SEND"})
                elif top != "GeoscapeState":
                    self.pilot.step(n, gc)
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
            return all(now != first[n] for n, now in party_leave.clocks(self.p).items())
        assert party_leave.wait(runs, 30.0), "the clock stands still: %s" % self.p.describe()
        self.p.slow_clock()

    def failed(self, number, error):
        for n in list(self.hangs):
            self.p.thaw(n)
        self.players = list(self.presses_of.values())
        super().failed(number, error)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--players", type=int, default=4)
    parser.add_argument("--mode", choices=("shared", "separate", "battle"), default="battle")
    parser.add_argument("--transport", choices=("tcp", "udp"), default="tcp")
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--steps", type=int, default=8, help="in a round")
    parser.add_argument("--minutes", type=float, default=0, help="stop after the round in which this time is over")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.seed is None:
        args.seed = random.SystemRandom().randrange(1, 1000000)
    again = "python tools/coop_test/everybody_comes_back.py --players %d --mode %s --transport %s --rounds %d --steps %d --seed %d" % (
        args.players, args.mode, args.transport, args.rounds, args.steps, args.seed)
    print("SEED %d. The same steps again: %s" % (args.seed, again), flush=True)
    started = time.monotonic()
    with party.Party("comes_back", players=args.players, transport=args.transport, options={"battleAutoEnd": False}) as p:
        with open(os.path.join(p.dir(0), "presses.txt"), "w", encoding="utf-8") as out:
            def write(line):
                out.write("%7.1f %s\n" % (time.monotonic() - started, line))
                out.flush()
            p.host.cmd({"cmd": "set_seed", "seed": args.seed})
            if args.mode == "battle":
                p.start_battle(seed=args.seed)
            else:
                p.start_campaign(args.mode)
            run = Run(p, args, write)
            for number in range(1, args.rounds + 1):
                write("--- round %d" % number)
                run.count = {}
                try:
                    run.round(number)
                except Exception as e:  # noqa: BLE001
                    run.failed(number, e)
                    raise
                print("round %d of %d: equal, %s, %s, %.0f s" % (number, args.rounds, session.top_state(p.host),
                                                                 run.count, time.monotonic() - started), flush=True)
                if args.mode == "battle" and not run.in_battle():
                    print("the battle is over", flush=True)
                    break
                if args.minutes and time.monotonic() - started > args.minutes * 60:
                    break
    print("PASS everybody comes back, seed %d" % args.seed, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
