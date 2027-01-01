"""Everybody works: three or four players run one campaign at the same time, each with real orders of its own, for months.

Not a test of the ordinary run: started by hand, because it runs long and looks for what nobody thought of. Its sister
everybody_plays.py presses buttons at random, this one gives orders that make sense.

  a player   a thread of its own, so the orders really cross. It buys, sells, hires, researches, builds, transfers, moves
             the bases in the list, equips and sends craft, patrols, intercepts, answers the landing question and votes,
             opens and closes screens and chooses the speed of the clock. In a Separate campaign it uses its own bases
  a round    everybody gives its orders while the clock runs, then the clock runs on for some hours or days. Everybody
             closes the windows, and all worlds are equal: bases, money, research, soldiers, craft, UFOs, mission sites. No
             machine has asked for a repair, and the clock goes on for everybody
  a landing  ends in a battle. Everybody enters it, the crew's players give it up with a vote, and the round goes on
  between    the host gets UFOs and mission sites near the bases, and money comes in when it runs out

What a player wants comes from the seed alone. What becomes of it also depends on when the others' orders arrive, so a
run with the same seed is alike, but not the same. Every order is in the file orders.txt next to the host's log, with the
second, the player and the answer. Refused orders are normal, for example two players who spend the same money. They are
counted by their reason at the end.

Run:  python tools/coop_test/everybody_works.py [--players 4] [--mode shared|separate] [--months 3] [--orders 15]
                                                [--seed N] [--minutes M]
Exit 0 = every round passed, 1 = a difference, a crash or a game that stands still.
"""
import argparse
import collections
import os
import random
import sys
import threading
import time
import traceback

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import session  # noqa: E402

GAMES = 4
GLOBE = "GeoscapeState"
ITEMS = ("STR_RIFLE", "STR_RIFLE_CLIP", "STR_GRENADE", "STR_PISTOL", "STR_PISTOL_CLIP", "STR_SMOKE_GRENADE",
         "STR_STINGRAY_MISSILES", "STR_CANNON_ROUNDS_X50", "STR_TANK_CANNON", "STR_HWP_CANNON_SHELLS")
T_SCIENTIST, T_ENGINEER = 3, 4
SCORE = 8000
FACILITIES = ("STR_LIVING_QUARTERS", "STR_GENERAL_STORES", "STR_LABORATORY", "STR_WORKSHOP", "STR_SMALL_RADAR_SYSTEM",
              "STR_HANGAR", "STR_MISSILE_DEFENSES", "STR_ALIEN_CONTAINMENT")
WEAPONS = ("STR_STINGRAY", "STR_AVALANCHE", "STR_CANNON_UC", "")
SCREENS = ("purchase", "sell", "research", "new_research", "manufacture", "stores", "soldiers", "crafts", "transfers")
NEW_BASES = ((5.20, 0.45), (2.40, 0.55), (0.35, -0.85), (-1.70, -0.70), (1.20, -1.00), (3.60, -0.80), (0.20, -0.20),
             (5.00, -0.90), (2.00, -0.90), (0.45, 0.10))
UFOS = ("STR_SMALL_SCOUT", "STR_MEDIUM_SCOUT", "STR_LARGE_SCOUT")
STANCES = ("aggressive", "standard", "cautious", "standoff", "disengage", "minimize", "weaponToggle")
RICH = 30000000
STILL_S = 90                # this long the clock may take for the time of one round
BATTLE = ("BriefingState", "InventoryState", "BattlescapeState", "NextTurnState", "AliensCrashState")


def minutes_of(t):
    """Game time as a number that only grows. The days of a month are counted as 31."""
    return (((t["year"] * 12 + t["month"]) * 31 + t["day"]) * 24 + t["hour"]) * 60 + t["minute"]


