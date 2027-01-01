"""test_clock_rule_table.py: how fast the globe's clock runs with two players, as one table.

The host runs the clock. In one tick (80 ms) it runs a number of 5-second steps, and that number depends on the speed
button of both players and on what the host knows about the other one: how old its last heartbeat is, whether that one said
that the player left the globe ("away") or has a window open ("hold"), and which screen the player opened.

SAME and OTHER are the table. For every kind of campaign and every state of the other player:
  SAME   both chose the same speed         "speed" = the steps of the slower one of the two speeds, "5s" = one step,
                                           "stop" = none
  OTHER  they chose different speeds       the same words
FRESH is the plain case written out: both on the globe, all 36 pairs of speeds.

Every cell of the table is checked with all 36 pairs of speeds, by the test command clock_rule. It sets the state, asks
GeoscapeState::timeAdvance how many steps it would run, and puts everything back: no step runs, so nothing is timed here.
The last row lets the real clock run and compares it with the table.

Campaigns:
  shared     Shared
  separate   Separate
  pvp_xcom   PvP on one world, the host plays the aliens: the other player plays X-COM
  pvp_alien  PvP on one world, the host plays X-COM: the other player plays the aliens
Rows:
  <campaign>-host      the table on the host
  <campaign>-client    the client's own clock never runs a step, whatever the state is
  <campaign>-hostonly  the option that lets the host alone choose the speed: the client's button follows the host's, the
                       host's own rule stays the same
  shared-live          both at 1 Min: ticks of 12 steps. Host 1 Min, client 5 Mins: ticks of 12 steps too
ONE run, every row runs after a failure. Exit 0 iff every row passes, else 2.
Run: python tools/coop_test/test_clock_rule_table.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import shared_fixture  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

SILENT_SKIP = {2: "sets the state of the second player itself, and the second player is a silent one here"}

NAMES = ("5 Secs", "1 Min", "5 Mins", "30 Mins", "1 Hour", "1 Day")
STEPS = (1, 12, 60, 360, 720, 17280)    # 5-second steps of one tick at each speed

# both players on the globe: FRESH[host's speed][client's speed]
FRESH = (
    (1,  1,  1,   1,   1,     1),
    (1, 12, 12,  12,  12,    12),
    (1, 12, 60,  60,  60,    60),
    (1, 12, 60, 360, 360,   360),
    (1, 12, 60, 360, 720,   720),
    (1, 12, 60, 360, 720, 17280),
)

# what the host knows about the other player. The limits of the rule are 300 ms (late) and 1000 ms (silent).
STATES = {
    "globe":       {},
    "globe_250ms": {"ageMs": 250},
    "late":        {"ageMs": 350},
    "late_950ms":  {"ageMs": 950},
    "silent":      {"ageMs": 1100},
    "away":        {"away": True},
    "away_silent": {"away": True, "ageMs": 1100},
    "window":      {"hold": True},
    "away_window": {"away": True, "hold": True},
    "dogfight":    {"screen": 0},
    "bases":       {"screen": 1},
    "bases_away":  {"screen": 1, "away": True},
    "funding":     {"screen": 5},
}
CAMPAIGNS = ("shared", "separate", "pvp_xcom", "pvp_alien")
#                shared            separate          pvp_xcom          pvp_alien
#                same     other    same     other    same     other    same     other
TABLE = {
    "globe":       ("speed", "speed", "speed", "speed", "speed", "speed", "speed", "speed"),
    "globe_250ms": ("speed", "speed", "speed", "speed", "speed", "speed", "speed", "speed"),
    "late":        ("5s",    "5s",   "5s",    "5s",   "5s",    "5s",   "5s",    "5s"),
    "late_950ms":  ("5s",    "5s",   "5s",    "5s",   "5s",    "5s",   "5s",    "5s"),
    "silent":      ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "away":        ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "away_silent": ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "window":      ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "away_window": ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "dogfight":    ("speed", "speed", "stop", "stop", "stop",  "stop", "speed", "speed"),
    "bases":       ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "bases_away":  ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
    "funding":     ("stop",  "stop", "stop",  "stop", "stop",  "stop", "stop",  "stop"),
}
PAIRS = [(own, other) for own in range(6) for other in range(6)]
results = {}


def row(name, bad, evidence):
    results[name] = not bad
    print("EVIDENCE %s: %s" % (name, json.dumps(evidence)), flush=True)
    print("PASS %s" % name if not bad else "FAIL %s: %d wrong: %s" % (name, len(bad), "; ".join(bad[:12])), flush=True)


def ask(gc, state, host_only=False):
    """The answers of clock_rule for all 36 pairs of speeds, in the order of PAIRS."""
    replies = gc.cmd_together(*[{"cmd": "clock_rule", "speed": own, "partner": dict(STATES[state], speed=other),
                                 "hostOnly": host_only} for own, other in PAIRS])
    for r in replies:
        if not r.get("ok"):
            raise RuntimeError("clock_rule on %s: %s" % (gc.name, r))
    return replies


def want(campaign, state, own, other):
    i = CAMPAIGNS.index(campaign) * 2
    word = TABLE[state][i if own == other else i + 1]
    return {"speed": STEPS[min(own, other)], "5s": 1, "stop": 0}[word]


def check_campaign(campaign, host, client):
    for gc in (host, client):                       # a clock that hardly moves while the table is read
        gc.ok({"cmd": "geo_set_speed", "idx": 0})
    t0 = geo.game_minutes(host)
    bad, seen = [], {}
    for state in STATES:
        got = ask(host, state)
        seen[state] = [got[0]["steps"], got[7]["steps"], got[1]["steps"]]   # 5 Secs twice, 1 Min twice, a mixed pair
        for (own, other), r in zip(PAIRS, got):
            exp = want(campaign, state, own, other)
            if state == "globe" and exp != FRESH[own][other]:
                bad.append("the test's own tables differ for %s / %s" % (NAMES[own], NAMES[other]))
            if r["steps"] != exp or r["speed"] != own:
                bad.append("%s, host %s, client %s: %s steps, want %s (button %s)" % (
                    state, NAMES[own], NAMES[other], r["steps"], exp, r["speed"]))
    row(campaign + "-host", bad, {"5s+5s, 1m+1m, 5s+1m": seen, "minutesPassed": geo.game_minutes(host) - t0})

    bad = ["%s, client %s, host %s: %s steps" % (state, NAMES[own], NAMES[other], r["steps"])
           for state in STATES for (own, other), r in zip(PAIRS, ask(client, state)) if r["steps"] != 0]
    row(campaign + "-client", bad, {"states": len(STATES), "pairs": len(PAIRS)})

    bad = []
    for (own, other), r in zip(PAIRS, ask(client, "globe", host_only=True)):
        if r["steps"] != 0 or r["speed"] != other:
            bad.append("client %s, host %s: %s steps, button %s" % (NAMES[own], NAMES[other], r["steps"], r["speed"]))
    for (own, other), r in zip(PAIRS, ask(host, "globe", host_only=True)):
        if r["steps"] != FRESH[own][other] or r["speed"] != own:
            bad.append("host %s, client %s: %s steps, button %s" % (NAMES[own], NAMES[other], r["steps"], r["speed"]))
    row(campaign + "-hostonly", bad, {"pairs": len(PAIRS)})


def ticks(host, client, own, other, seconds):
    """What the host's step counter gains from one change to the next while the real clock runs."""
    host.ok({"cmd": "geo_set_speed", "idx": own})
    client.ok({"cmd": "geo_set_speed", "idx": other})
    host.wait_for("the client's button on the host", lambda: host.cmd({"cmd": "geo_clock"}).get("peerSpeed") == (
        "_btn5Secs", "_btn1Min", "_btn5Mins")[other] or None, timeout=10)
    gains, last, end = [], host.ok({"cmd": "geo_clock"})["stepped"], time.monotonic() + seconds
    while time.monotonic() < end:
        now = host.ok({"cmd": "geo_clock"})["stepped"]
        if now != last:
            gains.append(now - last)
            last = now
        time.sleep(0.002)
    return gains[1:]                                # the first one may still belong to the speeds before


