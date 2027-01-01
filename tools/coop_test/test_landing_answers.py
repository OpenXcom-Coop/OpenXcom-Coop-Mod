"""Shared campaign: a craft is at its target and every player is asked whether it lands. The first YES lands it. A NO
only closes the window of the player who said it, and the craft goes home when everybody has said NO.

Boots, one campaign each:
  no      the second player says NO: the host is still asked and the craft waits. The host says NO: it goes home.
  yes     the host says NO: the second player is still asked and the craft waits. The second player says YES: it lands
          and both are in the battle.
  away    the craft is sent home by a player who said NO while the other one is still asked: that window closes.
  number  two craft of different types with the same number are at their targets. Everybody says NO to the first one:
          everybody is still asked about the second one.
  rejoin  the host has said NO and the second player's game dies. Back in the game they are asked again, the host is not.

  * PASS (exit 0): every check holds.
  * FAIL (exit 2): a check failed.

Run:  py -3 tools/coop_test/test_landing_answers.py [no] [yes] [away] [number] [rejoin]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drop_fixture  # noqa: E402
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
import test_two_landings_at_once as two  # noqa: E402
from test_two_landings_at_once import ASK, BRIEF, GEO, SKYRANGER, at, cell, craft_state, seen, stack, top  # noqa: E402

SILENT_SKIP = "compares how two players share the soldiers of a craft"

AVENGER = "STR_AVENGER"
STAYS_S = 1.5       # long enough for an answer to travel and close a window on the other machine


def asked(gc, craft):
    """the landing question about this craft is on top of this player's screen"""
    if top(gc) != ASK:
        return False
    texts = [w.get("text") or "" for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []]
    return any(craft["name"] in t.replace("\n", " ") for t in texts)


def bring_up(tag, ports):
    js = shared_fixture.bring_up(tag, ports)
    geo.slow_clock(js.host, js.client)
    return js, sep.geo(js.host)["bases"][0]["name"]


def ask_both(js, flights):
    """the craft arrive at new sites in the same step of the clock; returns the sites and the craft that both players are asked about first"""
    sites = two.to_sites(js.host, js.client, flights)
    bases = {b["name"]: b for b in sep.geo(js.host)["bases"]}
    for gc in (js.client, js.host):     # above their sites, because craft of two types fly at different speeds
        for r in gc.cmd_together(*[{"cmd": "craft_force", "base": base, "craft_id": c["id"], "craft_type": c["type"],
                                    "lon": bases[base]["lon"] + east, "lat": bases[base]["lat"] + 0.10} for base, c, east in flights]):
            assert r.get("status") == "STR_OUT", r
    two.run_until(js.host, js.client, lambda: all(top(gc) == ASK for gc in (js.host, js.client)), "both players are asked")
    first = next((c for _base, c, _east in flights if asked(js.host, c)), None)
    cell("setup: both players are asked about the same craft", first is not None and asked(js.client, first),
         [stack(gc) for gc in (js.host, js.client)])
    return sites, first


def state(js, craft):
    return {"host": stack(js.host), "second player": stack(js.client), "craft": craft_state(js.host, craft)}


def boot_no():
    js, base = bring_up("land_no", (49930, 49931, 48930))
    try:
        craft = two.transport(js.host, base)
        two.load(js.host, base, craft)
        site = ask_both(js, ((base, craft, 0.35),))[0][0]
        js.client.ok({"cmd": "decline_landing"})
        time.sleep(STAYS_S)
        cell("no: after the second player's NO the host is still asked and the craft waits",
             asked(js.host, craft) and ASK not in stack(js.client) and craft_state(js.host, craft) == at(site), state(js, craft))
        if not asked(js.host, craft):
            return
        js.host.ok({"cmd": "decline_landing"})
        cell("no: after both said NO the craft goes home",
             seen(lambda: craft_state(js.host, craft)["destKind"] == "base", 10) and not any(ASK in stack(gc) for gc in (js.host, js.client)),
             state(js, craft))
        cell("no: both are on the globe", stack(js.host) == [GEO] and stack(js.client) == [GEO], state(js, craft))
        js.finish()
    finally:
        js.shutdown()


def boot_yes():
    js, base = bring_up("land_yes", (49933, 49934, 48931))
    try:
        craft = two.transport(js.host, base)
        two.load(js.host, base, craft)
        site = ask_both(js, ((base, craft, 0.35),))[0][0]
        js.host.ok({"cmd": "decline_landing"})
        time.sleep(STAYS_S)
        cell("yes: after the host's NO the second player is still asked and the craft waits",
             asked(js.client, craft) and ASK not in stack(js.host) and craft_state(js.host, craft) == at(site), state(js, craft))
        if not asked(js.client, craft):
            return
        js.client.ok({"cmd": "confirm_landing"})
        cell("yes: the second player's YES lands the craft", seen(lambda: BRIEF in stack(js.host) and BRIEF in stack(js.client), 60), state(js, craft))
        two.only_battle(js.host, js.client, "yes", craft, (0, 1))
    finally:
        js.shutdown()


