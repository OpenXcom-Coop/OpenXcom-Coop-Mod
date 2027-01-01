"""test_room_service_battle.py: a co-op battle between two games that the room service introduced.

The service is room_service_stub.py on 127.0.0.1. The host opens a public room, the client joins it from the server
browser, and the two games are connected by libjuice over the local addresses that they exchanged.

  direct_battle       both reach the same battle and play a full turn with equal state; the host reported the direct
                      connection once and closed the room; prints how long the join took
  host_keeps_battle   the client leaves the battle: the host keeps it paused and opens a new room
  server_outage       the service is away for longer than a host in the lobby waits for it (shortened here): the host
                      keeps the paused battle and opens the room again once the service is back
  client2_rejoins     a new client joins that room, RESUME, equal state (these three rows as in test_udp_rejoin.py)

ONE run; exit 0 only all PASS, else 2."""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from room_service_stub import RoomServiceStub
from test_join_checks_udp import listed, public_room
import session
import test_delta_core as DC
import test_udp_rejoin as UR

HOST_NAME = "HostPlayer"


def joined_ms(gc):
    """The last join's time and path from the game's log: (milliseconds, path) or None."""
    hits = [re.search(r"\[coop-rooms\] joined after (\d+) ms \((.*)\)", line) for line in UR.log_lines(gc, "joined after")]
    return (int(hits[-1].group(1)), hits[-1].group(2)) if hits and hits[-1] else None


def battle(name, host, client, stub, ctx, path, reports):
    """The client joins the host's public room, and both play a turn. path: how the client's log says it is connected;
    reports: what the host told the service with rooms/arrived, as (the answer's status, direct)."""
    room = public_room(host, stub, "")
    host_name = stub.open_rooms()[room]["hostName"]
    skirmish_client_at_browser(client)
    if not listed(client, room, 20.0):
        raise AssertionError("room %s is not listed" % room)
    clicked = time.time()
    client.ok({"cmd": "server_list_join", "room": room, "player": "ClientPlayer"})
    for gc in (host, client):
        gc.wait_for("%s join popup" % gc.name, lambda gc=gc: session.has_state(gc, "Profile"), timeout=60, interval=0.02)
    popup_ms = round((time.time() - clicked) * 1000)
    for gc in (host, client):
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("BATTLE SETTINGS offered", lambda: host.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None)
    session.drive_to_battlescape(host, client, {}, seat_count=2, pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": 1}))
    session.pin_ai_neutral(host, client, tag="rooms_battle")
    session.wait_host_idle(host, client, timeout=UR.IDLE_S)
    session.assert_hash_clean(host, client, full=True, what="battle start")
    ctx.update(booted=True, room1=room, host_name=host_name, B0=UR.auth(host)[1].get("battleId"))
    notes, fails = [], []
    turn = DC.end_turn_cycle(host, client, notes)
    fails += notes
    session.assert_hash_clean(host, client, full=True, what="after a turn")
    after = UR.battle_state(host).get("turn")
    if after != turn + 1:
        fails.append("the battle is on turn %s after turn %s" % (after, turn))
    arrived = [(e["status"], e["fields"].get("direct")) for e in stub.events("rooms/arrived")]
    if arrived != reports or room in stub.open_rooms():
        fails.append("rooms/arrived answered %s, the room is open: %s" % (arrived, room in stub.open_rooms()))
    joined = joined_ms(client)
    if not joined or not joined[1].startswith(path):
        fails.append("the client's log says %s" % (joined,))
    for gc in (host, client):
        if UR.coop(gc).get("udpActive") is not True:
            fails.append("%s has no UDP session: %s" % (gc.name, UR.coop(gc)))
    UR.evidence(name, {"room": room, "joinMs": joined and joined[0], "path": joined and joined[1], "clickToPopupMs": popup_ms,
                                  "turns": [turn, after], "battleId": ctx["B0"], "arrived": arrived})
    return fails


def row_direct_battle(host, client, stub, ctx):
    return battle("direct_battle", host, client, stub, ctx, "direct, host to ", [(200, True)])


def main():
    t0, ctx, results = time.time(), {}, {}
    hdir = make_user_dir("rooms_battle_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host = GameClient("host", None, hdir)
    client = GameClient("client", None, make_user_dir("rooms_battle_client"))
    wait_room = stub.wait_room
    # the shared rows ask for a room by HostPlayer; public_room gives the host a name of its own
    stub.wait_room = lambda name, **kw: wait_room(ctx["host_name"] if name == HOST_NAME and "host_name" in ctx else name, **kw)
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name, fn in (("direct_battle", row_direct_battle), ("host_keeps_battle", UR.row_host_keeps_battle),
                         ("server_outage", UR.row_server_outage), ("client2_rejoins", UR.row_client2_rejoins)):
            if results and not ctx.get("booted"):
                results[name] = ["no battle"]
                continue
            started = time.time()
            try:
                results[name] = fn(host, client, stub, ctx)
            except Exception as e:
                UR.capture("%s raised" % name, UR.short(e, 800), [g for g in (host, client, ctx.get("client2")) if g], stub)
                results[name] = ["%s: %s" % (type(e).__name__, UR.short(e, 600))]
            print("  %s took %.1f s" % (name, time.time() - started), flush=True)
    finally:
        record, failures = UR.teardown(host, client, ctx.get("client2"))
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
