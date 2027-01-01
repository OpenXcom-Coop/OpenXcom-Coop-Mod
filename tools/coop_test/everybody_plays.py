"""Everybody plays: all players press things at random at the same time, and after every round all games are compared.

Not a test of the ordinary run: started by hand, because it runs long and looks for what nobody thought of.

  globe    each player opens base screens, clicks buttons, lists, the globe, sets the speed, presses keys. In a Shared
           campaign a mixed crew lands now and then, and the battle is played the same way
  battle   each player selects soldiers, walks, shoots, opens the inventory, clicks every button of the screen, presses
           END TURN. A round is a turn
  pvp      a campaign as on the globe, in which some players play the aliens. The seed says who
  sides    a battle in which some players play the aliens. The seed says who
  round    everybody closes the windows, then all worlds or all battles are equal, and nobody asked for a repair

A press is a real mouse click or key. What a press does comes from the seed alone: its random numbers are drawn before the
runner looks at the screen. The players press in turn, one press each, without waiting for the others' games. So one seed
gives the same presses again. The time between two games is not the same in every run, and a difference that needs an exact
moment may need several runs. The last presses of every player are printed when a round fails, all of them are in the file
presses.txt next to the host's log.

Run:  python tools/coop_test/everybody_plays.py [--players 4] [--mode shared|separate|battle|pvp|sides] [--rounds 20] [--presses 25]
                                                [--seed N] [--minutes M]
Exit 0 = every round passed, 1 = a difference, a crash or a game that stands still.
"""
import argparse
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import pvp_party  # noqa: E402
import session  # noqa: E402
import silent  # noqa: E402

GAMES = 4

# a button with one of these texts leaves the game, changes the settings of this computer or loads another game
LEAVES = ("ABANDON", "DISCONNECT", "SAVE", "LOAD", "QUIT", "OPTIONS", "MAIN MENU", "NEW GAME", "MODS", "GITHUB", "FOLDER",
          "SEND", "REPORT", "ABORT")
# a screen on which nothing is clicked at random, the key for "cancel" closes it
NOT_HERE = ("PauseState", "AbandonGameState", "ListLoadState", "ListSaveState", "SaveGameState", "LoadGameState", "Options",
            "CoopReportState", "FeedbackState", "CoopMenu", "LobbyMenu", "NotesState", "TestState", "DisconnectState")
WAITS = ("CoopState", "Profile", "NextTurnState", "BriefingState", "ConfirmLandingState", "AliensCrashState",
         "DebriefingState", "MonthlyReportState", "GeoscapeEventState", "UfoDetectedState", "MissionDetectedState")
ESCAPE, ENTER, SPACE, TAB, BACKSPACE = 27, 13, 32, 9, 8
GLOBE_KEYS = (ESCAPE, ENTER, ord("b"), ord("i"), ord("1"), ord("2"), ord("3"), ord("u"), ord("g"))
BATTLE_KEYS = (ESCAPE, ENTER, TAB, BACKSPACE, ord("k"), ord("i"), ord("e"), ord("c"), ord("z"), ord("x"), ord("r"), ord("m"))
SCREENS = ("purchase", "sell", "research", "new_research", "manufacture", "stores", "soldiers", "crafts")
BATTLES = ("battle", "sides")   # these modes are one custom battle
WINDOW_SCALE = 2                # a test game's window is 640x400, its screens are drawn for 320x200


