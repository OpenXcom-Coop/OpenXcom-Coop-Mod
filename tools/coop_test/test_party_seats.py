"""One player of a session is slow, silent, gone and back, and the others stay as they are (party.py).

Shared campaign, the first two steps over UDP with the last player behind a relay, the other two over TCP: a host that
listens on a UDP port for a test takes nobody in any more once its player was lost. One line per step:

  slow     an order of the last player over a line with 400 ms ping reaches everybody
  silent   its game stands still for 3 seconds, the others go on answering, and it goes on without a repair
  dropped  its game is killed: the host waits for it, its seat stays its own, a new game takes the seat again
  left     the player presses DISCONNECT and joins again under the same name

After every step all worlds are equal. The file runs with two players. OXC_PARTY_PLAYERS=3 and 4 run it with more, when
the build takes them in.

Run:  python tools/coop_test/test_party_seats.py
"""
import sys
import time

import party
import session

GAMES = 2
PISTOL, RIFLE = "STR_PISTOL", "STR_RIFLE"


def buy(gc, item, count):
    r = gc.cmd({"cmd": "buy", "item": item, "count": count})
    assert r.get("ok"), "the purchase was refused: %s" % r


def ordered(item, count):
    return lambda gc: party.transfers(gc, item) == count


def waits_for(p, name):
    """The host shows a waiting window that names the player who is not there."""
    d = p.host.cmd({"cmd": "coop_dialog_info"})
    return name in " ".join(str(d.get(k)) for k in ("title", "text", "body", "lines")) or None


def slow_and_silent():
    with party.Party("seats", players=GAMES, relay=(party.players_of(GAMES) - 1,)) as p:
        last = p.players - 1
        p.start_campaign("shared")
        p.slow_clock()

        p.slow(last, delay_ms=200)
        t0 = time.monotonic()
        buy(p.seat(last), PISTOL, 3)
        p.wait_all("the pistols are ordered", ordered(PISTOL, 3), timeout=20)
        took = time.monotonic() - t0
        assert took >= 0.4, "the order took %.2f s over a line with 0.4 s ping: the relay is not used" % took
        p.slow(last)
        p.assert_worlds_equal("slow")
        print("PASS slow: the order was everywhere after %.2f s" % took, flush=True)

        p.freeze(last)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            for n in range(last):
                assert p.seat(n).cmd({"cmd": "geo_state"}).get("ok")
            time.sleep(0.1)
        p.thaw(last)
        p.wait_globe()
        buy(p.host, RIFLE, 2)
        p.wait_all("the rifles are ordered", ordered(RIFLE, 2))
        p.assert_worlds_equal("silent")
        p.assert_no_desync("silent")
        print("PASS silent: 3 s without a sign, nobody was lost", flush=True)

        p.finish()


def gone_and_back():
    with party.Party("seats", players=GAMES, transport="tcp") as p:
        last = p.players - 1
        p.start_campaign("shared")
        p.slow_clock()
        buy(p.seat(last), PISTOL, 3)
        p.wait_all("the pistols are ordered", ordered(PISTOL, 3))
        for step, go in (("dropped", p.drop), ("left", p.leave)):
            go(last)
            assert not p.has_seat(last) and len(p.all) == last
            p.host.wait_for("the host waits for %s" % p.names[last], lambda: waits_for(p, p.names[last]), timeout=60)
            p.rejoin(last)
            p.wait_globe()
            p.slow_clock()
            assert p.seat(last).cmd({"cmd": "get_coop"})["localSeat"] == last
            p.assert_worlds_equal(step)
            print("PASS %s: seat %d is back" % (step, last), flush=True)
        p.wait_all("the pistols are still ordered", ordered(PISTOL, 3))
        for c in p.clients:
            session.assert_client_zero_disk(c.user_dir)
        return p.players


def main():
    slow_and_silent()
    players = gone_and_back()
    print("PASS test_party_seats with %d players" % players, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
