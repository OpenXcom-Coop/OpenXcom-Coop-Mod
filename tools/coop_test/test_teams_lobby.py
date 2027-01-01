"""test_teams_lobby.py: the sides in the lobby of a game with three players.

  battle    seat 1 stays with X-COM and seat 2 goes to the aliens: every machine names the same three sides, and only
            seat 2's row changed. Then the host changes over too. Two changes right after each other both count. All three
            on the aliens is allowed in a custom battle.
  shared    a new Shared campaign refuses the aliens for every row.
  separate  a new Separate campaign takes two alien players, and refuses the pick that would leave no X-COM player.

Run:  python tools/coop_test/test_teams_lobby.py [battle|shared|separate ...]
Exit 0 = every row passes; 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party
import pvp_fixture
import session

GAMES = 3


def sides(gc):
    return gc.ok({"cmd": "coop_sides"})["sides"][:GAMES]


def pick(p, seat, team):
    """The host's click on the team cell of `seat`'s row."""
    p.host.ok({"cmd": "lobby_set_team", "row": pvp_fixture.row_for(p.host, p.names[seat]), "team": team})


def agree(p, want, what):
    p.wait_all(f"{what}: the sides {want}", lambda gc: sides(gc) == want, timeout=10)


def refused(p, seat, before, what):
    pick(p, seat, "Alien")
    p.host.wait_for(what, lambda: session.top_state(p.host) == "CampaignTeamRefusedState" or None, timeout=5)
    p.host.ok({"cmd": "dismiss_popup"})
    agree(p, before, what)


def row_battle(p):
    p.lobby("battle")
    agree(p, ["xcom", "xcom", "xcom"], "at the start")
    pick(p, 2, "Alien")
    agree(p, ["xcom", "xcom", "alien"], "seat 2 changed over")
    pick(p, 0, "Alien")
    agree(p, ["alien", "xcom", "alien"], "the host changed over")
    pick(p, 1, "Alien")
    pick(p, 2, "XCOM")
    agree(p, ["alien", "alien", "xcom"], "two changes at once")
    pick(p, 2, "Alien")
    agree(p, ["alien", "alien", "alien"], "all on the aliens")


def row_shared(p):
    p.lobby("shared")
    for seat in range(GAMES):
        refused(p, seat, ["xcom"] * GAMES, f"no alien in a Shared campaign (seat {seat})")


def row_separate(p):
    p.lobby("separate")
    pick(p, 1, "Alien")
    pick(p, 2, "Alien")
    agree(p, ["xcom", "alien", "alien"], "two alien players")
    refused(p, 0, ["xcom", "alien", "alien"], "somebody has to play X-COM")


ROWS = {"battle": row_battle, "shared": row_shared, "separate": row_separate}


def main():
    bad = []
    for name in sys.argv[1:] or ROWS:
        try:
            with party.Party(f"teamlobby_{name}", players=GAMES) as p:
                ROWS[name](p)
            print(f"PASS {name}", flush=True)
        except Exception as e:
            bad.append(name)
            print(f"FAIL {name}: {type(e).__name__}: {str(e)[:700]}", flush=True)
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
