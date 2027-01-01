"""The host puts players on teams in the lobby of a custom battle, one click right after the other, faster than the list on
the screen follows. Every click counts, and both lobbies show the same teams afterwards.

Run:  python tools/coop_test/test_lobby_teams.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402

SILENT_SKIP = "puts both of exactly two players on one side"

# the clicks (player, team, "" = the other one), then the game mode and the teams that must come out
STEPS = (
    ("both to the aliens", ((0, "Alien"), (1, "Alien")), 4, ["Alien", "Alien"]),
    ("both back", ((1, "XCOM"), (0, "XCOM")), 1, ["XCOM", "XCOM"]),
    ("the second player", ((1, ""),), 2, ["XCOM", "Alien"]),
    ("change places", ((0, ""), (1, "")), 3, ["Alien", "XCOM"]),
    ("four clicks", ((0, ""), (1, ""), (0, ""), (1, "")), 3, ["Alien", "XCOM"]),
)


def shown(p, gc):
    """The game mode, and the teams of the host and the second player in this machine's list."""
    teams = gc.ok({"cmd": "lobby_state"}).get("playerTeams")
    return gc.ok({"cmd": "coop_sides"})["sessionGamemode"], [teams[p.lobby_row(gc, player)] for player in (0, 1)]


def main():
    bad = []
    with party.Party("lobby_teams", players=2) as p:
        p.lobby("battle")
        for name, clicks, mode, teams in STEPS:
            for row, team in [(p.lobby_row(p.host, player), team) for player, team in clicks]:
                p.host.ok({"cmd": "lobby_set_team", "row": row, "team": team})
            try:
                p.wait_all(name, lambda gc: shown(p, gc) == (mode, teams), timeout=6)
                print(f"PASS {name}: game mode {mode}, {teams}", flush=True)
            except TimeoutError:
                print(f"FAIL {name}: host {shown(p, p.host)}, second player {shown(p, p.seat(1))}, want {(mode, teams)}", flush=True)
                bad.append(name)
    print("PASS test_lobby_teams" if not bad else "FAIL test_lobby_teams", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