def boot_away():
    js, base = bring_up("land_away", (49936, 49937, 48932))
    try:
        craft = two.transport(js.host, base)
        two.load(js.host, base, craft)
        ask_both(js, ((base, craft, 0.35),))
        js.host.ok({"cmd": "decline_landing"})
        time.sleep(STAYS_S)
        if not cell("away: the second player is still asked", asked(js.client, craft), state(js, craft)):
            return
        js.host.ok({"cmd": "craft_order", "order": "return", "craft_id": craft["id"], "craft_type": craft["type"]})
        cell("away: the host sends the craft home, the second player's window closes",
             seen(lambda: stack(js.client) == [GEO] and craft_state(js.host, craft)["destKind"] == "base", 10), state(js, craft))
    finally:
        js.shutdown()


def boot_number():
    js, base = bring_up("land_number", (49939, 49940, 48933))
    host, client = js.host, js.client
    try:
        transport = two.transport(host, base)
        ids = [gc.ok({"cmd": "spawn_craft", "type": AVENGER, "base": base, "weapon": ""})["craft_id"] for gc in (client, host)]
        cell("setup: the two craft have the same number", ids == [transport["id"]] * 2, {"new": ids, "transport": transport["id"]})
        soldier = sep.soldiers_at(host, base)[0]["id"]
        host.cmd({"cmd": "craft_assign", "craft_id": ids[0], "craft_type": AVENGER, "base": base, "soldier_id": soldier, "on": True})
        avenger = next(c for b in sep.geo(host)["bases"] for c in b["crafts"] if (c["type"], c["id"]) == (AVENGER, ids[0]))
        for c in (transport, avenger):
            two.load(host, base, c)
        first = ask_both(js, ((base, transport, 0.35), (base, avenger, 0.45)))[1]
        second = avenger if first is transport else transport
        for gc in (client, host):
            if asked(gc, first):
                gc.ok({"cmd": "decline_landing"})
        seen(lambda: craft_state(host, first)["destKind"] == "base", 10)
        time.sleep(STAYS_S)
        cell("number: both players are still asked about the second craft", asked(host, second) and asked(client, second),
             {"first": state(js, first), "second": craft_state(host, second)})
        for gc in (client, host):
            if ASK in stack(gc):
                gc.ok({"cmd": "decline_landing"})
        cell("number: after both said NO it goes home too", seen(lambda: craft_state(host, second)["destKind"] == "base", 10), state(js, second))
    finally:
        js.shutdown()


def boot_rejoin():
    """the second player's game dies with the question open and comes back"""
    ports = (49942, 49943, 48934)
    js, base = bring_up("land_rejoin", ports)
    host = js.host
    back = GameClient("client2", None, make_user_dir("land_rejoin_client2"))
    try:
        craft = two.transport(host, base)
        two.load(host, base, craft)
        site = ask_both(js, ((base, craft, 0.35),))[0][0]
        host.ok({"cmd": "decline_landing"})
        js.client.kill()
        js.client = back
        host.wait_for("the host waits for the second player", lambda: top(host) == "CoopState" or None, timeout=30, interval=0.1)
        joined = drop_fixture.rejoin(host, back, ports[2], "ClientPlayer")
        session.press_back_when_shown(host, "host RESUME", codes=(60, 62))
        ok = seen(lambda: asked(back, craft), 30)
        cell("rejoin: the second player is asked again, the host is not", ok and stack(host) == [GEO] and craft_state(host, craft) == at(site),
             {"host": stack(host), "second player": stack(back), "craft": craft_state(host, craft), "joined": joined.get("endJoin")})
        if not ok:
            return
        back.ok({"cmd": "decline_landing"})
        cell("rejoin: their NO sends the craft home", seen(lambda: craft_state(host, craft)["destKind"] == "base", 10), craft_state(host, craft))
    finally:
        js.shutdown()


def main():
    t0 = time.time()
    only = sys.argv[1:]
    for name, boot in (("no", boot_no), ("yes", boot_yes), ("away", boot_away), ("number", boot_number),
                       ("rejoin", boot_rejoin)):
        if only and name not in only:
            continue
        try:
            boot()
        except Exception as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            two.fails.append(name + " boot")
            print("FAIL %s boot: %s: %s" % (name, type(e).__name__, str(e)[:900]), flush=True)
    print("test_landing_answers: %s in %.1f s %s" % ("PASS" if not two.fails else "FAIL", time.time() - t0, two.fails or ""), flush=True)
    return 0 if not two.fails else 2


if __name__ == "__main__":
    sys.exit(main())
