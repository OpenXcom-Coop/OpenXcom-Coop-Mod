"""Everybody fights: custom battles of three or four players by random moves, one after the other, each with an end.

Not a test of the ordinary run: started by hand, like everybody_plays.py, whose players press the same things here.

  battle   the next one of the list below, with a seed of its own: everybody at the same time and one after the other, all
           together against the computer and in teams. Its mission, map, units and presses come from the seed
  round    everybody presses at random, then all copies of the battle are equal, whoever has the turn ends it, and they
           are equal again. Nobody asked for a repair
  away     with --away 30 in 30 of 100 rounds a player who is not the host leaves, or its game is killed, and comes back
  end      after the last round the other side falls and the battle is over, unless the players ended it themselves. Everybody
           gets the page after the battle with the same numbers, closes it and is at the main menu

Run:  python tools/coop_test/everybody_fights.py [--players 4] [--battles 10] [--rounds 6] [--presses 25] [--seed N] [--only SPLIT/TURNS]
      [--away 30]
      --only "XXAA/traditional" = that kind of battle alone. X plays X-COM, A the aliens, the host is the first one.
Exit 0 = every battle ended with equal copies, 1 = a difference, a crash or a game that stands still.
"""
import argparse
import os
import random
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import everybody_plays as plays  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 4
SPLITS = {3: ("XXX", "XXA", "XAA", "AXX", "AAA"), 4: ("XXXX", "XXAA", "XXXA", "AXXA", "AAAA")}
MISSIONS = ("STR_TERROR_MISSION", "STR_MEDIUM_SCOUT", "STR_LARGE_SCOUT", "STR_ABDUCTOR", "STR_TERROR_SHIP", "STR_SUPPLY_SHIP")
PLAYER, ALIEN = 0, 1
PAGE = "DebriefingState"


def at_main_menu(gc):
    if session.top_state(gc) != "MainMenuState":
        gc.cmd({"cmd": "dismiss_popup"})
    return session.top_state(gc) == "MainMenuState" or None


