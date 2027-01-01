"""An evening: three or four players, one campaign, from the lobby to the last battle, everything at random and everybody at once.

Not a test of the ordinary run: started by hand. It joins what the other random runs do one by one.

  lobby    test_lobby_random_actions.py: players join, leave, press READY, lose their game, the host clicks their teams.
           Then everybody is there, the sides are the ones of this evening, and the host presses START. With --one-leaves
           one more player has come, and leaves for good before START: everybody behind that player moves up
  globe    everybody_works.py: everybody gives orders of its own at the same time, and sometimes only presses what is there
           (everybody_plays.py). UFOs, mission sites and attacks on bases come from the seed
  battle   everybody_fights.py: random moves of everybody, turn after turn, until the battle ends. After --turns turns the
           aliens fall. Everybody reads the page after the battle and goes on
  away     at a moment nobody chose, on the globe or in a battle, a player leaves by the menu or the player's game is killed.
           The player comes back, and the others go on without a press of anybody
  night    one player has left, the host presses SAVE & QUIT, everybody is at the main menu. The host loads the save,
           everybody joins at once and the game goes on, on the globe or in the middle of the battle
  final    the last battles: the final mission, both parts, after the months or when the time is over

After each of these all worlds, or all copies of the battle, are equal, nobody has asked for a repair, no crash file is there,
every window is closed and the clock runs for everybody.

Kinds of campaign: shared, separate, pvp (the seed chooses who plays the aliens, or --sides XAXA).
The players are connected by --line tcp, udp, direct or relay, --bad and --cuts N make it a bad line (evening_line.py).
The log evening.txt next to the host's log says what every player did, and when.

Run:  python tools/coop_test/everybody_evening.py --mode shared [--players 4] [--one-leaves] [--line tcp] [--minutes 25] [--months 3] [--seed N]
The same seed brings the same plan. Who is first when two do something at once is different in every run.
Exit 0 = the evening was clean, 1 = a difference, a crash or a game that stands still.
"""
import argparse
import glob
import os
import random
import sys
import threading
import time
import traceback
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import evening_line  # noqa: E402
import everybody_fights as fights  # noqa: E402
import everybody_plays as plays  # noqa: E402
import everybody_works as works  # noqa: E402
import harness  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
import test_lobby_random_actions as rooms  # noqa: E402  (main-guarded)

GAMES = 4
GLOBE, MAP = works.GLOBE, "BattlescapeState"
XCOM, ALIEN = "XCOM", "Alien"
NOT_IN_THE_LOBBY = ("other", "start", "cut", "settings")    # of the lobby's random actions
LAST_PART = "STR_MARS_THE_FINAL_ASSAULT"
ENDINGS = ("SlideshowState", "VideoState", "CutsceneState", "StatisticsState")      # of a campaign
SEATS_ON_BOARD, CREW_AT_LEAST = 14, 4
THE_END = "the campaign is over"
BACK_S = 120


class Table(rooms.Party):
    """The party. The lobby gives every player a seat, and from START on a player is named by that seat."""

    def __init__(self, *args, **more):
        self.folders = list(party.DIRS)
        self.again = 0
        super().__init__(*args, **more)

    def take_seats(self, order):
        for name in ("_games", "names", "bases", "_options", "folders"):
            values = getattr(self, name)
            setattr(self, name, [values[n] for n in order])

    def _new_game(self, n):
        """A new game of a player gets a folder of its own, the log of the one that was killed stays."""
        name = self.folders[n]
        if any(gc.name.startswith(name) for gc in self._all_games):
            self.again += 1
            name += "_again%d" % self.again
        gc = harness.GameClient(name, 0, harness.make_user_dir("%s_%s" % (self.tag, name), mods=self.mods,
                                                               options=self._options[n] or None))
        send, lock = gc._send, threading.Lock()

        def one_at_a_time(command):     # a player who joins asks the host's game for its port, from another thread
            with lock:
                return send(command)
        gc._send = one_at_a_time
        self._all_games.append(gc)
        gc.spawn()
        return gc