def check_live(host, client):
    same = ticks(host, client, 1, 1, 3.0)
    mixed = ticks(host, client, 1, 2, 3.0)
    bad = []
    if len(same) < 8 or same.count(STEPS[1]) < len(same) * 0.5:
        bad.append("both at 1 Min: most ticks run 12 steps, seen %s" % same)
    if len(mixed) < 8 or mixed.count(STEPS[1]) < len(mixed) * 0.5:
        bad.append("host 1 Min, client 5 Mins: most ticks run 12 steps, seen %s" % mixed)
    row("shared-live", bad, {"same": same, "mixed": mixed})


def run_shared():
    with shared_fixture.bring_up("clocktab_s", (49870, 49871, 47870)) as s:
        check_campaign("shared", s.host, s.client)
        check_live(s.host, s.client)


def run_separate():
    with separate_campaign_fixture.bring_up("clocktab_p", (49872, 49873, 47872)) as s:
        check_campaign("separate", s.host, s.client)


def run_pvp(campaign, alien_player, port):
    host = GameClient("host", 49874, make_user_dir(campaign + "_host"))
    client = GameClient("client", 49875, make_user_dir(campaign + "_client"))
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        pvp_fixture.start_pvp_campaign(host, client, port, alien_player)
        geo.wait_both_ready(host, client)
        check_campaign(campaign, host, client)
    finally:
        shutdown_clients(host, client)


def main():
    t0 = time.time()
    for name, fn in (("shared", run_shared), ("separate", run_separate),
                     ("pvp_xcom", lambda: run_pvp("pvp_xcom", "host", "47874")),
                     ("pvp_alien", lambda: run_pvp("pvp_alien", "client", "47876"))):
        try:
            fn()
        except Exception as e:      # noqa: BLE001 - the other campaigns still run
            row(name + "-error", ["%s: %s" % (type(e).__name__, str(e)[:600])], {})
    failed = [k for k, ok in results.items() if not ok]
    print("\ntest_clock_rule_table: %d/%d rows passed (fail=%s) in %.1f s" % (
        len(results) - len(failed), len(results), failed, time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
