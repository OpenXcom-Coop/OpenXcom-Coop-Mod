"""PvP campaigns with four players: two X-COM players against two alien players, and three against one.

Red before the change: the campaign has one wallet and one research list, and it starts after the first X-COM base.

Layouts, one campaign each. The alien seats are not the last ones, so a share or an owner that is counted by the seat
instead of by the place among the X-COM players shows:
  two_two    the host and seat 3 play the aliens, seats 1 and 2 play X-COM
  three_one  seat 1 plays the aliens, seats 0, 2 and 3 play X-COM
  three_one_alien_host  the host plays the aliens, seats 1, 2 and 3 play X-COM

Rows and cells as in test_pvp_party_two_xcom.py (pvp_party.Rows). With three X-COM players the 14 places of a Skyranger
are 5, 5 and 4, and the craft's own player is dealt to first: each of them starts with 5 soldiers aboard.
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_four.py [layout ...]   (default: all three)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pvp_party  # noqa: E402

GAMES = 4
LAYOUTS = {"two_two": (0, 3), "three_one": (1,), "three_one_alien_host": (0,)}


if __name__ == "__main__":
    pvp_party.run_layouts("pvp_four", GAMES, LAYOUTS, sys.argv[1:])
