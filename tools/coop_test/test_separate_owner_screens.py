"""Separate campaign: a screen or list never leads a player to an order for the other player's base, or to a mission that
belongs to the other player.

One campaign, every row played for both players. Both starting bases can hold 10 live aliens (test mod).
  soldier window   closing the window of an own soldier who is stationed at the other player's overfull base goes back to
                   where the player came from. The base's owner, who closes one of its own soldiers there, gets the storage
                   message and the Sell screen.
  overview         the production, research and prisoner overviews (keys P, C and J on the globe) list the player's own base
                   and not the other player's. A click on the own row opens that base, and the player's "+" mark on the
                   other player's globe goes from the speed button to BASES.
  tracker          INTERCEPT in the window the UFO tracker (key T) opens for a mission site: with different factions a site
                   that belongs to the other player gets "This mission belongs to <player>", as on the globe, and the host
                   refuses a craft order for it. The owner can send its craft. With one faction both players can.
  containment      both bases hold one live alien too many in the first hour after a load: each player gets the message and
                   the screen for its own base only. While the second player's screen is open, the host is back on the globe
                   and can order for its base. Nothing is refused and the clock runs again afterwards.

A shared campaign keeps its behaviour (row "shared"): the second player gets the overviews with the shared base, the
message and the Sell screen after closing a soldier's window, and may intercept any site.

  * PASS (exit 0): every row holds.
  * FAIL (exit 1): a row failed. "setup:" marks a row whose staging did not take.

Run:  py -3 tools/coop_test/test_separate_owner_screens.py [separate] [shared]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from test_partner_mark_in_base import MARKS, mark_stays_on, marks  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_OwnBase_Test")
OPTIONS = {"storageLimitsEnforced": True, "coopAutoReport": 2}
RIFLE, RIFLES = "STR_RIFLE", 300        # 60 of stores, more than the starting base has
ALIEN, ALIEN_ROOM = "STR_SECTOID_SOLDIER", 10
BOX, SELL, PRISON = "ErrorMessageState", "SellState", "ManageAlienContainmentState"
GLOBE = "GeoscapeState"
JOB, PROJECT = "STR_COOP_OWN_JOB", "STR_COOP_OWN_LONG"
OVERVIEWS = (("production", ord("p"), "GlobalManufactureState", "ManufactureState"),
             ("research", ord("c"), "GlobalResearchState", "ResearchState"),
             ("prisoners", ord("j"), "GlobalAlienContainmentState", PRISON))
UI_S, NET_S = 10, 30
FAILS = []


def check(row, ok, detail):
    print(("PASS " if ok else "FAIL ") + row + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        FAILS.append(row)


def stack(gc):
    return session.states_stripped(gc)


def top(gc):
    return (stack(gc) or [""])[-1]


def wait(fn, timeout=UI_S, interval=0.1):
    """fn()'s first true value, or its last value after the timeout: the caller reports it."""
    end = time.time() + timeout
    while True:
        value = fn()
        if value or time.time() > end:
            return value
        time.sleep(interval)


def texts(gc):
    return [w["text"] for w in gc.ok({"cmd": "list_widgets"})["widgets"] if w.get("text")]


def click(gc, caption):
    session.wait_widget_ready(gc, caption)
    return gc.cmd({"cmd": "click_widget", "match": caption})


def shown_base(gc):
    return gc.ok({"cmd": "screen_base"})


def base_list(gc):
    return gc.ok({"cmd": "geo_state"})["bases"]


def index(gc, base):
    return next(i for i, b in enumerate(base_list(gc)) if b["name"] == base)


def stock(gc, base, item):
    return gc.ok({"cmd": "base_report", "base": base})["storage"].get(item, 0)