# ---- the lobby ----------------------------------------------------------------------------------------------------------


def lobby(p, kind, sides, seed, actions, write, one_leaves=False):
    """Random actions, then everybody is there with these sides, START, and everybody is on the globe."""
    rng = random.Random("%s/lobby" % seed)
    rooms.WEIGHTS.update(dict.fromkeys(NOT_IN_THE_LOBBY, 0))
    run = rooms.Run(p, rng, False)
    run.open_other(types.SimpleNamespace(choice=lambda kinds: kind))
    for _ in range(actions):
        run.one()
        write("lobby: %s" % run.log[-1])
    while len(run.lobby.here) < p.players:
        done = run.do_join(rng)
        run.settle(done[0], done[1])
        write("lobby: %s" % done[2])
    if one_leaves:
        n = run.lobby.seats[rng.randrange(1, p.players - 1)]        # somebody sits behind this player
        write("lobby: %s leaves for good, the seats were %s" % (p.names[n], [p.names[i] for i in run.lobby.seats]))
        run.games[n].ok({"cmd": "disconnect_to_menu"})
        run.gone(n)
        run.settle((n,), 20)
        run.games[n].shutdown()
    for seat, n in enumerate(run.lobby.seats):
        team = ALIEN if sides[seat] == "A" else XCOM
        if run.lobby.teams[n] != team:
            p.host.ok({"cmd": "lobby_set_team", "row": p.lobby_row(p.host, n), "team": team})
            run.lobby.side(n, team)
            run.settle((0,))
    for n in run.machines():
        run.games[n].ok({"cmd": "press_ready", "on": True})
        run.lobby.ready.add(n)
    run.settle()
    write("lobby: START with the seats %s, sides %s" % ([p.names[n] for n in run.lobby.seats], sides))
    p.take_seats(run.lobby.seats)
    p.players = len(run.lobby.seats)
    p.teams = {seat: ALIEN for seat, side in enumerate(sides) if side == "A"}
    p.press_start()
    p.place_bases(kind)
    p.begin()


# ---- a player on the globe ------------------------------------------------------------------------------------------------


class Player(works.Player):
    """Gives orders, sometimes presses at random, and is sometimes away for a while."""

    def __init__(self, run, seat, gc):
        super().__init__(run, seat, gc)
        self.leaves = None          # (after this many orders, killed or not, seconds away)
        self.count = 0

    def work(self, number, *args):
        self.number, self.count = number, 0
        super().work(number, *args)

    def order(self, wish, fastest):
        self.count += 1
        if self.leaves and self.leaves[0] == self.count:
            return self.away(*self.leaves[1:])
        if wish[5] < 0.15:
            return self.press_around()
        super().order(wish, fastest)

    def press_around(self):
        hand = plays.Player(self.seat, self.gc, self.run.seed, self.run.write)
        hand.begin("%s/%s" % (self.number, self.count), 4)
        end = time.monotonic() + 10
        while hand.left and time.monotonic() < end and not self.run.stop.is_set():
            hand.turn()

    def away(self, killed, seconds):
        """In this player's own thread, in the middle of what the others do."""
        self.run.write("seat %d: %s" % (self.seat, "its game is killed" if killed else "leaves by the menu"))
        self.gc = self.run.away(self.seat, killed, seconds)
        self.gc.wait_for("seat %d is back in the game" % self.seat, lambda: self.top() in (GLOBE,) + works.BATTLE or None,
                         timeout=BACK_S)
        self.run.write("seat %d: is back" % self.seat)
        self.fails = 0

    def answer(self, top):
        stack = session.states_stripped(self.gc)
        if top == "BaseDefenseState":
            # the player of the base chooses, and everybody's OK starts the battle
            buttons = [b for b, shown in (self.gc.cmd({"cmd": "base_defense_view"}).get("buttons") or {}).items() if shown]
            if buttons:
                button = buttons[int(self.rng.random() * len(buttons))]
                self.note("base defence: %s" % button, self.gc.cmd({"cmd": "click_widget", "match": button}))
        elif top in ("BaseNameState", "PlaceLiftState"):
            self.names += 1
            self.note("gives a new base its name", self.gc.cmd({"cmd": "finish_new_base", "name": "Late %d of %d" % (
                self.names, self.seat)}))
        elif "BuildNewBaseState" in stack or top == "InventoryState" or any(n in top for n in plays.NOT_HERE if n != "CoopState"):
            if top == "InventoryState":     # an item on the mouse pointer goes back with a right click
                self.gc.cmd({"cmd": "inject_input", "kind": "click", "x": 2, "y": 2, "button": "right"})
            self.gc.cmd({"cmd": "inject_input", "kind": "key", "key": plays.ESCAPE})
        else:
            super().answer(top)


