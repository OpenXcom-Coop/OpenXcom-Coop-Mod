"""A player's game ends in the middle of a battle of a SHARED campaign with three players, and the player comes back.

Every player has two soldiers in the battle. Player 2's game is killed on turn 1.
  waiting   the host and player 3 get the window that names player 2 and nobody else. Player 3 keeps its battle: it is
            not sent anything new and still holds the same battle as the host.
  back      player 2 joins again: all three are on the battlescape, the window is gone, and all hold the same battle. The
            soldiers belong to whom they belonged before.
  goes_on   everybody presses END TURN: turn 2 begins on every machine.
  campaign  everybody votes to leave: all three are on the globe with one and the same world.

EVIDENCE line per row, then PASS / FAIL. The steps build on each other, so the first red row ends the test.
Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from shared_players import (Rows, box_text, boxes, fighters, fly_to_site, load, seats, skyranger, soldiers_of,  # noqa: E402
                            stack, until)

GAMES = 3

GONE = 1
NOTICED_S, BACK_S = 30, 90


def same_battle(p, seat):
    """No part of that machine's battle differs from the host's."""
    session.assert_hash_clean(p.host, p.seat(seat), full=True, what=f"host and seat {seat}")
    return True


def loads(gc):
    """How often this machine has loaded a world or a battle so far, from its log."""
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as log:
        return sum("[coop-ui] push" in line and "LoadGameState" in line for line in log)


def turn(gc):
    return gc.ok({"cmd": "battle_state"}).get("turn")


def main():
    with party.Party("spdrop", players=GAMES, transport="tcp") as p:
        p.start_campaign("shared")
        p.slow_clock()
        r = Rows()
        craft = skyranger(p.host)
        crew = {n: soldiers_of(p.host, n)[:2] for n in seats(p)}
        load(p, craft, crew)
        fly_to_site(p, craft)
        p.host.ok({"cmd": "confirm_landing"})
        p.enter_battle()
        p.assert_battles_equal("turn 1")
        want = {i: n for n, ids in crew.items() for i in ids}

        # waiting
        stay = [n for n in seats(p) if n != GONE]
        before = {n: loads(p.seat(n)) for n in stay}
        p.drop(GONE)
        named = until(lambda: all(p.names[GONE] in (box_text(p.seat(n)) or "") for n in stay), NOTICED_S)
        texts = {n: box_text(p.seat(n)) for n in stay}
        kept = all("BattlescapeState" in stack(p.seat(n)) and loads(p.seat(n)) == before[n] and (n == 0 or same_battle(p, n))
                   for n in stay)
        others = [p.names[n] for n in stay]
        if not r.check("waiting", named and kept and not any(o in (t or "") for t in texts.values() for o in others),
                       {"windows": texts, "stacks": {n: stack(p.seat(n)) for n in stay}, "battle kept": kept}):
            return r.result()

        # back
        p.rejoin(GONE)
        ok = until(lambda: all(stack(gc)[-1] == "BattlescapeState" and not boxes(gc) for gc in p.all), BACK_S)
        p.assert_battles_equal("everybody is back")
        kept = all(loads(p.seat(n)) == before[n] for n in stay)
        if not r.check("back", ok and kept and all(fighters(gc) == want for gc in p.all),
                       {"stacks": [stack(gc) for gc in p.all], "soldiers": [fighters(gc) for gc in p.all],
                        "the others loaded nothing": kept}):
            return r.result()

        # goes_on
        for gc in reversed(p.all):
            gc.ok({"cmd": "battle_action", "action": "end_turn"})
        ok = until(lambda: all(turn(gc) == 2 for gc in p.all), BACK_S)
        r.check("goes_on", ok, {"turns": [turn(gc) for gc in p.all]})
        p.wait_battle_idle(timeout=BACK_S)
        for gc in p.all:
            session.dismiss_battle_start_overlays(gc)
        p.assert_battles_equal("turn 2")

        # campaign
        p.leave_battle()
        p.wait_globe()
        p.assert_worlds_equal("back on the globe")
        r.check("campaign", all(stack(gc)[-1] == "GeoscapeState" for gc in p.all), {"stacks": [stack(gc) for gc in p.all]})
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