class Player:
    """One player and its thread."""

    def __init__(self, run, seat, gc):
        self.run, self.seat, self.gc = run, seat, gc
        self.name = run.p.names[seat]
        self.done, self.error, self.fails = collections.deque(maxlen=15), None, 0
        self.refused = collections.Counter()
        self.given = collections.Counter()
        self.names = 0

    # ---- what it sees -----------------------------------------------------------------------------------------------

    def top(self):
        return session.top_state(self.gc)

    def in_battle(self):
        """A battle of everybody. The equip screen of a craft holds a battle of its own, which is none."""
        return self.gc.cmd({"cmd": "battle_state"}).get("phase") not in (None, "Idle")

    def world(self):
        return self.gc.cmd({"cmd": "geo_state"})

    def bases(self, world):
        """The bases in which this player gives orders, with their places in the list."""
        return [(i, b) for i, b in enumerate(world.get("bases") or [])
                if self.run.kind == "shared" or b["ownerPlayerName"] == self.name]

    def soldiers(self, base):
        return [s for b in self.gc.cmd({"cmd": "get_soldiers"}).get("bases") or [] if b["name"] == base
                for s in b["soldiers"] if s["owner"] == self.seat and not s["dead"]]

    def note(self, what, answer=None):
        bad = "" if answer is None or answer.get("ok") else "  -> no: %s" % answer.get("error")
        self.done.append(what + bad)
        self.run.write("seat %d: %s%s" % (self.seat, what, bad))

    def count_refusals(self):
        r = self.gc.cmd({"cmd": "shared_stats"})
        if r.get("failCount", 0) > self.fails:
            self.refused[r.get("lastFail")] += r["failCount"] - self.fails
            self.fails = r["failCount"]
            self.note("refused: %s" % r.get("lastFail"))

    # ---- a round ----------------------------------------------------------------------------------------------------

    def work(self, number, orders, fastest, until):
        """In the thread: this player's orders of the round, then the clock until that time."""
        try:
            self.rng = random.Random("%s/%s/%s" % (self.run.seed, number, self.seat))
            self.given_up = False
            for seat, base, x, ufo in self.run.chase:
                if (seat == self.seat or self.run.kind == "separate") and self.to_globe() and \
                        base in [b["name"] for _, b in self.bases(self.world())]:
                    self.press("craft %d %s of %s after UFO %d" % (x["id"], x["type"], base, ufo),
                               {"cmd": "craft_order", "order": "target", "craft_id": x["id"], "craft_type": x["type"],
                                "ufo_id": ufo})
            for _ in range(orders):
                wish = [self.rng.random() for _ in range(6)]
                if not self.to_globe():
                    return
                self.order(wish, fastest)
                self.count_refusals()
                time.sleep(wish[5] * 0.15)
            end = time.monotonic() + STILL_S
            while time.monotonic() < end and not self.run.stop.is_set():
                if not self.to_globe():
                    return
                if minutes_of(self.world()["time"]) >= until:
                    self.run.there.add(self.seat)
                    if len(self.run.there) == len(self.run.players):
                        return      # until then this player goes on answering its windows
                self.gc.cmd({"cmd": "geo_set_speed", "idx": fastest})
                self.dogfight(None, 0, None, *[self.rng.random() for _ in range(3)])
                time.sleep(0.1)
            if not self.run.stop.is_set():
                raise AssertionError("the clock stands still or is too slow: wanted minute %d, %s" % (until, self.run.clocks()))
        except Exception as e:  # noqa: BLE001
            self.error = "%s: %s" % (type(e).__name__, str(e)[:1500])
            self.run.write("seat %d: %s" % (self.seat, traceback.format_exc()))
            self.run.stop.set()

    def to_globe(self):
        """Closes or answers the windows until the globe is free. False when a battle begins or the round is called off."""
        end = time.monotonic() + STILL_S
        while time.monotonic() < end:
            if self.run.stop.is_set():
                return False
            states = session.states_stripped(self.gc)
            top = states[-1] if states else ""
            if top == GLOBE:
                return True
            if self.in_battle():
                self.run.stop.set()
                return False
            self.answer(top)
            time.sleep(0.05)
        raise AssertionError("a window does not close: %s" % session.states_stripped(self.gc))

    def answer(self, top):
        """What a player does with the window on top."""
        a = self.rng.random()
        if top == "ConfirmLandingState":
            yes = a < 0.5
            self.note("landing: %s" % ("YES" if yes else "NO"),
                      self.gc.cmd({"cmd": "confirm_landing" if yes else "decline_landing"}))
        elif top == "VoteMenu":
            v = self.gc.cmd({"cmd": "vote_state"})
            if v.get("active") and (v.get("votes") or [])[v.get("localSeat", 0):][:1] == [-1]:
                self.note("vote: %s" % ("YES" if a < 0.7 else "NO"),
                          self.gc.cmd({"cmd": "vote_cast", "id": v["id"], "yes": a < 0.7}))
        elif top == "CoopState":
            d = self.gc.cmd({"cmd": "coop_dialog_info"})
            if d.get("backVisible") is True and str(d.get("backText")).strip().upper() == "OK":
                self.gc.cmd({"cmd": "coop_dialog_back"})
        else:
            # a briefing that was not there a moment ago begins a battle, and has more to do than to close
            r = self.gc.cmd({"cmd": "dismiss_popup", "keep": [] if top == "BriefingState" else ["BriefingState"]})
            if not r.get("ok") and not r.get("wait"):
                self.gc.cmd({"cmd": "close_screens"})

    def order(self, wish, fastest):
        """One order. `wish` has all its random numbers, so what the screen shows does not change the next wish."""
        world = self.world()
        mine = self.bases(world)
        kind = wish[0]
        if kind < 0.16 or not mine:
            speed = int(wish[1] * (fastest + 1))
            return self.note("speed %d" % speed, self.gc.cmd({"cmd": "geo_set_speed", "idx": speed}))
        index, base = mine[int(wish[1] * len(mine))]
        table = [f for name, weight in self.ORDERS for f in [getattr(self, name)] * weight]
        pick = table[int((kind - 0.16) / 0.84 * len(table))]
        pick(world, index, base, wish[2], wish[3], wish[4])

    ORDERS = (("buy", 4), ("sell", 6), ("hire", 4), ("sack", 1), ("research", 4), ("scientists", 3), ("produce", 3),
              ("build", 4), ("dismantle", 1), ("transfer", 5), ("new_base", 2), ("move_base", 2), ("rename_base", 1),
              ("crew", 4), ("load", 4), ("arm", 3), ("rename_soldier", 2), ("gift", 1), ("soldier_order", 1),
              ("fly", 10), ("patrol", 2), ("home", 3), ("dogfight", 4), ("screen", 6))

    def press(self, what, command):
        self.given[command.get("jcmd") or command["cmd"]] += 1
        self.note(what, self.gc.cmd(command))

    def protocol(self, what, command, index, payload):
        self.press(what, {"cmd": "shared_cmd", "jcmd": command, "baseId": index, "payload": payload})

    def buy(self, world, index, base, a, b, c):
        item, count = ITEMS[int(a * len(ITEMS))], 1 + int(b * 12)
        self.press("buy %d %s for %s" % (count, item, base["name"]),
                   {"cmd": "buy", "item": item, "count": count, "base": base["name"]})

    def sell(self, world, index, base, a, b, c):
        items = sorted(base["items"])
        if items:
            item = items[int(a * len(items))]
            count = 1 + int(b * base["items"][item])
            self.press("sell %d %s of %s" % (count, item, base["name"]),
                       {"cmd": "sell", "item": item, "count": count, "base": base["name"]})

    def hire(self, world, index, base, a, b, c):
        if a < 0.4:
            self.press("hire a soldier for %s" % base["name"],
                       {"cmd": "buy", "item": "STR_SOLDIER", "kind": "soldier", "count": 1 + int(b * 3), "base": base["name"]})
        else:
            count, kind = 1 + int(b * 10), T_SCIENTIST if a < 0.7 else T_ENGINEER
            self.protocol("hire %d of staff %d for %s" % (count, kind, base["name"]), "buy", index,
                          {"items": [{"type": kind, "rule": "", "qty": count}]})

    def sack(self, world, index, base, a, b, c):
        own = self.soldiers(base["name"])
        if len(own) > 6:
            self.press("sack a soldier of %s" % base["name"],
                       {"cmd": "sack", "soldierId": own[int(a * len(own))]["id"], "base": base["name"]})

    def research(self, world, index, base, a, b, c):
        topics = self.gc.cmd({"cmd": "available_research", "base": base["name"]}).get("topics") or []
        if topics:
            topic = topics[int(a * len(topics))]
            self.press("research %s in %s" % (topic, base["name"]),
                       {"cmd": "research_start", "topic": topic, "scientists": int(b * 10), "base": base["name"]})

    def scientists(self, world, index, base, a, b, c):
        running = base["research"]
        if running:
            topic = running[int(a * len(running))]["name"]
            if b < 0.15:
                self.protocol("cancel %s in %s" % (topic, base["name"]), "res_cancel", index, {"project": topic})
            else:
                self.protocol("%d scientists for %s in %s" % (int(c * 15), topic, base["name"]), "res_alloc", index,
                              {"project": topic, "assigned": int(c * 15)})

    def produce(self, world, index, base, a, b, c):
        running = base["productions"]
        if running and a < 0.5:
            item = running[int(b * len(running))]["item"]
            return self.protocol("stop %s in %s" % (item, base["name"]), "man_cancel", index, {"item": item}) if c < 0.3 \
                else self.protocol("%d engineers for %s in %s" % (int(c * 12), item, base["name"]), "man_alloc", index,
                                   {"item": item, "engineers": int(c * 12), "amount": 5})
        item = ("STR_MEDI_KIT", "STR_LASER_PISTOL", "STR_MOTION_SCANNER")[int(b * 3)]
        if item in world["discoveredResearch"] or self.run.kind == "separate":
            self.press("produce %s in %s" % (item, base["name"]), {"cmd": "manufacture_start", "item": item,
                       "engineers": int(c * 10), "qty": 1 + int(c * 4), "base": base["name"]})

    def build(self, world, index, base, a, b, c):
        kind, x, y = FACILITIES[int(a * len(FACILITIES))], int(b * 6), int(c * 6)
        self.press("build %s at %d,%d in %s" % (kind, x, y, base["name"]),
                   {"cmd": "fac_build", "facility": kind, "x": x, "y": y, "base": base["name"]})

    def dismantle(self, world, index, base, a, b, c):
        building = [f for f in base["facilities"] if f["buildTime"] > 0]
        if building:
            f = building[int(a * len(building))]
            self.protocol("dismantle %s at %d,%d in %s" % (f["type"], f["x"], f["y"], base["name"]), "fac_dismantle", index,
                          {"x": f["x"], "y": f["y"]})

    def transfer(self, world, index, base, a, b, c):
        others = [x["name"] for x in world["bases"] if x["name"] != base["name"]]
        if not others:
            return
        to = others[int(a * len(others))]
        what = {"cmd": "shared_transfer", "fromBase": base["name"], "toBase": to}
        own = self.soldiers(base["name"])
        if c < 0.3 and len(own) > 4:
            what["soldier_id"] = own[int(b * len(own))]["id"]
        elif c < 0.45 and base["crafts"]:
            what["craft_id"] = base["crafts"][int(b * len(base["crafts"]))]["id"]
        elif base["items"]:
            items = sorted(base["items"])
            what["item"] = items[int(b * len(items))]
            what["count"] = 1 + int(c * base["items"][what["item"]])
        else:
            return
        self.press("transfer %s" % {k: v for k, v in what.items() if k != "cmd"}, what)

    def new_base(self, world, index, base, a, b, c):
        if len(world["bases"]) < 8:
            lon, lat = NEW_BASES[int(a * len(NEW_BASES))]
            self.names += 1
            name = "New %d of %d" % (self.names, self.seat)
            self.press("build the base %s" % name, {"cmd": "build_new_base", "lon": lon, "lat": lat, "name": name,
                                                    "liftX": int(b * 6), "liftY": int(c * 6)})

    def move_base(self, world, index, base, a, b, c):
        self.protocol("move %s in the list" % base["name"], "base_move", index, {})

    def rename_base(self, world, index, base, a, b, c):
        self.names += 1
        name = "Base %d of %d" % (self.names, self.seat)
        self.press("rename %s to %s" % (base["name"], name), {"cmd": "base_rename", "base": base["name"], "name": name})

    def crew(self, world, index, base, a, b, c):
        own, craft = self.soldiers(base["name"]), [x for x in base["crafts"] if x["type"] == "STR_SKYRANGER"]
        if own and craft:
            s, x = own[int(a * len(own))], craft[int(b * len(craft))]
            self.press("soldier %d %s craft %d of %s" % (s["id"], "on" if c < 0.7 else "off", x["id"], base["name"]),
                       {"cmd": "craft_assign", "base": base["name"], "craft_id": x["id"], "craft_type": x["type"],
                        "soldier_id": s["id"], "on": c < 0.7})

    def load(self, world, index, base, a, b, c):
        craft = [x for x in base["crafts"] if x["type"] == "STR_SKYRANGER"]
        items = sorted(base["items"])
        if craft and items:
            x, item, count = craft[int(a * len(craft))], items[int(b * len(items))], int(c * 8) - 3
            self.press("load %d %s on craft %d of %s" % (count, item, x["id"], base["name"]),
                       {"cmd": "craft_equip", "base": base["name"], "craft_id": x["id"], "item": item, "count": count or 1})

    def arm(self, world, index, base, a, b, c):
        craft = [x for x in base["crafts"] if x["type"] == "STR_INTERCEPTOR"]
        if craft:
            x, weapon = craft[int(a * len(craft))], WEAPONS[int(b * len(WEAPONS))]
            self.press("weapon %r on interceptor %d of %s" % (weapon, x["id"], base["name"]),
                       {"cmd": "craft_rearm", "base": base["name"], "craft_id": x["id"], "craft_type": x["type"],
                        "slot": int(c * 2), "weapon": weapon})

    def rename_soldier(self, world, index, base, a, b, c):
        own = self.soldiers(base["name"])
        if own:
            s = own[int(a * len(own))]
            self.names += 1
            self.press("rename soldier %d" % s["id"], {"cmd": "soldier_rename", "soldierId": s["id"], "base": base["name"],
                                                       "name": "Soldier %d of %d" % (self.names, self.seat)})

    def gift(self, world, index, base, a, b, c):
        own = self.soldiers(base["name"])
        to = [n for n in range(len(self.run.players)) if n != self.seat]
        if len(own) > 4:
            s, other = own[int(a * len(own))], to[int(b * len(to))]
            self.press("soldier %d is a gift for seat %d" % (s["id"], other), {"cmd": "gift", "name": s["name"], "owner": other})

    def soldier_order(self, world, index, base, a, b, c):
        ids = [s["id"] for s in self.soldiers(base["name"])]
        random.Random(a).shuffle(ids)
        self.protocol("another order of the soldiers of %s" % base["name"], "soldier_order", index, {"order": ids})

    def fly(self, world, index, base, a, b, c):
        craft = [x for x in base["crafts"] if x["status"] in ("STR_READY", "STR_OUT")]
        if not craft:
            return
        down = [u for u in world["ufos"] if u["status"] != 0]       # landed or crashed
        troops = [x for x in craft if "INTERCEPTOR" not in x["type"]]
        if c < 0.5 and troops and (down or world["missionSites"]):
            craft = troops      # the craft that can land go where there is something to land at
        x = craft[int(a * len(craft))]
        order = {"cmd": "craft_order", "order": "target", "craft_id": x["id"], "craft_type": x["type"]}
        if c < 0.2 and troops and down:
            order["ufo_id"] = down[int(b * len(down))]["id"]
        elif 0.5 <= c < 0.8 and world["ufos"]:
            order["ufo_id"] = world["ufos"][int(b * len(world["ufos"]))]["id"]
        elif c < 0.5 and troops and world["missionSites"]:
            order["site_id"] = world["missionSites"][int(b * len(world["missionSites"]))]["id"]
        else:
            order.update(lon=base["lon"] + b * 0.5, lat=base["lat"] + (c - 0.5) * 0.5)
        self.press("send %s" % {k: v for k, v in order.items() if k not in ("cmd", "order")}, order)

    def _out(self, base, a):
        craft = [x for x in base["crafts"] if x["status"] == "STR_OUT"]
        return craft[int(a * len(craft))] if craft else None

    def patrol(self, world, index, base, a, b, c):
        x = self._out(base, a)
        if x:
            self.press("craft %d %s patrols" % (x["id"], x["type"]), {"cmd": "craft_order", "order": "patrol",
                                                                      "craft_id": x["id"], "craft_type": x["type"]})

    def home(self, world, index, base, a, b, c):
        x = self._out(base, a)
        if x:
            self.press("craft %d %s goes home" % (x["id"], x["type"]), {"cmd": "craft_order", "order": "return",
                                                                        "craft_id": x["id"], "craft_type": x["type"]})

    def dogfight(self, world, index, base, a, b, c):
        """One button in a dogfight window, now and then: a fight lasts for many of these calls."""
        fights = self.gc.cmd({"cmd": "dogfight_state"}).get("dogfights") or []
        self.run.fights.update((f.get("craftType"), f.get("craftId"), f.get("ufoId")) for f in fights)
        if fights and c < 0.3:
            f, stance = fights[int(a * len(fights))], STANCES[int(b * len(STANCES))]
            self.press("dogfight of craft %s: %s" % (f.get("craftId"), stance),
                       {"cmd": "dogfight_action", "action": stance, "craft_id": f.get("craftId", -1),
                        "ufo_id": f.get("ufoId", -1)})

    def screen(self, world, index, base, a, b, c):
        screen = SCREENS[int(a * len(SCREENS))]
        self.press("look at %s of %s" % (screen, base["name"]), {"cmd": "open_screen", "screen": screen, "base": base["name"]})
        time.sleep(0.1 + b * 0.6)
        self.gc.cmd({"cmd": "close_screens"})


