"""Results that the host works out alone on the geoscape reach the second player's copy of the world.

Only the host simulates. Each row lets the host change the world and compares both machines within APPLY_S, below the 3 s
a checksum mismatch must last, so that a world repair can never pass as the result. Test mod Coop_HostResults_Test.

Boot "separate" (one world, HostPlayer on difficulty 1, ClientPlayer on difficulty 4, private research):
  arc_owner       a monthly story arc grants a topic to each player, on both machines.
  arc_other       the next month's arc grants it to the one player who lacks it.
  run_limit       a mission script with "maxRuns: 1" that both difficulties share runs once in two months.
  run_counter     a script that waits for one earlier run of that mission starts.
  marker_counter  a script that waits for a terror site on the globe starts.
  event_once      a "one time" event that a despawned mission site already sent is not sent again by the month.
  arc_same        both players on one difficulty: one month gives each player the topic.
  arc_shared      shared research: one month gives the topic to both machines' common list.
  base_changed    an alien base is upgraded and changes its race at the month's end.
  base_destroyed  a researched topic destroys the alien base while a craft of the second player flies to it.
  missiles        a UFO's missiles flatten the second player's base, which the host never looked at.
Boot "shared":
  missiles        the same for the one common base.
  lost_craft      the second player leaves from a base screen after a craft was lost, the host loads an older save, and
                  the second player joins again: the craft that the host has is there on both machines.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_host_results_second_player.py [separate] [shared]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402

SILENT_SKIP = "counts players, votes or messages and expects the numbers of two players"

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_HostResults_Test")
PORTS = {"separate": (49610, 49611, 48610), "shared": (49612, 49613, 48612)}
ARC, LOCK, DESTRUCT, PROJECT = "STR_HOSTRES_ARC", "STR_HOSTRES_LOCK", "STR_HOSTRES_DESTRUCT", "STR_HOSTRES_PROJECT"
EVENT, GOODS = "STR_HOSTRES_EVENT", "STR_HOSTRES_GOODS"
INTERCEPTOR = "STR_INTERCEPTOR"
SAVE = "host_results_before.sav"
APPLY_S = 2.0
HOST_BASE = (0.6, -0.9)         # Eastern Europe: away from the second player's base in North America
SCIENTIST = 3                   # TransferType


def wait_until(pred, timeout, interval=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


def profiles(gc):
    return {p["name"]: p for p in gc.ok({"cmd": "separate_profile_state"})["players"]}


def topic_owners(gc, topic):
    return sorted(n for n, p in profiles(gc).items() if topic in (p.get("completedResearch") or []))


def requests(gc):
    return gc.ok({"cmd": "shared_resync_stats"})["requests"]


def alien_bases(gc):
    keys = ("coopId", "discovered", "race", "deployment", "startMonth")
    return sorted([b[k] for k in keys] for b in gc.ok({"cmd": "alien_base_state"})["alienBases"])


def base_of(gc, name):
    """Everything a destroyed facility can change at one base."""
    dump = next(b for b in shared_fixture.world_dump(gc)["bases"] if b["name"] == name)
    for machine_only in ("gear", "coopBase"):
        dump.pop(machine_only)
    roster = next(b for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == name)["soldiers"]
    dump["training"] = sorted(s["id"] for s in roster if s["training"])
    return dump


def crafts(gc, name):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == name)["crafts"]


class Rows:
    def __init__(self):
        self.results = {}

    def row(self, name, checks, evidence):
        fails = [f"{what}: {got}" for what, ok, got in checks if not ok]
        print(f"EVIDENCE {name}: {json.dumps(evidence, default=str, sort_keys=True)}", flush=True)
        print(f"PASS {name}" if not fails else f"FAIL {name}: " + " | ".join(fails), flush=True)
        self.results[name] = not fails


def roll_month(host, client):
    """Both clocks from the last evening of the month to the host's next month. Returns right after the host's step."""
    now = host.ok({"cmd": "geo_state"})["time"]
    last = {2: 28, 4: 30, 6: 30, 9: 30, 11: 30}.get(now["month"], 31)
    old = host.ok({"cmd": "separate_faction_mission_state"})["monthsPassed"]
    host.ok({"cmd": "set_geo_day", "day": last, "hour": 22})
    client.wait_for("the second player's clock on the month's last day",
                    lambda: (client.ok({"cmd": "geo_state"})["time"]["day"] == last) or None, timeout=20, interval=0.1)
    end = time.time() + 90
    while time.time() < end:
        if host.ok({"cmd": "separate_faction_mission_state"})["monthsPassed"] > old:
            return
        for gc in (host, client):
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        time.sleep(0.05)
    raise AssertionError(f"the month did not end after {old}")


def quiet(host, client):
    """Every window closed on both machines and the clocks slow, the new month adopted by the second player."""
    geo.settle(host, client)
    months = host.ok({"cmd": "separate_faction_mission_state"})["monthsPassed"]
    client.wait_for("the second player's new month", lambda: (geo.drain_popups(client) or True) and (
        client.ok({"cmd": "separate_faction_mission_state"})["monthsPassed"] == months) or None, timeout=45, interval=0.2)
    geo.settle(host, client)


def arc_month(host, client):
    """One month's end; how the topic is spread on both machines, read within APPLY_S of the host's step."""
    asked = requests(client)
    roll_month(host, client)
    want = topic_owners(host, ARC)
    same = wait_until(lambda: topic_owners(client, ARC) == want, APPLY_S)
    out = {"host": want, "client": topic_owners(client, ARC), "repairs": requests(client) - asked}
    out["same"] = same and not out["repairs"]
    quiet(host, client)
    return out


def missions(gc):
    return [m["type"] for m in gc.ok({"cmd": "separate_faction_mission_state"})["alienMissions"]]


def month_rows(host, client, rows):
    for gc in (host, client):
        for player, faction in (("HostPlayer", "difficulty:0"), ("ClientPlayer", "difficulty:3")):
            gc.ok({"cmd": "separate_profile_set", "player": player, "faction": faction})
        gc.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": False})
        gc.ok({"cmd": "shared_reset_resync_stats"})
    spot = next(b for b in host.ok({"cmd": "geo_state"})["bases"] if b["name"] == "HostBase")
    host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
             "lon": spot["lon"] + 0.4, "lat": spot["lat"] + 0.1, "race": "STR_SECTOID", "hours": 1})
    end = time.time() + 60
    while host.ok({"cmd": "geo_state"})["missionSites"] and time.time() < end:
        for gc in (host, client):
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        time.sleep(0.1)
    geo.settle(host, client)
    alien = host.ok({"cmd": "spawn_alien_base", "lon": spot["lon"] + 0.3, "lat": spot["lat"], "race": "STR_SECTOID"})
    host.ok({"cmd": "host_alien_base_found", "alien_base_id": alien["alien_base_id"]})
    client.wait_for("the alien base on the second player's globe", lambda: alien_bases(client) or None, timeout=20)
    geo.settle(host, client)
    before = alien_bases(host)
    assert before == alien_bases(client) and before[0][3] == "STR_ALIEN_BASE_ASSAULT", (before, alien_bases(client))

    roll_month(host, client)
    first, bases = topic_owners(host, ARC), alien_bases(host)
    wait_until(lambda: topic_owners(client, ARC) == first and alien_bases(client) == bases, APPLY_S)
    ev = {"host": first, "client": topic_owners(client, ARC), "requests": requests(client)}
    base_ev = {"before": before, "host": bases, "client": alien_bases(client)}
    quiet(host, client)
    rows.row("arc_owner", [("both players have the topic on the host", len(first) == 2, first),
                           ("the second player's copy has it", ev["client"] == first, ev)], ev)
    rows.row("base_changed", [("setup: upgraded and another race on the host", bases[0][2:4] == [
        "STR_FLOATER", "STR_HOSTRES_BASE_UPGRADED"], bases),
        ("the second player's globe", base_ev["client"] == bases, base_ev["client"])], base_ev)
    sent = {n: EVENT in (p.get("generatedEvents") or []) for n, p in profiles(host).items()}
    rows.row("event_once", [("the month sent it again", not any(sent.values()), sent)], {"sent by the month": sent})

    for gc in (host, client):
        gc.ok({"cmd": "separate_profile_set", "player": "ClientPlayer", "removeResearch": ARC})
    assert topic_owners(host, ARC) == ["HostPlayer"], "setup: one player lacks the topic"
    ev = arc_month(host, client)
    ev["scores"] = [gc.ok({"cmd": "geo_event_probe"})["researchScores"] for gc in (host, client)]
    rows.row("arc_other", [("both players have the topic on the host", len(ev["host"]) == 2, ev),
                           ("the second player's copy has it", ev["same"], ev),
                           ("the points of every month", ev["scores"][0] == ev["scores"][1], ev["scores"])], ev)
    kinds = missions(host)
    ev = {"missions": kinds}
    rows.row("run_limit", [("runs of a mission that may come once", kinds.count("STR_HOSTRES_MISSION") == 1, kinds)], ev)
    rows.row("run_counter", [("the script that waits for it", kinds.count("STR_HOSTRES_MISSION_AFTER") == 1, kinds)], ev)
    rows.row("marker_counter", [("the script that waits for a site",
                                 kinds.count("STR_HOSTRES_MISSION_MARKED") == 1, kinds)], ev)

    for gc in (host, client):       # both players on the host's difficulty from here on
        gc.ok({"cmd": "separate_profile_set", "player": "ClientPlayer", "faction": "difficulty:0"})
        for player in ("HostPlayer", "ClientPlayer"):
            gc.ok({"cmd": "separate_profile_set", "player": player, "removeResearch": ARC})
    ev = arc_month(host, client)
    rows.row("arc_same", [("both players after one month", len(ev["host"]) == 2 and ev["same"], ev)], ev)

    for gc in (host, client):
        for player in ("HostPlayer", "ClientPlayer"):
            gc.ok({"cmd": "separate_profile_set", "player": player, "removeResearch": ARC})
        gc.ok({"cmd": "set_option", "name": "EnableResearchSync", "value": True})
        gc.ok({"cmd": "separate_profile_set", "player": "HostPlayer", "sharing": True})

    def common(gc):
        return ARC in gc.ok({"cmd": "geo_state"})["discoveredResearch"]
    had = common(host)
    roll_month(host, client)
    wait_until(lambda: common(client), APPLY_S)
    ev = {"before": had, "host": common(host), "client": common(client)}
    quiet(host, client)
    rows.row("arc_shared", [("setup: new on the host", ev["host"] and not had, ev),
                            ("the second player's list", ev["client"], ev)], ev)

    craft = next(c for c in crafts(host, "ClientBase") if c["type"] == INTERCEPTOR)
    home = next(b for b in host.ok({"cmd": "geo_state"})["bases"] if b["name"] == "ClientBase")
    host.ok({"cmd": "send_to_alien_base", "base": "ClientBase", "craft_id": craft["id"], "craft_type": INTERCEPTOR,
             "coopId": bases[0][0], "lon": home["lon"] + 0.2, "lat": home["lat"]})

    def followers(gc):
        return next(c for c in crafts(gc, "ClientBase") if c["type"] == INTERCEPTOR and c["id"] == craft["id"])
    client.wait_for("the craft on its way on the second player's globe",
                    lambda: followers(client)["status"] == "STR_OUT" or None, timeout=20, interval=0.1)
    sent = followers(client)
    for gc in (host, client):
        gc.ok({"cmd": "discover_research", "topic": DESTRUCT})
    host.ok({"cmd": "set_geo_day", "day": 5, "hour": 23})
    end = time.time() + 60
    while alien_bases(host) and time.time() < end:
        for gc in (host, client):
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        time.sleep(0.05)
    geo.drain_popups(client)
    gone = wait_until(lambda: not alien_bases(client), APPLY_S)
    ev = {"host": alien_bases(host), "client": alien_bases(client), "craft before": sent,
          "craft after": {gc.name: followers(gc) for gc in (host, client)}}
    rows.row("base_destroyed", [("setup: gone on the host", not ev["host"], ev["host"]),
                                ("the second player's globe", gone, ev["client"])], ev)
    geo.settle(host, client)


def missiles_row(host, client, rows, base):
    index = [b["name"] for b in host.ok({"cmd": "geo_state"})["bases"]].index(base)
    owner = client if base == "ClientBase" else host

    def order(name, payload):
        owner.ok({"cmd": "shared_cmd", "jcmd": name, "baseId": index, "payload": payload})
    order("res_start", {"project": PROJECT, "assigned": 0})
    order("man_start", {"item": GOODS, "engineers": 4, "qty": 1})
    order("buy", {"items": [{"type": SCIENTIST, "rule": "STR_SCIENTIST", "qty": 2},
                            {"type": 0, "rule": "STR_RIFLE", "qty": 3}]})
    owner.wait_for("the project and the purchases on the host", lambda: (
        lambda b: b["research"] and b["productions"] and len(b["transfers"]) >= 2)(base_of(host, base)) or None, timeout=20, interval=0.1)
    order("res_alloc", {"project": PROJECT, "assigned": 5})
    trainee = next(s for s in next(b for b in host.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == base)["soldiers"]
                   if s["owner"] == (1 if base == "ClientBase" else 0))
    order("soldier_training", {"kind": "martial", "soldiers": [{"id": trainee["id"], "training": True}]})
    wait_until(lambda: base_of(host, base)["training"] and base_of(host, base)["research"][0][1] == 5, 10)
    wait_until(lambda: base_of(client, base) == base_of(host, base), 10)
    before = base_of(host, base)
    flying = [c for c in before["crafts"] if c[2] == "STR_OUT"]
    unequal = shared_fixture._diff(before, base_of(client, base))
    asked = requests(client)
    host.ok({"cmd": "spawn_base_assault", "type": "STR_BATTLESHIP", "base": base})
    end = time.time() + 90
    while time.time() < end:
        if len(next(b for b in host.ok({"cmd": "geo_state"})["bases"] if b["name"] == base)["facilities"]) == 1:
            break
        for gc in (host, client):
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        time.sleep(0.05)
    after = base_of(host, base)
    same = wait_until(lambda: base_of(client, base) == after, APPLY_S)
    diff = shared_fixture._diff(after, base_of(client, base))
    ev = {"before": {k: before[k] for k in ("crafts", "transfers", "research", "productions", "training", "freeScientists")},
          "after": {k: after[k] for k in ("crafts", "transfers", "research", "productions", "training", "freeScientists")},
          "requests": requests(client) - asked}
    rows.row(f"missiles_{base}", [
        ("setup: crafts, research, production, transfers and a training before the attack",
         before["crafts"] and before["productions"] and before["transfers"] and before["training"] and before["research"][0][1] == 5, ev["before"]),
        ("setup: equal bases before the attack", not unequal, unequal),
        ("the host lost every craft but one in flight", after["crafts"] == flying and len(before["crafts"]) > len(flying),
         after["crafts"]),
        ("the host's scientists left the project", after["research"] and after["research"][0][1] == 0, after["research"]),
        ("the host's transfers, production and training are gone",
         not after["transfers"] and not after["productions"] and not after["training"], ev["after"]),
        ("the second player's copy of the base", same, diff)], ev)


def to_main_menu(gc):
    gc.ok({"cmd": "disconnect_to_menu"})
    gc.wait_for("main menu", lambda: (
        session.states(gc) and "MainMenuState" in session.states(gc)[-1]) or None, timeout=60, interval=0.25)


def lost_craft_row(js, rows):
    host, client = js.host, js.client
    geo.settle(host, client)
    host.ok({"cmd": "save_game", "file": SAVE})
    craft = next(c for c in crafts(host, "HostBase") if c["type"] == INTERCEPTOR)
    client.ok({"cmd": "click_bases"})
    client.wait_for("the base screen", lambda: "Basescape" in session.states(client)[-1] or None, timeout=20)
    host.ok({"cmd": "lose_craft", "base": "HostBase", "craft_id": craft["id"], "craft_type": INTERCEPTOR})
    waiting = wait_until(lambda: client.ok({"cmd": "lost_crafts"})["pending"] == 1, 10)
    to_main_menu(client)
    left = client.ok({"cmd": "lost_crafts"})["pending"]
    to_main_menu(host)
    session.resume_campaign(host, client, SAVE, port=str(PORTS["shared"][2] + 1))
    geo.settle(host, client)
    time.sleep(1.0)
    have = {gc.name: sorted([c["type"], c["id"]] for c in crafts(gc, "HostBase")) for gc in (host, client)}
    ev = {"craft": craft["id"], "waiting in the base screen": waiting, "waiting at the main menu": left, "crafts": have}
    rows.row("lost_craft", [("setup: the loss waits while the second player is in the base screen", waiting, waiting),
                            ("losses kept after the session", left == 0, left),
                            ("setup: the host has the craft", [INTERCEPTOR, craft["id"]] in have[host.name], have),
                            ("the second player's crafts", have[client.name] == have[host.name], have)], ev)


def main():
    wanted = [a for a in sys.argv[1:] if a in PORTS] or list(PORTS)
    rows, t0 = Rows(), time.time()
    session.HOST_LON, session.HOST_LAT = HOST_BASE
    for boot in wanted:
        ports = PORTS[boot]
        if boot == "separate":
            js = shared_fixture.bring_up("host_results_sep", ports, mods=(MOD,), campaign_mode="coop")
        else:
            js = shared_fixture.bring_up("host_results_shared", ports, mods=(MOD,))
        try:
            if boot == "separate":
                if "missiles" not in sys.argv:
                    month_rows(js.host, js.client, rows)
                missiles_row(js.host, js.client, rows, "ClientBase")
            else:
                lost_craft_row(js, rows)
                missiles_row(js.host, js.client, rows, "HostBase")
        finally:
            js.shutdown()
        print(f"{boot}: {time.time() - t0:.1f} s so far", flush=True)
    failed = [n for n, ok in rows.results.items() if not ok]
    print(f"test_host_results_second_player: {len(rows.results) - len(failed)}/{len(rows.results)} passed "
          f"(fail={failed}) in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