# ---- a battle -------------------------------------------------------------------------------------------------------------


class CampaignOver(Exception):
    """The battle has ended the campaign, there is no page after it."""


class Fight(fights.Battle):
    """A battle of the campaign, by random moves. At the end everybody is on the globe."""

    def __init__(self, evening, number):
        self.evening = evening
        args = types.SimpleNamespace(seed="%s/battle %d" % (evening.seed, number), presses=evening.args.presses, mode="battle", away=0)
        sides = "".join("A" if evening.p.teams.get(n) == ALIEN else "X" for n in range(evening.p.players))
        super().__init__(evening.p, args, evening.write, sides)
        self.choice = random.Random(args.seed)
        self.turns = self.choice.randint(2, evening.args.turns)

    def presses(self, number):
        """Everybody presses, and sometimes one is away in the middle of it, or the evening ends here for today."""
        self.evening.write("--- turn %s" % number)
        for half in ("a", "b"):
            for player in self.players:
                player.gc = self.p.seat(player.seat)
            super().presses("%s%s" % (number, half))
            if half == "a" and not self.over():
                if self.evening.night_now(self.choice):
                    self.gather(self.choice)
                    self.evening.night(self.choice)
                elif self.choice.random() < 0.2:
                    seat, killed = self.choice.randrange(1, self.p.players), self.choice.random() < 0.5
                    self.evening.write("seat %d: %s in the battle" % (seat, "its game is killed" if killed else "leaves by the menu"))
                    self.evening.away(seat, killed, self.choice.uniform(0.5, 4))
                    self.evening.write("seat %d: joins again" % seat)
                    self.gather(self.choice)

    def close(self, n, gc, top, choice):
        if top in ENDINGS:
            raise CampaignOver
        super().close(n, gc, top, choice)

    def enter(self, timeout=180):
        """From the briefing over the equip screen to the first turn, everybody at its own pace."""
        end, calm = time.monotonic() + timeout, 0
        while calm < 3:
            calm = calm + 1 if all(session.top_state(gc) == MAP and session.battle_state(gc).get("turn") for gc in self.p.all) else 0
            for n, gc in enumerate(self.p.all):
                if session.top_state(gc) != MAP and self.choice.random() < 0.5:
                    self.pilot.step(n, gc)
            assert time.monotonic() < end, "the battle does not begin: %s" % self.p.describe()
            time.sleep(0.1)
        self.p.wait_battle_idle()

    def part(self):
        return session.battle_state(self.p.host).get("missionType")

    def aliens_fall(self):
        part = self.part()
        self.evening.write("the aliens of %s fall" % part)
        PB.win(self.p)
        if part == LAST_PART:       # the alien brain is no unit
            PB.on_all(self.p, {"cmd": "field_poke", "class": "battle", "field": "objectivesDestroyed", "restore": False, "value": 1})
        for _ in range(4):
            self.end_side(self.choice)
            if self.gather(self.choice) == fights.PAGE or self.part() != part:
                return
        raise AssertionError("no alien is left in %s, and the battle goes on" % part)

    def play(self):
        """Returns what everybody reads after the battle."""
        turn = 0
        try:
            while not self.over():
                turn += 1
                if turn > self.turns:
                    self.aliens_fall()
                    turn = 0
                else:
                    self.round(turn)
        except CampaignOver:
            return THE_END
        pages = self.p.each({"cmd": "debrief_state"})
        self.evening.write("the page after the battle: %s" % {s: [a.get("title"), a.get("rating")] for s, a in pages.items()})
        assert all(a.get("title") for a in pages.values()), "a player has no page after the battle: %s" % pages
        self.p.assert_no_desync("the end of a battle")
        return pages[0]["title"]