class Run:
    def __init__(self, p, kind, seed, write, attacks):
        self.p, self.kind, self.seed, self.write = p, kind, seed, write
        self.players = [Player(self, p.seat_of(gc), gc) for gc in p.all]
        self.stop = threading.Event()
        self.there = set()          # the seats whose clock has the time of this round
        self.battles = 0
        self.attacks = 0
        self.attack_chance = attacks
        self.fights = set()         # the dogfights somebody has seen: craft and UFO
        self.chase = []             # the round's fighters that go after the new UFO: (seat in Shared, base, craft, UFO)

    # ---- one round --------------------------------------------------------------------------------------------------

    def round(self, number, orders):
        choice = random.Random("%s/%s" % (self.seed, number))
        self.between(choice)
        fastest = choice.choice((2, 3, 3, 4, 4, 5))
        hours = choice.choice({2: (1, 6, 12), 3: (6, 24, 48), 4: (12, 48, 96), 5: (24, 96, 144)}[fastest])
        until = minutes_of(self.time(self.p.host)) + hours * 60
        self.write("%d hours, speed %d at most" % (hours, fastest))
        self.stop.clear()
        self.there = set()
        threads = [threading.Thread(target=pl.work, args=(number, orders, fastest, until)) for pl in self.players]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        bad = ["seat %d: %s" % (pl.seat, pl.error) for pl in self.players if pl.error]
        assert not bad, "; ".join(bad)
        self.gather(choice)
        self.compare(number)
        self.clock_runs()

    def time(self, gc):
        return gc.ok({"cmd": "geo_state"})["time"]

    def between(self, choice):
        """What the campaign gets from outside, at a moment when everything is quiet."""
        h, world = self.p.host, self.p.host.ok({"cmd": "geo_state"})
        # Every mission site that nobody visits costs 1000 points, and two bad months end the campaign.
        score = h.ok({"cmd": "month_scores"})["globeScore"]
        self.write("the month's score is %d" % score)
        if score < SCORE:
            h.ok({"cmd": "add_research_score", "points": SCORE - score})
        purses = h.ok({"cmd": "month_report"})["playerFunds"] if self.kind == "separate" else {"": world["funds"]}
        for name, money in purses.items():
            if money < RICH // 10:
                for gc in self.p.all:
                    gc.ok({"cmd": "set_funds", "value": RICH, **({"player": name} if name else {})})
        base, self.chase = choice.choice(world["bases"]), []
        fighters = {b["name"]: [x for x in b["crafts"] if "INTERCEPTOR" in x["type"] and x["status"] == "STR_READY"]
                    for b in world["bases"]}
        hunt = choice.random() < 0.5 and [b for b in world["bases"] if fighters[b["name"]]]
        if hunt:
            base = choice.choice(hunt)
        place = {"lon": base["lon"] + choice.uniform(-0.15, 0.15), "lat": base["lat"] + choice.uniform(-0.1, 0.1)}
        if hunt or choice.random() < 0.6 and len(world["ufos"]) < 6:
            state = "flying" if hunt else choice.choice(("flying", "flying", "landed", "crashed"))
            r = h.cmd(dict({"cmd": "spawn_ufo", "type": choice.choice(UFOS), "mission": "STR_ALIEN_RESEARCH",
                            "region": "STR_EUROPE", "trajectory": "P0", "race": "STR_SECTOID", "state": state,
                            "hours": 48, "speed": 1500}, **place))
            self.write("a UFO, %s, near %s: %s" % (state, base["name"], r))
            if hunt:
                self.chase = [(choice.randrange(len(self.players)), base["name"], x, r["ufo_id"])
                              for x in fighters[base["name"]][:2]]
        if choice.random() < 0.4 and len(world["missionSites"]) < 4:
            r = h.cmd(dict({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                            "race": "STR_SECTOID", "hours": 72}, **place))
            self.write("a mission site near %s: %s" % (base["name"], r))
        # An attack on a base while everybody works: it ends in a battle, or the base is lost. Everybody keeps a base.
        owners = [b["ownerPlayerName"] if self.kind == "separate" else "" for b in world["bases"]]
        spare = [b for b, owner in zip(world["bases"], owners) if owners.count(owner) >= (2 if owner else 3)]
        if choice.random() < self.attack_chance and spare:
            self.attacks += 1
            b = choice.choice(spare)
            self.write("an attack on %s: %s" % (b["name"], h.cmd({"cmd": "spawn_base_assault", "base": b["name"],
                                                                     "type": "STR_TERROR_SHIP", "race": "STR_SECTOID"})))
        for b in world["bases"]:
            for project in b["research"]:
                if choice.random() < 0.3:
                    for gc in self.p.all:
                        gc.cmd({"cmd": "set_research_cost", "topic": project["name"], "cost": 10, "base": b["name"]})

    def gather(self, choice, timeout=90):
        """Everybody closes what is open until all are on the globe and nothing is under way. A battle is given up."""
        end, calm = time.monotonic() + timeout, 0
        while time.monotonic() < end:
            if any(pl.in_battle() for pl in self.players):
                self.battle()
                end = time.monotonic() + timeout
            self.stop.clear()
            tops = [pl.top() for pl in self.players]
            calm = calm + 1 if set(tops) == {GLOBE} else 0
            if calm == 1:
                self.p.slow_clock()
            if calm == 4:
                return
            for pl, top in zip(self.players, tops):
                if top != GLOBE and top not in BATTLE:
                    pl.answer(top)
            time.sleep(0.1)
        raise AssertionError("the windows do not close: %s" % self.p.describe())

    def battle(self):
        """Everybody enters the battle, and it is given up."""
        self.battles += 1
        self.write("a battle")
        p = self.p
        p.wait_all("everybody is in the battle", lambda gc: gc.cmd({"cmd": "battle_state"}).get("inBattle"), timeout=180)

        def briefing(gc):       # the answer to an order of the globe can still lie on it
            top = session.top_state(gc)
            if top == "CoopState":
                self.players[p.seat_of(gc)].answer(top)
            return top == "BriefingState"
        for _ in range(2):
            p.wait_all("the briefing is on top", briefing, timeout=60)
            time.sleep(0.3)
        p.enter_battle()
        p.assert_battles_equal("battle %d" % self.battles)
        units = session.battle_state(p.host)["units"]
        crew = sorted({u["coop"] for u in units if u.get("isPlayerSoldier") and not u.get("isOut")})
        self.write("the crew belongs to the seats %s" % crew)
        asker = p.seat(crew[0])
        asker.ok({"cmd": "battle_ui_press", "control": "abort"} if crew[0] else {"cmd": "battle_action", "action": "abort"})
        asker.wait_for("the window ABORT MISSION", lambda: session.top_state(asker) == "AbortMissionState" or None, timeout=20)
        asker.ok({"cmd": "dismiss_popup"})
        for seat in crew[1:]:
            gc = p.seat(seat)
            gc.wait_for("the vote at seat %d" % seat, lambda gc=gc: gc.cmd({"cmd": "vote_state"}).get("menuOpen") or None,
                        timeout=30)
            gc.ok({"cmd": "vote_cast", "id": gc.cmd({"cmd": "vote_state"})["id"], "yes": True})
        p.wait_all("the page after the battle", lambda gc: not gc.cmd({"cmd": "battle_state"}).get("inBattle")
                   or any("Debriefing" in s for s in session.states_stripped(gc)), timeout=120)

        def out(gc):
            if session.top_state(gc) not in (GLOBE,):
                self.players[p.seat_of(gc)].answer(session.top_state(gc))
            return GLOBE == session.top_state(gc) and not gc.cmd({"cmd": "battle_state"}).get("inBattle")
        p.wait_all("everybody is back on the globe", out, timeout=120, interval=0.2)

    # ---- all machines hold the same campaign --------------------------------------------------------------------------

    def more(self, gc):
        """What the comparison of the bases leaves out."""
        g = gc.ok({"cmd": "geo_state"})
        world = {
            "ufos": sorted([u["id"], u["type"], u["status"]] for u in g["ufos"]),
            "sites": sorted([s["id"], s["type"]] for s in g["missionSites"]),
            "crafts": sorted([c["type"], c["id"], b["name"], c["status"], c["destKind"], c["destId"], c["damage"],
                              c["weaponLoadout"], c["lowFuel"], c["mission"]] for b in g["bases"] for c in b["crafts"]),
            "order of the bases": [b["name"] for b in g["bases"]],
            "staff": [[b["name"], b["freeScientists"], b["freeEngineers"]] for b in g["bases"]],
            "soldiers": [[b["name"], [{k: v for k, v in s.items() if k not in ("coop", "coopBase")} for s in b["soldiers"]]]
                         for b in gc.ok({"cmd": "get_soldiers"})["bases"]],
        }
        if self.kind == "separate":
            world["profiles"] = gc.ok({"cmd": "separate_profile_state"})["players"]
            for profile in world["profiles"]:       # no list of scores yet is the same as a month without points
                if not any(profile.get("factionScores") or []):
                    profile.pop("factionScores", None)
        return world

    def compare(self, number):
        tag = "round %d" % number
        self.p.assert_worlds_equal(tag)
        end = time.monotonic() + 20
        while True:
            worlds = [self.more(pl.gc) for pl in self.players]
            wrong = ["seat %d%s" % (pl.seat, line) for pl, w in zip(self.players, worlds)
                     for line in separate_campaign_fixture.differences(worlds[0], w)[:12]]
            if not wrong:
                break
            assert time.monotonic() < end, "%s: another world than the host's (host != player):\n  %s" % (tag, "\n  ".join(wrong))
            time.sleep(0.5)
        self.p.assert_no_desync(tag)

    def clocks(self):
        """What can hold the clock, of every player, twice a second apart: the time, the buttons, the windows, the dogfights."""
        told = []
        for _ in range(2):
            for pl in self.players:
                air = pl.gc.cmd({"cmd": "dogfight_state"})
                told.append({"seat": pl.seat, "minute": minutes_of(self.time(pl.gc)), "states": session.states(pl.gc),
                             "clock": pl.gc.cmd({"cmd": "geo_clock"}), "fights to begin": air.get("pending"), "dogfights": [
                                 {k: f.get(k) for k in ("craftType", "craftId", "ufoId", "minimized", "ended", "visible", "statusText")}
                                 for f in air.get("dogfights") or []]})
            time.sleep(1)
        told.append(self.players[0].gc.cmd({"cmd": "session_seats"}))
        return told

    def clock_runs(self, timeout=20):
        """Ten minutes on every globe. A window that opens meanwhile is closed, a dogfight is minimized: it stops the clock."""
        then = [minutes_of(self.time(pl.gc)) + 10 for pl in self.players]

        def on(gc):
            pl = self.players[self.p.seat_of(gc)]
            top = pl.top()
            if top == GLOBE:
                for f in fights(gc):
                    if not f.get("minimized"):
                        gc.cmd({"cmd": "dogfight_action", "action": "minimize", "craft_id": f["craftId"], "ufo_id": f["ufoId"]})
                gc.cmd({"cmd": "geo_set_speed", "idx": 1})
            elif top not in BATTLE and top != "ConfirmLandingState":
                pl.answer(top)
            return minutes_of(self.time(gc)) >= then[pl.seat] or any(
                x.top() == "ConfirmLandingState" for x in self.players)

        def fights(gc):
            return gc.cmd({"cmd": "dogfight_state"}).get("dogfights") or []
        try:
            self.p.wait_all("the clock goes on", on, timeout=timeout)
        except TimeoutError as e:
            raise AssertionError("%s dogfights by seat: %s" % (e, [
                [(f["craftId"], f["ufoId"], f["minimized"], f["ended"]) for f in fights(pl.gc)] for pl in self.players]))
        self.p.slow_clock()

    def months(self):
        return self.p.host.ok({"cmd": "geo_state"})["monthsPassed"]

    def told(self):
        """What was ordered and what was refused, over all players."""
        given, refused = collections.Counter(), collections.Counter()
        for pl in self.players:
            given += pl.given
            refused += pl.refused
        print("orders: %s" % ", ".join("%s %d" % x for x in sorted(given.items())))
        print("battles: %d, dogfights: %d, attacks on bases: %d" % (self.battles, len(self.fights), self.attacks))
        for reason, count in refused.most_common():
            print("  refused %4d times: %s" % (count, reason))

    def failed(self, number, error):
        print("\nFAILED in round %d of seed %s: %s: %s" % (number, self.seed, type(error).__name__, str(error)[:6000]))
        for pl in self.players:
            print("  the last orders of seat %d:" % pl.seat)
            for what in pl.done:
                print("    " + what)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", maxsplit=1)[0])
    parser.add_argument("--players", type=int, default=GAMES)
    parser.add_argument("--mode", choices=("shared", "separate"), default="separate")
    parser.add_argument("--months", type=int, default=3)
    parser.add_argument("--orders", type=int, default=15, help="of each player in a round")
    parser.add_argument("--minutes", type=float, default=0, help="stop after the round in which this time is over")
    parser.add_argument("--attacks", type=float, default=0.15, help="how likely a base is attacked in a round")
    parser.add_argument("--seed", type=int, default=None)
    args = parser.parse_args()
    if args.seed is None:
        args.seed = random.SystemRandom().randrange(1, 1000000)
    print("SEED %d: python tools/coop_test/everybody_works.py --players %d --mode %s --months %d --orders %d --seed %d" % (
        args.seed, args.players, args.mode, args.months, args.orders, args.seed), flush=True)
    started, number = time.monotonic(), 0
    with party.Party("works", players=args.players) as p:
        with open(os.path.join(p.dir(0), "orders.txt"), "w", encoding="utf-8") as out:
            lock = threading.Lock()

            def write(line):
                with lock:
                    out.write("%8.2f %s\n" % (time.monotonic() - started, line))
                    out.flush()
            p.host.cmd({"cmd": "set_seed", "seed": args.seed})
            p.start_campaign(args.mode)
            run = Run(p, args.mode, args.seed, write, args.attacks)
            while run.months() < args.months and not (args.minutes and time.monotonic() - started > args.minutes * 60):
                number += 1
                write("--- round %d" % number)
                try:
                    run.round(number, args.orders)
                except Exception as e:  # noqa: BLE001
                    run.failed(number, e)
                    run.told()
                    raise
                now = run.time(p.host)
                print("round %d: equal, %d-%02d-%02d, %.0f s" % (number, now["year"], now["month"], now["day"],
                                                               time.monotonic() - started), flush=True)
            run.told()
            p.finish()
    print("PASS everybody works, %s, %d rounds, seed %d" % (args.mode, number, args.seed), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
