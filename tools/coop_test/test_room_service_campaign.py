"""test_room_service_campaign.py: a large Shared campaign between two games that cannot reach each other directly.

The service and its relay are room_service_stub.py on 127.0.0.1, with the direct path blocked as in
test_room_service_relay.py.

  new_campaign    a new Shared campaign starts over the relay, and both hold the same world
  large_world     the client leaves, the host quits at once, loads that campaign with the statistics of thousands of
                  missions in it, several MB, and hosts it, and the client rejoins: the world went over the relay, both
                  hold the same one, and no room of the ended session is left in the list
  service_outage  the client leaves, and the service is away for longer than a host in the lobby waits for it (shortened
                  here): the host's campaign stays open and waits, and the room is back once the service is

ONE run; exit 0 only all PASS, else 2."""

import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from room_service_stub import RoomServiceStub
from test_join_checks_udp import listed
from test_room_service_battle import joined_ms
import geo
import session
import shared_fixture
import test_udp_rejoin as UR

KEY = "49361"        # one lobby key (in-process only)
SAVE = "large.sav"
MISSIONS = 12000     # about 250 bytes each


def connect_through_a_room(stub, rooms):
    def connect(host, client):
        host.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": KEY, "player": "HostPlayer",
                 "password": ""})
        host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
        room = stub.wait_room("HostPlayer", after=rooms, timeout=30)
        rooms.append(room)
        skirmish_client_at_browser(client)
        if not room or not listed(client, room, 20.0):
            raise AssertionError("room %s is not listed" % room)
        client.ok({"cmd": "server_list_join", "room": room, "player": "ClientPlayer"})
    return connect


def add_missions(path, count):
    """Writes `count` finished missions into the save. Returns its size before and after."""
    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    rng, before, entries = random.Random(1), len(text), []
    for n in range(count):
        entries.append("  - {id: %d, time: {second: 0, minute: 0, hour: 12, weekday: 1, day: 1, month: 1, year: 1999}, "
                       "region: STR_EUROPE, country: STR_UNKNOWN, type: STR_%s, ufo: NO_UFO, success: true, score: %d, "
                       "rating: STR_RATING_GOOD, alienRace: STR_SECTOID, daylight: 0}\n"
                       % (n, "%016X" % rng.getrandbits(64), rng.randrange(1000)))
    if "\nmissionStatistics:" in text:
        raise AssertionError("the save already has mission statistics")
    text = text.rstrip("\r\n") + "\nmissionStatistics:\n" + "".join(entries)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    return before, len(text)


def row_new_campaign(host, client, stub, ctx):
    session.new_campaign(host, client, campaign_mode="shared", connect=connect_through_a_room(stub, ctx["rooms"]))
    geo.wait_both_ready(host, client)
    shared_fixture.assert_world_equal(host, client, "new campaign")
    joined = joined_ms(client)
    UR.evidence("new_campaign", {"joined": joined, "bytesFromHost": sum(stub.relay_messages("host"))})
    ctx["booted"] = True
    return [] if joined and joined[1] == "relay" else ["the client's log says %s" % (joined,)]


def row_large_world(host, client, stub, ctx):
    host.ok({"cmd": "save_game", "file": SAVE})
    for gc in (client, host):
        gc.ok({"cmd": "disconnect_to_menu"})
        gc.wait_for("%s main menu" % gc.name, lambda gc=gc: session.states_stripped(gc) == ["MainMenuState"] or None, timeout=60)
    path = next(os.path.join(folder, SAVE) for folder, _, names in os.walk(host.user_dir) if SAVE in names)
    before, after = add_missions(path, MISSIONS)
    sent, started = sum(stub.relay_messages("host")), time.time()
    session.resume_campaign(host, client, SAVE, connect=connect_through_a_room(stub, ctx["rooms"]))
    took = round(time.time() - started, 1)
    shared_fixture.assert_world_equal(host, client, "large campaign")
    sizes, joined = stub.relay_messages("host"), joined_ms(client)
    sent = sum(sizes) - sent
    seen = [gc.ok({"cmd": "geo_state"}).get("missionStatistics") for gc in (host, client)]
    UR.evidence("large_world", {"saveBytes": [before, after], "bytesFromHost": sent, "largestMessage": max(sizes),
                                "messagesFromHost": len(sizes), "loadToGeoscapeS": took, "joined": joined, "missions": seen})
    fails = [] if joined and joined[1] == "relay" else ["the client's log says %s" % (joined,)]
    if after < 2500000 or seen != [MISSIONS, MISSIONS]:
        fails.append("the save has %d bytes, and the games hold %s missions (want %d)" % (after, seen, MISSIONS))
    if stub.open_rooms():
        fails.append("still listed: %s" % stub.open_rooms())
    return fails


def row_service_outage(host, client, stub, ctx):
    client.ok({"cmd": "disconnect_to_menu"})
    room = stub.wait_room("HostPlayer", after=ctx["rooms"], timeout=30)
    if not room:
        return ["the host listed no room for a new player"]
    host.wait_for("the host waits", lambda: UR.dialog(host).get("code") == UR.COOP_DLG_WAIT_PLAYERS or None, timeout=30)
    host.ok({"cmd": "host_offline_limit", "ms": UR.OUTAGE_LIMIT_MS})
    stub.down()
    time.sleep(UR.OUTAGE_S)
    screens, dialog = session.states_stripped(host), UR.dialog(host)
    stub.up()
    again = stub.wait_room("HostPlayer", after=ctx["rooms"] + [room], timeout=15)
    host.ok({"cmd": "host_offline_limit", "ms": 0})
    UR.evidence("service_outage", {"screens": screens, "dialog": [dialog.get("code"), dialog.get("title")], "lost": room, "again": again})
    fails = [] if "GeoscapeState" in screens and dialog.get("code") == UR.COOP_DLG_WAIT_PLAYERS else [
        "without the service the host is on %s, dialog %s %r" % (screens, dialog.get("code"), dialog.get("title"))]
    return fails + ([] if again else ["no room within 15 s of the service's return"])


def main():
    t0, ctx, results = time.time(), {"rooms": []}, {}
    hdir = make_user_dir("rooms_campaign_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    stub.direct = "blocked"
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host = GameClient("host", None, hdir)
    client = GameClient("client", None, make_user_dir("rooms_campaign_client"))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name, fn in (("new_campaign", row_new_campaign), ("large_world", row_large_world),
                         ("service_outage", row_service_outage)):
            if results and not ctx.get("booted"):
                results[name] = ["no campaign"]
                continue
            started = time.time()
            try:
                results[name] = fn(host, client, stub, ctx)
            except Exception as e:
                UR.capture("%s raised" % name, UR.short(e, 800), (host, client), stub)
                results[name] = ["%s: %s" % (type(e).__name__, UR.short(e, 600))]
            print("  %s took %.1f s" % (name, time.time() - started), flush=True)
    finally:
        record, failures = UR.teardown(host, client, None)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    UR.evidence("teardown", {"rc": record, "failures": failures})
    if failures:
        results["teardown"] = failures
    for name, fails in results.items():
        print("PASS %s" % name if not fails else "FAIL %s: %s" % (name, "; ".join(fails)), flush=True)
    failed = [name for name, fails in results.items() if fails]
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not failed else "FAIL", len(failed)), flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
