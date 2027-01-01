"""PvP campaign with two X-COM players and one alien player: each X-COM player has a base, a wallet and a research list
of its own.

Red before the change: the campaign has one wallet and one research list, and it starts after the first X-COM base.

Layouts, one campaign each:
  host_xcom    seats 0 and 1 play X-COM, seat 2 plays the aliens
  host_aliens  the host plays the aliens, seats 1 and 2 play X-COM

Rows and cells (pvp_party.Rows). n is the number of X-COM players:
  start     waits          while the last X-COM player has no base, no other game is on the globe and no BEGIN is shown
            bases          every machine: one base per X-COM player, owned by that player, none of an alien player
            wallets        every machine: (country funding - (own base's upkeep - pay of its staff)) / n for each X-COM
                           player, no wallet for an alien player
            shown          each X-COM player sees its own wallet, an alien player $1,000
            crews          each first Skyranger carries at most its owner's share of the 14 places
  orders    own_wallet     every X-COM player buys 3 rifles, the last one first: each order costs only its own wallet
            alien_refused  a purchase of an alien player for every base is refused and costs nobody anything
  lobby     own_money      every X-COM player reads in the lobby's lines what each X-COM player really has
  research  own_list       the last X-COM player's project ends: only that player's list has the topic, on every machine
            windows        only that player sees the research window
  month     bonus_paid     control: every X-COM player's report shows the same performance bonus above 0
            wallets        every machine: before + (country funding - own upkeep) / n + the bonus of the own report
            report         each X-COM report: own upkeep, own player costs, own balance
            alien_report   no player costs, a balance of $1,000
            equal          every world equal to the host's
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_two_xcom.py [host_xcom] [host_aliens]   (default: both)
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pvp_party  # noqa: E402

GAMES = 3
LAYOUTS = {"host_xcom": (2,), "host_aliens": (0,)}


if __name__ == "__main__":
    pvp_party.run_layouts("pvp_two", GAMES, LAYOUTS, sys.argv[1:])