def soldiers(gc, base):
    return next(b["soldiers"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == base)


def give(host, client, base, item, count):
    for gc in (client, host):
        gc.ok({"cmd": "give_items", "base": base, "item": item, "count": count})


def hire_into(host, client, buyer, base, seat):
    """The buyer hires one soldier into the other player's base; it arrives. Returns its id."""
    def own():
        return {s["id"] for s in soldiers(host, base) if s["owner"] == seat}
    before = own()
    buyer.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": 1, "kind": "soldier", "base": base})
    for gc in (host, client):
        gc.wait_for("the recruit is on its way",
                    lambda gc=gc: gc.ok({"cmd": "incoming_transfers", "base": base})["soldiers"] == 1 or None,
                    timeout=NET_S, interval=0.1)
    host.ok({"cmd": "force_transfer_arrivals", "base": base})
    new = wait(lambda: own() - before, NET_S)
    assert len(new) == 1, f"setup: no recruit of player {seat} at {base}: {soldiers(host, base)}"
    guest = new.pop()
    client.wait_for("the recruit is in the second player's world",
                    lambda: any(s["id"] == guest for s in soldiers(client, base)) or None, timeout=NET_S, interval=0.1)
    return guest


def close_soldier(gc, base, sid):
    """Open the soldier's window over the globe and press its OK. Returns the screens that are left over the globe."""
    assert wait(lambda: top(gc) == GLOBE), f"setup: {gc.name} is not on the globe: {stack(gc)}"
    gc.ok({"cmd": "open_soldier_info", "base": base, "soldierId": sid, "foreign": True})
    assert wait(lambda: top(gc) == "SoldierInfoState"), f"setup: no soldier window on {gc.name}: {stack(gc)}"
    click(gc, "OK")
    assert wait(lambda: "SoldierInfoState" not in stack(gc)), f"setup: the soldier window stays open: {stack(gc)}"
    s = stack(gc)
    return s[s.index(GLOBE) + 1:]


def fix_amount(gc, item, amount, button):
    """Mark `amount` of `item` on the open base screen and press its button; True when the screen closed."""
    wait(lambda: bool(gc.cmd({"cmd": "screen_rows"}).get("rows")))
    depth = len(stack(gc))
    gc.cmd({"cmd": "screen_set_amount", "item": item, "amount": amount})
    click(gc, button)
    return wait(lambda: len(stack(gc)) < depth)


def row_soldier_window(host, client, owner, visitor, base, guest):
    seat = 0 if owner is host else 1
    own = next(s["id"] for s in soldiers(host, base) if s["owner"] == seat)
    give(host, client, base, RIFLE, RIFLES)
    r = host.ok({"cmd": "base_report", "base": base})
    assert r["usedStores"] > r["availableStores"], f"setup: {base} is not overfull: {r['usedStores']}"
    left = close_soldier(visitor, base, guest)
    if left:
        print(f"  {visitor.name}: {texts(visitor)[:2]}; below it {shown_base(visitor)}", flush=True)
    check(f"soldier window: {visitor.name} closes its soldier's window at the overfull {base} and is back where it came from",
          left == [], f"{left} opened")
    visitor.ok({"cmd": "close_screens"})
    left = close_soldier(owner, base, own)
    check(f"soldier window: {owner.name} gets the storage message and the Sell screen for its own {base}",
          left == [SELL, BOX], f"{left} opened")
    if left == [SELL, BOX]:
        owner.cmd({"cmd": "dismiss_popup"})
        fix_amount(owner, RIFLE, RIFLES, "Sell/Sack")
    owner.ok({"cmd": "close_screens"})
    sold = wait(lambda: stock(host, base, RIFLE) == stock(client, base, RIFLE) < RIFLES)
    assert sold, f"setup: {base}'s rifles were not sold: {stock(host, base, RIFLE)} / {stock(client, base, RIFLE)}"


def start_jobs(host, client, bases):
    for owner, base in bases:
        owner.ok({"cmd": "manufacture_start", "base": base, "item": JOB, "engineers": 2, "qty": 1})
        for gc in (client, host):
            gc.ok({"cmd": "start_research", "base": base, "topic": PROJECT, "cost": 100000, "scientists": 2})
        give(host, client, base, ALIEN, 1)


def row_overview(gc, partner, own, other, name, key, screen, opened):
    gc.ok({"cmd": "close_screens"})
    # the mark has left the screen of the row before
    assert wait(lambda: marks(partner) in [[b] for b in MARKS[:6]]), f"setup: {partner.name}'s marks: {marks(partner)}"
    gc.ok({"cmd": "inject_input", "kind": "key", "key": key})
    assert wait(lambda: top(gc) == screen), f"setup: {gc.name}: no {name} overview: {stack(gc)}"
    session.wait_widget_ready(gc, "OK")
    rows = gc.ok({"cmd": "top_list"})["rows"]
    names = [r["text"] for r in rows]
    check(f"overview: {gc.name}'s {name} list has its {own}" + (f" and not {other}" if other else ""),
          own in names and other not in names, names)

    def follow(base):
        """Click the row below the base's name."""
        row = rows[names.index(base) + 1]
        gc.ok({"cmd": "inject_input", "kind": "click", "x": row["wx"], "y": row["wy"]})
        wait(lambda: top(gc) == opened)
        return shown_base(gc)

    if other in names:
        print(f"  {gc.name}: a click on {other}'s row opens {follow(other)}", flush=True)
        gc.ok({"cmd": "close_screens"})
        gc.ok({"cmd": "inject_input", "kind": "key", "key": key})
        wait(lambda: top(gc) == screen)
        session.wait_widget_ready(gc, "OK")
    if own in names:
        got = follow(own)
        check(f"overview: a click on the row opens {gc.name}'s own base ({name})",
              (got["state"], got["base"]) == (opened, own), got)
        ok, seen = mark_stays_on(partner, "BASES")
        check(f"overview: {partner.name} sees {gc.name}'s mark on BASES only while it is on that screen ({name})", ok,
              f"marks seen: {seen}")
    gc.ok({"cmd": "close_screens"})


def spawn_site(host, client, near, owner):
    b = next(b for b in base_list(host) if b["name"] == near)
    sid = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                   "lon": b["lon"] + 0.3, "lat": b["lat"], "race": "STR_SECTOID", "hours": 2000, "owner": owner})["site_id"]
    client.wait_for("the site is in the second player's world",
                    lambda: any(s["id"] == sid for s in client.ok({"cmd": "geo_state"})["missionSites"]) or None,
                    timeout=NET_S, interval=0.1)
    return sid


