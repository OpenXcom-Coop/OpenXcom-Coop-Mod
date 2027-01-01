"""The defence of a base and the final mission of a SHARED campaign with four players, both played to the end.

  defence  aliens attack the base: every player has soldiers in the battle and walks one, and END TURN counts to three
           before the fourth press ends the turn. The last alien falls: everybody gets the same page after the battle and
           closes it alone, nobody who still reads is disturbed. The base stands and all worlds are equal.
  start    two soldiers of every player are on board, and every player is in the battle. On every machine each soldier is
           under the command of its owner.
  first    every player walks a soldier, END TURN counts 1/4, 2/4 and 3/4 and the fourth press ends the turn.
  falls    the soldiers of player 3 die: END TURN counts to three, nobody waits for player 3.
  second   the last alien falls and everybody presses END TURN: every player gets the briefing of the second stage. The
           three with soldiers equip and wait for each other, player 3 has nothing to equip and is not waited for.
  rounds   in the second stage everybody has the same soldiers as before, walks one, and END TURN counts to three. Player 3
           watches.
  ending   the aliens' brain is destroyed: every player sees that the campaign is won, player 3 too.

Run:  python tools/coop_test/test_party_battle_campaign.py [number of players]
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
import shared_players as SP  # noqa: E402
import test_party_battle_start as start  # noqa: E402
from session import battle_state  # noqa: E402

GAMES = 4

LANDING, ASSAULT = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"
FALLEN = 2      # the seat whose soldiers die
UFO = {"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
       "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"}
WON = 1         # the ending of a campaign that is won


def mission(gc):
    return battle_state(gc).get("missionType")


def squads(gc, seats):
    """{seat: its living units} as this machine sees them"""
    return {s: PB.soldiers(gc, s) for s in seats}


def defence(p, c):
    everybody = PB.seats_of(p)
    owners = {i: owner for i, (owner, _name) in SP.soldiers(p.host).items()}
    ufo = p.host.ok(UFO)
    p.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
    p.wait_all("the defence of the base", SP.in_battle, timeout=90)
    p.enter_battle()
    for s in everybody:
        c.want(f"defence, seat {s}: soldier and who commands it", SP.fighters(p.seat(s)), owners)
    PB.pin_aliens(p)
    one_round(p, c, everybody)
    PB.win(p)
    for seat in everybody:
        PB.press_end_turn(p.seat(seat))

    def pages():
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(PB.page_open(gc) for gc in p.all) or None
    p.host.wait_for("the page after the battle on every machine", pages, timeout=90, interval=0.2)
    page = {s: [a.get(k) for k in ("title", "rating", "rows", "total", "recovered")] for s, a in p.each({"cmd": "debrief_state"}).items()}
    c.want("the same numbers on every page", all(v == page[0] for v in page.values()) and bool(page[0][0]), True)
    reading = list(everybody)
    for seat in [1, 0] + everybody[2:]:
        p.seat(seat).ok({"cmd": "dismiss_popup"})
        reading.remove(seat)
        time.sleep(2)
        c.want(f"seat {seat} has closed its page, on top for the others",
               {s: session.top_state(p.seat(s)) for s in reading}, {s: "DebriefingState" for s in reading})
    SP.answer_reports(p)
    c.want("the base stands on every machine", [len(gc.ok({"cmd": "geo_state"})["bases"]) for gc in p.all], [1] * len(p.all))
    c.want("soldiers and owners after the defence", [{i: o for i, (o, _n) in SP.soldiers(gc).items()} for gc in p.all],
           [owners] * len(p.all))
    p.assert_worlds_equal("after the defence")


def fly(p):
    """Two soldiers of each player on the Skyranger, and off to the final mission. Whoever is asked says yes."""
    craft = SP.skyranger(p.host)
    crew = {s: SP.soldiers_of(p.host, s)[:2] for s in PB.seats_of(p)}
    SP.load(p, craft, crew)
    p.host.ok({"cmd": "craft_force", "craft_id": craft, "craft_type": SP.SKYRANGER, "status": "STR_READY"})
    p.host.ok({"cmd": "open_cydonia", "craft_id": craft, "craft_type": SP.SKYRANGER})
    p.host.wait_for("the question", lambda: session.has_state(p.host, "ConfirmCydoniaState") or None)
    p.host.ok({"cmd": "confirm_cydonia"})

    def there():
        for gc in p.all:
            if session.top_state(gc) == "VoteMenu":
                gc.cmd({"cmd": "click_widget", "match": "YES"})
        return all(SP.in_battle(gc) for gc in p.all) or None
    p.host.wait_for("everybody is in the battle", there, timeout=180, interval=0.3)
    return crew


def one_round(p, c, players):
    turn = battle_state(p.host).get("turn")
    for seat in players:
        c.want(f"turn {turn}: a soldier of seat {seat} walks", bool(PB.step(p, seat)), True)
    for n, seat in enumerate(players[:-1], 1):
        PB.press_end_turn(p.seat(seat))
        text = f"END TURN {n}/{len(players)}"
        c.step(f"turn {turn}: {text} after seat {seat}'s press", p.wait_all, text, lambda gc: PB.end_turn_text(gc) == text)
    PB.press_end_turn(p.seat(players[-1]))
    PB.next_turn(p, turn)
    p.assert_battles_equal(f"turn {turn} is over")


def same_squads(p, c, what, want):
    for s in PB.seats_of(p):
        c.want(f"{what}, seat {s} sees the soldiers of every seat", squads(p.seat(s), PB.seats_of(p)), want)


def second_stage(p, c, players, want):
    PB.win(p)
    for seat in players:
        PB.press_end_turn(p.seat(seat))

    def briefings():
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(mission(gc) == ASSAULT and session.has_state(gc, "BriefingState") for gc in p.all) or None
    p.host.wait_for("the second briefing on every machine", briefings, timeout=120, interval=0.2)
    start.close_briefings(p, PB.seats_of(p))
    start.on_equip_screen(p, players)
    time.sleep(1.0)
    c.want("nothing to equip for the player without soldiers", bool(session.has_state(p.seat(FALLEN), "InventoryState")), False)
    start.press_ok(p.seat(players[0]))
    start.waits_for(p, c, players[0], players[1:])
    for seat in players[1:]:
        start.press_ok(p.seat(seat))
    p.wait_all("turn 1 of the second stage", lambda gc: battle_state(gc).get("turn") == 1, timeout=90)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    p.wait_battle_idle()
    p.assert_battles_equal("the second stage begins")
    same_squads(p, c, "second stage", want)


def ending(p, c, players):
    for s in reversed(PB.seats_of(p)):
        p.seat(s).ok({"cmd": "field_poke", "class": "battle", "field": "objectivesDestroyed", "restore": False, "value": 1})
    for seat in players:
        PB.press_end_turn(p.seat(seat))

    def over():
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(gc.ok({"cmd": "ending_state"}).get("ending") == WON for gc in p.all) or None
    c.step("the ending", p.host.wait_for, "the ending on every machine", over, 60, 0.2)
    time.sleep(2.0)
    for s in PB.seats_of(p):
        e = p.seat(s).ok({"cmd": "ending_state"})
        c.want(f"seat {s}: the campaign is won", e.get("ending"), WON)
        print(f"seat {s}: {SP.stack(p.seat(s))} {e}", flush=True)


def main(games=GAMES):
    c = PB.Checks(f"test_party_battle_campaign with {games} players")
    with party.Party("pbcamp", players=games, options={"battleAutoEnd": False}) as p:
        p.start_campaign("shared")
        p.slow_clock()
        everybody = PB.seats_of(p)
        c.step("defence", defence, p, c)
        crew = fly(p)
        p.enter_battle()
        c.want("the mission on every screen", [mission(gc) for gc in p.all], [LANDING] * games)
        for s in everybody:
            c.want(f"seat {s}: soldier and who commands it", SP.fighters(p.seat(s)), {i: o for o, ids in crew.items() for i in ids})
        PB.pin_aliens(p)
        c.step("first stage", one_round, p, c, everybody)
        for uid in PB.soldiers(p.host, FALLEN):
            p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "unit": uid})
        PB.settled(p)
        players = [s for s in everybody if s != FALLEN]
        c.step("a player without soldiers", one_round, p, c, players)
        want = squads(p.host, everybody)
        c.want("soldiers left", {s: len(ids) for s, ids in want.items()}, {s: 0 if s == FALLEN else 2 for s in everybody})
        second_stage(p, c, players, want)
        PB.pin_aliens(p)
        c.step("second stage", one_round, p, c, players)
        ending(p, c, players)
        c.step("no copy went its own way", p.assert_no_desync)
    return c.done()


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else GAMES))
