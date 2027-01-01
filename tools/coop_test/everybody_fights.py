"""Everybody fights: custom battles of four players by random moves, one after the other, each with an end.

Not a test of the ordinary run: started by hand, like everybody_plays.py, whose players press the same things here.

  battle   the next one of the list below, with a seed of its own: everybody at the same time and one after the other, all
           together against the computer and in teams. Its mission, map, units and presses come from the seed
  round    everybody presses at random, then all four copies of the battle are equal, the side ends its turn, and they are
           equal again. Nobody asked for a repair
  end      after the last round the aliens fall and the battle is over, unless the players ended it themselves. Everybody
           gets the page after the battle with the same numbers, closes it and is at the main menu

Run:  python tools/coop_test/everybody_fights.py [--battles 10] [--rounds 6] [--presses 25] [--seed N] [--only SPLIT/TURNS]
      --only "XXAA/traditional" = that kind of battle alone. X plays X-COM, A the aliens, the host is the first one.
Exit 0 = every battle ended with equal copies, 1 = a difference, a crash or a game that stands still.
"""
import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import everybody_plays as plays  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 4
KINDS = [(split, turns) for split in ("XXXX", "XXAA", "XXXA", "AXXA", "AAAA") for turns in ("parallel", "traditional")]
MISSIONS = ("STR_TERROR_MISSION", "STR_MEDIUM_SCOUT", "STR_LARGE_SCOUT", "STR_ABDUCTOR", "STR_TERROR_SHIP", "STR_SUPPLY_SHIP")
PLAYER, ALIEN = 0, 1
PAGE = "DebriefingState"


def at_main_menu(gc):
    if session.top_state(gc) != "MainMenuState":
        gc.cmd({"cmd": "dismiss_popup"})
    return session.top_state(gc) == "MainMenuState" or None


class Player(plays.Player):
    """Also one who plays the aliens."""

    def battle_tile(self, a, b, c, d):
        state = self.gc.cmd({"cmd": "battle_state"})
        for u in state.get("units") or []:
            if u.get("coop") == self.seat:
                u["faction"] = PLAYER
        gc = self.gc

        class Seen:
            """The same game, whose own units all count as soldiers."""
            def cmd(self, req):
                return state if req["cmd"] == "battle_state" else gc.cmd(req)
        self.gc = Seen()
        try:
            super().battle_tile(a, b, c, d)
        finally:
            self.gc = gc


class Battle(plays.Run):
    def __init__(self, p, args, write, split):
        super().__init__(p, args, write)
        self.players = [Player(p.seat_of(gc), gc, args.seed, write) for gc in p.all]
        self.pilot.stays = True         # on the page after the battle
        self.sides = {PLAYER: [s for s, c in enumerate(split) if c == "X"], ALIEN: [s for s, c in enumerate(split) if c == "A"]}

    def runs(self):
        """The computer moves, or the host still shows something. A shot that answers an order belongs to no player."""
        state = battle_state(self.p.host)
        return not self.sides.get(state.get("side")) or state.get("isBusy") or state.get("pendingStates")

    def over(self):
        return any(PB.page_open(gc) for gc in self.p.all)

    def gather(self, choice, timeout=120):
        """Everybody closes what is open, until all are on the battlescape, no computer moves and nothing runs, or all are on
        the page after the battle. Nobody closes that page here."""
        end, calm = time.monotonic() + timeout, 0
        while time.monotonic() < end:
            tops = [session.top_state(gc) for gc in self.p.all]
            if set(tops) == {PAGE} or (set(tops) == {"BattlescapeState"} and not self.runs()):
                calm += 1
                if calm == 3:
                    return tops[0]
            else:
                calm = 0
                for n, (gc, top) in enumerate(zip(self.p.all, tops)):
                    self.close(n, gc, top, choice)
            time.sleep(0.1)
        raise AssertionError("the windows did not close: %s" % self.p.describe())

    def close(self, n, gc, top, choice):
        if top in ("BattlescapeState", PAGE, "MainMenuState") or PB.page_open(gc):
            return
        if top == "VoteMenu":
            self.vote(gc, choice)
        elif top == "InventoryState":
            # an item on the mouse pointer goes back with a right click, before that OK does nothing
            gc.cmd({"cmd": "inject_input", "kind": "click", "x": 2, "y": 2, "button": "right"})
            gc.cmd({"cmd": "close_inventory"})
        elif top == "NextTurnState":
            gc.cmd({"cmd": "close_nextturn"})       # the page after the battle may be next, and that one stays
        elif not self.pilot.step(n, gc) and top not in plays.WAITS:
            gc.cmd({"cmd": "inject_input", "kind": "key", "key": plays.ESCAPE})

    def compare(self, where, number):
        if where != PAGE:
            super().compare(where, number)

    def end_side(self, choice, timeout=240):
        """The players whose turn it is press END TURN until the next side with players moves or the battle is over."""
        now = battle_state(self.p.host)
        before, end = (now.get("turn"), now.get("side")), time.monotonic() + timeout
        while time.monotonic() < end:
            state = battle_state(self.p.host)
            if not state.get("inBattle") or self.over():
                return
            at_turn = self.sides.get(state.get("side")) or []
            if at_turn and (state.get("turn"), state.get("side")) != before:
                return
            for n, gc in enumerate(self.p.all):
                seat, top = self.p.seat_of(gc), session.top_state(gc)
                if top == "BattlescapeState":
                    e = event_state(gc)
                    ready = (e.get("coopEndTurnTally") or {}).get("ready") or []
                    if seat in at_turn and seat not in ready and e.get("coopActiveSeat") in (-1, None, seat):
                        PB.press_end_turn(gc)
                else:
                    self.close(n, gc, top, choice)
            time.sleep(0.2)
        raise AssertionError("turn %s of side %s does not end: %s" % (before + (self.p.describe(),)))

    def round(self, number):
        choice = random.Random("%s/%s" % (self.args.seed, number))
        self.p.host.cmd({"cmd": "set_seed", "seed": choice.randrange(1, 1 << 30)})
        self.presses(number)
        where = self.gather(choice)
        self.compare(where, number)
        if where == "BattlescapeState":
            self.end_side(choice)
            self.compare(self.gather(choice), number)

    def finish(self):
        """The aliens fall, the turn ends, everybody reads the same page and goes to the main menu."""
        choice = random.Random("%s/end" % self.args.seed)
        if not self.over():
            PB.win(self.p)
            for _ in range(4):
                self.end_side(choice)
                if self.gather(choice) == PAGE:
                    break
        pages = {s: [a.get(k) for k in ("title", "rating", "rows", "total", "recovered")]
                 for s, a in self.p.each({"cmd": "debrief_state"}).items()}
        assert pages[0][0] and all(v == pages[0] for v in pages.values()), "different pages after the battle: %s" % pages
        self.p.assert_no_desync("the end")
        for gc in self.p.all:
            gc.ok({"cmd": "dismiss_popup"})
        self.p.wait_all("the main menu", at_main_menu, timeout=40)
        return pages[0][0]


