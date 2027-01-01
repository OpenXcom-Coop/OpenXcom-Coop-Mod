"""The month's scripts in a Separate campaign with private research run once, as in a solo game, and look at every player.

A script counts when all its conditions hold for at least one player. That player owns the event, or the mission that asks
for its faction. When several players fulfil it, it still runs once and one of them is the owner. Nobody waits for a month
of their own. Story topics add no mission, so every player who fulfils their conditions gets them. Test mod
Coop_MonthScripts_Test: scripts that ask for a topic (month 1) or for a difficulty (month 2, the two factions).

Boot "solo" (one game, knows all three topics): what a solo game rolls in month 1, to compare the numbers with.
Boot "month" (Separate, two players, private research):
  one_outcome     both players know the topic: one event with one owner, one mission.
  every_player    a topic that only one of them knows: the event is that player's, in the same month for both players, and
                  the mission starts.
  story_topics    the story topic goes to each player who fulfils its conditions, on both machines.
  solo_number     as many events and alien missions as in the solo game.
  factions        two difficulties: in one month the events and missions of both factions, each owned by its player, and
                  what both factions fulfil once, a mission for everybody.
Rule "model" (no session, three players):
  first_asked     each player is asked first equally often; the players of a finished faction are not asked; an unfinished
                  faction that waits for its finale is asked first.
  one_faction     two players of one faction share its run limits, one-time events and missions, the third player does not.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_month_scripts.py [month] [model]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import separate_campaign_fixture  # noqa: E402
from harness import GameClient, LAND_LAT, LAND_LON, make_user_dir  # noqa: E402

SILENT_SKIP = "a script runs for one of the players who fulfil it, and that can be a silent one"

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_MonthScripts_Test")
PORTS = (49898, 49899, 47898)
PRE = "STR_MONTHSCR_"
KNOWN = {"BOTH": ("HostPlayer", "ClientPlayer"), "HOST": ("HostPlayer",), "CLIENT": ("ClientPlayer",)}
APPLY_S = 3.0
RESULTS = {}


def row(name, checks, evidence):
    fails = [f"{what}: {got}" for what, ok, got in checks if not ok]
    print(f"EVIDENCE {name}: {json.dumps(evidence, default=str, sort_keys=True)}", flush=True)
    print(f"PASS {name}" if not fails else f"FAIL {name}: " + " | ".join(fails), flush=True)
    RESULTS[name] = not fails


def months(gc):
    return gc.ok({"cmd": "separate_faction_mission_state"})["monthsPassed"]


def events(gc):
    """The mod's scheduled events: (name without the prefix, owner)."""
    return sorted((e["name"][len(PRE + "EV_"):], e["owner"]) for e in gc.ok({"cmd": "geo_events"})["events"]
                  if e["name"].startswith(PRE))


def missions(gc):
    """Every alien mission since the start: (id, type, owner)."""
    return sorted((m["id"], m["type"], m["ownerPlayerName"])
                  for m in gc.ok({"cmd": "separate_faction_mission_state"})["alienMissions"])


def own(found):
    return sorted((kind[len(PRE):], owner) for _, kind, owner in found if kind.startswith(PRE))


def topics(gc, suffix):
    return sorted(p["name"] for p in gc.ok({"cmd": "separate_profile_state"})["players"]
                  if PRE + "ARC_" + suffix in (p.get("completedResearch") or []))


def roll_month(*games):
    """The clocks from the month's last evening to the next month. Returns right after the first game's month step."""
    first = games[0]
    now = first.ok({"cmd": "geo_state"})["time"]
    last = {2: 28, 4: 30, 6: 30, 9: 30, 11: 30}.get(now["month"], 31)
    old, end = months(first), time.time() + 90
    first.ok({"cmd": "set_geo_day", "day": last, "hour": 22})
    while months(first) == old:
        if time.time() > end:
            raise AssertionError(f"the month did not end after {old}")
        for gc in games:
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        time.sleep(0.05)
    for gc in games:
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})


def solo_month():
    """(events, new alien missions) of month 1 in a game of one player who knows all three topics."""
    gc = GameClient("solo", 1, make_user_dir("monthscr_solo", mods=(MOD,)))
    try:
        gc.spawn()
        gc.connect()
        gc.ok({"cmd": "open_new_game", "mode": "solo"})
        gc.wait_for("difficulty", lambda: session.has_state(gc, "NewGameState"))
        gc.ok({"cmd": "newgame_ok"})
        gc.wait_for("base placement", lambda: session.has_state(gc, "BuildNewBaseState"), timeout=60)
        gc.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "SoloBase"})
        gc.wait_for("the globe", lambda: (geo.drain_popups(gc) or True) and geo.on_geoscape(gc) or None, timeout=30,
                    interval=0.3)
        for suffix in KNOWN:
            gc.ok({"cmd": "discover_research", "topic": PRE + "TOPIC_" + suffix})
        before = missions(gc)
        roll_month(gc)
        return [name for name, _ in events(gc)], [m for m in missions(gc) if m not in before]
    finally:
        gc.shutdown()


