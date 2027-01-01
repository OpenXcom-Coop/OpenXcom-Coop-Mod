"""The checks for a campaign of one X-COM player against one to three alien players, used by the tests test_teams_campaign_*.

A split is one letter per seat, the host first: "AXA" = the host and seat 2 play the aliens, seat 1 plays X-COM.

Steps, one PASS / FAIL line each:
  start      every machine names the same sides. There is one base, the X-COM player's, on every machine.
  objects    an undetected UFO of the host's world is on every alien player's globe.
  orders     the host refuses each order of an alien player. X-COM's own order goes through.
  defence    a UFO reaches the base: every player has the window, only the X-COM player chooses, and the battle starts
             after the OK of all, not before the last one.
  battle     seats and sides in that battle, equal battles, the aliens surrender. All are on the globe again.
  month      the month ends, all worlds are equal and every alien player is shown $1,000.
"""

import time

import party
import pvp_fixture
import session
import team_battle as TB
from harness import LAND_LAT, LAND_LON

BASE = "XcomBase"
BUY = {"items": [{"type": 0, "rule": "STR_ELECTRO_FLARE", "qty": 1}]}
SHOWN_FUNDS = 1000
LET_IN = "Let them in..."
REFUSED = 556


def geo_state(gc):
    return gc.ok({"cmd": "geo_state"})


def bring_up(p, split):
    x = split.index("X")
    p.lobby("separate")
    for n in TB.seats_of(split, "A"):
        p.host.ok({"cmd": "lobby_set_team", "row": p.lobby_row(p.host, n), "team": "Alien"})
        p.wait_all("the pick", lambda gc: gc.ok({"cmd": "coop_sides"})["sides"][n] == "alien", timeout=10)
    p.ready()
    p.press_start()
    xcom = p.seat(x)
    xcom.wait_for("the first base", lambda: session.has_state(xcom, "BuildNewBaseState") or None, timeout=60)
    xcom.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": BASE})
    p.begin()
    p.slow_clock()
    return xcom


def check_start(p, split):
    TB.check_sides(p, split)
    for n in range(len(split)):
        bases = [b["name"] for b in geo_state(p.seat(n))["bases"]]
        TB.want(bases == [BASE], f"seat {n} holds the bases {bases}")
    p.assert_worlds_equal("start")


def check_objects(p, split):
    r = p.host.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
                   "trajectory": "P0", "state": "flying", "lon": LAND_LON + 2.0, "lat": -LAND_LAT})
    for n in TB.seats_of(split, "A"):
        gc = p.seat(n)
        gc.wait_for(f"the UFO at seat {n}", lambda: any(u["id"] == r["ufo_id"] for u in geo_state(gc)["ufos"]) or None, timeout=10)


def check_orders(p, split):
    def flares(gc):
        return party.transfers(gc, "STR_ELECTRO_FLARE")

    for n in TB.seats_of(split, "A"):
        before = p.host.cmd({"cmd": "shared_stats"}).get("failCount", 0)
        p.seat(n).cmd({"cmd": "shared_cmd", "jcmd": "buy", "baseId": 0, "payload": BUY})
        if n:
            p.host.wait_for(f"the refusal of seat {n}'s order",
                            lambda: p.host.cmd({"cmd": "shared_stats"}).get("failCount", 0) > before or None, timeout=10)
        time.sleep(0.5)
        TB.want(flares(p.host) == 0, f"seat {n}, an alien player, bought for X-COM")
        # the window that names the refusal stops the clock
        session.press_back_when_shown(p.seat(n), f"the refusal at seat {n}", codes=(REFUSED,), timeout=10)
    p.seat(split.index("X")).ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": 0, "payload": BUY})
    p.wait_all("X-COM's own order", lambda gc: flares(gc) == 1, timeout=10)


