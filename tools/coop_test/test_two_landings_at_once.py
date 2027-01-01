"""Both players say YES to a landing at the same moment: only the first YES starts a battle.

Two transports are at their targets and a landing question is open for each. One YES reaches the host while the battle of
the other YES starts. That battle goes on for both players as if the late YES had not come. The late craft stays at its
target and is asked about again after the battle.

The race is the same on every run: the host's game stands still (pump_hold) while the second player's YES travels, and the
host's own YES ends that, so the host takes its own YES first and reads the second player's right after it.

Boots, one campaign each. All but shared are Separate campaigns.
  host      host first: its landing is played, then the second player is asked again and lands.
  second    second player first: their landing is played, then the host's question is back and the host lands.
  shared    both players are asked about both craft. The host says YES to the first one while the second player has
            answered it with NO and says YES to the next one. The host's landing is played, then the other craft is
            asked about again and lands.
  defence   the second player's YES reaches the host while the battle for the host's base starts.
  final     the second player's YES reaches the host while the host asks about the final mission: the craft lands, the
            question about the final mission closes by itself.

  * PASS (exit 0): every check holds.
  * FAIL (exit 2): a check failed or a game process crashed.

Run:  py -3 tools/coop_test/test_two_landings_at_once.py [host] [second] [shared] [defence] [final]
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402

SILENT_SKIP = "expects the crews split between exactly two players"

GEO, ASK, BRIEF, REPORT = ("GeoscapeState", "ConfirmLandingState", "BriefingState", "CoopReportState")
SKYRANGER = "STR_SKYRANGER"
TERROR = {"mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION", "race": "STR_SECTOID", "hours": 240}
ARRIVED_S = 0.5     # the second player's YES is at the host: it is a local connection

fails = []


def cell(name, ok, ev=None):
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, json.dumps(ev, sort_keys=True, default=str)[:900]), flush=True)
    if not ok:
        fails.append(name)
    return ok


def stack(gc):
    return [s.rsplit("::", 1)[-1] for s in session.states(gc)]


def top(gc):
    return (stack(gc) or [""])[-1]


def seen(pred, timeout, interval=0.1):
    """True once pred() holds; False after `timeout` s (the caller's cell shows the values)"""
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


def question(gc):
    """the text of the landing question on top of this machine's screen, None without one"""
    if top(gc) != ASK:
        return None
    texts = [w.get("text") or "" for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []]
    return next((t.replace("\n", " ") for t in texts if "SKYRANGER" in t), "")


def craft_state(gc, craft):
    for b in sep.geo(gc)["bases"]:
        for c in b["crafts"]:
            if (c["type"], c["id"]) == (craft["type"], craft["id"]):
                return {k: c.get(k) for k in ("status", "destKind", "destId")}
    return None


def at(site):
    """craft_state of a craft that waits at the site"""
    return {"status": "STR_OUT", "destKind": "site", "destId": site}


def sites(gc):
    return sorted(s["id"] for s in sep.geo(gc)["missionSites"])


def battle(gc):
    b = session.battle_state(gc)
    seats = {}
    for u in b.get("units") or []:
        if u.get("originalFaction") == 0 and u.get("soldierId", -1) != -1:
            seats[u["coop"]] = seats.get(u["coop"], 0) + 1
    return {"in": b.get("inBattle"), "craft": b.get("strCraftOrBase"), "target": b.get("strTarget"),
            "map": b.get("mapFingerprint"), "type": b.get("missionType"), "id": (b.get("authority") or {}).get("battleId"),
            "desync": (b.get("authority") or {}).get("desyncFrozen"), "soldiers per player": seats}


def hold(gc):
    """the machine's game stands still until its next command"""
    gc.sock.sendall((json.dumps({"cmd": "pump_hold", "timeoutMs": 20000}) + "\n").encode())
    r = read_line(gc)
    assert r.get("pumpHold") == "holding", r


def go(gc, req):
    """`req` ends the hold and runs before anything that has arrived meanwhile; returns its reply"""
    gc.sock.sendall((json.dumps(req) + "\n").encode())
    r = read_line(gc)
    assert r.get("releasedBy") == "next", r
    return read_line(gc)


def read_line(gc):
    while b"\n" not in gc.buf:
        chunk = gc.sock.recv(65536)
        if not chunk:
            raise ConnectionError("%s: socket closed" % gc.name)
        gc.buf += chunk
    line, gc.buf = gc.buf.split(b"\n", 1)
    return json.loads(line)


def run_until(host, client, pred, what, timeout=60):
    """run both clocks until pred(); nothing on the screens is touched"""
    def step():
        if pred():
            return True
        for gc in (host, client):
            if top(gc) == GEO:
                gc.cmd({"cmd": "geo_set_speed", "idx": 1})
        return None
    host.wait_for(what, step, timeout=timeout, interval=0.2)
    for gc in (host, client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})


