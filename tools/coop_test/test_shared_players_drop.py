"""A player's game ends in the middle of a battle of a SHARED campaign with three players, and the player comes back.

Every player has two soldiers in the battle. Player 2's game is killed on turn 1.
  waiting   the host and player 3 get the window that names player 2 and nobody else. Player 3 keeps its battle: it is
            not sent anything new and still holds the same battle as the host.
  back      player 2 joins again: all three are on the battlescape, the window is gone, and all hold the same battle. The
            soldiers belong to whom they belonged before.
  explored  every machine has explored the same places again, the empty air too, as before player 2 left. Smoke that
            drifts into a place that one machine has not explored would make the battles differ.
  goes_on   everybody presses END TURN: turn 2 begins on every machine.
  campaign  everybody votes to leave: all three are on the globe with one and the same world.
  repair    player 3's copy of the world has one wrong owner and its repair is on its way when player 2's game ends. The
            repair goes on: player 3 has the right world while player 2 is away. Player 2 comes back, nobody asks for
            another repair, and all hold the same world.
  gift      player 3 gives a soldier to player 2, whose game ends at once. When player 2 is back, the soldier belongs to
            one and the same player on every machine, the giver or the receiver, and no other soldier has changed.

EVIDENCE line per row, then PASS / FAIL. The steps build on each other, so the first red row ends the test.
Exit 0 iff every row passes, else 1.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from shared_players import (Rows, answer_reports, back_again, box_text, end_turn, fighters, fly_to_site, load, seats,  # noqa: E402
                            skyranger, soldiers, soldiers_of, stack, until)

GAMES = 3

GONE = 1
NOTICED_S, REPAIR_S, BACK_S, EXPLORED_S = 30, 25, 90, 15


def same_battle(p, seat):
    """No part of that machine's battle differs from the host's."""
    session.assert_hash_clean(p.host, p.seat(seat), full=True, what=f"host and seat {seat}")
    return True


def explored(p):
    """Per machine the players' explored map, tile by tile, and how many of its tiles are empty air."""
    got = {n: p.seat(n).ok({"cmd": "reveal_state", "bits": True}) for n in seats(p)}
    return {n: x["playerBits"] for n, x in got.items()}, {n: x["discoveredVoid"] for n, x in got.items()}


def explored_alike(p):
    return len(set(explored(p)[0].values())) == 1


def loads(gc):
    """How often this machine has loaded a world or a battle so far, from its log."""
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as log:
        return sum("[coop-ui] push" in line and "LoadGameState" in line for line in log)


def names_the_gone(p, stay):
    return until(lambda: all(p.names[GONE] in (box_text(p.seat(n)) or "") for n in stay), NOTICED_S)


def row_repair(r, p, stay):
    wrong = stay[-1]

    def asked():
        return {n: p.seat(n).ok({"cmd": "shared_resync_stats"})["requests"] for n in stay}

    for n in stay:
        p.seat(n).ok({"cmd": "shared_reset_resync_stats"})
    sid = soldiers_of(p.host, 0)[0]
    p.host.ok({"cmd": "hold_world_stream", "on": True, "seat": wrong})
    try:
        p.seat(wrong).ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": wrong})
        began = until(lambda: asked()[wrong] == 1, REPAIR_S)
        p.drop(GONE)
        named = names_the_gone(p, stay[:1])
        before = soldiers(p.seat(wrong))[sid][0]
    finally:
        p.host.ok({"cmd": "hold_world_stream", "on": False, "seat": wrong})
    repaired = until(lambda: soldiers(p.seat(wrong)).get(sid, (None,))[0] == 0, REPAIR_S)
    windows = {n: box_text(p.seat(n)) for n in stay}
    p.rejoin(GONE, wait=False)
    back = until(lambda: back_again(p, GONE), BACK_S)
    ok = r.check("repair", began and named and before == wrong and repaired and back and asked() == {n: 1 for n in stay},
                 {"repair began": began, "owner before": before, "repaired while player 2 is away": repaired,
                  "windows then": windows, "player 2 is back": back, "asked (host: served)": asked(),
                  "stacks": {n: stack(p.seat(n)) for n in seats(p)}})
    if ok:
        answer_reports(p)
        p.repair_was_wanted()
        p.assert_worlds_equal("repaired, and everybody is back")
    return ok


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
        alike, air = until(lambda: explored_alike(p), EXPLORED_S), explored(p)[1]
        before = {n: loads(p.seat(n)) for n in stay}
        p.drop(GONE)
        named = names_the_gone(p, stay)
        texts = {n: box_text(p.seat(n)) for n in stay}
        kept = all("BattlescapeState" in stack(p.seat(n)) and loads(p.seat(n)) == before[n] and (n == 0 or same_battle(p, n))
                   for n in stay)
        others = [p.names[n] for n in stay]
        if not r.check("waiting", named and kept and not any(o in (t or "") for t in texts.values() for o in others),
                       {"windows": texts, "stacks": {n: stack(p.seat(n)) for n in stay}, "battle kept": kept}):
            return r.result()

        # back
        p.rejoin(GONE, wait=False)
        ok = until(lambda: back_again(p, GONE) and all(stack(gc)[-1] == "BattlescapeState" for gc in p.all), BACK_S)
        p.assert_battles_equal("everybody is back")
        kept = all(loads(p.seat(n)) == before[n] for n in stay)
        if not r.check("back", ok and kept and all(fighters(gc) == want for gc in p.all),
                       {"stacks": [stack(gc) for gc in p.all], "soldiers": [fighters(gc) for gc in p.all],
                        "the others loaded nothing": kept}):
            return r.result()

        # explored
        ok = until(lambda: explored_alike(p), EXPLORED_S)
        if not r.check("explored", alike and ok and min(air.values()) > 0, {"alike before": alike, "alike now": ok,
                                                                           "explored air before": air, "now": explored(p)[1]}):
            return r.result()

        # goes_on
        ok = end_turn(p)
        if not r.check("goes_on", ok, {"stacks": [stack(gc) for gc in p.all], "turns": [
                gc.ok({"cmd": "battle_state"})["turn"] for gc in p.all]}):
            return r.result()
        p.assert_battles_equal("turn 2")

        # campaign
        p.leave_battle()
        p.wait_globe()
        p.assert_worlds_equal("back on the globe")
        if not r.check("campaign", all(stack(gc)[-1] == "GeoscapeState" for gc in p.all), {"stacks": [stack(gc) for gc in p.all]}):
            return r.result()

        # repair: there has to be a player besides the host and the one who leaves
        if len(stay) > 1 and not row_repair(r, p, stay):
            return r.result()

        # gift
        giver = stay[-1]
        had = soldiers(p.host)
        sid = soldiers_of(p.host, giver)[-1]
        p.seat(giver).ok({"cmd": "gift", "name": had[sid][1], "owner": GONE})
        p.drop(GONE)
        named = names_the_gone(p, stay)
        p.rejoin(GONE, wait=False)
        ok = until(lambda: back_again(p, GONE) and all(stack(gc) == ["GeoscapeState"] for gc in p.all), BACK_S)
        now = [soldiers(gc) for gc in p.all]
        r.check("gift", named and ok and all(x == now[0] for x in now) and now[0][sid][0] in (giver, GONE)
                and {i: x for i, x in now[0].items() if i != sid} == {i: x for i, x in had.items() if i != sid},
                {"soldier": sid, "from and to": [giver, GONE], "owners": [x.get(sid, [None])[0] for x in now],
                 "stacks": [stack(gc) for gc in p.all]})
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