# ---- the evening ----------------------------------------------------------------------------------------------------------


class Evening(works.Run):
    def __init__(self, p, args, sides, write):
        super().__init__(p, "shared" if args.mode == "shared" else "separate", args.seed, write, 0)   # the evening attacks bases itself
        self.args, self.sides, self.started = args, sides, time.monotonic()
        self.players = [Player(self, p.seat_of(gc), gc) for gc in p.all]
        self.crashes = crash_files()
        self.nights = self.attacks = self.aways = 0
        self.titles = []

    def part(self):
        """How much of the evening is over, 0 to 1."""
        return (time.monotonic() - self.started) / (self.args.minutes * 60)

    def away(self, seat, killed, seconds):
        """That player is away for so long and joins again. Returns its game, which is on its way back."""
        self.aways += 1
        (self.p.drop if killed else self.p.leave)(seat)
        time.sleep(seconds)
        return self.p.rejoin(seat, wait=False)

    def night_now(self, choice):
        """One night at least, in the second third of the evening, and a few by chance."""
        return self.nights == 0 and self.part() > 0.4 or choice.random() < 0.03

    def night(self, choice):
        """SAVE & QUIT, and everybody comes back to the loaded save."""
        p = self.p
        self.nights += 1
        file, first = "evening%d" % self.nights, choice.randrange(1, p.players)
        self.write("--- seat %d leaves, the host presses SAVE & QUIT" % first)
        games = list(p.all)
        p.leave(first)
        p.host.wait_for("the host's window about the player who has left", lambda: (
            p.host.cmd({"cmd": "coop_dialog_info"}).get("code") == party.WAIT_RESUME) or None, timeout=30)
        session.click_widget_ready(p.host, "SAVE & QUIT")
        p.host.wait_for("the host's list of saves", lambda: session.top_state(p.host) == "ListSaveState" or None, timeout=20)
        p.host.ok({"cmd": "list_save_confirm", "name": file})

        def menu(gc):
            top = session.top_state(gc)
            if top == "CoopState" and gc.cmd({"cmd": "coop_dialog_info"}).get("backVisible"):
                gc.cmd({"cmd": "coop_dialog_back"})
            return session.states_stripped(gc) == ["MainMenuState"]
        p.wait_all("everybody is at the main menu", menu, timeout=60)
        p._left.pop(first)
        p._games[:] = games
        self.write("--- the host loads %s, everybody joins" % file)
        p.open_save(file + ".sav")
        for n in choice.sample(range(1, p.players), p.players - 1):
            p.join_start(n)

        def there(gc):
            p._close_join_windows()
            state = gc.cmd({"cmd": "lobby_state"})
            return state.get("lobbyOpen") and session.top_state(gc) == "LobbyMenu" and all(
                any(name in str(r) for r in state.get("players") or []) for name in p.names)
        p.wait_all("everybody is in the lobby of the save", there, timeout=party.BRING_UP_S)
        p.ready(*range(p.players))
        p.press_resume()
        where = {session.top_state(gc) for gc in p.all}
        assert len(where) == 1, "after the night: %s" % p.describe()
        if where == {GLOBE}:
            p.slow_clock()
            p.assert_worlds_equal("after the night")
        else:
            p.assert_battles_equal("after the night")
        self.check("after the night")

    def check(self, tag):
        self.p.assert_no_desync(tag)
        evening_line.chat(self.p)
        new = crash_files() - self.crashes
        assert not new, "crash files: %s" % sorted(new)

    # ---- a round on the globe ---------------------------------------------------------------------------------------

    def between(self, choice):
        super().between(choice)
        world = self.p.host.ok({"cmd": "geo_state"})
        if choice.random() < 0.12 or self.attacks == 0 and self.part() > 0.3:
            crewed = {b["name"] for b in self.p.host.ok({"cmd": "get_soldiers"})["bases"] if b["soldiers"]}
            bases = [b["name"] for b in world["bases"] if b["name"] in crewed]
            if bases:
                self.attacks += 1
                base = choice.choice(bases)
                self.write("a battleship attacks %s: %s" % (base, self.p.host.cmd({"cmd": "spawn_base_assault", "base": base})))

    def round(self, number, orders):
        choice = random.Random("%s/%s/away" % (self.seed, number))
        for pl in self.players:
            pl.leaves = (choice.randint(1, orders), choice.random() < 0.5, choice.uniform(0.5, 6)) if (
                pl.seat and choice.random() < 0.15) else None
        super().round(number, orders)
        self.check("round %d" % number)
        if self.night_now(choice):
            self.night(choice)
            self.clock_runs()

    def battle(self):
        """Everybody enters the battle, and it is fought."""
        self.battles += 1
        p, began = self.p, time.monotonic()
        self.write("=== battle %d" % self.battles)
        p.wait_all("everybody is in the battle", lambda gc: self.players[p.seat_of(gc)].in_battle(), timeout=180)
        fight = Fight(self, self.battles)
        fight.enter()
        p.assert_battles_equal("battle %d" % self.battles)
        mission, title = fight.part(), fight.play()
        self.titles.append("%s: %s" % (mission, title))
        print("battle %d, %s: %s, %.0f s" % (self.battles, mission, title, time.monotonic() - began), flush=True)
        self.check("battle %d" % self.battles)
        for pl in self.players:
            pl.gc = p.seat(pl.seat)
            pl.rng = random.Random("%s/%s/%s" % (self.seed, self.battles, pl.seat))

        def out(gc):
            top = session.top_state(gc)
            if top != GLOBE:
                self.players[p.seat_of(gc)].answer(top)
            return top == GLOBE and not self.players[p.seat_of(gc)].in_battle()
        if title == THE_END:
            p.wait_all("everybody is at the main menu", self.to_the_menu, timeout=120, interval=0.3)
        else:
            p.wait_all("everybody is back on the globe", out, timeout=120, interval=0.2)
        self.write("=== battle %d is over, %s" % (self.battles, title))


    # ---- the last battles -------------------------------------------------------------------------------------------

    def people(self):
        return {b["name"]: [s for s in b["soldiers"] if not s["dead"]]
                for b in self.p.host.ok({"cmd": "get_soldiers"})["bases"]}

    def more_people(self, base):
        """New soldiers at this base, the same on every machine: of every X-COM player, or of the one whose base it is."""
        p = self.p
        for n in range(p.players):
            if p.teams.get(n) == ALIEN or (self.kind == "separate" and base["ownerPlayerName"] != p.names[n]):
                continue
            for gc in reversed(p.all):
                gc.ok({"cmd": "set_seed", "seed": self.seed + n})
                gc.ok({"cmd": "spawn_soldier", "base": base["name"], "type": "STR_SOLDIER", "owner": n, "count": CREW_AT_LEAST})
            self.write("%d new soldiers of seat %d at %s" % (CREW_AT_LEAST, n, base["name"]))
        return self.people()

    def final(self):
        """A Skyranger with a crew of everybody flies to Mars. Returns False when X-COM has no base."""
        p, choice = self.p, random.Random("%s/final" % self.seed)
        p.slow_clock()
        bases, people = p.host.ok({"cmd": "geo_state"})["bases"], self.people()
        if not bases:
            return False
        if max(len(people.get(b["name"], ())) for b in bases) < CREW_AT_LEAST:      # too many were lost
            people = self.more_people(max(bases, key=lambda b: len(people.get(b["name"], ()))))
        bases = [b for b in bases if people.get(b["name"])]
        craft = [(len(people[b["name"]]), c["id"], b) for b in bases for c in b["crafts"] if c["type"] == "STR_SKYRANGER"]
        if not craft:       # all were lost: a new one at the base with most soldiers, on every machine
            base = max(bases, key=lambda b: len(people[b["name"]]))
            new = {gc.ok({"cmd": "spawn_craft", "type": "STR_SKYRANGER", "base": base["name"]})["craft_id"] for gc in reversed(p.all)}
            if len(new) != 1:
                raise AssertionError("the new Skyranger has different numbers: %s" % new)
            self.write("a new Skyranger at %s" % base["name"])
            craft = [(0, new.pop(), base)]
        _, number, base = max(craft, key=lambda x: x[:2])
        ref = {"craft_id": number, "craft_type": "STR_SKYRANGER"}
        for gc in reversed(p.all):      # it may be away, damaged or without fuel
            gc.ok(dict(ref, cmd="craft_force", base=base["name"], status="STR_READY", dest="patrol", damage=0, fuel=999999,
                       lowFuel=False, mission=False, lon=base["lon"], lat=base["lat"]))
        own, crew = {}, []
        for s in people[base["name"]]:
            own.setdefault(s["owner"], []).append(s)
        for place in range(SEATS_ON_BOARD):
            crew += [mine[place]["id"] for mine in own.values() if place < len(mine)]
        crew = crew[:SEATS_ON_BOARD]
        for on in (False, True):        # first those who stay at home, they make room
            for s in people[base["name"]]:
                if (s["id"] in crew) == on:
                    p.seat(s["owner"]).cmd(dict(ref, cmd="craft_assign", base=base["name"], soldier_id=s["id"], on=on))
            time.sleep(1)
        for n, gc in enumerate(p.all):
            while session.top_state(gc) == "CoopState":     # no room for everybody: a tank is on board
                self.write("seat %d: %s" % (n, gc.cmd({"cmd": "coop_dialog_info"}).get("title")))
                session.press_back_when_shown(gc, "the refused order", codes=(556,), timeout=10)
                time.sleep(0.2)
        asker = choice.choice(sorted(own))
        self.write("=== seat %d sends the Skyranger of %s to Mars" % (asker, base["name"]))
        p.seat(asker).ok(dict(ref, cmd="open_select_destination"))
        p.seat(asker).ok(dict(ref, cmd="open_cydonia"))
        p.seat(asker).ok({"cmd": "confirm_cydonia"})

        def begins(gc):
            v = gc.cmd({"cmd": "vote_state"})
            if v.get("active") and v.get("menuOpen") and (v.get("votes") or [])[v.get("localSeat", 0):][:1] == [-1]:
                gc.cmd({"cmd": "vote_cast", "id": v["id"], "yes": True})
            return self.players[p.seat_of(gc)].in_battle()
        p.wait_all("the final mission", begins, timeout=120)
        self.battle()
        return True

    def to_the_menu(self, gc):
        """From the last pictures of the campaign. The host looks at them until everybody has them: its way out ends the line."""
        top = session.top_state(gc)
        if gc is self.p.host and any(session.top_state(c) == MAP for c in self.p.clients):
            return False
        if top == "StatisticsState":
            gc.cmd({"cmd": "click_widget", "match": "OK"})
        elif top == fights.PAGE:
            gc.cmd({"cmd": "dismiss_popup"})
        elif top != "MainMenuState":
            gc.cmd({"cmd": "inject_input", "kind": "key", "key": plays.ESCAPE})
        return top == "MainMenuState"