def tracker_intercept(gc, sid):
    """Globe, key T, a click on the site's row, INTERCEPT. Returns (the state on top, its texts)."""
    gc.ok({"cmd": "close_screens"})
    gc.ok({"cmd": "inject_input", "kind": "key", "key": ord("t")})
    assert wait(lambda: top(gc) == "UfoTrackerState"), f"setup: {gc.name}: no tracker: {stack(gc)}"
    session.wait_widget_ready(gc, "Cancel")     # the window drops a click while it opens, which takes longer on a busy machine
    rows = gc.ok({"cmd": "top_list"})["rows"]
    row = next((r for r in rows if "terror" in r["text"].lower() and r["text"].endswith(f"-{sid}")), None)
    assert row, f"setup: {gc.name}: the tracker does not list site {sid}: {[r['text'] for r in rows]}"
    gc.ok({"cmd": "inject_input", "kind": "click", "x": row["wx"], "y": row["wy"]})
    assert wait(lambda: top(gc) == "TargetInfoState"), f"setup: {gc.name}: no target window: {stack(gc)}"
    click(gc, "INTERCEPT")
    wait(lambda: top(gc) != "TargetInfoState")
    out = top(gc), " ".join(texts(gc))
    gc.ok({"cmd": "close_screens"})
    return out


def order(host, client, gc, base, sid):
    """The player sends its Interceptor to the site. Returns (accepted, the host's reason)."""
    craft = next(c for c in next(b for b in base_list(host) if b["name"] == base)["crafts"]
                 if c["type"] == "STR_INTERCEPTOR")
    for m in (host, client):
        m.ok({"cmd": "craft_force", "base": base, "craft_id": craft["id"], "craft_type": craft["type"],
              "status": "STR_READY", "fuel": 999999, "lowFuel": False})
        m.ok({"cmd": "shared_reset_stats"})
    gc.ok({"cmd": "craft_order", "order": "target", "craft_id": craft["id"], "craft_type": craft["type"], "site_id": sid})

    def answered():
        s = gc.ok({"cmd": "shared_stats"})
        status = next(c["status"] for b in base_list(host) if b["name"] == base for c in b["crafts"]
                      if (c["type"], c["id"]) == (craft["type"], craft["id"]))
        return (status == "STR_OUT", s["lastFail"]) if s["failCount"] or status == "STR_OUT" else None

    got = wait(answered, NET_S)
    wait(lambda: top(gc) != GLOBE, 1)       # the refusal's window
    refusal = " ".join(texts(gc)) if top(gc) == "CoopState" else ""
    gc.ok({"cmd": "close_screens"})
    if got and got[0]:
        gc.ok({"cmd": "craft_order", "order": "return", "craft_id": craft["id"], "craft_type": craft["type"]})
    return got, refusal