def differences(p):
    """What of the battle differs between the host and each client, field by field."""
    def fields(gc):
        out = {}

        def walk(where, value):
            if isinstance(value, dict) and value:
                for k, v in value.items():
                    walk(where + "." + str(k), v)
            elif isinstance(value, list) and value and isinstance(value[0], dict):
                for i, v in enumerate(value):
                    walk("%s[%s]" % (where, v.get("id", i)), v)
            else:
                out[where] = value
        walk("synced", gc.cmd({"cmd": "synced_census"}))
        for u in battle_state(gc).get("units") or []:
            walk("unit[%s]" % u["id"], u)
        for i in gc.cmd({"cmd": "battle_items"}).get("items") or []:
            walk("item[%s]" % i["id"], i)
        return out
    host = fields(p.host)
    for gc in p.clients:
        mine = fields(gc)
        for where in sorted(set(host) | set(mine)):
            if host.get(where) != mine.get(where):
                print("  seat %d %s: %s, the host has %s" % (p.seat_of(gc), where, str(mine.get(where))[:150],
                                                            str(host.get(where))[:150]))


def battle(args, n, split, turns):
    args.seed = args.first + n
    chance = random.Random("battle %s" % args.seed)
    mission = chance.choice(MISSIONS)
    print("----- battle %d: seed %d, %s, %s, %s" % (n + 1, args.seed, split, turns, mission), flush=True)
    started = time.monotonic()
    with party.Party("fights", players=GAMES, options={"battleAutoEnd": False, "CoopTurnMode": turns}) as p:
        with open(os.path.join(p.dir(0), "presses.txt"), "w", encoding="utf-8") as out:
            def write(line):
                out.write(line + "\n")
                out.flush()
            p.start_battle(mission=mission, seed=args.seed, teams={s: "Alien" for s, c in enumerate(split) if c == "A"},
                           seats={s: 2 for s, c in enumerate(split) if c == "X" and s})
            run = Battle(p, args, write, split)
            number = 0
            try:
                for number in range(1, args.rounds + 1):
                    write("--- round %d" % number)
                    run.round(number)
                    if run.over():
                        break
                title = run.finish()
            except Exception as e:  # noqa: BLE001
                run.failed(number, e)
                if "HASH" in str(e):
                    differences(p)
                return False
    print("equal, %d rounds, \"%s\", %.0f s" % (number, title, time.monotonic() - started), flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--battles", type=int, default=10)
    parser.add_argument("--rounds", type=int, default=6, help="a side's turn with players is one round")
    parser.add_argument("--presses", type=int, default=25, help="of each player in a round")
    parser.add_argument("--seed", type=int, default=None, help="of the first battle, the others count up")
    parser.add_argument("--only", default="", help="SPLIT/TURNS, one kind of battle")
    parser.add_argument("--go-on", action="store_true", help="play the others too when a battle has failed")
    args = parser.parse_args()
    args.mode, args.first = "battle", args.seed or random.SystemRandom().randrange(1, 1000000)
    kinds = [tuple(args.only.split("/"))] if args.only else KINDS
    bad = []
    for n in range(args.battles):
        split, turns = kinds[n % len(kinds)]
        if not battle(args, n, split, turns):
            print("the same battle again: python tools/coop_test/everybody_fights.py --battles 1 --rounds %d --presses %d --seed %d "
                  "--only %s/%s" % (args.rounds, args.presses, args.first + n, split, turns), flush=True)
            bad.append(args.first + n)
            if not args.go_on:
                break
    print("%s everybody fights, seed %d%s" % ("FAIL" if bad else "PASS", args.first, ": battles with seed %s" % bad if bad else ""))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