def answered(gc, before):
    """the host has read this player's answer and replied to it"""
    return gc.ok({"cmd": "shared_stats"})["okCount"] > before


def only_battle(host, client, name, craft, seats):
    """Both players are in the one battle of `craft`, its soldiers belong to `seats` (0 the host, 1 the second player,
    -1 nobody: such a soldier takes no orders) and nobody reads of a desync."""
    want = craft["name"]
    seen(lambda: BRIEF in stack(client) or REPORT in stack(client), 60)
    time.sleep(1.0)     # a second battle that came with the late YES has reached both screens
    h, c = battle(host), battle(client)
    ok = cell("%s: both are in the battle of %s" % (name, want),
              want in str(h["craft"]) and want in str(c["craft"]) and h["map"] == c["map"] and h["id"] == c["id"],
              {"host": h, "client": c})
    ok &= cell("%s: its soldiers have their player" % name, set(h["soldiers per player"]) == set(seats) == set(c["soldiers per player"]),
               {"host": h["soldiers per player"], "client": c["soldiers per player"]})
    ok &= cell("%s: no desync" % name, not h["desync"] and not c["desync"] and not any(REPORT in stack(gc) for gc in (host, client)),
               {"host": stack(host), "client": stack(client)})
    return ok


def play_and_leave(host, client, name):
    """Both close the briefing and the equipment screen, stand in the battle and leave it. Ends on the globe or on a
    landing question."""
    ready = session.drive_both_to_tactical(host, client, timeout=60)
    if not cell("%s: both reach the battle map" % name, ready, {"host": stack(host), "client": stack(client)}):
        return False
    voters = session.abort_voters(host, client)
    host.ok({"cmd": "battle_action", "action": "abort"})
    host.wait_for("the abort question", lambda: top(host) == "AbortMissionState" or None, timeout=30, interval=0.1)
    host.cmd({"cmd": "dismiss_popup"})
    session.abort_answers(host, voters, (client,))

    def out():
        done = True
        for gc in (host, client):
            t = top(gc)
            if t in (GEO, ASK):
                continue
            done = False
            if t not in session.NO_DISMISS_STATES:
                gc.cmd({"cmd": "dismiss_popup", "keep": [ASK]})
        return done or None
    host.wait_for("both are back on the globe", out, timeout=60, interval=0.25)
    return True


def to_sites(host, client, flights):
    """flights: (base, craft, distance to the east) each. A new terror site per craft, then all craft are put the same
    way before their sites in one frame, so they arrive in the same step of the clock. Returns the sites' numbers."""
    bases = {b["name"]: b for b in sep.geo(host)["bases"]}
    out, moves = [], []
    for base, craft, east in flights:
        lon, lat = bases[base]["lon"] + east, bases[base]["lat"] + 0.10
        site = host.ok(dict(TERROR, cmd="spawn_mission_site", lon=lon, lat=lat))["site_id"]
        client.wait_for("the site is on the client", lambda: site in sites(client) or None, timeout=30, interval=0.1)
        moves.append({"cmd": "craft_force", "base": base, "craft_id": craft["id"], "craft_type": craft["type"], "status": "STR_OUT",
                      "fuel": 999999, "lowFuel": False, "lon": lon - 0.01, "lat": lat, "dest": "site:%d" % site})
        out.append(site)
    for gc in (client, host):
        for r in gc.cmd_together(*moves):
            assert r.get("status") == "STR_OUT", r
    return out


def load(gc, base, craft):
    """one item aboard: a transport without equipment may not be asked about"""
    gc.ok({"cmd": "craft_equip", "base": base, "craft_id": craft["id"], "craft_type": craft["type"], "item": "STR_RIFLE", "count": 1})


def transport(gc, base):
    b = next(x for x in sep.geo(gc)["bases"] if x["name"] == base)
    return next(c for c in b["crafts"] if c["type"] == SKYRANGER)


# ---------------------------------------------------------------- two landings, Separate


def both_asked(host, client):
    """Each player's transport is at its own site and each player is asked. Returns the two craft and the two sites."""
    geo.slow_clock(host, client)
    mine, other = transport(host, "HostBase"), transport(host, "ClientBase")
    load(host, "HostBase", mine)
    load(client, "ClientBase", other)
    site1, site2 = to_sites(host, client, (("HostBase", mine, 0.35), ("ClientBase", other, 0.35)))
    run_until(host, client, lambda: top(host) == ASK and top(client) == ASK, "both questions")
    cell("setup: each player is asked about their own craft",
         mine["name"] in question(host) and other["name"] in question(client), {"host": question(host), "client": question(client)})
    return mine, other, site1, site2


