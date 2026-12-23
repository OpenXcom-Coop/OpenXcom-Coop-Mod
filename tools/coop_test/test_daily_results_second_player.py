"""What the host's hourly and daily steps change at a base reaches the second player in the same hour or day.

Only the host runs these steps. Each row lets the host take one step, stops both clocks and compares both machines within
APPLY_S, below the 3 s a checksum mismatch must last, so that a world repair can never pass as the result. Test mod
Coop_DailyResults_Test. Both boots run the same rows, "separate" at a base of each player, "shared" at the common base:
  materials    productions that use up materials, craft and money for every unit, one of them for sale, unit by unit.
  fallback     the engineers that the fallback production takes by itself.
  facilities   the days left of a facility under construction, on two days.
  ruled_out    a finished topic rules out a project that runs: its scientists and its item come back.
  granted      (shared) the same for a topic that nobody researched, at the next change of day.
  fast_days    the clock at one day per step with a facility under construction: no repair, equal at the end.
  world_check  a facility that differs on the second player's machine is noticed and repaired.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_daily_results_second_player.py [separate] [shared]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import shared_fixture  # noqa: E402
from test_host_results_second_player import APPLY_S, Rows, base_of, requests, wait_until  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_DailyResults_Test")
PORTS = {"separate": (49652, 49653, 48692), "shared": (49654, 49655, 48693)}
PLATE, REFIT, SOLD, IDLE = ("STR_DAILY_" + n for n in ("PLATE", "REFIT", "SOLD", "IDLE"))
TOPIC, RULED_OUT, GRANTED, RULED_OUT_TOO = ("STR_DAILY_" + n for n in ("TOPIC", "RULED_OUT", "GRANTED", "RULED_OUT_TOO"))
ALLOYS, RIFLE, INTERCEPTOR = "STR_ALIEN_ALLOYS", "STR_RIFLE", "STR_INTERCEPTOR"
QUARTERS, QUARTERS_DAYS = "STR_LIVING_QUARTERS", 16
UNIT = 10                       # engineer hours of one unit of the test productions
ROLL_S = 60.0


class Boot:
    def __init__(self, name, js, rows):
        self.name, self.host, self.client, self.rows = name, js.host, js.client, rows
        self.bases = ["HostBase", "ClientBase"] if name == "separate" else ["HostBase"]

    def owner(self, base):
        """Who gives the orders at a base: its owner, and the second player at the common base."""
        return self.client if self.name == "shared" or base == "ClientBase" else self.host

    def order(self, base, name, payload):
        index = [b["name"] for b in self.host.ok({"cmd": "geo_state"})["bases"]].index(base)
        self.owner(base).ok({"cmd": "shared_cmd", "jcmd": name, "baseId": index, "payload": payload})

    def world(self, gc):
        """What these steps change: every base, the money and the month's research points."""
        funds = {"funds": gc.ok({"cmd": "geo_state"})["funds"]} if self.name == "shared" else gc.ok({"cmd": "month_report"})["playerFunds"]
        return {"money": funds, "points": gc.ok({"cmd": "prod_fx_probe"})["score"], **{b: base_of(gc, b) for b in self.bases}}

    def both(self, command):
        for gc in (self.host, self.client):
            gc.ok(command)

    def equal(self, what, timeout=20):
        """Setup: both machines hold the same world before the step."""
        if not wait_until(lambda: self.world(self.host) == self.world(self.client), timeout):
            raise AssertionError(f"{self.name}, {what}: {shared_fixture._diff(self.world(self.host), self.world(self.client))}")

    def step(self, done, speed):
        """Run both clocks until `done` holds on the host, stop them, and compare. Returns the host's world and what
        differs on the second player's machine after APPLY_S."""
        asked, end = requests(self.client), time.time() + ROLL_S
        while not done():
            if time.time() > end:
                raise AssertionError(f"{self.name}: the host's step did not come in {ROLL_S} s: {self.world(self.host)}")
            for gc in (self.host, self.client):
                geo.drain_popups(gc)
                gc.cmd({"cmd": "geo_set_speed", "idx": speed})
            time.sleep(0.05)
        for gc in (self.host, self.client):
            gc.cmd({"cmd": "geo_set_speed", "idx": 0})
        after = self.world(self.host)
        wait_until(lambda: self.world(self.client) == after, APPLY_S)
        diff = shared_fixture._diff(after, self.world(self.client))
        if requests(self.client) != asked:
            diff.append("the second player asked for a repair")
        return after, diff

    def day(self):
        """The next day change on the host."""
        now = self.host.ok({"cmd": "geo_state"})["time"]
        self.host.ok({"cmd": "set_geo_day", "day": now["day"], "hour": 23})
        return self.step(lambda: self.host.ok({"cmd": "geo_state"})["time"]["day"] != now["day"], 3)

    def settle(self):
        """Close the windows and start the next step from equal worlds. The step was judged already, so what it left
        different is repaired here, else it would hide the results after it."""
        geo.settle(self.host, self.client)
        if not wait_until(lambda: self.world(self.host) == self.world(self.client), 1.0):
            self.client.ok({"cmd": "force_resync"})
            self.client.wait_for("the repair", lambda: not self.client.ok({"cmd": "shared_resync_stats"})["pending"] or None,
                                 timeout=30, interval=0.1)
            geo.settle(self.host, self.client)
        self.equal("between two steps", 30)