def month_rows():
    solo_events, solo_missions = solo_month()
    js = separate_campaign_fixture.bring_up("monthscr", PORTS, mods=[MOD], host_options={"EnableResearchSync": False},
                                            client_options={"EnableResearchSync": False})
    host, client = js.host, js.client
    try:
        geo.settle(host, client)
        for gc in (host, client):
            assert gc.ok({"cmd": "separate_profile_state"})["researchSharingEnabled"] is False, "setup: private research"
            for suffix, players in KNOWN.items():
                for player in players:
                    gc.ok({"cmd": "separate_profile_set", "player": player, "research": PRE + "TOPIC_" + suffix})
        before = missions(host)
        roll_month(host, client)
        ev, new = events(host), [m for m in missions(host) if m not in before]
        mine = own(new)
        arcs = {s: topics(host, s) for s in KNOWN}
        end = time.time() + APPLY_S
        while {s: topics(client, s) for s in KNOWN} != arcs and time.time() < end:
            time.sleep(0.05)
        proof = {"events": ev, "missions": new, "topics": arcs, "client": {s: topics(client, s) for s in KNOWN},
                 "solo": {"events": solo_events, "missions": solo_missions}}
        both = [e for e in ev if e[0] == "BOTH"]
        row("one_outcome", [("one event", len(both) == 1, both),
                            ("one of the players owns it", both and both[0][1] in KNOWN["BOTH"], both),
                            ("one mission for everybody", mine.count(("BOTH", "")) == 1, mine)], proof)
        row("every_player", [("the second player's event", ("CLIENT", "ClientPlayer") in ev, ev),
                             ("the host's event", ("HOST", "HostPlayer") in ev, ev),
                             ("both missions", [k for k, _ in mine].count("CLIENT") == [k for k, _ in mine].count("HOST")
                              == 1, mine)], {"events": ev, "missions": mine})
        row("story_topics", [("who has each topic", arcs == {s: sorted(p) for s, p in KNOWN.items()}, arcs),
                             ("the second player's copy", proof["client"] == arcs, proof["client"])],
            {"host": arcs, "client": proof["client"]})
        row("solo_number", [("events", sorted(n for n, _ in ev) == sorted(solo_events), (ev, solo_events)),
                            ("alien missions", len(new) == len(solo_missions), (len(new), len(solo_missions)))],
            {"events": len(ev), "missions": len(new), "solo": [len(solo_events), len(solo_missions)]})

        geo.settle(host, client)
        client.wait_for("the second player's new month", lambda: (geo.drain_popups(client) or True)
                        and months(client) == months(host) or None, timeout=45, interval=0.2)
        geo.settle(host, client)
        for gc in (host, client):
            for player, faction in (("HostPlayer", "difficulty:0"), ("ClientPlayer", "difficulty:3")):
                gc.ok({"cmd": "separate_profile_set", "player": player, "faction": faction})
        before, old = missions(host), events(host)
        roll_month(host, client)
        ev, mine = [e for e in events(host) if e not in old], own([m for m in missions(host) if m not in before])
        want = [("EASY", "HostPlayer"), ("HARD", "ClientPlayer"), ("ONCE_HARD", "ClientPlayer")]
        common = [e for e in ev if e[0] == "ALL"]
        row("factions", [("each faction's events", [e for e in ev if e[0] != "ALL"] == want, ev),
                         ("one common event with one owner", len(common) == 1 and common[0][1] in KNOWN["BOTH"], common),
                         ("missions", mine == sorted(want + [("ALL", "")]), mine)], {"events": ev, "missions": mine})
    finally:
        js.shutdown()


def model_rows():
    gc = GameClient("model", 1, make_user_dir("monthscr_model"))
    try:
        gc.spawn()
        gc.connect()

        def model(factions, **more):
            return gc.ok(dict({"cmd": "month_players_model", "factions": factions}, **more))
        same = model(["", "", ""], months=4)["asked"]
        mixed = model(["A", "B", "B"], months=3)["asked"]
        done = model(["A", "B", "B"], months=3, finished=[1])["asked"]
        over = model(["A", "B", "B"], months=1, finished=[0, 1])["asked"]
        waiting = model(["A", "B", "C"], months=2, finished=[0], waiting=True)["asked"]
        turns = [["P1", "P2", "P3"], ["P2", "P3", "P1"], ["P3", "P1", "P2"], ["P1", "P2", "P3"]]
        row("first_asked", [("one faction", same == turns, same), ("two factions", mixed == turns[:3], mixed),
                            ("faction B has won", done == [["P1"]] * 3, done), ("all have won", over == [[]], over),
                            ("two factions wait for their finale", waiting == [["P2", "P3"], ["P2", "P3"]], waiting)],
            {"same": same, "mixed": mixed, "done": done, "over": over, "waiting": waiting})
        history = model(["A", "B", "B"], months=0, actor=1)["history"]
        row("one_faction", [("P1 of faction A", history["P1"] == {"runs": 0, "event": False, "othersMarkers": 1,
                                                                 "mission": False}, history["P1"]),
                            ("P2 who did it and P3 of the same faction", history["P2"] == history["P3"] == {
                                "runs": 1, "event": True, "othersMarkers": 0, "mission": True}, history)], history)
    finally:
        gc.shutdown()


def main():
    chosen = sys.argv[1:] or ["month", "model"]
    if "month" in chosen:
        month_rows()
    if "model" in chosen:
        model_rows()
    bad = [name for name, ok in RESULTS.items() if not ok]
    print("test_month_scripts:", "PASS" if not bad else f"FAIL {bad}", flush=True)
    sys.exit(2 if bad else 0)


if __name__ == "__main__":
    main()
