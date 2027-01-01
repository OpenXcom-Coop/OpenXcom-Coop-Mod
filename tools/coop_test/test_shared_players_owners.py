"""In a SHARED campaign with four players every soldier belongs to the same player on every machine, from the start on.

One SHARED campaign with the mod Coop_GeoEvent_Test.
  start_deal   the eight starting soldiers are dealt to all players, as evenly as it goes, the same on every machine.
  event        an event brings two soldiers: each belongs to a player, the same one on every machine.
  gift         player 2 gives a soldier to player 3 while the host and player 4 look at their Sell screens: the soldier
               belongs to player 3 on every machine. Player 3 reads who gave which soldier, nobody else gets a window,
               and the Sell screens stay.
  wrong_owner  player 4's machine has a wrong owner for one soldier: that machine asks for a repair and gets it. Players 2
               and 3, both with the Sell screen open, keep their screen and their amounts. They ask for nothing.

EVIDENCE line per row, then PASS / FAIL. Exit 0 iff every row passes, else 1.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
from shared_players import (Rows, STAY_S, answer_reports, open_list, seats, soldiers, soldiers_of, stack, until)  # noqa: E402

GAMES = 4

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_GeoEvent_Test")
EVENT, ITEM = "STR_GEOEV_EV_TRANSFER", "STR_RIFLE"
REPAIR_S = 30   # the check waits 3 s before it asks, the world itself comes in under a second


def shares(gc, p):
    return [len(soldiers_of(gc, n)) for n in seats(p)]


def row_start_deal(r, p):
    n = len(seats(p))
    first = soldiers(p.host)
    want = [len(first) // n + (1 if i < len(first) % n else 0) for i in range(n)]
    got = [shares(gc, p) for gc in p.all]
    r.check("start_deal", len(first) == 8 and all(sorted(g, reverse=True) == want for g in got)
            and all(soldiers(gc) == first for gc in p.all), {"want": want, "soldiers of each seat": got})


def row_event(r, p):
    before = set(soldiers(p.host))
    p.host.ok({"cmd": "spawn_event", "name": EVENT})
    p.skip_minutes(26 * 60)  # an hour until the event, then 24 for the way
    p.wait_globe()
    came = lambda gc: {i: owner for i, (owner, _name) in soldiers(gc).items() if i not in before}  # noqa: E731
    ok = until(lambda: len(came(p.host)) == 2 and all(came(gc) == came(p.host) for gc in p.all))
    got = [came(gc) for gc in p.all]
    r.check("event", ok and all(owner in seats(p) for g in got for owner in g.values()), {"owners by soldier": got})


def row_gift(r, p):
    giver, receiver = (1, 2) if p.has_seat(2) else (1, 0)
    lookers = [n for n in seats(p) if n not in (giver, receiver)]
    for n in lookers:
        open_list(p.seat(n), "sell", "SellState", ITEM, 1)
    sid = soldiers_of(p.host, giver)[0]
    p.seat(giver).ok({"cmd": "gift", "name": soldiers(p.host)[sid][1], "owner": receiver})
    ok = until(lambda: all(soldiers(gc)[sid][0] == receiver for gc in p.all))
    time.sleep(STAY_S)  # a window on another machine would open now
    stacks = {n: stack(p.seat(n)) for n in seats(p)}
    windows = {n: p.seat(n).ok({"cmd": "get_notices"})["messages"] for n in seats(p)}
    told = [n for n in windows if windows[n]]
    named = len(windows[receiver]) == 1 and all(x in windows[receiver][0] for x in (p.names[giver], soldiers(p.host)[sid][1]))
    r.check("gift", ok and told == [receiver] and named and all(stacks[n][-1] == "SellState" for n in lookers),
            {"soldier": sid, "owners": [soldiers(gc)[sid][0] for gc in p.all], "windows": windows, "stacks": stacks})
    for n in told:
        p.seat(n).ok({"cmd": "dismiss_notice"})
    p.each({"cmd": "close_screens"}, seats=lookers)
    p.wait_globe()


def row_wrong_owner(r, p):
    victim = seats(p)[-1]
    others = [n for n in seats(p) if n not in (0, victim)]  # the host's check goes out while it is on the globe
    for gc in p.all:
        gc.ok({"cmd": "shared_reset_resync_stats"})
    for n in others:
        open_list(p.seat(n), "sell", "SellState")
    if others:
        p.seat(others[-1]).ok({"cmd": "screen_set_amount", "item": ITEM, "amount": 2})
    sid = soldiers_of(p.host, 0)[0]
    p.seat(victim).ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": victim})
    ok = until(lambda: soldiers(p.seat(victim)).get(sid, (None,))[0] == 0, REPAIR_S)
    time.sleep(STAY_S)
    asked = {n: p.seat(n).ok({"cmd": "shared_resync_stats"})["requests"] for n in seats(p)}
    stacks = {n: stack(p.seat(n)) for n in others}
    rows = {n: [row["cells"] for row in p.seat(n).ok({"cmd": "screen_rows"})["rows"] if row.get("item") == ITEM]
            for n in others}
    r.check("wrong_owner", ok and asked == {n: 1 if n in (0, victim) else 0 for n in seats(p)}
            and all(s[-1] == "SellState" for s in stacks.values()) and all("2" in v[0] for v in rows.values()),
            {"soldier": sid, "asked (host: served)": asked, "stacks of the others": stacks, "their rows": rows})
    p.each({"cmd": "close_screens"}, seats=others)
    answer_reports(p)
    p.repair_was_wanted()


def main():
    with party.Party("spowners", players=GAMES, mods=(MOD,)) as p:
        p.start_campaign("shared")
        p.slow_clock()
        r = Rows()
        for row in (row_start_deal, row_event, row_gift, row_wrong_owner):
            r.run(row.__name__, row, p)
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
