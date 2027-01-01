"""PvP campaign on the host's one world: what X-COM gets outside a lab, the items of a random production, and the hours of
its transfers reach the other machine at once, whoever plays X-COM.

Only the host runs these, so it must send each result. Rows, in gm2 (host = X-COM) and gm3 (client = X-COM), one campaign
per layout with the mods Coop_ResearchGrant_Test, Coop_GeoEvent_Test and Coop_ProdFx_Test on both machines:
  despawn            a terror site despawns untouched: a topic, its free topic, a counter and score.
  event              a Geoscape event gives a topic and one of its two free topics, both of which run in X-COM's lab: the
                     project of the topic that X-COM got ends.
  random_production  one unit of a production with random output is made at X-COM's base.
  arc                the first month roll starts a story arc: its topic and its Ufopaedia article, which needs the topic. The
                     X-COM player's machine opens the article, the alien player's machine opens none.
  transfers          the X-COM player hires a soldier and buys clips. COUNT_H hours or more later both are still on their way,
                     with the same hours left on both machines. The clock then runs until the clips are in the stores.
Within APPLY_S of the change on the host the other machine has the host's researched topics, their statuses, the research
diary, running projects, research scores and the counter (random_production and transfers: the stores and transfers of
X-COM's base).
Then QUIET_S with the clock running: still equal, equal world checksums, no resync request and no desync report on either
machine. "setup:" marks a row whose staging did not take.

Run:  py -3 tools/coop_test/test_pvp_host_results.py [gm2] [gm3] [a row's name]
Exit 0 = pass; 2 = failure.
"""

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = {2: "the alien player's game reads the research of the first X-COM player, here a silent one"}

PORTS, KEY = (49820, 49821), "48552"
BASE = "XcomBase"
# Coop_ProdFx_Test also holds back the first UFOs, whose windows would stop the clock.
MODS = tuple(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", m)
             for m in ("Coop_ResearchGrant_Test", "Coop_GeoEvent_Test", "Coop_ProdFx_Test"))
# A desync report is still written, but its window does not stay open over the geoscape (2 = never send).
OPTIONS = {"coopAutoReport": 2, "autosave": False}
DESPAWN, FREE, COUNTER = "STR_GRANTTEST_DESPAWN", "STR_GRANTTEST_FREE", "STR_GRANTTEST_DESPAWN_CNT"
EVENT, EVENT_TOPIC, EVENT_FREE = "STR_GEOEV_EV_RESEARCH", "STR_GEOEV_RES_A", ("STR_GEOEV_RES_B", "STR_GEOEV_RES_C")
ARC = "STR_GRANTTEST_ARC"
TOPICS = [DESPAWN, FREE, EVENT_TOPIC, *EVENT_FREE, ARC]
RANDOM, RANDOM_TIME = "STR_PRODFX_RANDOM", 10
OUTPUTS = ("STR_SMALL_ROCKET", "STR_LARGE_ROCKET")
SOLDIER, CLIP, CLIPS = "STR_SOLDIER", "STR_RIFLE_CLIP", 4   # 72 and 24 hours on their way
COUNT_H = 3
ROWS = ("despawn", "event", "random_production", "arc", "transfers")
SEEN = 1            # a topic's status up to here is each player's own "new" mark in the lab; above it the topic is closed
RESULT_S = 60       # the host has the result
ORDER_S = 15        # an order of the X-COM player is on both machines
APPLY_S = 2.0       # below the 3 s a checksum mismatch must last, so a repair cannot pass as the host's own message
QUIET_S = 5.0       # above those 3 s
GEO = "GeoscapeState"


def top(gc):
    return (session.states_stripped(gc) or [""])[-1]


def x_base(gc):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == BASE)


def research_view(gc):
    """X-COM's research on one machine."""
    state = gc.ok({"cmd": "geo_state"})
    probe = gc.ok({"cmd": "geo_event_probe", "names": TOPICS, "items": [], "tail": 0})
    grants = gc.ok({"cmd": "research_probe", "names": [], "tail": 50})
    return {"researched": sorted(state["discoveredResearch"]),
            "closed": {k: v["status"] for k, v in probe["research"].items() if v["status"] > SEEN},
            "popped": sorted(k for k, v in probe["research"].items() if v["popped"]),
            "diary": grants["diary"],
            "projects": sorted([b["name"], r["name"], r["assigned"], r["cost"]] for b in state["bases"] for r in b["research"]),
            "scores": probe["researchScores"], "counter": grants["ids"].get(COUNTER)}


def stock_view(gc):
    """What X-COM's base holds and what is on its way there."""
    b = x_base(gc)
    return {"stores": {k: v for k, v in b["items"].items() if v},
            "transfers": sorted([t["type"], t["rule"], t["qty"], t["hours"]] for t in b["transfers"])}


def differences(host, other):
    return {k: [host[k], other[k]] for k in host if host[k] != other[k]}


def reports(gc):
    return len(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))


