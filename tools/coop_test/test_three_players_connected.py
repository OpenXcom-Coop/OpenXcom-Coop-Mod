"""test_three_players_connected.py: three games in one Shared campaign, and what one does never costs another.

One boot over TCP and one over UDP, every row in both ("tcp ..." and "udp ...").

  same_number   players 1 and 2 each give their first order, so both orders have number 1. The host works on both at
                once. Each player gets its own answer and nobody the answer of another.
  own_name      a chat line in which player 2 calls itself player 1 shows player 2 on the host and on player 1's machine,
                once on each.
  stopped       player 1's game stands still and reads nothing, while the host sends it 24 MB. The host answers every
                command at once and player 2's purchase is on both other machines within 2 seconds. After 15 seconds of
                silence the host waits for player 1.
  dropped       player 2 keeps its connection and its world. Player 1 comes back with a new game: everybody goes on, all
                worlds are equal and nothing had to be repaired.
  left          the same with a player who presses DISCONNECT, this time player 2 leaves and player 1 stays.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
Run:  python tools/coop_test/test_three_players_connected.py [tcp|udp]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
from test_join_many_players import table  # noqa: E402
from test_message_sender import chat, say  # noqa: E402
from test_order_checks import check as check_row, poll, results  # noqa: E402
from test_party_seats import buy, ordered  # noqa: E402

GAMES = 3
PISTOL, RIFLE = "STR_PISTOL", "STR_RIFLE"
over = ""   # the connection type of this boot


def check(name, ok, detail):
    check_row(over + " " + name, ok, detail)


def fails(gc):
    r = gc.ok({"cmd": "shared_stats"})
    return r["failCount"], r["lastFail"]


def close_boxes(gc):
    for _ in range(5):
        if not gc.cmd({"cmd": "coop_dialog_info"}).get("present"):
            return
        gc.cmd({"cmd": "coop_dialog_back"})
        time.sleep(0.1)


def waits_for(gc, name):
    """This machine shows a window that names the player who is not there."""
    return name in str(gc.cmd({"cmd": "coop_dialog_info"}).get("title")) or None


def same_number(p):
    before = [fails(gc)[0] for gc in p.all]
    p.host.ok({"cmd": "shared_update_defer", "on": True})
    try:
        for n in (1, 2):
            p.seat(n).ok({"cmd": "shared_cmd", "jcmd": "order_of_player_%d" % n, "baseId": 0})
        time.sleep(0.5)  # both orders are on the host now
    finally:
        p.host.ok({"cmd": "shared_update_defer", "on": False})
    poll(lambda: all(fails(p.seat(n))[0] > before[n] for n in (1, 2)), 10)
    time.sleep(0.3)      # an answer too many would arrive now
    now = [fails(gc) for gc in p.all]
    more = [f[0] - b for f, b in zip(now, before)]      # the host counts the refusals it has given
    check("same_number", more == [2, 1, 1] and all("order_of_player_%d" % n in now[n][1] for n in (1, 2))
          and not p.host.cmd({"cmd": "coop_dialog_info"}).get("present"), now)
    for gc in p.all:
        close_boxes(gc)


def own_name(p):
    say(p.seat(2), p.names[1], "who is this")
    want = [(p.names[2], "who is this")]

    def lines(n):
        return [m for m in chat(p.seat(n)) if m[1] == "who is this"]
    poll(lambda: lines(0) and lines(1), 5)
    time.sleep(0.3)
    got = [lines(n) for n in (0, 1)]
    check("own_name", got == [want, want], got)


def stopped(p):
    p.freeze(1)
    t0 = time.monotonic()
    for _ in range(24):
        p.host.ok({"cmd": "send_peer_message", "seat": 1, "message": {"state": "nothing", "fill": "x" * 1000000}})
    slowest = 0.0
    buy(p.seat(2), PISTOL, 3)
    bought = time.monotonic()
    done = None
    while time.monotonic() < bought + 3:
        t = time.monotonic()
        p.host.ok({"cmd": "geo_state"})
        slowest = max(slowest, time.monotonic() - t)
        if done is None and ordered(PISTOL, 3)(p.host) and ordered(PISTOL, 3)(p.seat(2)):
            done = time.monotonic() - bought
        time.sleep(0.05)
    check("stopped: the host answers at once", slowest < 0.5, "slowest answer %.2f s" % slowest)
    check("stopped: the others play on", done is not None and done < 2, done)
    poll(lambda: waits_for(p.host, p.names[1]), 25)
    took = time.monotonic() - t0
    check("stopped: lost after 15 seconds", waits_for(p.host, p.names[1]) and 14 <= took <= 22, "%.1f s" % took)


def gone_and_back(p, row, n, go):
    other = 3 - n
    go(n)
    poll(lambda: waits_for(p.host, p.names[n]), 20)
    title = str(p.host.cmd({"cmd": "coop_dialog_info"}).get("title"))
    check(row + ": the host waits for that player alone", p.names[n] in title and p.names[other] not in title, title)
    check(row + ": the other one stays", table(p.host) == [(0, p.names[0]), (other, p.names[other])]
          and table(p.seat(other)) == table(p.host), (table(p.host), table(p.seat(other))))
    p.rejoin(n)
    p.wait_globe()
    p.slow_clock()
    check(row + ": back on the same seat", all(table(gc) == list(enumerate(p.names)) for gc in p.all),
          [table(gc) for gc in p.all])
    buy(p.seat(n), RIFLE, 2)
    p.assert_worlds_equal(row)
    p.assert_no_desync(row)
    check(row + ": equal worlds, no repair", True, "")


def main():
    global over
    for over in sys.argv[1:] or ("tcp", "udp"):
        with party.Party("three_" + over, players=GAMES, transport=over) as p:
            p.start_campaign("shared")
            p.slow_clock()
            same_number(p)
            own_name(p)
            stopped(p)
            gone_and_back(p, "dropped", 1, p.drop)
            gone_and_back(p, "left", 2, p.leave)
            p.finish()
    failed = [name for name, ok in results if not ok]
    print(f"test_three_players_connected: {len(results) - len(failed)}/{len(results)} rows passed {failed or ''}")
    return 2 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())
