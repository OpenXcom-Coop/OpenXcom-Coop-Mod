"""In a SHARED campaign with three players every order counts for the player who gave it, and only that player reads the
host's answer.

Every machine numbers its own orders from 1. So the host has to know whose order it works on, and an answer that went to
everybody would close the screen of another player who waits for the same number, or show a box for somebody else's order.

One SHARED campaign. Each row runs for player 3 with player 2 as the one who looks on, then the other way round.
  hire        the actor hires a soldier: it belongs to the actor's seat on every machine.
  own_soldier the actor renames its own first soldier: every machine shows the new name.
  no          the actor orders more than the money buys: the actor counts one refusal and has the box with the reason.
              No other client counts a refusal, nobody else has a box.
  yes_and_no  the actor sells and the other one buys for more money than there is. Both orders have the same number, and
              the host holds them back until both are given. The actor's screen closes and the sale is on every machine.
              The other one's screen stays open under the box with the reason. Nobody else has a box.

EVIDENCE line per row, then PASS / FAIL. Exit 0 iff every row passes, else 1.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from shared_players import (Rows, STAY_S, boxes, close_boxes, in_transit, open_list, order_stats, seats,  # noqa: E402
                            set_funds, soldiers, soldiers_of, stack, stock, until)

GAMES = 3

ITEM, OTHER_ITEM = "STR_RIFLE", "STR_PISTOL"
SELL_OK, BUY_OK = "Sell/Sack", "OK"


def refused(p, before):
    """{seat: [refusals since `before`, open boxes]}. The host also counts the refusals it sends, so its count reads None."""
    return {n: [order_stats(p.seat(n))["failCount"] - before[n] if n else None, boxes(p.seat(n))] for n in seats(p)}


def only(p, seat):
    """What `refused` reads when only the player of `seat` was refused."""
    return {n: [(1 if n == seat else 0) if n else None, 1 if n == seat else 0] for n in seats(p)}


def counts(p):
    return {n: order_stats(p.seat(n))["failCount"] for n in seats(p)}


def row_hire(r, p, actor, other):
    before = in_transit(p.host)
    p.seat(actor).ok({"cmd": "buy", "kind": "soldier", "item": "STR_SOLDIER", "count": 1})
    want = sorted(before + [actor])
    ok = until(lambda: all(in_transit(gc) == want for gc in p.all))
    r.check(f"hire by seat {actor}", ok, {"want": want, "owners": [in_transit(gc) for gc in p.all]})


def row_own_soldier(r, p, actor, other):
    mine, name = soldiers_of(p.seat(actor), actor)[0], f"Named By {actor}"
    p.seat(actor).ok({"cmd": "soldier_rename", "soldierId": mine, "name": name})
    ok = until(lambda: all(soldiers(gc).get(mine) == (actor, name) for gc in p.all))
    r.check(f"own soldier of seat {actor}", ok, {"soldier": mine, "all": [soldiers(gc).get(mine) for gc in p.all]})


def row_no(r, p, actor, other):
    before = counts(p)
    p.seat(actor).ok({"cmd": "buy", "item": ITEM, "count": 100000})
    until(lambda: boxes(p.seat(actor)))
    time.sleep(STAY_S)  # a box on another machine would open now
    got = refused(p, before)
    r.check(f"no for seat {actor}", got == only(p, actor), {"refusals and boxes by seat": got})
    close_boxes(p)


def last_order(gc):
    return order_stats(gc)["lastOrder"]


def same_number(p, actor, other):
    """The machine that gave fewer orders so far renames an own soldier until both have given the same number."""
    late, ahead = sorted((actor, other), key=lambda n: last_order(p.seat(n)))
    gc, mine = p.seat(late), soldiers_of(p.seat(late), late)[0]
    while last_order(gc) < last_order(p.seat(ahead)):
        gc.ok({"cmd": "soldier_rename", "soldierId": mine, "name": f"Number {last_order(gc) + 1}"})


def row_yes_and_no(r, p, actor, other):
    a, b = p.seat(actor), p.seat(other)
    same_number(p, actor, other)
    had, funds, before = stock(p.host, ITEM), p.host.ok({"cmd": "geo_state"})["funds"], counts(p)
    open_list(a, "sell", "SellState", ITEM, 1)
    open_list(b, "purchase", "PurchaseState", OTHER_ITEM, 20)
    set_funds(p, 1000)
    p.host.ok({"cmd": "shared_update_defer", "on": True})
    try:
        session.click_widget_ready(a, SELL_OK)
        session.click_widget_ready(b, BUY_OK)
        numbers = [last_order(a), last_order(b)]
        time.sleep(0.5)
    finally:
        p.host.ok({"cmd": "shared_update_defer", "on": False})
    sold = until(lambda: all(stock(gc, ITEM) == had - 1 for gc in p.all))
    until(lambda: boxes(b))
    time.sleep(STAY_S)
    got, screens = refused(p, before), {actor: stack(a), other: stack(b)}
    r.check(f"yes for seat {actor}, no for seat {other}",
            numbers[0] == numbers[1] and sold and got == only(p, other) and "SellState" not in screens[actor]
            and "PurchaseState" in screens[other],
            {"order numbers": numbers, "sold everywhere": sold, "refusals and boxes by seat": got, "screens": screens})
    close_boxes(p)
    p.each({"cmd": "close_screens"})
    set_funds(p, funds)


def main():
    with party.Party("sporders", players=GAMES) as p:
        p.start_campaign("shared")
        p.slow_clock()
        r = Rows()
        for actor, other in [(2, 1), (1, 2)] if p.has_seat(2) else [(1, 0)]:
            for row in (row_hire, row_own_soldier, row_no, row_yes_and_no):
                r.run(f"{row.__name__} {actor}", row, p, actor, other)
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
