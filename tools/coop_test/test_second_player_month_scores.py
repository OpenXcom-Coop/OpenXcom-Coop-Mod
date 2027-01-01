"""The score points of the running month are the same on both machines.

Only the host runs the world, so only the host adds score points while a month runs: UFOs in the air and on the ground,
mission sites, alien bases, shot down and lost craft, events, finished productions and research. The second player reads
them in the Graphs, in the Statistics at the end of a campaign and in the debug display on the globe, and in a Separate
campaign with a faction each its monthly report shows its own faction's points.

One campaign per mode, both machines with the test mod Coop_MonthScores_Test:
  shared       a Shared campaign
  separate     a Separate campaign, a faction each (the mod gives Veteran its own starting base)
  pvp_client   PvP, the second player plays the aliens
  pvp_host     PvP, the host plays the aliens
Steps, each followed by the comparison (research scores, the X-COM and alien activity of every region and country, the
faction scores, the debug display's score and the average rating, every month of them):
  start        both players on the globe
  ufos         a UFO in the air and one on the ground over North America, three hours
  production   one unit with score points at an X-COM base
  events       an event with points and no region, one with points for a region
  own_event    separate only: an event of the second player's faction
  report       the month ends with the UFOs still there; read while both reports are open, before either OK
  after        some hours of the new month
  screen       the second player opens a base (the alien player: the Graphs) and comes back
  rejoin       the second player's game ends and a new one joins the running campaign
  next_month   some hours and the next month's end
  repair       shared only: points that only the second player's machine has are noticed, and the host's world repairs them
While the clock runs, the second player's alien activity may never go down within one month. No resync may be requested
and no desync report written (before the repair step).

One PASS or FAIL line per step. "setup:" marks a step whose staging did not take. Exit 0 only when every step passes.

Run:  python tools/coop_test/test_second_player_month_scores.py [shared] [separate] [pvp_client] [pvp_host]
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_MonthScores_Test")
VETERAN = 2
PORTS = {"shared": (0, 0, 48664), "separate": (0, 0, 48665), "pvp_client": (0, 0, 48666), "pvp_host": (0, 0, 48667)}
OPTIONS = {"coopAutoReport": 2}     # a desync report is written, but no window for it opens
OVER = (-1.68, -0.70)               # in North America and in the USA
ITEM, WORLD_EVENT, REGION_EVENT = "STR_COOP_SCORE_ITEM", "STR_COOP_SCORE_WORLD", "STR_COOP_SCORE_REGION"
REPORT, EVENT = "MonthlyReportState", "GeoscapeEventState"
EQUAL_S = 2.0       # the second player has the host's values within this time
HALF_HOUR, HOUR, DAY = 3, 4, 5      # clock steps


def scores(gc):
    r = gc.ok({"cmd": "month_scores"})
    return {k: r[k] for k in ("monthsPassed", "research", "regions", "countries", "factions", "globeScore",
                              "averageRating")}


def flat(view):
    """{what: number or list of months} without the entries that are 0 in every month."""
    out = {k: view[k] for k in ("monthsPassed", "globeScore", "averageRating", "research")}
    for kind in ("regions", "countries"):
        for name, sides in view[kind].items():
            for side, months in sides.items():
                out[f"{name} {side}"] = months
    for name, months in view["factions"].items():
        out[f"faction of {name}"] = months
    return out


def differences(host, client):
    a, b = flat(scores(host)), flat(scores(client))
    return {k: {"host": a.get(k), "second player": b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def tops(*gcs):
    return [geo.top_state(gc).split("::")[-1] for gc in gcs]


class Run:
    mod = MOD

    def __init__(self, mode):
        self.mode, self.failed, self.drops, self.last = mode, [], [], None
        self.pvp = mode.startswith("pvp")
        self.port = str(PORTS[mode][2])
        self.tag = f"scores_{mode}"

    def boot(self):
        if self.pvp:
            dirs = [make_user_dir(f"{self.tag}_{who}", mods=[MOD], options=OPTIONS) for who in ("host", "client")]
            self.host = GameClient("host", PORTS[self.mode][0], dirs[0])
            self.client = GameClient("client", PORTS[self.mode][1], dirs[1])
            for gc in (self.host, self.client):
                gc.spawn()
            for gc in (self.host, self.client):
                gc.connect()
                gc.wait_for("main menu", lambda gc=gc: session.has_state(gc, "MainMenuState"), timeout=120)
            pvp_fixture.start_pvp_campaign(self.host, self.client, self.port,
                                           alien_player=self.mode.split("_")[1])
        else:
            js = shared_fixture.bring_up(
                self.tag, PORTS[self.mode], mods=(MOD,), host_options=OPTIONS, client_options=OPTIONS,
                campaign_mode="shared" if self.mode == "shared" else "coop",
                client_difficulty=VETERAN if self.mode == "separate" else None)
            self.host, self.client = js.host, js.client
        geo.slow_clock(self.host, self.client)
        self.dirs = [self.host.user_dir, self.client.user_dir]

    def both(self):
        return self.host, self.client

    # ---- the clock ----
    def sample(self):
        """The second player's alien activity may not go down within a month."""
        view = scores(self.client)
        now = {f"{kind} {name}": sides["alien"][-1] for kind in ("regions", "countries")
               for name, sides in view[kind].items() if sides["alien"]}
        month = max(len(sides["alien"]) for sides in view["regions"].values())  # rolls a moment before monthsPassed
        if self.last and self.last[0] == month:
            self.drops += [f"{k} {self.last[1][k]} -> {v}" for k, v in now.items() if v < self.last[1].get(k, v)]
        self.last = (month, now)

    def run_clock(self, speed, until, timeout, keep=()):
        """Both clocks at this step until the condition holds; every popup but the kept ones is closed."""
        end = time.time() + timeout
        while time.time() < end:
            for gc in self.both():
                if not any(name in geo.top_state(gc) for name in keep):
                    geo.drain_popups(gc, interest=geo.popup(*keep) if keep else None)
                gc.cmd({"cmd": "geo_set_speed", "idx": speed})
            self.sample()
            if until():
                return True
            time.sleep(0.05)
        return False

    def hours(self, n, speed=HALF_HOUR):
        start = geo.game_minutes(self.host)
        ok = self.run_clock(speed, lambda: geo.game_minutes(self.host) >= start + 60 * n, 60)
        geo.slow_clock(self.host, self.client)
        assert ok, f"setup: the clock did not run {n} hours: {tops(*self.both())}"
        for gc in self.both():  # a UFO can be seen in the last tick, and its window would cover the globe's buttons
            geo.drain_popups(gc)

    # ---- the comparison ----
    def compare(self, step, wanted=None):
        """wanted: what the host must hold for the step to prove anything, as (description, holds)."""
        t0, diff = time.time(), None
        while True:
            diff = differences(self.host, self.client)
            if not diff or time.time() - t0 > EQUAL_S:
                break
            time.sleep(0.05)
        host = flat(scores(self.host))
        held = {k: v for k, v in host.items() if any(v if isinstance(v, list) else [v])}
        print(f"EVIDENCE {self.mode} {step}: {json.dumps({'host': held, 's': round(time.time() - t0, 2)})}", flush=True)
        fails = []
        if wanted and not wanted[1](host):
            fails.append(f"setup: {wanted[0]}")
        if diff:
            fails.append(f"{len(diff)} values differ: {json.dumps(diff)}")
        if self.drops:
            fails.append(f"values went down within a month: {self.drops[:6]}")
            self.drops = []
        self.verdict(step, fails)

    def verdict(self, step, fails):
        print(f"{'FAIL' if fails else 'PASS'} {self.mode} {step}" + (": " + " | ".join(fails) if fails else ""),
              flush=True)
        if fails:
            self.failed.append(step)

    # ---- the steps ----
    def spawn_ufos(self, step):
        for i, state in enumerate(("flying", "landed")):
            self.host.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                          "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": state,
                          "speed": 1, "hours": 24 * 40, "lon": OVER[0] + 0.01 * i, "lat": OVER[1]})
        self.hours(3)
        self.compare(step, ("the UFOs gave the aliens points in the USA and in North America",
                            lambda h: h["STR_USA alien"][-1] > 0 and h["STR_NORTH_AMERICA alien"][-1] > 0))

    def production(self):
        before = flat(scores(self.host))["research"][-1]
        xcom = self.client if self.mode == "pvp_host" else self.host
        r = xcom.ok({"cmd": "shared_cmd", "jcmd": "man_start", "baseId": 0,
                     "payload": {"item": ITEM, "engineers": 5, "qty": 1, "infinite": False, "sell": False,
                                 "fallback": False}})
        self.hours(3)
        self.compare("production", (f"the production gave points ({r})", lambda h: h["research"][-1] >= before + 15))

    def event(self, step, name, owner, holds):
        self.host.ok({"cmd": "spawn_event", "name": name, "owner": owner})
        shown = []

        def fired():
            shown.extend(t for t in tops(*self.both()) if t == EVENT)
            return holds(flat(scores(self.host)))
        ok = self.run_clock(HALF_HOUR, fired, 30)
        self.hours(1)
        self.compare(step, (f"{name} fired on the host ({ok})", holds))

    def to_report(self):
        self.host.ok({"cmd": "set_geo_day", "day": 31 if self.last_month() in (1, 3, 5) else 28, "hour": 20})
        ok = self.run_clock(HOUR, lambda: tops(*self.both()) == [REPORT, REPORT], 60, keep=(REPORT,))
        assert ok, f"setup: both reports did not open: {tops(*self.both())}"

    def last_month(self):
        return self.host.ok({"cmd": "month_scores"})["month"]

    def report(self, step):
        self.to_report()
        self.compare(step, ("the UFOs gave points in the new month",
                            lambda h: h["STR_NORTH_AMERICA alien"][-1] > 0))
        if self.mode == "separate":
            rows = [next((w["text"] for w in gc.ok({"cmd": "list_widgets"})["widgets"]
                          if "RATING" in str(w.get("text", "")).upper()), None) for gc in self.both()]
            print(f"EVIDENCE {self.mode} {step} rating lines (host, second player): {rows}", flush=True)
        geo.slow_clock(self.host, self.client)
        for gc in self.both():
            geo.drain_popups(gc)
        geo.wait_both_ready(self.host, self.client)

    def screen(self):
        gc = self.client
        if self.mode == "pvp_client":
            pvp_fixture.open_graphs(gc)
            gc.ok({"cmd": "inject_input", "kind": "key", "key": 27})
        else:
            assert session.click_widget_ready(gc, "BASES").get("ok"), "setup: no BASES button"
            gc.wait_for("the base screen", lambda: "BasescapeState" in geo.top_state(gc) or None, timeout=10)
            time.sleep(0.5)
            assert session.click_widget_ready(gc, "GEOSCAPE").get("ok"), "setup: no GEOSCAPE button"
        gc.wait_for("the globe", lambda: geo.on_geoscape(gc) or None, timeout=10)
        self.compare("screen")
        self.hours(2)
        self.compare("screen_later")

    def rejoin(self):
        self.client.kill()
        self.host.wait_for("the host waits for the second player", lambda: (
            lambda d: (d.get("present") and d.get("code") == 62) or None)(self.host.ok({"cmd": "coop_dialog_info"})),
            timeout=60, interval=0.2)
        c = GameClient("client", None, make_user_dir(f"{self.tag}_client2", mods=[self.mod], options=OPTIONS))
        c.spawn()
        c.connect()
        c.wait_for("main menu", lambda: session.has_state(c, "MainMenuState"), timeout=120)
        self.client, self.last = c, None
        self.dirs.append(c.user_dir)
        session.keep_waiting(self.host)
        c.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": self.port, "player": "ClientPlayer"})

        def held():
            for gc in self.both():
                if session.has_state(gc, "Profile"):
                    gc.cmd({"cmd": "profile_ok", "top": True})
            return (session.has_state(c, "CoopState") and not session.has_state(self.host, "Profile")
                    and self.host.ok({"cmd": "get_coop"}).get("resumeAck")) or None
        c.wait_for("the new game holds the world", held, timeout=60, interval=0.2)
        session.press_back_when_shown(self.host, "host RESUME", codes=(60, 62))
        geo.wait_both_ready(self.host, self.client)
        geo.slow_clock(self.host, self.client)
        self.compare("rejoin")
        self.hours(3)
        self.compare("rejoin_later")

    def no_desync(self):
        asked = {gc.name: gc.ok({"cmd": "shared_resync_stats"})["requests"] for gc in self.both()}
        reports = [f for d in self.dirs for f in glob.glob(os.path.join(d, "desync-reports", "*.zip"))]
        self.verdict("no_desync", [f"resync requests {asked}, reports {len(reports)}"]
                     if any(asked.values()) or reports else [])

    def repair(self):
        self.client.ok({"cmd": "add_research_score", "points": 7})
        assert differences(self.host, self.client), "setup: the second player's points did not change"
        end = time.time() + 20
        while differences(self.host, self.client) and time.time() < end:
            for gc in self.both():
                geo.drain_popups(gc)
            time.sleep(0.1)
        asked = self.client.ok({"cmd": "shared_resync_stats"})["requests"]
        self.verdict("repair", [] if asked == 1 and not differences(self.host, self.client)
                     else [f"requests {asked}, want 1; differences {differences(self.host, self.client)}"])

    def play(self):
        self.compare("start")
        self.spawn_ufos("ufos")
        self.production()
        research = flat(scores(self.host))["research"][-1]
        region = flat(scores(self.host))["STR_NORTH_AMERICA xcom"][-1]
        self.event("event_world", WORLD_EVENT, "", lambda h: h["research"][-1] >= research + 40)
        self.event("event_region", REGION_EVENT, "", lambda h: h["STR_NORTH_AMERICA xcom"][-1] >= region + 77)
        if self.mode == "separate":
            self.event("own_event", WORLD_EVENT, "ClientPlayer",
                       lambda h: h.get("faction of ClientPlayer", [0])[-1] == 40)
        self.report("report")
        self.hours(3)
        self.compare("after")
        self.screen()
        self.rejoin()
        self.report("next_month")
        self.hours(3)
        self.compare("next_month_after")
        self.no_desync()
        if self.mode == "shared":
            self.repair()


def main(wanted):
    assert all(mode in PORTS for mode in wanted), f"unknown mode in {wanted}, known: {list(PORTS)}"
    failed = []
    for mode in wanted:
        t0, run = time.time(), Run(mode)
        try:
            run.boot()
            run.play()
        except (AssertionError, TimeoutError, RuntimeError) as e:
            run.verdict("played to the end", [f"{type(e).__name__}: {str(e)[:900]}"])
        finally:
            if hasattr(run, "host"):
                shutdown_clients(run.host, run.client)
        print(f"{mode}: {round(time.time() - t0, 1)} s, failed steps {run.failed}", flush=True)
        failed += [f"{mode} {step}" for step in run.failed]
    if failed:
        print("FAIL: " + ", ".join(failed))
        return 1
    print("PASS: the running month's score points are the same on both machines")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(PORTS)))
