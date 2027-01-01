"""Campaigns of two players on two sides.

  XA  the host plays X-COM, the second player the aliens.
  AX  the host plays the aliens, the second player X-COM.

For each: sides and bases, a UFO on the aliens' globes, orders refused by the player who sent them, a base defence that
needs everybody's OK, its battle, one month. See team_campaign.py.

Run:  python tools/coop_test/test_teams_campaign_two.py [XA AX]
Exit 0 = every step of every campaign passes; 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import team_campaign  # noqa: E402


def main():
    bad = []
    for split in sys.argv[1:] or ("XA", "AX"):
        bad += team_campaign.play(f"teamcamp2_{split}", split)
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
