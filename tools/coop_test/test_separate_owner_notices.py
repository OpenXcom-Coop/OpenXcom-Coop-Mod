"""Separate campaign: notices about a base reach the player who owns it, and a notice that both players get opens one of
the player's own bases.

One campaign, every row played for both players (test mod: a Skyranger that refuels with an item no base has, an
Interceptor that reports when it is ready, one topic per base that unlocks something of every kind, no research needed for
a psi lab).
  fuel       at each base a Skyranger finds nothing to refuel with and an Interceptor is fuelled up in the same half hour:
             each player gets the two windows of its own base and none of the other base.
  dogfight   the second player gets "unable to engage" for its own craft and not for the host's.
  research   Shared Research on, both bases finish a topic in the same night: both players get the five "we can now ..."
             windows of both topics, and their second button opens one of the player's own bases every time.
  psi        month end, psi training once a month. A psi lab at the second player's base only: the second player gets the
             psi training window with its base, the host gets no window. A month later the host's base has a lab too and
             a soldier of the second player lives there: the second player's window has both bases, its page for the host's
             base lists only its own soldier, and the host's window has only the host's base. While a player is on a base's
             page, its mark on the partner's globe sits on BASES (after the monthly report it sat on FUNDING).

A shared campaign keeps its behaviour (row "shared"): both players get the fuel, dogfight and psi training windows, and the
buttons open the shared base.

  * PASS (exit 0): every row holds.
  * FAIL (exit 1): a row failed. "setup:" marks a row whose staging did not take.

Run:  py -3 tools/coop_test/test_separate_owner_notices.py [separate] [shared]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import shared_fixture  # noqa: E402
import test_separate_owner_screens as screens  # noqa: E402
from test_partner_mark_in_base import MARKS  # noqa: E402
from test_separate_owner_screens import (  # noqa: E402
    FAILS, GLOBE, NET_S, base_list, check, click, hire_into, hold_events, index, shown_base, soldiers, stack, texts, top,
    wait)

BASES_MARK = MARKS.index("BASES")
NOTICE, REPORT, PSI, PSI_PAGE = "CraftErrorState", "MonthlyReportState", "PsiTrainingState", "AllocatePsiTrainingState"
PSI_LAB, PSI_CELL = "STR_PSIONIC_LABORATORY", (0, 3)       # a free cell of the starting base
# the window -> its second button and the screen that opens
UNLOCKS = {"NewPossibleResearchState": ("ALLOCATE RESEARCH", "ResearchState"),
           "NewPossibleManufactureState": ("ALLOCATE MANUFACTURE", "ManufactureState"),
           "NewPossiblePurchaseState": ("PURCHASE", "PurchaseState"),
           "NewPossibleCraftState": ("PURCHASE", "PurchaseState"),
           "NewPossibleFacilityState": ("BASES", "BasescapeState")}


def run(host, client, handle, done, timeout):
    """Run both clocks at 5 minutes a step until done() is true. handle(gc, state) deals with a window on top of a
    machine's globe and returns True, or returns False to have it closed. Returns done()'s last value."""
    end = time.time() + timeout
    while time.time() < end and not done():
        for gc in (host, client):
            state = top(gc)
            if state == GLOBE:
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
            elif not handle(gc, state):
                gc.cmd({"cmd": "dismiss_popup"})
        time.sleep(0.05)
    geo.slow_clock(host, client)
    return done()


def drain(host, client, handle, quiet=1.0):
    """Deal with the windows that are still coming, until both globes stay clear for `quiet` seconds."""
    clear = time.time()
    while time.time() - clear < quiet:
        for gc in (host, client):
            state = top(gc)
            if state != GLOBE:
                clear = time.time()
                if not handle(gc, state):
                    gc.cmd({"cmd": "dismiss_popup"})
        time.sleep(0.05)


def refuel_at(host, client, base):
    """The base's Skyranger is short of fuel, its first Interceptor full; both are in the refuelling step."""
    crafts = next(b for b in base_list(host) if b["name"] == base)["crafts"]
    for kind, fuel in (("STR_SKYRANGER", 100), ("STR_INTERCEPTOR", 999999)):
        craft = next(c for c in crafts if c["type"] == kind)
        for gc in (client, host):
            gc.ok({"cmd": "craft_force", "base": base, "craft_id": craft["id"], "craft_type": kind,
                   "status": "STR_REFUELLING", "fuel": fuel, "lowFuel": False})


def fuel_notices(host, client):
    """Half an hour and a bit. Returns the texts of the notices each machine got."""
    got = {host.name: [], client.name: []}

    def handle(gc, state):
        if state == NOTICE:
            got[gc.name].append(" ".join(texts(gc)))
        return False

    start = geo.game_minutes(host)
    assert run(host, client, handle, lambda: geo.game_minutes(host) - start >= 35, 45), "setup: the clock did not run"
    drain(host, client, handle)
    return got


