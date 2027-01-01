"""A custom battle with four players on the X-COM side: the start of test_party_battle_start, the three rounds, the gift
and the page after the battle of test_party_battle_rounds, and the order of the turns of test_party_battle_turns, each
with four games. Four games fill a machine with four processors, so this file runs alone.

Run:  python tools/coop_test/test_party_battle_four.py [start | rounds | turns]
Exit 0 = pass, 1 = fail.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_party_battle_rounds as rounds  # noqa: E402
import test_party_battle_start as start  # noqa: E402
import test_party_battle_turns as turns  # noqa: E402

GAMES = 4
PARTS = {"start": start.main, "rounds": rounds.main, "turns": turns.main}


def main():
    wrong = [name for name in (sys.argv[1:] or PARTS) if PARTS[name](GAMES) != 0]
    print(f"\ntest_party_battle_four: {'FAILED: ' + ', '.join(wrong) if wrong else 'PASSED'}")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
