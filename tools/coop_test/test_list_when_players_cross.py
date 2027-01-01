"""Three players of a Shared campaign on one Sell list, and two things happen at the same time.

  leaves   The second player leaves the game while the third one's click is under way. The others wait, their lists stay
           open under the waiting window and keep every mark, also the click that reaches the host while it waits. When the
           second player is back, the lists are on top again without that name, and a change is on both. The second player
           opens the list: the same amounts and signs as on the other screens. That player's OK sells everything once.
  ok       The third player has a slow line. While its click is under way, the second player presses OK.
             another row: the OK sells what the host's list held, the mark that comes later stands on the new list.
             the same row: three rifles are sold, and the third player's one more is one rifle on the new list.
             held button: the same with several clicks, some before and some after the OK. Sold and marked together are
             what the third player's screen showed.
             two OKs: the third player's OK for the list that the second one has sold already sells nothing, also not what
             the host has marked since.

  * PASS (exit 0) or FAIL (exit 1) with what each machine shows.

Run:  python tools/coop_test/test_list_when_players_cross.py [leaves] [ok]
"""
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
import test_list_of_all_players as lists  # noqa: E402
import test_shared_list_marks as marks  # noqa: E402
import test_shared_page3 as p3  # noqa: E402
import test_shared_selection as selection  # noqa: E402
from test_list_of_all_players import PISTOL, RIFLE, amounts, check, state, until  # noqa: E402

GAMES = 3
DELAY_MS = 500      # the slow line, each way
LEAVE_MS = 1500     # the same while a player leaves


def start(tag, **kw):
    p = party.Party(tag, players=GAMES, **kw)
    try:
        p.start_campaign("shared")
        p.slow_clock()
        for gc in p.clients + [p.host]:
            for item in (RIFLE, PISTOL):
                gc.ok({"cmd": "give_items", "item": item, "count": 60, "base": lists.BASE})
    except BaseException:
        print("PARTY %s: %s" % (tag, p.describe()), flush=True)
        p.close()
        raise
    return p


def signs(gc, _seat=None):
    gc.ok({"cmd": "screen_rows", "show": RIFLE})
    return marks.marks(marks.rows(gc), RIFLE)


def stocks(gc, _seat=None):
    return state(gc)[:2]


def waits(gc, _seat=None):
    """The list with the waiting window over it, and the players whom the window names."""
    return session.states_stripped(gc)[-2:], gc.cmd({"cmd": "coop_dialog_info"}).get("title")


def rows(gc, _seat=None):
    return selection.sel_rows(gc, selection.SEL_KEY)


def leaves():
    with start("crossleave", relay=(2,)) as p:
        everybody, stay = [0, 1, 2], [0, 2]
        lists.open_list(p)
        for n in everybody:
            p3.set_amount(p.seat(n), n + 1, item=RIFLE)
            until(p, amounts, lambda _: [n + 1, 0], everybody)
        gone = p.seat(1)
        p.slow(2, delay_ms=LEAVE_MS)
        p3.set_amount(p.seat(2), 2, item=PISTOL)
        p.leave(1)
        p.host.wait_for("the host waits", lambda: session.top_state(p.host) == "CoopState" or None, timeout=30, interval=0.02)
        before = rows(p.host)
        check("leaves: the click is still under way when the host waits",
              [] if before == {"i:" + RIFLE: 3} else [f"the host's list has {before}"])
        want = {"i:" + RIFLE: 3, "i:" + PISTOL: 2}
        check("leaves: the others wait, their lists keep the marks and the click that came late",
              until(p, waits, lambda _: (["SellState", "CoopState"], f"Waiting for {p.names[1]} to reconnect..."), stay, 30)
              + until(p, lists.viewers, lambda _: stay, stay) + until(p, rows, lambda _: want, stay))
        p.slow(2)
        p.rejoin(1, wait=False)

        def back():
            for gc in p.all:
                if session.has_state(gc, "Profile"):
                    gc.cmd({"cmd": "profile_ok"})
                elif session.top_state(gc) == "CoopState" and gc.cmd({"cmd": "coop_dialog_info"}).get("backVisible") is True:
                    gc.cmd({"cmd": "coop_dialog_back"})
            return session.top_state(gone) == "GeoscapeState" and session.top_state(p.host) in ("SellState", "GeoscapeState")
        p.host.wait_for("the second player is back", lambda: back() or None, timeout=60, interval=0.2)
        check("leaves: the lists of the others are on top again with every mark, without that name", until(
            p, lambda gc, _: session.top_state(gc), lambda _: "SellState", stay) + until(p, amounts, lambda _: [3, 2], stay)
            + lists.names(p, stay))
        p3.set_amount(p.seat(2), 4, item=PISTOL)
        check("leaves: a change after the return is on both lists", until(p, amounts, lambda _: [3, 4], stay))
        gone.ok({"cmd": "open_screen", "screen": "sell", "base": lists.BASE})
        check("leaves: back on the list, three equal screens", until(p, amounts, lambda _: [3, 4], everybody)
              + until(p, lists.viewers, lambda _: everybody, everybody) + until(p, signs, lambda _: everybody, everybody)
              + lists.names(p, everybody))
        had = stocks(p.host)
        p3.click(gone, "Sell/Sack")
        sold = [had[0] - 3, had[1] - 4]
        bad = until(p, stocks, lambda _: sold, everybody) + until(p, amounts, lambda _: [0, 0], stay)
        time.sleep(1)
        check("leaves: that player's OK sells everything once", bad + until(p, stocks, lambda _: sold, everybody, 0))
        for n in stay:
            p3.click(p.seat(n), "Cancel")
        p.wait_globe()
        p.assert_worlds_equal("after the return")