def materials(b):
    for base in b.bases:
        b.both({"cmd": "give_items", "base": base, "item": ALLOYS, "count": 40})
        for item, qty, sell in ((PLATE, 3, False), (REFIT, 2, False), (SOLD, 3, True)):
            b.order(base, "man_start", {"item": item, "engineers": 1, "qty": qty, "sell": sell})
    b.host.wait_for("the productions on the host", lambda: all(len(base_of(b.host, n)["productions"]) == 3 for n in b.bases) or None,
                    timeout=20, interval=0.1)
    b.equal("the productions started")
    start, checks, ev = b.world(b.host), [], {}
    ev["start"] = {n: [start[n]["items"][ALLOYS], len(start[n]["crafts"])] for n in b.bases}
    # what the host has left at each base: alloys (4 for each plate, 2 for each sold one) and craft
    for unit, alloys, crafts in ((1, 6, 1), (2, 12, 1), (3, 12, 1)):
        rifles = {n: base_of(b.host, n)["items"].get(RIFLE, 0) for n in b.bases}
        for base in b.bases:
            for item in (PLATE, SOLD) if unit == 3 else (PLATE, REFIT, SOLD):
                b.both({"cmd": "set_production_progress", "base": base, "item": item, "timeSpent": unit * UNIT - 1})
        after, diff = b.step(lambda: all(base_of(b.host, n)["items"].get(RIFLE, 0) == rifles[n] + 1 for n in b.bases), 2)
        left = {n: [after[n]["items"].get(ALLOYS, 0), len(after[n]["crafts"])] for n in b.bases}
        want = {n: [start[n]["items"][ALLOYS] - alloys, len(start[n]["crafts"]) - crafts] for n in b.bases}
        ev[f"unit {unit}"] = {"host": left, "client differs": diff}
        checks += [(f"setup: the host's alloys and craft after unit {unit}", left == want, f"{left}, want {want}"),
                   (f"the second player's copy after unit {unit}", not diff, diff)]
        b.settle()
    b.rows.row(f"materials_{b.name}", checks, ev)


def fallback(b):
    before = {n: base_of(b.host, n)["freeEngineers"] for n in b.bases}
    for base in b.bases:
        b.order(base, "man_start", {"item": IDLE, "engineers": 0, "qty": 1, "fallback": True})
    b.host.wait_for("the fallback productions", lambda: all(base_of(b.host, n)["productions"] for n in b.bases) or None, timeout=20, interval=0.1)
    b.equal("the fallback productions started")
    after, diff = b.step(lambda: all(base_of(b.host, n)["freeEngineers"] == 0 for n in b.bases), 2)
    ev = {"free before": before, "host": {n: after[n]["productions"] for n in b.bases}, "client differs": diff}
    b.rows.row(f"fallback_{b.name}", [("setup: engineers to take", all(before.values()), before),
                                      ("the second player's engineers", not diff, diff)], ev)
    b.settle()


def research(b, base, topic, scientists):
    b.order(base, "res_start", {"project": topic, "assigned": 0})
    b.order(base, "res_alloc", {"project": topic, "assigned": scientists})