def boot_host():
    js = sep.bring_up("two_land_host", (49724, 49725, 48870))
    host, client = js.host, js.client
    try:
        mine, other, site1, site2 = both_asked(host, client)
        n = client.ok({"cmd": "shared_stats"})["okCount"]
        hold(host)
        client.ok({"cmd": "confirm_landing"})
        time.sleep(ARRIVED_S)
        r = go(host, {"cmd": "confirm_landing"})
        cell("setup: the host reads the second player's YES after its own", r.get("ok") and seen(lambda: answered(client, n), 10), r)
        if not only_battle(host, client, "host first", mine, (0,)):
            return
        cell("host first: the other craft stays at its site", craft_state(host, other) == at(site2), craft_state(host, other))
        if not play_and_leave(host, client, "host first"):
            return
        cell("host first: the fought site is gone, the other one is left", sites(host) == [site2], {"sites": sites(host), "fought": site1})
        run_until(host, client, lambda: top(client) == ASK, "the second player's question again")
        cell("host first: the second player is asked again", other["name"] in question(client), {"client": question(client), "host": stack(host)})
        client.ok({"cmd": "confirm_landing"})
        only_battle(host, client, "host first, then the second player's YES", other, (1,))
    finally:
        js.shutdown()


def boot_second():
    js = sep.bring_up("two_land_second", (49720, 49721, 48873))
    host, client = js.host, js.client
    try:
        mine, other, site1, site2 = both_asked(host, client)
        client.ok({"cmd": "confirm_landing"})
        cell("second player first: the host's question waits under the briefing", seen(lambda: stack(host) == [GEO, ASK, BRIEF], 10), stack(host))
        if not only_battle(host, client, "second player first", other, (1,)) or not play_and_leave(host, client, "second player first"):
            return
        cell("second player first: the host is asked again", mine["name"] in str(question(host)), {"stack": stack(host), "question": question(host)})
        cell("second player first: the host's craft stays at its site", craft_state(host, mine) == at(site1), craft_state(host, mine))
        cell("second player first: the fought site is gone, the other one is left", sites(host) == [site1], {"sites": sites(host), "fought": site2})
        host.ok({"cmd": "confirm_landing"})
        only_battle(host, client, "second player first, then the host's YES", mine, (0,))
    finally:
        js.shutdown()


# ---------------------------------------------------------------- two landings, Shared


def boot_shared():
    js = shared_fixture.bring_up("two_land_sha", (49726, 49727, 48871))
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        base = sep.geo(host)["bases"][0]["name"]
        first = transport(host, base)
        ids = [gc.ok({"cmd": "spawn_craft", "type": SKYRANGER, "base": base, "weapon": ""})["craft_id"] for gc in (client, host)]
        assert ids[0] == ids[1], ids
        roster = sep.soldiers_at(host, base)    # the starting soldiers are shared out between the two players
        crew = [next(s["id"] for s in roster if s["owner"] == seat) for seat in (0, 1)]
        for s in crew:
            host.cmd({"cmd": "craft_assign", "craft_id": ids[0], "craft_type": SKYRANGER, "base": base, "soldier_id": s, "on": True})
        second = next(c for b in sep.geo(host)["bases"] for c in b["crafts"] if (c["type"], c["id"]) == (SKYRANGER, ids[0]))
        for c in (first, second):
            load(host, base, c)
        site1, site2 = to_sites(host, client, ((base, first, 0.35), (base, second, 0.45)))
        run_until(host, client, lambda: top(host) == ASK and top(client) == ASK, "both players are asked")
        cell("setup: both players are asked about the first craft", all(first["name"] in question(gc) for gc in (host, client)),
             [question(gc) for gc in (host, client)])

        name = "shared"
        n = client.ok({"cmd": "shared_stats"})["okCount"]
        hold(host)
        client.ok({"cmd": "decline_landing"})
        cell("setup: the second player is asked about the second craft", seen(lambda: second["name"] in str(question(client)), 10), question(client))
        client.ok({"cmd": "confirm_landing"})
        time.sleep(ARRIVED_S)
        r = go(host, {"cmd": "confirm_landing"})
        cell("setup: the host reads both answers after its own YES", r.get("ok") and seen(lambda: answered(client, n + 1), 10), r)
        if not only_battle(host, client, name, first, (0, 1)):
            return
        cell("%s: the other craft stays at its site" % name, craft_state(host, second) == at(site2), craft_state(host, second))
        if not play_and_leave(host, client, name):
            return
        cell("%s: the fought site is gone, the other one is left" % name, sites(host) == [site2], {"sites": sites(host), "fought": site1})
        run_until(host, client, lambda: ASK in (top(host), top(client)), "a question about the second craft")
        cell("%s: the second craft is asked about again" % name, second["name"] in str(question(host)),
             {"host": question(host), "client": question(client)})
        host.ok({"cmd": "confirm_landing"})
        only_battle(host, client, "%s, then the second craft" % name, second, (0, 1))
    finally:
        js.shutdown()


