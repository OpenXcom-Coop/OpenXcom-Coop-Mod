"""The checks for a campaign of one X-COM player against one to three alien players, used by the tests test_teams_campaign_*.

A split is one letter per seat, the host first: "AXA" = the host and seat 2 play the aliens, seat 1 plays X-COM.

Steps, one PASS / FAIL line each:
  start      every machine names the same sides. There is one base, the X-COM player's, on every machine.
  objects    an undetected UFO of the host's world is on every alien player's globe.
  orders     the host refuses each order of an alien player. X-COM's own order goes through.
  waypoint   X-COM's craft reaches a point on the globe: the point is gone on every machine, only X-COM has the window.
  lobby      the line about a player in the lobby, before START and over the running campaign: an alien player reads $1,000
             and nothing about X-COM's bases and crafts, the X-COM player reads its own.
  defence    a UFO reaches the base: every player has the window, only the X-COM player chooses, and the battle starts
             after the OK of all, not before the last one.
  battle     seats and sides in that battle, equal battles, the aliens surrender. Only the X-COM player has SELL on the page
             after it and the windows about its base. All are on the globe again.
  month      the month ends, all worlds are equal and every alien player is shown $1,000.
"""

import time

import geo
import party
import pvp_fixture
import session
import team_battle as TB
import test_lobby_details_line as details
import test_shared_page3 as page3
from harness import LAND_LAT, LAND_LON

BASE = "XcomBase"
BUY = {"items": [{"type": 0, "rule": "STR_ELECTRO_FLARE", "qty": 1}]}
SHOWN_FUNDS = 1000
LET_IN = "Let them in..."
REFUSED = 556
SPARE_LINE = f"Funds: {SHOWN_FUNDS}"
AFTER_BATTLE = ("GeoscapeState", "DebriefingState", "CoopState")


def geo_state(gc):
    return gc.ok({"cmd": "geo_state"})


def lobby_lines(gc):
    """The line about each player. The mouse on a list that was not drawn yet has no effect: once more then."""
    for _ in range(4):
        lines = details.shown(gc)
        if all(isinstance(line, tuple) or "Funds" in line for line in lines.values()):
            break
    return lines


def bring_up(p, split):
    x = split.index("X")
    p.lobby("separate")
    for n in TB.seats_of(split, "A"):
        p.host.ok({"cmd": "lobby_set_team", "row": p.lobby_row(p.host, n), "team": "Alien"})
        p.wait_all("the pick", lambda gc: gc.ok({"cmd": "coop_sides"})["sides"][n] == "alien", timeout=10)
    p.lines_before_start = [lobby_lines(gc) for gc in p.all]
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


def check_waypoint(p, split):
    """X-COM's craft reaches a point on the globe: the point and the craft's target are gone on every machine, and only the
    X-COM player has the window about it."""
    xcom = p.seat(split.index("X"))

    def craft(gc):
        return next(c for b in geo_state(gc)["bases"] for c in b["crafts"] if c["type"] == "STR_INTERCEPTOR")

    def targets():
        return [(len(geo_state(gc)["waypoints"]), craft(gc)["destKind"]) for gc in p.all]

    xcom.ok({"cmd": "craft_order", "order": "target", "craft_id": craft(xcom)["id"], "craft_type": "STR_INTERCEPTOR",
             "lon": LAND_LON + 0.03, "lat": LAND_LAT})
    p.wait_all("the craft's point", lambda gc: (len(geo_state(gc)["waypoints"]), craft(gc)["destKind"]) == (1, "other"), timeout=10)
    p.skip_minutes(120, speed_idx=2, interest=geo.popup("CraftPatrolState"))
    TB.want(session.has_state(xcom, "CraftPatrolState"), f"the craft did not arrive within two hours: {targets()}")
    time.sleep(1.0)
    shown = [n for n in range(len(split)) if session.has_state(p.seat(n), "CraftPatrolState")]
    TB.want(shown == [split.index("X")], f"the window about the craft is open at the seats {shown}")
    TB.want(targets() == [(0, "none")] * len(split), f"points on the globe and the craft's target per seat: {targets()}")
    xcom.ok({"cmd": "dismiss_popup"})
    xcom.ok({"cmd": "craft_order", "order": "return", "craft_id": craft(xcom)["id"], "craft_type": "STR_INTERCEPTOR"})
    p.wait_globe()


def check_lobby(p, split):
    x = split.index("X")
    for gc in p.all:
        details.coop_lobby(gc)
    funds = geo_state(p.seat(x))["funds"]
    base = geo_state(p.seat(x))["bases"][0]
    right = (funds, 1, len(base["crafts"]))
    wrong = []
    for when, lines in (("before START", p.lines_before_start), ("running", [lobby_lines(gc) for gc in p.all])):
        for n, shown in enumerate(lines):
            line = next(v for k, v in shown.items() if k.startswith(p.names[x]))
            if n != x and SPARE_LINE not in str(line):
                wrong.append(f"{when}: seat {n}, an alien player, reads {line} about X-COM")
            if n == x and when == "running" and line != right:
                wrong.append(f"{when}: X-COM's player reads {line}, want {right}")
    for gc in p.all:
        gc.ok({"cmd": "dismiss_popup"})
    p.wait_globe()
    TB.want(not wrong, "; ".join(wrong))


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


def close_pages(p, split):
    """Every player reads and closes its windows after the battle, until all are on the globe. What is sold and what
    the base has no room for is for the X-COM player only."""
    windows = {n: [] for n in range(len(split))}

    def page(gc):
        if session.top_state(gc) == "CoopState":
            gc.cmd({"cmd": "coop_dialog_back"})
        return session.top_state(gc) == "DebriefingState"
    p.wait_all("the page after the battle", page, timeout=30)
    time.sleep(2)       # the world after the battle reaches the other machines behind the page
    buttons = {}
    for n in windows:
        TB.want(page3.to_page2(p.seat(n)), f"seat {n} cannot turn to the page of the recovered items")
        shown = p.seat(n).ok({"cmd": "debrief_state"})
        buttons[n] = [k for k in ("sellVisible", "transferVisible") if shown.get(k)]

    def step(gc):
        top = session.top_state(gc)
        if top == "GeoscapeState":
            return True
        seen = windows[p.all.index(gc)]
        if top not in AFTER_BATTLE and top not in seen:
            seen.append(top)
        gc.cmd({"cmd": "coop_dialog_back" if top == "CoopState" else "dismiss_popup"})
        return False
    p.wait_all("the globe after the battle", step, timeout=60, interval=0.25)
    print(f"     buttons {buttons}, windows {windows}", flush=True)
    aliens = TB.seats_of(split, "A")
    TB.want("sellVisible" in buttons[split.index("X")], f"the X-COM player cannot sell: {buttons}")
    TB.want(not any(buttons[n] for n in aliens), f"alien players can sell X-COM's items: {buttons}")
    TB.want(not any(windows[n] for n in aliens), f"alien players have windows about X-COM's base: {windows}")


def check_battle(p, split):
    p.enter_battle()
    TB.check_sides(p, split)
    TB.check_units(p, split)
    TB.check_sight(p, split)
    p.assert_battles_equal("base defence")
    TB.aliens_turn(p, split)
    TB.check_giving_up(p, split, TB.seats_of(split, "A")[-1])       # X-COM keeps its only base
    close_pages(p, split)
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


STEPS = {"start": check_start, "objects": check_objects, "orders": check_orders, "waypoint": check_waypoint, "lobby": check_lobby,
         "defence": check_defence, "battle": check_battle, "month": check_month}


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
