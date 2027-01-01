"""A custom battle in teams with four players who play one after the other (traditional turns). Two against two, three
against one, and the host on the aliens with an ally. At the same time: test_party_battle_teams.py.

  turns    the players of X-COM one after the other, then those of the aliens. Only the active one can walk. Its allies read
           whose turn it is, the other side does not
Copies are equal after every part.

Run:  python tools/coop_test/test_party_battle_teams_in_turn.py [XXAA] [XXXA] [AXXA]     (default: all three)
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import team_battle as TB  # noqa: E402
import test_party_battle_start as start  # noqa: E402
import test_party_battle_turns as turns  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
from test_party_battle_teams import KEEP, STEPS, calm, next_side, own, put, run, setup  # noqa: E402

GAMES = 4
ON_TURN = "It is %s's turn"


def traditional(split):
    c = PB.Checks(f"test_party_battle_teams_in_turn {split}")
    with party.Party(f"t{split}t", players=GAMES, options=dict(KEEP, CoopTurnMode="traditional")) as p:
        setup(p, split)
        for seat in TB.seats_of(split, "X"):
            start.on_equip_screen(p, [seat])
            start.press_ok(p.seat(seat))
        p.wait_all("turn 1", lambda gc: battle_state(gc).get("turn") == 1, timeout=60)
        for gc in p.all:
            session.dismiss_battle_start_overlays(gc)
        calm(p, split)
        for turn in (1, 2):
            for letter, then in (("X", (1, turn)), ("A", (0, turn + 1))):
                for seat in TB.seats_of(split, letter):
                    turns.wait_holder(p, c, seat)
                    who_reads_whose_turn(p, c, split, seat)
                    if turn == 1:
                        c.step(f"seat {seat} walks alone", walks_alone, p, c, split, seat)
                    PB.press_end_turn(p.seat(seat))
                c.step(f"side and turn {then}", next_side, p, then)
                p.assert_battles_equal(f"side and turn {then}")
        c.step("end", p.finish)
    return c.done()


def who_reads_whose_turn(p, c, split, active):
    """The line stands above the map once the windows of the new turn are closed."""
    text = ON_TURN % p.names[active]
    allies = [s for s in TB.seats_of(split, split[active]) if s != active]
    read, begin = set(), time.time()
    while time.time() < begin + 1 or (time.time() < begin + 5 and not set(allies) <= read):
        for s in PB.seats_of(p):
            TB.close_turn_window(p.seat(s))
            if text in (battle_state(p.seat(s)).get("coopWaitText") or ""):
                read.add(s)
    c.want(f"who reads \"{text}\"", sorted(read), allies)


def walks_alone(p, c, split, active):
    """The order of everybody else does nothing, the walk of the active player arrives."""
    for seat in [s for s in PB.seats_of(p) if s != active] + [active]:
        uid = own(p, split, seat)[0]
        home = PB.pos(p.host, uid)
        tile, dest = STEPS[0]
        put(p, uid, tile)
        try:
            if seat or active == 0:
                PB.order_walk(p, seat, uid, dest)
            else:       # not the host's turn: TAB need not reach the unit, the click is what counts
                p.host.cmd({"cmd": "map_tile_click", "x": dest[0], "y": dest[1], "z": dest[2]})
        except AssertionError as e:
            print(f"     seat {seat} cannot send its order: {str(e)[:120]}", flush=True)
        time.sleep(1.2)
        p.wait_battle_idle()
        c.want(f"seat {active}'s turn: the unit of seat {seat} is on", PB.pos(p.host, uid), dest if seat == active else tile)
        PB.send_back(p, uid, home)
    p.assert_battles_equal(f"after the walk of seat {active}")


if __name__ == "__main__":
    sys.exit(run("test_party_battle_teams_in_turn", traditional))