def row_tracker(host, client):
    bases = {host: ("HostBase", "HostPlayer"), client: ("ClientBase", "ClientPlayer")}
    sites = {gc: spawn_site(host, client, base, owner) for gc, (base, owner) in bases.items()}
    for gc, other in ((host, client), (client, host)):
        state, _ = tracker_intercept(gc, sites[other])
        check(f"tracker: one faction: {gc.name} can intercept a site kept under the other player's name",
              state == "InterceptState", state)
    for gc in (client, host):
        for i, (_, player) in enumerate(bases.values()):
            gc.ok({"cmd": "separate_profile_set", "player": player, "faction": f"test:{i}"})
    for gc, other in ((host, client), (client, host)):
        base, _ = bases[gc]
        owner = bases[other][1]
        words = f"This mission belongs to {owner}."
        state, said = tracker_intercept(gc, sites[other])
        check(f"tracker: two factions: {gc.name} is told that {owner}'s site is not its own",
              state == "CraftErrorState" and words in said, f"{state}: {said}")
        got, said = order(host, client, gc, base, sites[other])
        check(f"tracker: two factions: the host refuses {gc.name}'s craft for {owner}'s site",
              got == (False, words) and words in said, f"{got} {said!r}")
        state, _ = tracker_intercept(gc, sites[gc])
        check(f"tracker: two factions: {gc.name} can intercept its own site", state == "InterceptState", state)
        got, _ = order(host, client, gc, base, sites[gc])
        check(f"tracker: two factions: {gc.name}'s craft leaves for its own site", bool(got and got[0]), got)
    # One faction again, so that nothing below depends on it.
    for gc in (client, host):
        for _, player in bases.values():
            gc.ok({"cmd": "separate_profile_set", "player": player, "faction": "test:0"})


def hold_events(host):
    for event in host.ok({"cmd": "geo_events"})["events"]:
        if not event["over"]:
            host.ok({"cmd": "set_event_countdown", "name": event["name"], "minutes": 100000})


def run_minutes(host, client, minutes, on_window, timeout=60):
    """Run both clocks for `minutes`. on_window(gc, state) handles a window on top of a machine's globe and returns True,
    or returns False to have it closed. Returns whether the time passed."""
    start, end = geo.game_minutes(host), time.time() + timeout
    while time.time() < end:
        for gc in (host, client):
            state = top(gc)
            if state == GLOBE:
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
            elif not on_window(gc, state):
                gc.cmd({"cmd": "dismiss_popup"})
        if geo.game_minutes(host) - start >= minutes:
            geo.slow_clock(host, client)
            return True
        time.sleep(0.1)
    return False


