"""A custom battle with three players on the X-COM side, one player after the other (traditional turns).

  order    the turn goes from the host to player 2, to player 3, then to the aliens, and back to the host. Every screen
           names the same player, and only that player can walk: the order of each other player is refused
  skip     player 2's soldiers fall: the turn goes from the host straight to player 3, two rounds long
  again    the host's soldiers fall too: player 3 alone begins and ends the turn
The copies are equal after every walk and at the begin of every turn.

Run:  python tools/coop_test/test_party_battle_turns.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 3


def holder(gc):
    return event_state(gc).get("coopActiveSeat")


def wait_holder(p, c, seat):
    c.step(f"it is seat {seat}'s turn on every machine", p.wait_all, f"the turn of seat {seat}", lambda gc: holder(gc) == seat)


def only_one_walks(p, c, active):
    """Every other player's order does nothing, the active player's walk arrives."""
    for seat in PB.seats_of(p):
        mine = PB.soldiers(p.host, seat)
        if seat == active or not mine:
            continue
        uid = mine[0]
        home = PB.pos(p.host, uid)
        dest = PB.stage(p, uid, 1)
        try:
            PB.order_walk(p, seat, uid, dest)
        except AssertionError as e:
            print(f"     seat {seat} cannot even send its order: {str(e)[:120]}", flush=True)
        time.sleep(1.5)
        c.want(f"seat {seat}'s soldier stays while it is seat {active}'s turn", PB.pos(p.host, uid), PB.LANES[1][0])
        PB.send_back(p, uid, home)
    PB.walk(p, active, PB.soldiers(p.host, active)[0], 0)


def one_round(p, c, players, orders):
    turn = battle_state(p.host).get("turn")
    for seat in players:
        wait_holder(p, c, seat)
        if orders:
            c.step(f"turn {turn}, seat {seat}: only this player walks", only_one_walks, p, c, seat)
        PB.press_end_turn(p.seat(seat))
    PB.next_turn(p, turn)
    p.assert_battles_equal(f"turn {turn + 1} begins", full=True)
    p.assert_no_desync(f"turn {turn + 1}")


def fall(p, seat):
    """All soldiers of that player die on the host, the others hear of it."""
    p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "coop_side": seat})
    PB.settled(p)
    p.assert_battles_equal(f"the soldiers of seat {seat} have fallen")


def main(games=GAMES):
    c = PB.Checks(f"test_party_battle_turns with {games} players")
    with party.Party(f"p{games}turns", players=games, options={"CoopTurnMode": "traditional", "battleAutoEnd": False}) as p:
        PB.begin(p, seats={s: 2 for s in range(1, len(p.all))})
        everybody = PB.seats_of(p)
        c.step("order", one_round, p, c, everybody, True)
        c.step("order, the second round", one_round, p, c, everybody, False)
        if len(everybody) > 2:
            fall(p, 1)
            for n in (1, 2):
                c.step(f"skip, round {n}", one_round, p, c, [s for s in everybody if s != 1], n == 1)
        fall(p, 0)
        PB.press_end_turn(p.host)   # the host held the turn when its soldiers fell
        c.step("again", one_round, p, c, [s for s in everybody if s not in (0, 1)] or [1], False)
        c.step("end", p.finish)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