def checksum(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def wait_until(pred, timeout, interval=0.05):
    end = time.time() + timeout
    while not pred():
        if time.time() > end:
            return False
        time.sleep(interval)
    return True


class Campaign:
    def __init__(self, tag, host, client):
        self.tag, self.host, self.client = tag, host, client
        self.xcom, self.alien = (host, client) if tag == "gm2" else (client, host)
        self.articles = set()       # the articles closed on the X-COM player's screen

    def run_clock(self, speed):
        """Both clocks at a speed, windows closed as they come."""
        for gc in (self.host, self.client):
            now = top(gc)
            if "CoopState" in now:
                gc.cmd({"cmd": "coop_dialog_back"})
            elif now != GEO:
                # The reply names what it closed: a window can open after the read above.
                closed = gc.cmd({"cmd": "dismiss_popup"})
                if gc is self.xcom and closed.get("article"):
                    self.articles.add(closed["article"])
            gc.cmd({"cmd": "geo_set_speed", "idx": speed})

    def run_to(self, what, pred, speed):
        """Runs the clock until the host has the row's result."""
        def step():
            if pred():
                return True
            self.run_clock(speed)
            return False
        assert wait_until(step, RESULT_S), f"setup: the host never had {what} in {RESULT_S} s"

    def order(self, what, cmd, pred):
        """An order the X-COM player gives, until both machines hold it."""
        self.xcom.ok(cmd)
        assert wait_until(lambda: all(pred(gc) for gc in (self.host, self.client)), ORDER_S, 0.1), \
            f"setup: {what} is not on both machines after {ORDER_S} s"


def stage_despawn(x, ev):
    b = x_base(x.host)
    x.host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
               "lon": b["lon"] + 0.40, "lat": b["lat"] + 0.10, "race": "STR_SECTOID", "hours": 1})
    x.run_to("the despawned site's topic", lambda: x.host.ok({"cmd": "is_researched", "topic": DESPAWN})["researched"], 3)
    got = ev["host"] = x.host.ok({"cmd": "research_probe", "names": [DESPAWN, FREE], "tail": 2})
    assert all(got["researched"].values()) and got["ids"].get(COUNTER) == 2, f"setup: the despawn's result on the host is {got}"


def stage_event(x, ev):
    for topic in EVENT_FREE:
        x.order(f"the project {topic}", {"cmd": "research_start", "topic": topic, "scientists": 0, "base": BASE},
                lambda gc, topic=topic: any(r["name"] == topic for r in x_base(gc)["research"]))
    x.host.ok({"cmd": "spawn_event", "name": EVENT})
    x.run_to("the event's topic", lambda: x.host.ok({"cmd": "is_researched", "topic": EVENT_TOPIC})["researched"], 3)
    got = x.host.ok({"cmd": "research_probe", "names": list(EVENT_FREE), "tail": 0})["researched"]
    left = [r["name"] for r in x_base(x.host)["research"]]
    ev["free topics and projects left on the host"] = [got, left]
    assert sorted(got.values()) == [False, True] and left == [t for t in EVENT_FREE if not got[t]], \
        f"setup: the event's free topic and the projects left on the host are {got} {left}"


def stage_random_production(x, ev):
    x.order(f"the production {RANDOM}", {"cmd": "manufacture_start", "item": RANDOM, "engineers": 1, "qty": 1, "base": BASE},
            lambda gc: any(p["item"] == RANDOM for p in x_base(gc)["productions"]))
    before = {k: x_base(x.host)["items"].get(k, 0) for k in OUTPUTS}
    x.host.ok({"cmd": "set_production_progress", "item": RANDOM, "timeSpent": RANDOM_TIME - 1, "base": BASE})
    def made():
        now = x_base(x.host)["items"]
        return {k: now.get(k, 0) - before[k] for k in OUTPUTS if now.get(k, 0) != before[k]}
    x.run_to("the random unit", made, 2)
    ev["made on the host"] = made()


def stage_arc(x, ev):
    x.host.ok({"cmd": "set_geo_day", "day": 31, "hour": 22})
    x.run_to("the arc's topic", lambda: x.host.ok({"cmd": "is_researched", "topic": ARC})["researched"], 5)


def stage_transfers(x, ev):
    left = lambda gc: {t["rule"]: t["hours"] for t in x_base(gc)["transfers"]}
    stock = x_base(x.host)["items"].get(CLIP, 0)
    x.order("the hired soldier", {"cmd": "buy", "item": SOLDIER, "count": 1, "kind": "soldier", "base": BASE},
            lambda gc: SOLDIER in left(gc))
    x.order("the clips", {"cmd": "buy", "item": CLIP, "count": CLIPS, "base": BASE}, lambda gc: CLIP in left(gc))
    ordered = left(x.host)
    x.run_to(f"{COUNT_H} hours less for the clips", lambda: left(x.host).get(CLIP, 0) <= ordered[CLIP] - COUNT_H, 3)
    x.run_clock(0)
    t0 = time.time()
    same = wait_until(lambda: not differences(stock_view(x.host), stock_view(x.client)), APPLY_S)
    later = left(x.host)
    ev["hours left"] = {"when ordered": ordered, "later": later, "client equal": [same, round(time.time() - t0, 2)]}
    assert {SOLDIER, CLIP} <= set(later), f"setup: want both still on their way, the host has {later}"
    assert same, (f"on their way since {ordered}, the client differs from the host [host, client] "
                  f"{json.dumps(differences(stock_view(x.host), stock_view(x.client)))}")
    x.run_to("the clips in the stores", lambda: CLIP not in left(x.host), 4)
    x.run_clock(0)
    got = x_base(x.host)["items"].get(CLIP, 0)
    ev["clips in the host's stores"] = [stock, got]
    assert got == stock + CLIPS, f"setup: the host's stores hold {got} clips, want {stock} + {CLIPS}"