class Player(plays.Player):
    """Also one who plays the aliens, and one who attacks: a unit, its weapon, a line of the menu, an enemy, one press each."""
    plan = ()

    def turn(self):
        """A press takes effect before the next one: a soldier walks, a menu opens."""
        super().turn()
        time.sleep(0.05)

    def press(self, widgets):
        begins, a, b = (self.rng.random() for _ in range(3))
        top = session.top_state(self.gc)
        if self.plan:
            what, self.plan = self.plan[0], self.plan[1:]
            if what(top, a):
                return
            self.plan = ()
        elif top == "BattlescapeState" and begins < 0.3 and self.attack(a, b):
            return
        super().press(widgets)

    def attack(self, a, b):
        units = battle_state(self.gc).get("units") or []
        own = [u for u in units if u.get("coop") == self.seat and not u.get("isOut")]
        if not own:
            return False
        u = own[int(a * len(own))]
        enemies = sorted((u["x"] - e["x"]) ** 2 + (u["y"] - e["y"]) ** 2 + e["id"] / 1e9 for e in units)
        enemies = [e for d in enemies[:12] for e in units if (u["x"] - e["x"]) ** 2 + (u["y"] - e["y"]) ** 2 + e["id"] / 1e9 == d
                   and e.get("faction") not in (u.get("faction"), 2) and not e.get("isOut") and e.get("visibleHere", True)][:3]
        if not enemies:
            return False
        e = enemies[int(b * len(enemies))]
        self.plan = (self.weapon, self.menu, lambda top, a: self.tile(e, "left"))
        return self.tile(u, "left")

    def tile(self, u, button):
        self.gc.cmd({"cmd": "battle_camera_center", "x": u["x"], "y": u["y"], "z": u["z"]})
        answer = self.gc.cmd({"cmd": "map_tile_click", "x": u["x"], "y": u["y"], "z": u["z"], "button": button})
        self.note("attack: %s click on unit %d at %d,%d,%d%s" % (button, u["id"], u["x"], u["y"], u["z"],
                                                                "" if answer.get("clicked") else ", not on the screen"))
        return True

    def weapon(self, top, a):
        if top != "BattlescapeState":
            return False
        self.click(20 if a < 0.3 else 300, 170, "left", "attack: the %s hand" % ("left" if a < 0.3 else "right"))
        return True

    def menu(self, top, a):
        items = [w for w in self.gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
                 if "ActionMenuItem" in w["type"] and w["visible"]] if top == "ActionMenuState" else []
        if not items:
            return False
        w = items[int(a * len(items))]
        self.click(w["x"] + w["w"] // 2, w["y"] + w["h"] // 2, "left", "attack: the menu")
        return True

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
        # the side of the battle that each one plays. With nobody on X-COM all players are the first side
        aliens = [s for s, c in enumerate(split) if c == "A" and "X" in split]
        self.away = 0
        self.sides = {PLAYER: [s for s in range(len(split)) if s not in aliens], ALIEN: aliens}

    def presses(self, number):
        """With --away: in some rounds one of the others leaves between two presses, or its game is killed, and comes back."""
        choice = random.Random("%s/%s/away" % (self.args.seed, number))
        gone, killed = choice.randrange(1, len(self.players)), choice.random() < 0.5
        if choice.randrange(100) >= self.args.away:
            return super().presses(number)
        every = self.args.presses
        self.args.presses = choice.randrange(1, every)
        try:
            super().presses(number)
            player = next(pl for pl in self.players if pl.seat == gone)
            if self.over() or session.top_state(player.gc) == "MainMenuState":
                return
            player.note("the game is killed" if killed else "leaves")
            (self.p.drop if killed else self.p.leave)(gone)
            time.sleep(choice.random() * 18)        # the host has noticed it by then or not
            player.note("comes back")
            player.gc = self.p.rejoin(gone, wait=False)
            self.p.wait_all("everybody is back in the battle", self.back, timeout=120)
            self.away += 1
            self.args.presses = every - self.args.presses
            super().presses("%s, the rest" % number)
        finally:
            self.args.presses = every

    def back(self, gc):
        """The battle is there and no window waits for a player. Screens of the game itself may be open. Who comes back
        before the host's waiting window is open leaves a "has joined" window there, which wants an OK."""
        tops = session.states_stripped(gc)
        if tops[-1:] == ["Profile"]:
            gc.cmd({"cmd": "profile_ok", "top": True})
        elif tops[-1:] == ["NextTurnState"]:
            gc.cmd({"cmd": "close_nextturn"})       # the waiting window of who came back lies under it
        elif tops[-1:] == ["InfoboxOKState"]:
            gc.cmd({"cmd": "inject_input", "kind": "key", "key": plays.ESCAPE})    # a soldier is down: the battle goes on after OK
        # or the battle has ended with this player away, and everybody is on the page
        return PAGE in tops or ("BattlescapeState" in tops and not any(t in tops for t in ("CoopState", "Profile")))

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
        if top == "CoopState" and PB.page_open(gc):     # one side has left or given up: the other side reads it over the page
            window = gc.cmd({"cmd": "coop_dialog_info"})
            if window.get("backVisible") is True and str(window.get("backText")).strip().upper() == "OK":
                gc.cmd({"cmd": "coop_dialog_back"})
            return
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

    def whose(self):
        """(turn, side, the one player whose turn it is or -1)"""
        state = battle_state(self.p.host)
        return state.get("turn"), state.get("side"), event_state(self.p.host).get("coopActiveSeat")

    def end_side(self, choice, timeout=240):
        """The players whose turn it is press END TURN until somebody else has the turn or the battle is over."""
        before, end = self.whose(), time.monotonic() + timeout
        while time.monotonic() < end:
            now = self.whose()
            if not battle_state(self.p.host).get("inBattle") or self.over():
                return
            at_turn = self.sides.get(now[1]) or []
            if at_turn and now != before:
                return
            for n, gc in enumerate(self.p.all):
                seat, top = self.p.seat_of(gc), session.top_state(gc)
                if top == "BattlescapeState":
                    ready = (event_state(gc).get("coopEndTurnTally") or {}).get("ready") or []
                    if seat in at_turn and seat not in ready and now[2] in (-1, None, seat):
                        PB.press_end_turn(gc)
                else:
                    self.close(n, gc, top, choice)
            time.sleep(0.2)
        raise AssertionError("turn %s of side %s, player %s, does not end: %s" % (before + (self.p.describe(),)))

    def orders(self):
        """How many orders the host has carried out: of the other players, and all together."""
        e = event_state(self.p.host)
        taken = {k: v.get("admitted", 0) for k, v in (e.get("intentsReceived") or {}).items() if v.get("admitted")}
        return sum(taken.values()), taken, e.get("lastSeqEmitted") or 0

    def round(self, number):
        choice = random.Random("%s/%s" % (self.args.seed, number))
        self.p.host.cmd({"cmd": "set_seed", "seed": choice.randrange(1, 1 << 30)})
        self.presses(number)
        where = self.gather(choice)
        self.compare(where, number)
        if where == "BattlescapeState":
            self.end_side(choice)
            self.compare(self.gather(choice), number)

    def meet(self, choice, reach=7):
        """All units of one tile come together on the ground around one place, so that they see each other."""
        m = self.p.host.cmd({"cmd": "battle_state"})
        units = [u for u in m["units"] if not u.get("isOut") and u.get("faction") != 2]
        taken = {(u["x"], u["y"], u["z"]) for u in m["units"] if not u.get("isOut")}
        for _ in range(40):
            x, y = choice.randrange(reach, 50 - reach), choice.randrange(reach, 50 - reach)
            around = [(x + dx, y + dy, 0) for dx in range(-reach, reach + 1) for dy in range(-reach, reach + 1)]
            free = [t for t in around if session.tile_walkable(self.p.host, t, taken)]
            if len(free) >= 3 * len(units):
                break
        else:
            return self.write("nobody is moved, no open place found")
        choice.shuffle(free)
        for u in units:
            while free:
                t = free.pop()
                try:
                    PB.on_all(self.p, {"cmd": "battle_teleport_unit", "unit": u["id"], "x": t[0], "y": t[1], "z": t[2],
                                       "dir": choice.randrange(8)})
                    break
                except AssertionError:
                    continue            # a unit of four tiles, or something in the way
        self.p.assert_battles_equal("the units meet")

    def finish(self):
        """The other side falls, the turn ends, everybody reads the same page and goes to the main menu."""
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
    with party.Party("fights", players=len(split), options={"battleAutoEnd": False, "CoopTurnMode": turns}) as p:
        with open(os.path.join(p.dir(0), "presses.txt"), "w", encoding="utf-8") as out:
            def write(line):
                out.write(line + "\n")
                out.flush()
            try:
                p.start_battle(mission=mission, seed=args.seed, teams={s: "Alien" for s, c in enumerate(split) if c == "A"},
                               seats={s: 2 for s, c in enumerate(split) if c == "X" and s})
            except TimeoutError:
                if session.top_state(p.host) != "AliensCrashState":
                    raise
                print("no alien has survived the crash, %.0f s" % (time.monotonic() - started), flush=True)
                return True
            run = Battle(p, args, write, split)
            number, orders = 0, (0, {}, 0)
            try:
                run.gather(chance)          # a computer's X-COM moves first
                run.meet(chance)
                for number in range(1, args.rounds + 1):
                    write("--- round %d" % number)
                    run.round(number)
                    write("--- orders of players 2 to 4 so far, and events: %s" % (run.orders(),))
                    orders = max(orders, run.orders(), key=lambda o: o[2])
                    if run.over():
                        break
                title = run.finish()
            except Exception as e:  # noqa: BLE001
                run.failed(number, e)
                kept = p.dir(0) + "_battle_%d" % args.seed
                shutil.rmtree(kept, ignore_errors=True)
                for gc in p.all:
                    shutil.copytree(gc.user_dir, os.path.join(kept, gc.name), dirs_exist_ok=True)
                print("  the folders of all games: " + kept)
                if "HASH" in str(e):
                    differences(p)
                return False
    back = ", %d times somebody left and came back" % run.away if args.away else ""
    print('equal, %d rounds, "%s", %.0f s%s. %d orders of players 2 to %d: %s. %d events' % (
        number, title, time.monotonic() - started, back, orders[0], len(split),
        ", ".join("%s %d" % o for o in sorted(orders[1].items())), orders[2]), flush=True)
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--players", type=int, choices=sorted(SPLITS), default=GAMES)
    parser.add_argument("--battles", type=int, default=10)
    parser.add_argument("--rounds", type=int, default=6, help="one turn of a side, or of one player when they play one after the other")
    parser.add_argument("--presses", type=int, default=25, help="of each player in a round")
    parser.add_argument("--seed", type=int, default=None, help="of the first battle, the others count up")
    parser.add_argument("--away", type=int, default=0, help="percent of the rounds in which a player leaves and comes back")
    parser.add_argument("--only", default="", help="SPLIT/TURNS, one kind of battle")
    parser.add_argument("--go-on", action="store_true", help="play the others too when a battle has failed")
    args = parser.parse_args()
    args.mode, args.first = "battle", args.seed or random.SystemRandom().randrange(1, 1000000)
    kinds = [tuple(args.only.split("/"))] if args.only else [
        (split, turns) for split in SPLITS[args.players] for turns in ("parallel", "traditional")]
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