class Player:
    """One player who presses at random."""

    def __init__(self, seat, gc, seed, write, faction=0):
        self.seat, self.gc, self.seed, self.write, self.faction = seat, gc, seed, write, faction
        self.done, self.left = [], 0

    def note(self, what):
        self.done.append(what)
        self.write("seat %d: %s" % (self.seat, what))

    def begin(self, number, presses):
        self.rng, self.left = random.Random("%s/%s/%s" % (self.seed, number, self.seat)), presses

    def turn(self):
        """One press, unless a window is just opening: for that quarter of a second it takes no press."""
        widgets = self.gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
        if any(w.get("hidden") for w in widgets):
            time.sleep(0.02)
            return
        self.left -= 1
        self.press(widgets)

    def press(self, widgets):
        """Always the same number of random numbers, whatever the screen is."""
        kind, a, b, c, d = (self.rng.random() for _ in range(5))
        top = session.top_state(self.gc)
        if top == "AbortMissionState" and kind > 0.1:
            return self.key(ESCAPE, top)
        if top in WAITS or any(n in top for n in NOT_HERE):
            return self.key(ESCAPE, top) if top not in WAITS else None
        if top == "BattlescapeState" and kind < 0.35:
            return self.battle_tile(a, b, c, d)
        if top == "GeoscapeState" and kind < 0.25:
            screen = SCREENS[int(a * len(SCREENS))]
            answer = self.gc.cmd({"cmd": "open_screen", "screen": screen})
            return self.note("open %s%s" % (screen, "" if answer.get("ok") else ": " + str(answer.get("error"))))
        if kind < 0.45:
            keys = BATTLE_KEYS if top == "BattlescapeState" else GLOBE_KEYS
            return self.key(keys[int(a * len(keys))], top)
        if kind < 0.50:
            return self.click(int(a * 320), int(b * 200), "right" if c < 0.3 else "left", top)
        self.widget(widgets, a, b, c, d, top)

    def key(self, key, top):
        self.gc.cmd({"cmd": "inject_input", "kind": "key", "key": key})
        self.note("key %d on %s" % (key, top))

    def click(self, x, y, button, what):
        self.gc.cmd({"cmd": "inject_input", "kind": "click", "x": x * WINDOW_SCALE, "y": y * WINDOW_SCALE, "button": button})
        self.note("%s click %d,%d on %s" % (button, x, y, what))

    def widget(self, widgets, a, b, c, d, top):
        """A random place on a random control of the screen."""
        usable = [w for w in widgets if w["interactive"] and w["visible"] and w["w"] > 0 and w["h"] > 0
                  and not any(word in str(w.get("text") or "").upper() for word in LEAVES)]
        if not usable:
            return self.key(ESCAPE, top)
        w = usable[int(a * len(usable))]
        self.click(int(w["x"] + b * w["w"]), int(w["y"] + c * w["h"]), "right" if d < 0.15 else "left",
                   "%s [%s]" % (top, w.get("text") or w["type"].rstrip("E")[-16:]))

    def battle_tile(self, a, b, c, d):
        """Select an own soldier, or click on the map near the selected one: it walks, turns or shoots."""
        state = self.gc.cmd({"cmd": "battle_state"})
        own = [u for u in state.get("units") or [] if u.get("coop") == self.seat and u.get("faction") == self.faction
               and not u.get("isOut")]
        if not own:
            return self.key(TAB, "BattlescapeState")
        u = next((u for u in own if u["id"] == state.get("selectedUnit")), own[int(a * len(own))])
        if a < 0.2:
            u = own[int(b * len(own))]
            x, y = u["x"], u["y"]
        else:
            x, y = u["x"] + int(b * 11) - 5, u["y"] + int(c * 11) - 5
        button = "right" if d < 0.25 else "left"
        answer = self.gc.cmd({"cmd": "map_tile_click", "x": x, "y": y, "z": u["z"], "button": button})
        self.note("%s click on tile %d,%d,%d%s" % (button, x, y, u["z"], "" if answer.get("clicked") else ", not on the screen"))


