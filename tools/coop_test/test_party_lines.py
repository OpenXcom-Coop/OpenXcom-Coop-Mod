"""What waits for one player holds up nobody else (party.py), and the two test commands that show it.

Shared campaign with three games over UDP, the third player behind a relay. Before each step the money of both clients is
made wrong in their own copy, and both ask the host for its world.

  held     the host keeps the copy for player 3 back (hold_world_stream with a seat): player 2 has the right money again
           while player 3 still waits, and player 3 gets its copy as soon as the hold ends
  queue    the line to player 3 takes 3 kB a second: session_seats of the host shows messages that wait for player 3 for
           seconds and none for player 2, who has had the right money for long. With the line free again nothing waits

After each step all worlds are equal.

Run:  python tools/coop_test/test_party_lines.py
"""
import sys
import time

import party

GAMES = 3
WRONG = 1234567


def funds(gc):
    return gc.ok({"cmd": "geo_state"})["funds"]


def waiting(p, seat):
    rows = p.host.ok({"cmd": "session_seats"})["seats"]
    return next(row["queue"] for row in rows if row["seat"] == seat)


def ask_for_the_world(p):
    for gc in p.clients:
        gc.ok({"cmd": "set_funds", "value": WRONG})
        gc.ok({"cmd": "force_resync"})


def main():
    with party.Party("lines", players=GAMES, relay=(2,)) as p:
        p.start_campaign("shared")
        p.slow_clock()
        right = funds(p.host)
        assert right != WRONG and [funds(gc) for gc in p.clients] == [right] * 2, "setup: the money"

        p.host.ok({"cmd": "hold_world_stream", "on": True, "seat": 2})
        ask_for_the_world(p)
        p.seat(1).wait_for("player 2 has the host's world", lambda: funds(p.seat(1)) == right or None, timeout=20, interval=0.1)
        time.sleep(1.0)
        assert funds(p.seat(2)) == WRONG, "held: player 3 has its copy although the host holds it back"
        p.host.ok({"cmd": "hold_world_stream", "on": False})
        p.seat(2).wait_for("player 3 has the host's world", lambda: funds(p.seat(2)) == right or None, timeout=20, interval=0.1)
        p.assert_worlds_equal("held")
        print("PASS held: player 2 was ready while player 3 waited", flush=True)

        p.slow(2, bytes_per_s=3000)
        ask_for_the_world(p)
        t0 = time.monotonic()
        p.seat(1).wait_for("player 2 has the host's world", lambda: funds(p.seat(1)) == right or None, timeout=20, interval=0.1)
        took = time.monotonic() - t0
        # the connection itself takes about 10 seconds of it, only then the host's own messages begin to wait
        p.host.wait_for("messages that wait for player 3 for 4 seconds",
                        lambda: waiting(p, 2)["oldestMs"] >= 4000 or None, timeout=40, interval=0.2)
        most = waiting(p, 2)
        assert most["messages"] >= 2 and most["bytes"] > 0, "queue: for player 3 waits %s" % most
        assert waiting(p, 1)["oldestMs"] < 1000, "queue: for player 2 waits %s" % waiting(p, 1)
        assert funds(p.seat(2)) == WRONG, "setup: the slow line was not slow"
        p.slow(2)
        p.seat(2).wait_for("player 3 has the host's world", lambda: funds(p.seat(2)) == right or None, timeout=60, interval=0.1)
        p.host.wait_for("nothing waits", lambda: not any(waiting(p, n)["bytes"] for n in (1, 2)) or None, timeout=20, interval=0.1)
        p.assert_worlds_equal("queue")
        print("PASS queue: player 2 was ready after %.1f s, for player 3 waited %s" % (took, most), flush=True)
    print("PASS test_party_lines", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
