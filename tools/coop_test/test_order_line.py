"""Whose order is next when three or four players order at the same time, as a table. One game, no battle.

Whoever has waited longest has the next order alone for one second. A player who does not use it lets the others go
first and keeps the place. A player whose order was answered or given up leaves the line.

  * PASS (exit 0): every step gives the wanted result.
  * FAIL (exit 2): a step gives another result.

Run:  py -3 tools/coop_test/test_order_line.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

W, L, P, M = "wait", "leave", "pass", "may"
CASES = {
    "nobody waits, everybody may order": [
        ((M, 0), True), ((M, 3), True), ((P, True, 0), -1)],
    "the one who waits longest is next, a second refusal keeps the place": [
        ((W, 2), [2]), ((W, 0), [2, 0]), ((W, 1), [2, 0, 1]), ((W, 2), [2, 0, 1]),
        ((M, 2), True), ((M, 0), False), ((M, 1), False), ((M, 3), False),
        ((P, False, 0), -1), ((P, True, 10), 2), ((P, True, 20), -1),
        ((L, 2), [0, 1]), ((M, 0), True), ((M, 2), False), ((P, False, 30), -1), ((P, True, 40), 0),
        ((L, 0), [1]), ((P, True, 50), 1), ((L, 1), []), ((M, 3), True)],
    "a player who is late lets the next one go first and keeps the place": [
        ((W, 1), [1]), ((W, 2), [1, 2]), ((P, True, 5000), 1), ((P, True, 5999), -1), ((M, 2), False),
        ((P, True, 6000), 2), ((M, 2), True), ((M, 1), True), ((M, 3), False),
        ((L, 2), [1]), ((P, False, 6100), -1), ((W, 2), [1, 2]), ((M, 2), False), ((P, True, 7000), 1)],
    "everybody is late: the next order is free": [
        ((W, 1), [1]), ((P, True, 100), 1), ((P, True, 1100), -1), ((M, 0), True), ((M, 1), True)],
    "the time starts again after an action": [
        ((W, 3), [3]), ((P, True, 100), 3), ((P, False, 900), -1), ((P, True, 2000), 3), ((P, True, 2999), -1), ((M, 0), False)],
    "the clock passes its end": [
        ((W, 1), [1]), ((P, True, 4294967000), 1), ((P, True, 100), -1), ((M, 2), False), ((P, True, 704), -1), ((M, 2), True)],
    "the first one gives up": [
        ((W, 1), [1]), ((W, 3), [1, 3]), ((P, True, 100), 1), ((L, 1), [3]), ((P, True, 200), 3)],
    "another one gives up, the time of the first one goes on": [
        ((W, 1), [1]), ((W, 3), [1, 3]), ((P, True, 100), 1), ((L, 3), [1]), ((P, True, 200), -1), ((M, 0), False)],
}


def main():
    gc = GameClient("line", None, make_user_dir("order_line"))
    bad = count = 0
    try:
        gc.spawn()
        gc.connect()
        for name, steps in CASES.items():
            got = gc.ok({"cmd": "order_line", "steps": [list(step) for step, _want in steps]})["results"]
            assert len(got) == len(steps), got
            for n, ((step, want), result) in enumerate(zip(steps, got)):
                count += 1
                if type(result) is not type(want) or result != want:
                    bad += 1
                    print("FAIL %s, step %d %s: %s (want %s)" % (name, n + 1, step, result, want))
    finally:
        shutdown_clients(gc)
    print("%d steps, %d wrong" % (count, bad), flush=True)
    return 0 if not bad else 2


if __name__ == "__main__":
    sys.exit(main())
