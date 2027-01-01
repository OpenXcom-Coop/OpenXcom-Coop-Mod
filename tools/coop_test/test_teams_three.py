"""test_teams_three.py: custom battles of three players on two sides, and all three on the aliens.

  XXA  the host and seat 1 play X-COM against seat 2. Seat 1 gives up: only the host is asked, X-COM leaves.
  XAA  the host plays X-COM against two. Seat 2 gives up: only seat 1 is asked, the aliens surrender.
  AXX  the host plays the aliens against two.
  AAX  the host and seat 1 play the aliens against seat 2. Seat 1 gives up.
  AAA  all three play the aliens, the computer runs X-COM.

For each: every machine knows every side, units per player (aliens dealt in turn, rank by rank), allies see the same,
the order of the turns, scanner marks, chat and gifts stay on one side, equal hashes, the vote, the result per player.
See team_battle.py.

Run:  python tools/coop_test/test_teams_three.py [XXA ...]
Exit 0 = every check of every battle passes; 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import team_battle

GAMES = 3
ASKER = {"XXA": 1, "XAA": 2, "AXX": 2, "AAX": 1, "AAA": 2}


def main():
    bad = []
    for split in sys.argv[1:] or ASKER:
        bad += team_battle.play(f"teams3_{split}", split, ASKER[split])
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