def row_containment(host, client, port):
    bases = {"HostBase": host, "ClientBase": client}
    for base in bases:
        give(host, client, base, ALIEN, ALIEN_ROOM + 1 - stock(host, base, ALIEN))
    geo.slow_clock(host, client)
    marks = {gc.name: geo._log_cursor(gc) for gc in (host, client)}
    session.save_and_resume(host, client, "owner_screens.sav", port)
    marks = {gc.name: geo._log_cursor(gc) for gc in (host, client)}
    hold_events(host)
    refused = {gc.name: gc.ok({"cmd": "shared_stats"})["failCount"] for gc in (host, client)}
    told, shown = {host.name: [], client.name: []}, {host.name: [], client.name: []}

    def pushed(gc):
        return [t for op, t, _ in geo._read_coop_ui(gc, marks[gc.name])[0] if op == "push" and t in (BOX, PRISON)]

    end = time.time() + 60
    while time.time() < end and not any(pushed(gc) for gc in (host, client)):
        for gc in (host, client):
            if top(gc) == GLOBE:
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
            else:
                # the message and the screen can open after the check above: they stay for solve()
                gc.cmd({"cmd": "dismiss_popup", "keep": [BOX, PRISON]})
        time.sleep(0.1)
    wait(lambda: all(pushed(gc) for gc in (host, client)), 3)

    def solve(gc):
        """Read the message, open the screen behind it and remove one alien there, until the globe is back."""
        while top(gc) in (BOX, PRISON):
            if top(gc) == BOX:
                told[gc.name].append(" ".join(texts(gc)))
                gc.cmd({"cmd": "dismiss_popup"})
                wait(lambda: top(gc) != BOX, 3)
                wait(lambda: top(gc) != GLOBE, 1)
                continue
            shown[gc.name].append(shown_base(gc)["base"])
            fix_amount(gc, ALIEN, 1, "Remove Selected")
            if top(gc) != PRISON:
                wait(lambda: top(gc) != GLOBE, 1)
            else:
                gc.ok({"cmd": "close_screens"})

    solve(host)
    if top(client) in (BOX, PRISON):
        before = host.ok({"cmd": "incoming_transfers", "base": "HostBase"})
        host.ok({"cmd": "buy", "base": "HostBase", "item": RIFLE, "count": 1})
        bought = wait(lambda: host.ok({"cmd": "incoming_transfers", "base": "HostBase"}) != before)
        check("containment: the host is on the globe and orders for its base while the second player still decides",
              top(host) == GLOBE and bought and top(client) in (BOX, PRISON), (stack(host), bought, stack(client)))
    solve(client)
    for base, gc in bases.items():
        check(f"containment: {gc.name} is told about its {base} only",
              len(told[gc.name]) == 1 and base in told[gc.name][0], told[gc.name])
        check(f"containment: {gc.name} gets the screen of its {base} only", shown[gc.name] == [base], shown[gc.name])
        wait(lambda: stock(host, base, ALIEN) == stock(client, base, ALIEN) == ALIEN_ROOM)
        check(f"containment: one alien left {base} on both machines",
              [stock(m, base, ALIEN) for m in (host, client)] == [ALIEN_ROOM] * 2,
              [stock(m, base, ALIEN) for m in (host, client)])
    now = {gc.name: gc.ok({"cmd": "shared_stats"}) for gc in (host, client)}
    check("containment: nothing was refused", all(now[n]["failCount"] == refused[n] for n in now),
          {n: (s["failCount"] - refused[n], s["lastFail"]) for n, s in now.items()})
    marks.update({gc.name: geo._log_cursor(gc) for gc in (host, client)})
    ran = run_minutes(host, client, 70, lambda gc, state: False)
    check("containment: the clock runs again for both players and no screen comes back",
          ran and not pushed(host) and not pushed(client), (ran, pushed(host), pushed(client)))


def separate():
    js = shared_fixture.bring_up("sep_owner_screens", (47460, 47461, 47462), campaign_mode="coop",
                                 host_base="HostBase", client_base="ClientBase", mods=(MOD,),
                                 host_options=OPTIONS, client_options=OPTIONS)
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        hold_events(host)
        guest_c = hire_into(host, client, client, "HostBase", 1)
        guest_h = hire_into(host, client, host, "ClientBase", 0)
        for gc in (host, client):
            geo.drain_popups(gc)
        row_soldier_window(host, client, host, client, "HostBase", guest_c)
        row_soldier_window(host, client, client, host, "ClientBase", guest_h)
        start_jobs(host, client, ((host, "HostBase"), (client, "ClientBase")))
        for gc, partner, own, other in ((host, client, "HostBase", "ClientBase"), (client, host, "ClientBase", "HostBase")):
            for overview in OVERVIEWS:
                row_overview(gc, partner, own, other, *overview)
        row_tracker(host, client)
        row_containment(host, client, 47463)
    finally:
        js.shutdown()


def shared():
    js = shared_fixture.bring_up("shared_owner_screens", (47464, 47465, 47466), mods=(MOD,),
                                 host_options=OPTIONS, client_options=OPTIONS)
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        hold_events(host)
        base = base_list(client)[0]["name"]
        start_jobs(host, client, ((host, base),))
        for overview in OVERVIEWS:
            row_overview(client, host, base, "", *overview)
        state, _ = tracker_intercept(client, spawn_site(host, client, base, "HostPlayer"))
        check("shared: the second player can intercept any site", state == "InterceptState", state)
        give(host, client, base, RIFLE, RIFLES)
        left = close_soldier(client, base, next(s["id"] for s in soldiers(client, base) if s["owner"] == 1))
        check("shared: the second player gets the storage message and the Sell screen of the shared base",
              left == [SELL, BOX], left)
        client.ok({"cmd": "close_screens"})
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
    print("PASS: every screen and list leads a player to its own bases and missions")


if __name__ == "__main__":
    main()