def kinds(notices, base):
    """How many notices of each kind name the base."""
    named = [t for t in notices if base in t]
    return (sum("refuel" in t.lower() for t in named), sum("ready" in t.lower() for t in named))


def row_fuel(host, client):
    for base in ("HostBase", "ClientBase"):
        refuel_at(host, client, base)
    got = fuel_notices(host, client)
    for gc, own, other in ((host, "HostBase", "ClientBase"), (client, "ClientBase", "HostBase")):
        check(f"fuel: {gc.name} gets the two notices of its {own}", kinds(got[gc.name], own) == (1, 1), got[gc.name])
        check(f"fuel: {gc.name} gets no notice of {other}", kinds(got[gc.name], other) == (0, 0), got[gc.name])


def dogfight_notice(host, client, base):
    """The host's "unable to engage" for the base's Interceptor. Returns whether the second player gets the window."""
    craft = next(c for c in next(b for b in base_list(host) if b["name"] == base)["crafts"]
                 if c["type"] == "STR_INTERCEPTOR")
    applied = client.ok({"cmd": "shared_stats"})["applyCount"]
    host.ok({"cmd": "shared_alert", "cls": "DogfightErrorState", "msg": "STR_UNABLE_TO_ENGAGE_AIRBORNE",
             "craft_id": craft["id"], "craft_type": craft["type"]})
    client.wait_for("the notice reached the second player's machine",
                    lambda: client.ok({"cmd": "shared_stats"})["applyCount"] > applied or None, timeout=NET_S, interval=0.05)
    shown = bool(wait(lambda: top(client) == "DogfightErrorState", 1))
    client.ok({"cmd": "close_screens"})
    return shown


def row_research(host, client):
    for gc in (client, host):
        gc.ok({"cmd": "set_research_sync", "enabled": True})
        for base, topic in (("HostBase", "STR_COOP_OWN_FOUND_H"), ("ClientBase", "STR_COOP_OWN_FOUND_C")):
            gc.ok({"cmd": "start_research", "base": base, "topic": topic, "cost": 1, "scientists": 5})
    opened = night_windows(host, client, 2 * len(UNLOCKS))
    for gc, own in ((host, "HostBase"), (client, "ClientBase")):
        windows = [w for w, _, _ in opened[gc.name]]
        check(f"research: {gc.name} gets the five windows of both bases' topics",
              all(windows.count(w) == 2 for w in UNLOCKS), windows)
        for window, (_, screen) in UNLOCKS.items():
            got = [(s, b) for w, s, b in opened[gc.name] if w == window]
            check(f"research: {gc.name}'s button in {window} opens its own {own}",
                  bool(got) and all(g == (screen, own) for g in got), got)


def night_windows(host, client, want):
    """Midnight comes. Press the second button of every "we can now ..." window. Returns {machine: [(window, screen that
    opened, its base)]}."""
    opened = {host.name: [], client.name: []}

    def handle(gc, state):
        if state not in UNLOCKS:
            return False
        click(gc, UNLOCKS[state][0])
        wait(lambda: top(gc) not in (state, GLOBE))
        shown = shown_base(gc)
        opened[gc.name].append((state, shown["state"], shown["base"]))
        gc.ok({"cmd": "close_screens"})
        return True

    day = host.ok({"cmd": "geo_clock"})["day"]
    host.ok({"cmd": "set_geo_day", "day": day, "hour": 23})
    start = geo.game_minutes(host)
    run(host, client, handle, lambda: geo.game_minutes(host) - start >= 70 or all(len(o) >= want for o in opened.values()),
        60)
    drain(host, client, handle)
    return opened


def build_lab(host, client, owner, base):
    x, y = PSI_CELL
    owner.ok({"cmd": "fac_build", "base": base, "facility": PSI_LAB, "x": x, "y": y})

    def at(gc):
        facs = base_list(gc)[index(gc, base)]["facilities"]
        return next((i for i, f in enumerate(facs) if (f["type"], f["x"], f["y"]) == (PSI_LAB, x, y)), None)

    for gc in (client, host):
        gc.wait_for("the lab is placed", lambda gc=gc: at(gc) is not None or None, timeout=NET_S, interval=0.1)
        gc.ok({"cmd": "set_facility_build_time", "baseId": index(gc, base), "index": at(gc), "time": 0})


def partner_in_bases(gc):
    """Whether gc's game knows that its partner is in the bases. The mark itself is drawn when no window covers the globe."""
    return bool(gc.ok({"cmd": "peer_marks"})["marks"][BASES_MARK]["shownSeats"])


