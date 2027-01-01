"""One month of a SHARED campaign with four players: orders of everybody, a battle, the end of the month, a save, the end
of the session, and the same campaign going on with the same four players.

  orders   player 2 starts a research project, player 3 a production, player 4 buys, everybody hires one soldier. Every
           machine has all of it.
  battle   the craft lands with soldiers of all four. Everybody is in the battle, everybody votes to leave it, everybody
           is on the globe with one world.
  month    the month ends: every machine has the same month, money and monthly numbers.
  save     the host saves and everybody goes to the main menu.
  names    the host opens the save. Three players join, and a fourth under a name that is not in the save: that one is not
           let in, and the campaign cannot go on without player 4.
  resume   player 4 joins under the right name: everybody is on the globe with the world of before the save, every
           soldier belongs to whom it belonged, every player has the own seat.
  next     one more order of every player, one more month end.

EVIDENCE line per row, then PASS / FAIL. The steps build on each other, so the first red row ends the test.
Exit 0 iff every row passes, else 1.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from shared_players import (Rows, STAY_S, asked, fighters, fly_to_site, in_battle, load, on_the_way, seats,  # noqa: E402
                            skyranger, soldiers, soldiers_of, stack, until)

GAMES = 4

SAVE = "four_players_month.sav"
PRODUCT, BOUGHT = "STR_LASER_PISTOL", "STR_PISTOL"
STRANGER = "Stranger"
BATTLE_S, MONTH_S = 60, 240


def base(gc):
    return gc.ok({"cmd": "geo_state"})["bases"][0]


def month(gc):
    g = gc.ok({"cmd": "geo_state"})
    return [g[k] for k in ("monthsPassed", "funds", "maintenanceTail", "incomeTail", "expenditureTail")]


def owners(gc):
    return {i: owner for i, (owner, _name) in soldiers(gc).items()}


def near_month_end(p):
    """The clock jumps to the 28th. Only with nothing on its way: the host counts a transfer down hour by hour, a client
    by the clock, so a jump would leave them with different hours."""
    end = time.time() + MONTH_S
    while base(p.host)["transfers"] and time.time() < end:
        p.skip_minutes(12 * 60)
    assert not base(p.host)["transfers"], base(p.host)["transfers"]
    p.host.ok({"cmd": "set_geo_day", "day": 28, "hour": 12})


def end_month(p):
    """The clock runs until every machine is in the next month. True when all have the same numbers."""
    passed = month(p.host)[0]
    end = time.time() + MONTH_S
    while month(p.host)[0] == passed and time.time() < end:
        p.skip_minutes(2 * 24 * 60)
    same = until(lambda: all(month(gc) == month(p.host) for gc in p.all), 60)
    return same and month(p.host)[0] == passed + 1


def everybody_hires(p):
    had = len(p.host.ok({"cmd": "incoming_transfers"})["soldierOwners"])
    for n in seats(p):
        p.seat(n).ok({"cmd": "buy", "kind": "soldier", "item": "STR_SOLDIER", "count": 1})
    return until(lambda: all(len(gc.ok({"cmd": "incoming_transfers"})["soldierOwners"]) == had + len(seats(p)) for gc in p.all))


def at_menu(gc):
    """Closes a co-op window. True when only the main menu is left."""
    if stack(gc)[-1:] == ["CoopState"]:
        gc.cmd({"cmd": "coop_dialog_back"})
    return stack(gc) == ["MainMenuState"]


def main():
    with party.Party("spmonth", players=GAMES, transport="tcp") as p:  # over UDP a host takes nobody in after a refusal
        p.start_campaign("shared")
        p.slow_clock()
        r, last = Rows(), seats(p)[-1]

        # orders
        for gc in reversed(p.all):
            gc.ok({"cmd": "discover_research", "topic": PRODUCT})
        topic = p.host.ok({"cmd": "available_research"})["topics"][0]
        p.seat(1).ok({"cmd": "research_start", "topic": topic, "scientists": 2})
        p.seat(seats(p)[-2] or 1).ok({"cmd": "manufacture_start", "item": PRODUCT, "engineers": 1, "qty": 40})
        p.seat(last).ok({"cmd": "buy", "item": BOUGHT, "count": 2})
        hired = everybody_hires(p)

        def all_there(gc):
            b = base(gc)
            return ([x["name"] for x in b["research"]], [x["item"] for x in b["productions"]], on_the_way(gc, BOUGHT)) \
                == ([topic], [PRODUCT], 2)
        if not r.check("orders", hired and until(lambda: all(all_there(gc) for gc in p.all)),
                       {"hired": hired, "there": [all_there(gc) for gc in p.all]}):
            return r.result()
        p.assert_worlds_equal("after the orders")

        # battle
        craft, crew = skyranger(p.host), {n: soldiers_of(p.host, n)[:2] for n in seats(p)}
        load(p, craft, crew)
        fly_to_site(p, craft)
        p.seat(last).ok({"cmd": "confirm_landing"})
        p.wait_all("the battle", lambda gc: in_battle(gc) and not asked(gc), timeout=BATTLE_S)
        want = {i: n for n, ids in crew.items() for i in ids}
        fight = until(lambda: all(fighters(gc) == want for gc in p.all))
        p.enter_battle()
        p.assert_battles_equal("turn 1")
        p.leave_battle()
        p.wait_globe()
        if not r.check("battle", fight, {"want": want}):
            return r.result()
        p.assert_worlds_equal("after the battle")

        # month
        near_month_end(p)
        ok = end_month(p)
        if not r.check("month", ok, {"month, money, monthly numbers": [month(gc) for gc in p.all]}):
            return r.result()
        p.assert_worlds_equal("after the month's end")

        # save
        before = owners(p.host), month(p.host)
        p.host.ok({"cmd": "save_game", "file": SAVE})
        for gc in p.clients + [p.host]:
            gc.ok({"cmd": "disconnect_to_menu"})
        ok = until(lambda: all(stack(gc)[-1:] == ["MainMenuState"] for gc in p.all), 30)
        if not r.check("save", ok, {"stacks": [stack(gc) for gc in p.all]}):
            return r.result()

        # names
        p.host.ok({"cmd": "load_save_menu", "file": SAVE})
        p.host.wait_for("the host window", lambda: session.has_state(p.host, "HostMenu"))
        p._host_lobby(True)
        for n in seats(p)[1:-1]:
            p.join(n)
        right, p.names = p.names, p.names[:-1] + (STRANGER,)
        p.join_start(last)
        p.names = right
        time.sleep(STAY_S)
        lobby = p.host.ok({"cmd": "lobby_state"})
        texts = [w["text"] for w in p.seat(last).ok({"cmd": "list_widgets"})["widgets"] if w.get("text")]
        ok = not lobby["startEligible"] and not any(STRANGER in str(row) for row in lobby["players"]) \
            and not session.has_state(p.seat(last), "LobbyMenu")
        r.check("names", ok, {"lobby of the host": lobby, "screen of the stranger": [stack(p.seat(last)), texts]})
        assert until(lambda: at_menu(p.seat(last))), stack(p.seat(last))

        # resume
        p.join(last)
        p.ready()
        p.host.wait_for("RESUME is possible", lambda: p.host.ok({"cmd": "lobby_state"})["startEligible"] or None)
        p.host.ok({"cmd": "lobby_action"})
        p._come_in(p.clients)
        ok = until(lambda: all((owners(gc), month(gc)) == before for gc in p.all))
        own = {n: p.seat(n).ok({"cmd": "get_coop"})["localSeat"] for n in seats(p)}
        r.check("resume", ok and own == {n: n for n in own}, {"before": before, "seats": own, "after": [
            [owners(gc), month(gc)] for gc in p.all]})
        p.assert_worlds_equal("after the resume")

        # next
        near_month_end(p)
        hired = everybody_hires(p)
        r.check("next", hired and end_month(p), {"hired": hired, "months": [month(gc) for gc in p.all]})
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