def crossing(p, what, before, click, first, want_left, want_sold):
    """Everybody has the list with `before` on it. The third player's `click` is under way, then `first` acts on the host's
    side. What is sold and what the lists show then, on every machine."""
    lists.open_list(p)
    for item, n in before.items():
        p3.set_amount(p.seat(1), n, item=item)
    now = [before.get(RIFLE, 0), before.get(PISTOL, 0)]
    bad = until(p, amounts, lambda _: now, [0, 1, 2])
    had = stocks(p.host)
    p.slow(2, delay_ms=DELAY_MS)
    click(p.seat(2))
    first()
    time.sleep(4 * DELAY_MS / 1000.0)
    p.slow(2)
    sold = lambda gc, _: [a - b for a, b in zip(had, stocks(gc))]
    bad += [f"sold: {b}" for b in until(p, sold, lambda _: want_sold, [0, 1, 2], 5)]
    open_lists = [n for n in (0, 1, 2) if session.top_state(p.seat(n)) == "SellState"]
    bad += [f"marked: {b}" for b in until(p, amounts, lambda _: want_left, open_lists, 5)]
    if 0 not in open_lists:
        bad.append("the host's list is closed")
    check(f"ok, {what}", bad)
    for n in open_lists:
        p3.click(p.seat(n), "Cancel")
    p.wait_globe()
    until(p, lambda gc, _: selection.sel(gc, selection.SEL_KEY), lambda _: None, [0, 1, 2])


def ok():
    with start("crossok", relay=(2,)) as p:
        press = lambda n: (lambda: p3.click(p.seat(n), "Sell/Sack"))
        set_to = lambda item, *steps: (lambda gc: [p3.set_amount(gc, n, item=item) for n in steps])

        def late_ok():
            time.sleep(0.1)
            press(1)()
        crossing(p, "another row", {RIFLE: 3}, set_to(PISTOL, 2), late_ok, [0, 2], [3, 0])
        crossing(p, "the same row", {RIFLE: 3}, set_to(RIFLE, 4), late_ok, [1, 0], [3, 0])

        def held():
            time.sleep(DELAY_MS / 1000.0 + 0.15)        # the first clicks have reached the host
            press(1)()
        sold = {}

        def clicks(gc):
            for n in range(4, 16):
                p3.set_amount(gc, n, item=RIFLE)
                time.sleep(0.1)
        lists.open_list(p)
        p3.set_amount(p.seat(1), 3, item=RIFLE)
        until(p, amounts, lambda _: [3, 0], [0, 1, 2])
        had = stocks(p.host)
        p.slow(2, delay_ms=DELAY_MS)
        hand = threading.Thread(target=clicks, args=(p.seat(2),))
        hand.start()
        held()
        hand.join()
        time.sleep(4 * DELAY_MS / 1000.0)
        p.slow(2)
        for n in (0, 2):
            sold[n] = [had[0] - stocks(p.seat(n))[0], amounts(p.seat(n))[0]]
        good = all(a + b == 15 and a > 3 and b > 0 for a, b in sold.values()) and sold[0] == sold[2]
        check("ok, held button", [] if good else [f"[sold, still marked] by seat {sold}: together 15 on both, each above 0"])
        for n in (0, 2):
            p3.click(p.seat(n), "Cancel")
        p.wait_globe()

        def host_marks():
            press(1)()
            p.host.wait_for("the sale", lambda: amounts(p.host) == [0, 0] or None, timeout=10, interval=0.02)
            p3.set_amount(p.host, 2, item=PISTOL)
        crossing(p, "two OKs", {RIFLE: 3}, lambda gc: p3.click(gc, "Sell/Sack"), host_marks, [0, 2], [3, 0])
        p.assert_worlds_equal("after the crossings")


def main():
    for name in sys.argv[1:] or ["leaves", "ok"]:
        t0 = time.time()
        try:
            {"leaves": leaves, "ok": ok}[name]()
        except (AssertionError, TimeoutError, RuntimeError) as e:
            check(f"{name}: the run", [f"{type(e).__name__}: {e}"])
        print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    if lists.fails:
        print("FAILED: " + ", ".join(lists.fails))
        sys.exit(1)
    print("PASS: nothing is lost or sold twice when the players cross")


if __name__ == "__main__":
    main()