def crash_files():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def play(args, write):
    sides = args.sides or "X" * args.players
    with evening_line.table(Table, "evening", args.line, args.bad, args.cuts, players=args.players + args.one_leaves, options={
            "battleAutoEnd": False, "CoopTurnMode": random.Random(args.seed).choice(("parallel", "traditional"))}) as p:
        write.out = open(os.path.join(p.dir(0), "evening.txt"), "w", encoding="utf-8")
        p.host.cmd({"cmd": "set_seed", "seed": args.seed})
        run, number, months = None, 0, 0
        try:
            lobby(p, "shared" if args.mode == "shared" else "separate", sides, args.seed, args.actions, write,
                  args.one_leaves)
            print("START, sides %s, %.0f s" % (sides, time.monotonic() - write.began), flush=True)
            run = Evening(p, args, sides, write)
            while run.months() < args.months and run.part() < 1:
                number += 1
                write("--- round %d" % number)
                run.round(number, args.orders)
                now, months = run.time(p.host), run.months()
                print("round %d: equal, %d-%02d-%02d, %.0f s" % (number, now["year"], now["month"], now["day"],
                                                               time.monotonic() - write.began), flush=True)
            p.finish()
            if args.final and not run.final():
                print("no final mission: X-COM has no base", flush=True)
        except Exception as e:  # noqa: BLE001
            write(traceback.format_exc())
            if run:
                run.failed(number, e)
                if "HASH" in str(e):
                    fights.differences(p)
            print("FAIL the evening, %s, seed %d: %s: %s\n%s" % (args.mode, args.seed, type(e).__name__, str(e)[:3000],
                                                                 p.describe()), flush=True)
            return False
        finally:
            if run:
                run.told()
                print("%d rounds, %d months, battles %s, away %d times, %d nights, %d attacks on a base" % (
                    number, months, run.titles, run.aways, run.nights,
                    run.attacks), flush=True)
    print("PASS the evening, %s, seed %d" % (args.mode, args.seed), flush=True)
    return True