def month_end(host, client, last_day):
    """The month ends. Both players close their report and look into every base of the psi training window. Returns
    {machine: {base: the soldiers its page lists}}, {} for a player who got no window; None without a report."""
    seen = {host.name: None, client.name: None}

    def handle(gc, state):
        if state == REPORT:
            if seen[gc.name] is None:
                seen[gc.name] = {}
            click(gc, "OK")
            wait(lambda: top(gc) != REPORT)
            return True
        if state != PSI:
            return False
        names = [b["name"] for b in base_list(gc)]
        for base in [t for t in texts(gc) if t in names]:
            click(gc, base)
            wait(lambda: top(gc) == PSI_PAGE)
            other = client if gc is host else host
            check(f"psi: {other.name} sees {gc.name}'s mark on BASES while it is on the page of {base}",
                  wait(lambda: partner_in_bases(other), 3), other.ok({"cmd": "peer_marks"})["marks"][BASES_MARK])
            page = wait(lambda: gc.ok({"cmd": "alloc_screen_probe", "base": base}).get("rows"), 3) or []
            seen[gc.name][base] = sorted(r["soldierId"] for r in page)
            click(gc, "OK")
            wait(lambda: top(gc) == PSI)
        click(gc, "OK")
        wait(lambda: top(gc) != PSI)
        return True

    host.ok({"cmd": "set_geo_day", "day": last_day, "hour": 23})
    run(host, client, handle, lambda: all(s is not None for s in seen.values()), 60)
    drain(host, client, handle)
    return seen


def ids(gc, base, seat=None):
    return sorted(s["id"] for s in soldiers(gc, base) if seat in (None, s["owner"]))


def row_psi(host, client):
    build_lab(host, client, client, "ClientBase")
    seen = month_end(host, client, 31)
    check("psi: a lab at the second player's base only: the host gets no psi training window", seen["host"] == {}, seen)
    check("psi: the second player trains its own soldiers at its base",
          seen["client"] == {"ClientBase": ids(host, "ClientBase", 1)}, seen)
    build_lab(host, client, host, "HostBase")
    guest = hire_into(host, client, client, "HostBase", 1)
    seen = month_end(host, client, 28)
    check("psi: labs at both bases: the host's window has only its own base with its own soldiers",
          seen["host"] == {"HostBase": ids(host, "HostBase", 0)}, seen)
    check("psi: the second player's window has the host's base too, with only its own soldier there",
          seen["client"] == {"HostBase": [guest], "ClientBase": ids(host, "ClientBase", 1)}, seen)


def bring_up(tag, ports, **kw):
    js = shared_fixture.bring_up(tag, ports, mods=(screens.MOD,), host_options=screens.OPTIONS,
                                 client_options=screens.OPTIONS, **kw)
    for gc in (js.host, js.client):
        gc.ok({"cmd": "set_seed", "seed": 7})
    geo.slow_clock(js.host, js.client)
    hold_events(js.host)
    return js


def separate():
    js = bring_up("sep_owner_notices", (47470, 47471, 47472), campaign_mode="coop", host_base="HostBase",
                  client_base="ClientBase")
    host, client = js.host, js.client
    try:
        row_fuel(host, client)
        check("dogfight: the second player is not told that the host's craft cannot engage",
              not dogfight_notice(host, client, "HostBase"), stack(client))
        check("dogfight: the second player is told that its own craft cannot engage",
              dogfight_notice(host, client, "ClientBase"), stack(client))
        row_research(host, client)
        row_psi(host, client)
    finally:
        js.shutdown()


def shared():
    js = bring_up("shared_owner_notices", (47473, 47474, 47475))
    host, client = js.host, js.client
    try:
        base = base_list(host)[0]["name"]
        refuel_at(host, client, base)
        got = fuel_notices(host, client)
        check("shared: both players get the two fuel notices of the shared base",
              [kinds(got[gc.name], base) for gc in (host, client)] == [(1, 1)] * 2, got)
        check("shared: the second player is told that the craft cannot engage", dogfight_notice(host, client, base),
              stack(client))
        for gc in (client, host):
            gc.ok({"cmd": "start_research", "base": base, "topic": "STR_COOP_OWN_FOUND_H", "cost": 1, "scientists": 5})
        opened = night_windows(host, client, len(UNLOCKS))
        want = [(w, s, base) for w, (_, s) in UNLOCKS.items()]
        check("shared: the buttons of both players' windows open the shared base",
              all(sorted(opened[gc.name]) == sorted(want) for gc in (host, client)), opened)
        build_lab(host, client, host, base)
        seen = month_end(host, client, 31)
        check("shared: both players get the psi training window, each with its own soldiers",
              all(seen[gc.name] == {base: ids(gc, base, seat)} for gc, seat in ((host, 0), (client, 1))), seen)
    finally:
        js.shutdown()


def main():
    rows = {"separate": separate, "shared": shared}
    for name in sys.argv[1:] or list(rows):
        t0 = time.time()
        try:
            rows[name]()
        except (AssertionError, TimeoutError, RuntimeError, StopIteration) as e:
            check(name, False, f"{type(e).__name__}: {e}")
        print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    if FAILS:
        print(f"FAILED {len(FAILS)} rows")
        sys.exit(1)
    print("PASS: every notice reaches the owner of its base, and its buttons open an own base")


if __name__ == "__main__":
    main()
