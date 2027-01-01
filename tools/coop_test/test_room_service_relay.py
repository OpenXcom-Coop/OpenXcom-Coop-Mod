"""test_room_service_relay.py: a co-op battle between two games that cannot reach each other directly.

The service and its relay are room_service_stub.py on 127.0.0.1. It gives each game an address for the other one at which
nothing gets through, so both have to use the relay. Their rendezvous.json names the service's key, so they seal their
calls to it, as a game on Windows XP does.

  relay_battle    both reach the same battle over the relay and play a full turn with equal state; the host did not report
                  a direct connection; prints how long the join took
  relay_ends      the relay has reached its limit for the day and ends the running game: both players are told so, and the
                  host keeps the battle paused

ONE run; exit 0 only all PASS, else 2."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from room_service_stub import RoomServiceStub
from test_room_service_battle import battle
from test_skirmish_rejoin_battle import COOP_DLG_WAIT_PLAYERS, dialog
import test_udp_rejoin as UR

LIMIT = "The relay has reached today's free limit."


def row_relay_battle(host, client, stub, ctx):
    fails = battle("relay_battle", host, client, stub, ctx, "relay", [(200, False)])
    sizes = {side: stub.relay_messages(side) for side in ("host", "joiner")}
    UR.evidence("relay", {side: {"messages": len(got), "bytes": sum(got), "largest": max(got or [0])}
                          for side, got in sizes.items()})
    readable = [e["ev"] for e in stub.events() if not e["sealed"]]
    if readable:
        fails.append("calls that were not sealed: %s" % readable)
    if not all(sizes.values()):
        fails.append("the relay passed %s messages" % {side: len(got) for side, got in sizes.items()})
    return fails


def row_relay_ends(host, client, stub, ctx):
    stub.relay_full = True
    ended = time.time()
    stub.end_relays("daily_limit")
    fails, told = [], {}
    for gc in (host, client):
        try:
            told[gc.name] = gc.wait_for("%s is told why" % gc.name, lambda gc=gc: (
                lambda d: d if LIMIT in (d.get("title") or "") else None)(dialog(gc)), timeout=30, interval=0.05)
        except Exception:
            told[gc.name] = dialog(gc)
            fails.append("%s is not told about the limit: %s" % (gc.name, told[gc.name].get("title")))
        told[gc.name] = dict({k: told[gc.name].get(k) for k in ("code", "title")}, afterS=round(time.time() - ended, 2))
    phase, authority = UR.auth(host)
    got = [phase, authority.get("battleId"), authority.get("peerAbsent"), told["host"]["code"]]
    if got != ["Active", ctx["B0"], True, COOP_DLG_WAIT_PLAYERS] or "reconnect" not in told["host"]["title"]:
        fails.append("the host has phase, battle, peerAbsent, dialog %s (want the paused battle %s)" % (got, ctx["B0"]))
    UR.evidence("relay_ends", {"told": told, "host": got})
    return fails


def main():
    t0, ctx, results = time.time(), {}, {}
    hdir = make_user_dir("rooms_relay_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    stub.direct = "blocked"
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"), key=stub.key)  # before any spawn
    host = GameClient("host", None, hdir)
    client = GameClient("client", None, make_user_dir("rooms_relay_client"))
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name, fn in (("relay_battle", row_relay_battle), ("relay_ends", row_relay_ends)):
            if results and not ctx.get("booted"):
                results[name] = ["no battle"]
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
