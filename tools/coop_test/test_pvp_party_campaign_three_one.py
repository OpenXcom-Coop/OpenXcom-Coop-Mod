"""Two whole months of a PvP campaign with four players: three X-COM players against the host, who plays the aliens.

The campaign of test_pvp_party_campaign.py, where the steps are explained, in its layout three_one. Exit 0 only when every
cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_campaign_three_one.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_pvp_party_campaign as campaign  # noqa: E402

GAMES = 4

if __name__ == "__main__":
    campaign.play("three_one")