STAGES = {"despawn": (stage_despawn, research_view), "event": (stage_event, research_view),
          "random_production": (stage_random_production, stock_view), "arc": (stage_arc, research_view),
          "transfers": (stage_transfers, stock_view)}


def run_row(x, row):
    """One row. True when it holds."""
    stage, view = STAGES[row]
    name, ev, bad = f"{x.tag} {row}", {}, []
    machines = (x.host, x.client)
    try:
        start = {gc.name: differences(view(x.host), view(gc)) for gc in machines}
        assert not start["client"], f"setup: the machines differ before the row [host, client]: {start['client']}"
        for gc in machines:
            gc.ok({"cmd": "shared_reset_resync_stats"})
        had = {gc.name: reports(gc) for gc in machines}
        cursors = {gc.name: geo._log_cursor(gc) for gc in machines}
        stage(x, ev)
        t0 = time.time()
        same = wait_until(lambda: not differences(view(x.host), view(x.client)), APPLY_S)
        ev["client equal"] = [same, round(time.time() - t0, 2)]
        if not same:
            bad.append(f"the client differs from the host [host, client] {json.dumps(differences(view(x.host), view(x.client)))}")
        end = time.time() + QUIET_S
        while time.time() < end:
            x.run_clock(0)
            time.sleep(0.1)
        resync = {gc.name: gc.ok({"cmd": "shared_resync_stats"})["requests"] for gc in machines}
        new = {gc.name: reports(gc) - had[gc.name] for gc in machines}
        ev["resync requests"], ev["desync reports"] = resync, new
        if any(resync.values()) or any(new.values()):
            bad.append(f"desync: resync requests {resync}, reports {new} (want none)")
        late = differences(view(x.host), view(x.client))
        if same and late:
            bad.append(f"the client differs after {QUIET_S} s [host, client] {json.dumps(late)}")
        sums = differences(*(checksum(gc) for gc in machines))
        if sums:
            bad.append(f"world checksum [host, client] {json.dumps(sums)}")
        if row == "arc":
            opened = {gc.name: [t for op, t, _ in geo._read_coop_ui(gc, cursors[gc.name])[0] if op == "push" and "Article" in t]
                      for gc in machines}
            ev["article screens"] = [opened, sorted(x.articles)]
            if not opened[x.xcom.name] or ARC not in x.articles:
                bad.append(f"the X-COM player's machine did not open the article {ARC}: {ev['article screens']}")
            if opened[x.alien.name]:
                bad.append(f"the alien player's machine opened {opened[x.alien.name]}")
    except (AssertionError, TimeoutError, RuntimeError) as e:
        bad.append(f"{type(e).__name__}: {e}")
    if any(gc.proc.poll() is not None for gc in machines):
        bad.append("a game process died")
    print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    print(f"FAIL {name}: " + " | ".join(bad) if bad else f"PASS {name}", flush=True)
    if bad:
        # A repair replaces the client's world: the next row starts after it.
        wait_until(lambda: not x.client.ok({"cmd": "shared_resync_stats"})["pending"], 30, 0.25)
        geo.settle(x.host, x.client)
    return not bad


def run_layout(tag, rows, failed):
    dirs = [make_user_dir(f"pvp_host_results_{tag}_{side}", mods=MODS, options=OPTIONS) for side in ("host", "client")]
    host, client = (GameClient(side, port, d) for side, port, d in zip(("host", "client"), PORTS, dirs))
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        PF.start_pvp_campaign(host, client, KEY, alien_player="client" if tag == "gm2" else "host")
        geo.slow_clock(host, client)
        x = Campaign(tag, host, client)
        failed += [f"{tag} {row}" for row in rows if not run_row(x, row)]
    except (AssertionError, TimeoutError, RuntimeError) as e:
        print(f"FAIL {tag}: {type(e).__name__}: {e}", flush=True)
        failed.append(tag)
    finally:
        shutdown_clients(host, client)


def main():
    args = sys.argv[1:]
    assert set(args) <= {"gm2", "gm3", *ROWS}, f"unknown name in {args}, known: gm2 gm3 {' '.join(ROWS)}"
    rows = [r for r in ROWS if r in args] or list(ROWS)
    failed = []
    for tag in [t for t in ("gm2", "gm3") if t in args] or ["gm2", "gm3"]:
        t0 = time.time()
        run_layout(tag, rows, failed)
        print(f"  ({tag}: {time.time() - t0:.1f} s)", flush=True)
    print(f"\ntest_pvp_host_results: {'FAIL ' + ', '.join(failed) if failed else 'PASS'}", flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
