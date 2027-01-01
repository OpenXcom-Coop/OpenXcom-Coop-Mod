"""Custom battles of two players in every split, with the checks that the battles of three and four players use.

  XA  the host plays X-COM, the second player the aliens and surrenders.
  AX  the host plays the aliens, the second player X-COM and leaves.
  AA  both play the aliens, the computer runs X-COM.

For each: every machine knows every side, units per player, what each side sees, the order of the turns, scanner marks,
chat and gifts, equal hashes, the end and the result per player. See team_battle.py.

Run:  python tools/coop_test/test_teams_two.py [XA AX AA]
Exit 0 = every check of every battle passes; 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import team_battle  # noqa: E402

SILENT_SKIP = "has one player on each side, a silent third one is an ally of X-COM. test_teams_three.py has the rows for that"


def main():
    bad = []
    for split in sys.argv[1:] or ("XA", "AX", "AA"):
        bad += team_battle.play(f"teams2_{split}", split, 1)
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