class Run:
    def __init__(self, p, args, write, aliens=()):
        self.p, self.args, self.write, self.aliens = p, args, write, aliens
        self.players = [Player(p.seat_of(gc), gc, args.seed, write, int(p.seat_of(gc) in aliens)) for gc in p.all]
        self.pilot = silent.Autopilot()
        self.bases = 0

    def in_battle(self):
        return bool(self.p.host.cmd({"cmd": "battle_state"}).get("inBattle"))

    def vote(self, gc, choice):
        """Everybody has an opinion on what is asked. The host's own vote is YES already."""
        v = gc.cmd({"cmd": "vote_state"})
        if not v.get("active"):
            gc.cmd({"cmd": "vote_close"})       # the vote has failed, its window waits for CLOSE
            return
        if v.get("active") and (v.get("votes") or [])[v.get("localSeat", 0):][:1] == [-1]:
            yes = choice.random() < (0.1 if v.get("action") == "abandon_mission" else 0.6)   # a long battle shows more
            gc.cmd({"cmd": "vote_cast", "id": v["id"], "yes": yes})
            self.write("seat %d votes %s" % (self.p.seat_of(gc), "YES" if yes else "NO"))

    def others_turn(self, top):
        """The presses may have ended the turn of all players: then the aliens and the civilians play first. Aliens that
        belong to players wait for those."""
        ours = (0, "player") + ((1, "hostile") if self.aliens else ())
        return top == "BattlescapeState" and self.p.host.cmd({"cmd": "battle_state"}).get("side") not in ours

    def finish_base(self, gc):
        """A new base that got as far as its name has no way back: it gets its name and its lift."""
        self.bases += 1
        r = gc.cmd({"cmd": "finish_new_base", "name": "Base %d" % self.bases})
        self.write("seat %d finishes a new base: %s" % (self.p.seat_of(gc), r))

    def gather(self, choice, timeout=120):
        """Everybody closes what is open, until all are on the globe, all on the battlescape or, after a custom battle, all at
        the main menu, and nothing is under way."""
        ends = ("GeoscapeState", "BattlescapeState") + (("MainMenuState",) if self.args.mode in BATTLES else ())
        end, calm = time.monotonic() + timeout, 0
        while time.monotonic() < end:
            tops = [session.top_state(gc) for gc in self.p.all]
            if len(set(tops)) == 1 and tops[0] in ends and not self.others_turn(tops[0]):
                calm += 1
                if calm == 3:
                    return tops[0]
            else:
                calm = 0
                for n, (gc, top) in enumerate(zip(self.p.all, tops)):
                    if top == "BattlescapeState" and {"BasescapeState", "StatsForNerdsState"} & set(session.states_stripped(gc)):
                        # a click on the lift of a base shows how its soldiers would stand in a defence, and "Preview" on the
                        # page of numbers about a craft shows its places
                        gc.cmd({"cmd": "inject_input", "kind": "key", "key": ESCAPE})
                        continue
                    if top in ("GeoscapeState", "BattlescapeState", "MainMenuState"):
                        continue
                    if top == "VoteMenu":
                        self.vote(gc, choice)
                    elif top == "InventoryState":
                        # an item on the mouse pointer goes back with a right click, before that OK does nothing
                        gc.cmd({"cmd": "inject_input", "kind": "click", "x": 2, "y": 2, "button": "right"})
                        gc.cmd({"cmd": "close_inventory"})
                    elif top in ("BaseNameState", "PlaceLiftState"):
                        self.finish_base(gc)
                    elif "BuildNewBaseState" in session.states_stripped(gc) or (    # the pilot would place a first base
                            not self.pilot.step(n, gc) and top not in WAITS):
                        gc.cmd({"cmd": "inject_input", "kind": "key", "key": ESCAPE})
            time.sleep(0.1)
        raise AssertionError("the windows did not close: %s" % self.p.describe())

    def presses(self, number):
        for player in self.players:
            player.begin(number, self.args.presses)
        end = time.monotonic() + 60 + self.args.presses
        while any(player.left for player in self.players):
            for player in self.players:
                if player.left:
                    player.turn()
            if time.monotonic() > end:
                raise AssertionError("a window does not finish opening: %s" % self.p.describe())

    def end_turn(self, choice, timeout=180):
        """Everybody presses END TURN until the next turn has begun or the battle is over."""
        turn = self.p.host.cmd({"cmd": "battle_state"}).get("turn")
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            state = self.p.host.cmd({"cmd": "battle_state"})
            if not state.get("inBattle") or state.get("turn") != turn:
                return
            for n, gc in enumerate(self.p.all):
                if session.top_state(gc) == "BattlescapeState":
                    seat, tally = self.p.seat_of(gc), (session.event_state(gc).get("coopEndTurnTally") or {}).get("ready") or []
                    if seat not in tally:
                        gc.cmd({"cmd": "battle_action", "action": "end_turn_button"})
                elif session.top_state(gc) == "VoteMenu":
                    self.vote(gc, choice)
                else:
                    self.pilot.step(n, gc)
            time.sleep(0.2)
        raise AssertionError("turn %s does not end: %s" % (turn, self.p.describe()))

    def compare(self, where, number):
        tag = "round %d" % number
        if where == "MainMenuState":
            return
        if where == "BattlescapeState":
            self.p.assert_battles_equal(tag)
        else:
            self.p.slow_clock()
            self.p.assert_worlds_equal(tag)
        self.p.assert_no_desync(tag)

    def round(self, number):
        choice = random.Random("%s/%s" % (self.args.seed, number))
        self.p.host.cmd({"cmd": "set_seed", "seed": choice.randrange(1, 1 << 30)})
        self.presses(number)
        where = self.gather(choice)
        self.compare(where, number)
        if where == "BattlescapeState":
            self.end_turn(choice)
            self.compare(self.gather(choice), number)
        elif self.args.mode == "shared" and choice.random() < 0.2:
            self.land(choice)

    def land(self, choice):
        """A crew of everybody's soldiers lands. Skipped when the presses have sold or sent away what it needs."""
        base = self.p.host.cmd({"cmd": "geo_state"})["bases"][0]
        free = len(self.p.host.cmd({"cmd": "get_soldiers"})["bases"][0]["soldiers"])
        craft = [c for c in base["crafts"] if c["type"] == "STR_SKYRANGER" and c["status"] == "STR_READY"]
        if not craft or free < len(self.players):
            return self.write("no landing: %d soldiers, craft %s" % (free, [c["status"] for c in base["crafts"]]))
        self.write("a crew of everybody lands")
        self.p.land({pl.seat: 1 + (free >= 2 * len(self.players)) for pl in self.players}, seed=choice.randrange(1, 1 << 30))

    def failed(self, number, error):
        print("\nFAILED in round %d of seed %s: %s: %s" % (number, self.args.seed, type(error).__name__, str(error)[:3000]))
        for player in self.players:
            print("  the last presses of seat %d:" % player.seat)
            for what in player.done[-12:]:
                print("    " + what)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--players", type=int, default=4)
    parser.add_argument("--mode", choices=("shared", "separate", "battle", "pvp", "sides"), default="shared")
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--presses", type=int, default=25, help="of each player in a round")
    parser.add_argument("--minutes", type=float, default=0, help="stop after the round in which this time is over")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.seed is None:
        args.seed = random.SystemRandom().randrange(1, 1000000)
    again = "python tools/coop_test/everybody_plays.py --players %d --mode %s --rounds %d --presses %d --seed %d" % (
        args.players, args.mode, args.rounds, args.presses, args.seed)
    print("SEED %d. The same presses again: %s" % (args.seed, again), flush=True)
    started = time.monotonic()
    with party.Party("plays", players=args.players, options={"battleAutoEnd": False}) as p:
        with open(os.path.join(p.dir(0), "presses.txt"), "w", encoding="utf-8") as out:
            def write(line):
                out.write(line + "\n")
                out.flush()
            p.host.cmd({"cmd": "set_seed", "seed": args.seed})
            aliens = ()
            if args.mode in ("pvp", "sides"):
                choice = random.Random(args.seed)
                aliens = tuple(sorted(choice.sample(range(args.players), choice.randrange(1, args.players))))
                print("the aliens belong to seat %s" % " and ".join(map(str, aliens)), flush=True)
            if args.mode in BATTLES:
                p.start_battle(seed=args.seed, teams={n: "Alien" for n in aliens},
                               mission="STR_TERROR_MISSION" if aliens else None)     # enough aliens for everybody
            elif args.mode == "pvp":
                pvp_party.start(p, aliens)
            else:
                p.start_campaign(args.mode)
            run = Run(p, args, write, aliens)
            for number in range(1, args.rounds + 1):
                write("--- round %d" % number)
                try:
                    run.round(number)
                except Exception as e:  # noqa: BLE001
                    run.failed(number, e)
                    raise
                print("round %d of %d: equal, %s, %.0f s" % (number, args.rounds, session.top_state(p.host),
                                                              time.monotonic() - started), flush=True)
                if args.mode in BATTLES and not run.in_battle():
                    print("the battle is over", flush=True)
                    break
                if args.minutes and time.monotonic() - started > args.minutes * 60:
                    break
    print("PASS everybody plays, seed %d" % args.seed, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
