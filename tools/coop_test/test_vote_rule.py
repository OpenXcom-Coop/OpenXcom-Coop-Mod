"""What the answers of two, three and four players add up to, as a table. One game, no campaign, no partner.

  firstYes   a landing in a Shared campaign: one YES is enough, NO needs everybody.
  allYes     giving up a battle, the final mission: YES needs everybody, one NO is enough.
  majority   the other votes: YES needs more than half of the players who are asked.

A player who has not answered is waited for, unless the others have decided already. Also asks the question with nobody
in the list: allYes is a YES then, because nobody is left to ask.

  * PASS (exit 0): every row holds.
  * FAIL (exit 2): a row gives another result.

Run:  py -3 tools/coop_test/test_vote_rule.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

_, N, Y = -1, 0, 1
ROWS = [    # answers, firstYes, allYes, majority
    ([], "no", "yes", "no"),
    ([_], "open", "open", "open"),
    ([Y], "yes", "yes", "yes"),
    ([N], "no", "no", "no"),
    ([_, _], "open", "open", "open"),
    ([Y, _], "yes", "open", "open"),
    ([_, Y], "yes", "open", "open"),
    ([N, _], "open", "no", "no"),
    ([_, N], "open", "no", "no"),
    ([Y, Y], "yes", "yes", "yes"),
    ([Y, N], "yes", "no", "no"),
    ([N, Y], "yes", "no", "no"),
    ([N, N], "no", "no", "no"),
    ([_, _, _], "open", "open", "open"),
    ([Y, _, _], "yes", "open", "open"),
    ([N, _, _], "open", "no", "open"),
    ([N, N, _], "open", "no", "no"),
    ([Y, Y, _], "yes", "open", "yes"),
    ([Y, Y, N], "yes", "no", "yes"),
    ([Y, N, _], "yes", "no", "open"),
    ([Y, N, N], "yes", "no", "no"),
    ([Y, Y, Y], "yes", "yes", "yes"),
    ([N, N, N], "no", "no", "no"),
    ([_, _, _, _], "open", "open", "open"),
    ([Y, Y, _, _], "yes", "open", "open"),
    ([Y, Y, Y, _], "yes", "open", "yes"),
    ([Y, Y, N, N], "yes", "no", "no"),
    ([N, N, _, _], "open", "no", "no"),
    ([N, N, N, _], "open", "no", "no"),
    ([N, _, _, _], "open", "no", "open"),
    ([Y, Y, Y, N], "yes", "no", "yes"),
    ([Y, Y, Y, Y], "yes", "yes", "yes"),
    ([N, N, N, N], "no", "no", "no"),
]


def main():
    gc = GameClient("vote", None, make_user_dir("vote_rule"))
    try:
        gc.spawn()
        gc.connect()
        rows = [(rule, answers, want[i]) for answers, *want in ROWS for i, rule in enumerate(("firstYes", "allYes", "majority"))]
        got = gc.ok({"cmd": "vote_rule", "rows": [{"rule": r, "answers": a} for r, a, _w in rows]})["results"]
    finally:
        shutdown_clients(gc)
    bad = 0
    for (rule, answers, want), result in zip(rows, got):
        if result != want:
            bad += 1
            print("FAIL %s %s: %s (want %s)" % (rule, answers, result, want))
    print("%d rows, %d wrong" % (len(rows), bad), flush=True)
    return 0 if len(got) == len(rows) and not bad else 2


if __name__ == "__main__":
    sys.exit(main())