# ---------------------------------------------------------------- the other battles that start from the globe


def boot_other(name, ports, start, mission):
    """The second player's question is open and the host is on the globe. The second player's YES travels while the host
    starts the battle with start(host, its transport)."""
    js = sep.bring_up("two_land_" + name, ports)
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        mine, other = transport(host, "HostBase"), transport(host, "ClientBase")
        load(client, "ClientBase", other)
        site = to_sites(host, client, (("ClientBase", other, 0.35),))[0]
        run_until(host, client, lambda: top(client) == ASK, "the second player's question")
        begin = start(host, mine)
        n = client.ok({"cmd": "shared_stats"})["okCount"]
        hold(host)
        client.ok({"cmd": "confirm_landing"})
        time.sleep(ARRIVED_S)
        r = go(host, begin)
        cell("setup: the host reads the second player's YES after its own start", r.get("ok") and seen(lambda: answered(client, n), 10), r)
        seen(lambda: BRIEF in stack(client) or REPORT in stack(client), 60)
        time.sleep(1.0)     # a second battle that came with the late YES has reached both screens
        h, c = battle(host), battle(client)
        cell("%s: both are in the battle the host started" % name, h["type"] == c["type"] == mission and h["map"] == c["map"],
             {"host": h, "client": c})
        cell("%s: no desync" % name, not h["desync"] and not c["desync"] and not any(REPORT in stack(gc) for gc in (host, client)),
             {"host": stack(host), "client": stack(client)})
        cell("%s: the other craft stays at its site" % name, craft_state(host, other) == at(site), craft_state(host, other))
    finally:
        js.shutdown()


def boot_defence():
    def start(host, _craft):
        ufo = host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
                       "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"})
        return {"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]}
    boot_other("defence", (49728, 49729, 48872), start, "STR_BASE_DEFENSE")


def boot_final():
    js = sep.bring_up("two_land_final", (49722, 49723, 48873))
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        mine, other = transport(host, "HostBase"), transport(host, "ClientBase")
        load(client, "ClientBase", other)
        to_sites(host, client, (("ClientBase", other, 0.35),))
        run_until(host, client, lambda: top(client) == ASK, "the second player's question")
        host.ok({"cmd": "open_select_destination", "craft_id": mine["id"], "craft_type": mine["type"]})
        host.ok({"cmd": "open_cydonia", "craft_id": mine["id"], "craft_type": mine["type"]})
        hold(host)
        client.ok({"cmd": "confirm_landing"})
        time.sleep(ARRIVED_S)
        r = go(host, {"cmd": "confirm_cydonia"})
        cell("setup: the host asks about the final mission", r.get("ok") and seen(
            lambda: host.cmd({"cmd": "vote_state"}).get("action") == "final_mission", 10), r)
        seen(lambda: BRIEF in stack(client) or REPORT in stack(client), 60)
        time.sleep(1.0)
        h, c = battle(host), battle(client)
        cell("final: both are in the battle of the craft that landed",
             h["type"] == c["type"] and h["type"] not in (None, "", "STR_MARS_CYDONIA_LANDING") and h["map"] == c["map"], {"host": h, "client": c})
        cell("final: no desync", not h["desync"] and not c["desync"] and not any(REPORT in stack(gc) for gc in (host, client)),
             {"host": stack(host), "client": stack(client)})
        votes = {gc.name: gc.cmd({"cmd": "vote_state"}) for gc in (host, client)}
        cell("final: nobody is asked about the final mission any more", all(not v.get("active") and not v.get("passed") for v in votes.values()), votes)
        session.briefings_to_battlescape(host, client)
        session.assert_hash_clean(host, client, full=True, what="the battle of the craft that landed")
    finally:
        js.shutdown()


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("host", boot_host), ("second", boot_second), ("shared", boot_shared), ("defence", boot_defence),
                       ("final", boot_final)):
        if only and name not in only:
            continue
        tb = time.time()
        try:
            boot()
        except Exception as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            fails.append(name + " boot")
            print("FAIL %s boot: %s: %s" % (name, type(e).__name__, str(e)[:900]), flush=True)
        print("boot %s %.1f s" % (name, time.time() - tb), flush=True)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no crash", not new, new)
    print("test_two_landings_at_once: %s in %.1f s %s" % ("PASS" if not fails else "FAIL", time.time() - t0, fails or ""), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