def build_defence(p, xcom):
    """A finished missile defence: without one no window opens."""
    kind, x, y = "STR_MISSILE_DEFENSES", 0, 3
    xcom.ok({"cmd": "fac_build", "facility": kind, "x": x, "y": y, "base": BASE})
    p.wait_all("the defence", lambda gc: pvp_fixture._facility_index(gc, BASE, kind, x, y) is not None, timeout=10)
    for gc in p.clients + [p.host]:
        gc.ok({"cmd": "set_facility_build_time", "baseId": pvp_fixture._base_index(gc, BASE), "time": 0,
               "index": pvp_fixture._facility_index(gc, BASE, kind, x, y)})


def check_defence(p, split, before_choice=None):
    x = split.index("X")
    build_defence(p, p.seat(x))
    p.host.ok({"cmd": "spawn_base_assault", "base": BASE, "type": "STR_BATTLESHIP"})
    for gc in p.all:
        gc.cmd({"cmd": "geo_set_speed", "idx": 1})
    p.wait_all("the base defence window", lambda gc: gc.ok({"cmd": "base_defense_view"})["found"], timeout=30)
    p.slow_clock()
    if before_choice:
        before_choice()
    chooser = [n for n in range(len(split)) if p.seat(n).ok({"cmd": "base_defense_view"})["buttons"].get(LET_IN)]
    TB.want(chooser == [x], f"the choice is offered to the seats {chooser}, want {[x]}")
    session.click_widget_ready(p.seat(x), LET_IN)
    aliens = TB.seats_of(split, "A")
    for n in [x] + aliens[:-1]:
        session.click_widget_ready(p.seat(n), "OK")
    time.sleep(3)
    TB.want(not session.has_state(p.host, "BriefingState"), f"the battle started without the OK of seat {aliens[-1]}")
    session.click_widget_ready(p.seat(aliens[-1]), "OK")
    p.wait_all("the briefing", lambda gc: session.has_state(gc, "BriefingState"), timeout=30)


def close_pages(p):
    """Every player reads and closes its windows after the battle, until all are on the globe."""
    def step(gc):
        top = session.top_state(gc)
        if top == "GeoscapeState":
            return True
        gc.cmd({"cmd": "coop_dialog_back" if top == "CoopState" else "dismiss_popup"})
        return False
    p.wait_all("the globe after the battle", step, timeout=60, interval=0.25)


def check_battle(p, split):
    p.enter_battle()
    TB.check_sides(p, split)
    TB.check_units(p, split)
    TB.check_sight(p, split)
    p.assert_battles_equal("base defence")
    TB.aliens_turn(p, split)
    TB.check_giving_up(p, split, TB.seats_of(split, "A")[-1])       # X-COM keeps its only base
    close_pages(p)
    p.wait_globe()


def check_month(p, split):
    before = geo_state(p.host)["monthsPassed"]
    p.host.ok({"cmd": "set_geo_day", "day": 28, "hour": 12})
    end = time.time() + 180
    while geo_state(p.host)["monthsPassed"] == before:
        TB.want(time.time() < end, "the month did not end within 180 s")
        p.skip_minutes(60 * 24)
    p.wait_globe()
    p.assert_worlds_equal("after the month")
    for n in TB.seats_of(split, "A"):
        shown = p.seat(n).cmd({"cmd": "pvp_funds_shown"}).get("fundsShown")
        TB.want(shown == SHOWN_FUNDS, f"seat {n} is shown {shown}")


STEPS = {"start": check_start, "objects": check_objects, "orders": check_orders, "defence": check_defence,
         "battle": check_battle, "month": check_month}


def play(tag, split):
    """One campaign of `split` through all steps. Prints one line per step, returns the names of those that failed."""
    bad = []
    with party.Party(tag, players=len(split)) as p:
        bring_up(p, split)
        for name, run in STEPS.items():
            try:
                run(p, split)
                print(f"PASS {split}-{name}", flush=True)
            except Exception as e:
                bad.append(f"{split}-{name}")
                print(f"FAIL {split}-{name}: {type(e).__name__}: {str(e)[:700]}", flush=True)
                if name in ("defence", "battle"):       # the next step needs the globe
                    break
    return bad
