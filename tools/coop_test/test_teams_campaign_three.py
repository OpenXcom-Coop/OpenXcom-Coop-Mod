"""Campaigns of one X-COM player against two alien players.

  XAA  the host plays X-COM.
  AXA  the host plays the aliens, seat 1 plays X-COM, seat 2 is the second alien player.

For each: sides and bases, a UFO on the aliens' globes, orders refused by the player who sent them, a base defence that
needs everybody's OK, its battle, one month. See team_campaign.py.

Run:  python tools/coop_test/test_teams_campaign_three.py [XAA AXA]
Exit 0 = every step of every campaign passes; 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import team_campaign  # noqa: E402

GAMES = 3


def main():
    bad = []
    for split in sys.argv[1:] or ("XAA", "AXA"):
        bad += team_campaign.play(f"teamcamp3_{split}", split)
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
