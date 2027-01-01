"""Who commands which unit in a battle with several players on a side. One game, no session: the game splits one battle over
the players of each case, as the host does at a battle's start.

  deal       aliens are dealt like cards: rank by rank, highest first, and the next rank goes on where the last one stopped
  splits     X-COM's soldiers obey their owners when these play X-COM, else the first X-COM player; the aliens are dealt over
             the alien players; civilians obey nobody; an alien with a player has no AI
  new units  a zombie goes to the player whose alien struck the victim last, a Chryssalid out of a zombie stays with the
             zombie's player, and an alien that appears by itself goes to the player with the fewest living units
  all aliens with three and four players the same, with two players the first half of the list and the rest as before
Run:  python tools/coop_test/test_units_per_player.py
Exit 0 = pass, 1 = fail.
"""

import contextlib
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402

PLAYER, HOSTILE, NEUTRAL = 0, 1, 2
NONE = -1
MISSION, RACE = "STR_TERROR_MISSION", "STR_SNAKEMAN"
SIDE = {"X": "xcom", "A": "alien"}
bad = []


def want(what, got, wanted):
    ok = got == wanted
    print(("PASS " if ok else "FAIL ") + what + ("" if ok else f": {got}, want {wanted}"), flush=True)
    if not ok:
        bad.append(what)


def battle(g):
    """A fresh battle without a session, at its briefing."""
    g.ok({"cmd": "open_new_battle"})
    g.wait_for("the NEW BATTLE screen", lambda: session.top_state(g) == "NewBattleState" or None, timeout=15)
    g.ok({"cmd": "newbattle_mission", "type": MISSION})
    g.ok({"cmd": "newbattle_race", "race": RACE})
    g.ok({"cmd": "newbattle_ok"})
    g.wait_for("the briefing", lambda: any("BriefingState" in s for s in session.states(g)) or None, timeout=60)


def dealt(units, seats):
    """The rule in this file's own words: {unit id: seat}."""
    order = sorted(units, key=lambda u: -u["rank"])
    return {u["id"]: seats[n % len(seats)] for n, u in enumerate(order)}


def split(g, sides, owners=(0, 1, 2, 3)):
    mode = 4 if "X" not in sides else (3 if sides[0] == "A" else 2)
    return g.ok({"cmd": "split_battle", "gamemode": mode, "sides": [SIDE[s] for s in sides], "owners": list(owners),
                 "seats": list(range(len(sides)))})["units"]


def check_pvp(g, sides):
    units = split(g, sides)
    xcom = [n for n, s in enumerate(sides) if s == "X"]
    aliens = [n for n, s in enumerate(sides) if s == "A"]
    soldiers = [u for u in units if u["faction"] == PLAYER]
    hostile = [u for u in units if u["faction"] == HOSTILE]
    want(f"{sides}: soldiers", {u["id"]: u["seat"] for u in soldiers},
         {u["id"]: u["owner"] if u["owner"] in xcom else xcom[0] for u in soldiers})
    want(f"{sides}: aliens", {u["id"]: u["seat"] for u in hostile}, dealt(hostile, aliens))
    want(f"{sides}: no alien has an AI", [u["id"] for u in hostile if u["ai"]], [])
    want(f"{sides}: civilians", {u["seat"] for u in units if u["faction"] == NEUTRAL}, {NONE})
    return units


def new_units(g, sides, units, side_faction):
    """A new alien in the battle that has just been split."""
    seats = [n for n, s in enumerate(sides) if s == "A"]
    count = {n: sum(u["seat"] == n for u in units) for n in seats}
    fewest = min(seats, key=lambda n: (count[n], n))
    seat = lambda **more: g.ok({"cmd": "new_unit_seat", "type": "STR_ZOMBIE", "faction": side_faction, **more})
    want(f"{sides}: a new alien, by itself", seat(), {**seat(), "seat": fewest, "ai": False})
    victim = next(u for u in units if u["seat"] not in seats and u["faction"] not in (side_faction, NEUTRAL))["id"]
    for n in seats:
        alien = next(u for u in units if u["seat"] == n)["id"]
        want(f"{sides}: made by a unit of player {n + 1}", seat(**{"from": alien})["seat"], n)
        want(f"{sides}: out of a victim of player {n + 1}", seat(**{"from": victim, "killer": alien})["seat"], n)


def check_all_aliens(g, players):
    units = split(g, "A" * players)
    seats = list(range(players))
    aliens = [u for u in units if u["faction"] == PLAYER]
    if players == 2:
        half = len(aliens) // 2
        rule = {u["id"]: 1 if n < half else 0 for n, u in enumerate(aliens)}
    else:
        rule = dealt(aliens, seats)
    want(f"{players} players on the aliens: aliens", {u["id"]: u["seat"] for u in aliens}, rule)
    want(f"{players} players on the aliens: X-COM is the computer's", {u["seat"] for u in units if u["faction"] == HOSTILE},
         {NONE})
    if players > 2:
        new_units(g, "A" * players, units, PLAYER)


@contextlib.contextmanager
def game():
    g = GameClient("units-per-player", None, make_user_dir("units_per_player"))
    try:
        g.spawn()
        g.connect(timeout=60)
        g.wait_for("the main menu", lambda: session.top_state(g) == "MainMenuState" or None, timeout=60)
        yield g
    finally:
        g.shutdown()


def main():
    with game() as g:
        deal = lambda ranks, seats: g.ok({"cmd": "deal_units", "ranks": ranks, "seats": seats})["dealt"]
        want("deal: 5 soldiers, 2 leaders over 3 players", deal([0, 0, 4, 0, 0, 4, 0], [0, 1, 2]), [2, 0, 0, 1, 2, 1, 0])
        want("deal: one player gets all", deal([0, 5, 0], [2]), [2, 2, 2])
        want("deal: nobody there", deal([0, 5], []), [NONE, NONE])

        battle(g)
        for sides in ("XA", "AX", "XXA", "XAA", "AXX", "AAX", "XXAA", "XAXA", "XAAA", "AXXX"):
            units = check_pvp(g, sides)
            if sides.count("A") > 1:
                new_units(g, sides, units, HOSTILE)
    for players in (2, 3, 4):       # this split turns the sides round, so each one gets a battle of its own
        with game() as g:
            battle(g)
            check_all_aliens(g, players)
    print("PASS test_units_per_player" if not bad else f"FAIL test_units_per_player: {len(bad)} checks", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