class Log:
    """What every player did, with the second in which it did it."""

    def __init__(self):
        self.began, self.lock, self.out = time.monotonic(), threading.Lock(), None

    def __call__(self, line):
        with self.lock:
            if self.out:
                self.out.write("%8.2f %s\n" % (time.monotonic() - self.began, line))
                self.out.flush()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--mode", choices=("shared", "separate", "pvp"), default="shared")
    parser.add_argument("--players", type=int, choices=(3, 4), default=GAMES)
    parser.add_argument("--one-leaves", action="store_true", help="a fourth player leaves the lobby for good before START, with --players 3")
    parser.add_argument("--sides", default="", help="pvp: a letter for each seat, X plays X-COM and A the aliens")
    parser.add_argument("--minutes", type=float, default=25)
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--actions", type=int, default=20, help="in the lobby")
    parser.add_argument("--orders", type=int, default=15, help="of each player in a round on the globe")
    parser.add_argument("--turns", type=int, default=6, help="of a battle at most, then the aliens fall")
    parser.add_argument("--presses", type=int, default=12, help="of each player in half a turn of a battle")
    parser.add_argument("--no-final", dest="final", action="store_false", help="without the final mission")
    parser.add_argument("--line", choices=evening_line.LINES, default="tcp", help="direct and relay: a public room")
    parser.add_argument("--bad", action="store_true", help="a line with delay that loses packets")
    parser.add_argument("--cuts", type=float, default=0, help="seconds, one guest again and again")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    args.seed = args.seed or random.SystemRandom().randrange(1, 1000000)
    if args.one_leaves and args.players == GAMES:
        parser.error("--one-leaves needs --players 3")
    if args.mode == "pvp" and not args.sides:
        args.sides = random.Random(args.seed).choice(("XAXA", "XXAA", "AXXA", "AXXX", "XAAA", "XXXA") if args.players == GAMES else (
            "XXA", "XAX", "AXX", "XAA", "AXA"))
    print("SEED %d: python tools/coop_test/everybody_evening.py --players %d%s --mode %s%s --line %s%s --minutes %g --months %d --seed %d" % (
        args.seed, args.players, " --one-leaves" if args.one_leaves else "", args.mode, " --sides " + args.sides if args.sides else "",
        args.line, (" --bad" if args.bad else "") + (" --cuts %g" % args.cuts if args.cuts else ""), args.minutes, args.months,
        args.seed), flush=True)
    return 0 if play(args, Log()) else 1


if __name__ == "__main__":
    sys.exit(main())