def daily(b):
    """The rows that share the change of day: facilities, ruled_out, granted."""
    lab, granted = b.bases[-1], b.name == "shared"
    for base in b.bases:
        taken = {(f[1], f[2]) for f in base_of(b.host, base)["facilities"]}
        spot = next(s for s in ((1, 2), (3, 1), (4, 2), (5, 3)) if s not in taken)
        b.order(base, "fac_build", {"facilityType": QUARTERS, "x": spot[0], "y": spot[1]})
        b.both({"cmd": "give_items", "base": base, "item": ALLOYS, "count": 1})
        research(b, base, RULED_OUT, 3)
    research(b, lab, TOPIC, 1)

    def building(w):
        return {n: [f[3] for f in w[n]["facilities"] if f[3] > 0] for n in b.bases}

    def staffed(w):
        return sorted(p[1] for p in w[lab]["research"])
    b.host.wait_for("the orders on the host", lambda: (lambda w: all(building(w).values()) and staffed(w) == [1, 3])(
        b.world(b.host)) or None, timeout=20, interval=0.1)
    b.host.ok({"cmd": "set_research_cost", "base": lab, "topic": TOPIC, "cost": 1})
    b.client.ok({"cmd": "set_research_cost", "base": lab, "topic": TOPIC, "cost": 1})
    b.equal("the orders of the day")
    before = b.world(b.host)

    def split(diff):
        return [d for d in diff if ".facilities" in d], [d for d in diff if ".facilities" not in d]
    one, diff_one = b.day()
    days_one, rest_one = split(diff_one)
    gone = all(p[0] not in (TOPIC, RULED_OUT) for p in one[lab]["research"])
    back = one[lab]["items"].get(ALLOYS, 0) - before[lab]["items"].get(ALLOYS, 0)
    ev = {"host": one[lab]["research"], "free scientists": [before[lab]["freeScientists"], one[lab]["freeScientists"]],
          "alloys back": back, "client differs": rest_one}
    b.rows.row(f"ruled_out_{b.name}", [
        ("setup: both projects ended on the host, the item came back", gone and back == 1, ev),
        ("the second player's projects, scientists and stores", not rest_one, rest_one)], ev)
    b.settle()

    if granted:
        research(b, lab, RULED_OUT_TOO, 2)
        b.host.wait_for("the second project", lambda: staffed(b.world(b.host)) == [2] or None, timeout=20, interval=0.1)
        b.equal("the second project")
        b.both({"cmd": "discover_research", "topic": GRANTED})
        assert base_of(b.host, lab)["research"], "the project ended before the change of day"
    two, diff_two = b.day()
    days_two, rest_two = split(diff_two)
    if granted:
        ev = {"host": two[lab]["research"], "client differs": rest_two}
        b.rows.row(f"granted_{b.name}", [("setup: the project ended on the host", not two[lab]["research"], ev),
                                         ("the second player's projects and scientists", not rest_two, rest_two)], ev)
    ev = {"start": building(before), "day 1": building(one), "day 2": building(two), "client differs": [days_one, days_two]}
    want = [{n: [QUARTERS_DAYS - d] for n in b.bases} for d in (0, 1, 2)]
    b.rows.row(f"facilities_{b.name}", [
        ("setup: the host counts the days", [building(before), building(one), building(two)] == want, ev),
        ("the second player's days after one day", not days_one, days_one),
        ("the second player's days after two days", not days_two, days_two)], ev)
    b.settle()


def quarters(gc, base):
    return next((i, f) for i, f in enumerate(next(x for x in gc.ok({"cmd": "geo_state"})["bases"] if x["name"] == base)["facilities"])
                if f["buildTime"] > 0)


def fast_days(b):
    base = b.bases[-1]
    index = [x["name"] for x in b.host.ok({"cmd": "geo_state"})["bases"]].index(base)
    for gc in (b.client, b.host):
        gc.ok({"cmd": "set_facility_build_time", "baseId": index, "index": quarters(gc, base)[0], "time": 900})
    b.settle()
    asked, end, samples = requests(b.client), time.time() + 6, []
    while time.time() < end:
        for gc in (b.host, b.client):
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 5})
        samples.append([quarters(gc, base)[1]["buildTime"] for gc in (b.host, b.client)])
        time.sleep(0.1)
    for gc in (b.host, b.client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    wait_until(lambda: quarters(b.host, base) == quarters(b.client, base), APPLY_S)
    ends = [quarters(gc, base)[1]["buildTime"] for gc in (b.host, b.client)]
    ev = {"days run": 900 - ends[0], "end": ends, "samples": samples[::6], "repairs": requests(b.client) - asked}
    b.rows.row(f"fast_days_{b.name}", [("setup: days that passed", ev["days run"] >= 10, ev["days run"]),
                                       ("equal at the end", ends[0] == ends[1], ends),
                                       ("no repair", ev["repairs"] == 0, ev["repairs"])], ev)
    b.settle()


def world_check(b):
    base = b.bases[-1]
    index = [x["name"] for x in b.host.ok({"cmd": "geo_state"})["bases"]].index(base)
    asked = requests(b.client)
    i, _ = quarters(b.client, base)
    b.client.ok({"cmd": "set_facility_build_time", "baseId": index, "index": i, "time": 3})
    noticed = wait_until(lambda: requests(b.client) > asked, 10, 0.1)
    same = noticed and wait_until(lambda: quarters(b.client, base) == quarters(b.host, base), 30, 0.2)
    ev = {"noticed": noticed, "days": [quarters(gc, base)[1]["buildTime"] for gc in (b.host, b.client)]}
    b.rows.row(f"world_check_{b.name}", [("the difference is noticed", noticed, ev), ("and repaired", same, ev)], ev)


def main():
    wanted = [a for a in sys.argv[1:] if a in PORTS] or list(PORTS)
    rows, t0 = Rows(), time.time()
    for name in wanted:
        js = shared_fixture.bring_up(f"daily_results_{name}", PORTS[name], mods=(MOD,),
                                     campaign_mode="coop" if name == "separate" else "shared")
        try:
            b = Boot(name, js, rows)
            for row in (materials, fallback, daily, fast_days, world_check):
                try:
                    row(b)
                except AssertionError as e:
                    rows.row(f"{row.__name__}_{name}", [("ran to its end", False, str(e)[:1500])], {})
        finally:
            js.shutdown()
        print(f"{name}: {time.time() - t0:.1f} s so far", flush=True)
    failed = [n for n, ok in rows.results.items() if not ok]
    print(f"test_daily_results_second_player: {len(rows.results) - len(failed)}/{len(rows.results)} passed "
          f"(fail={failed}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
