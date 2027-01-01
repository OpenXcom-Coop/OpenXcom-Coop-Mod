"""test_everyones_soldiers.py: the craft's and the base's soldier list show the soldiers of all players, in the order in
which they leave the craft, and every player can change that order (issue 125).

One base, one Skyranger with soldiers of both players aboard. Rows, for a Shared and for a Separate campaign:

  lists        on both machines both lists show everybody at the base, in one order. A soldier of another player is
               drawn dark, with the player's name in place of the rank
  default      before anybody changes it: Shared has the order of the roster, Separate deals the crew in turn, the host's
               soldier first
  move         one player moves a soldier of the other player up or down: both machines show the new order
  click        a left or right click on another player's soldier does nothing
  buttons      SEQUENCE puts the crew one player after the other, ALTERNATE deals it in turn
  only mine    the list shows the player's own soldiers. A move keeps them on the places they hold
  sort         sorting the base's list sorts the player's own soldiers on the places they hold
  inventory    the equipment screen opens on the own soldier of the row, and on the first own soldier in the order from
               another player's row and from the craft
  saved        the order is the same after a save and a load
  battle       the soldiers stand in the battle in the order of the list, on both machines

Run:  python tools/coop_test/test_everyones_soldiers.py [shared] [separate]
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_order_checks as orders  # noqa: E402

SILENT_SKIP = "ALTERNATE is there for two players only, test_crew_many_players.py has the rows for more"
BASE, SKY = "HostBase", "STR_SKYRANGER"
MODES = {"shared": ("shared", (48806, 48807, 48101)), "separate": ("coop", (48808, 48809, 48102))}
ALTERNATE, SEQUENCE, MINE = "ALTERNATE", "SEQUENCE", "MY SOLDIERS ONLY"
CRAFT_LIST, BASE_LIST = "craft list", "base list"
SCALE = 2                       # the game's window in the tests: 640x400
failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        failures.append(row)
    return ok


class Lists:
    """The two soldier lists of one base on both machines."""

    def __init__(self, mode, w):
        self.mode, self.w, self.host, self.client = mode, w, w.host, w.client
        self.craft = next(c["id"] for c in w.base(w.host, BASE)["crafts"] if c["type"] == SKY)

    def roster(self, gc):
        return self.w.soldiers(gc, BASE)

    def owner(self):
        return {s["id"]: s["owner"] for s in self.roster(self.host)}

    def crew(self, gc):
        """The ids aboard the craft."""
        return {s["id"] for s in self.roster(gc) if s["craftId"] == self.craft and s["craft"] == SKY}

    def open(self, gc, which):
        gc.ok({"cmd": "close_screens"})
        if which == BASE_LIST:
            gc.ok({"cmd": "open_soldiers", "base": BASE})
        else:
            gc.ok({"cmd": "open_screen", "screen": "craft_soldiers", "base": BASE, "craft_id": self.craft, "craft_type": SKY})
        top = "SoldiersState" if which == BASE_LIST else "CraftSoldiersState"
        gc.wait_for(top, lambda: session.top_state(gc).endswith(top) or None, timeout=10, interval=0.05)

    def shown(self, gc):
        return gc.ok({"cmd": "screen_state"}).get("displayed")

    def move(self, gc, which, row, up, whole=False):
        gc.ok({"cmd": "soldiers_reorder" if which == BASE_LIST else "roster_screen",
               "action": "move_up" if up else "move_down", "row": row, "max": whole})

    def press(self, gc, caption):
        return gc.cmd({"cmd": "click_widget", "match": caption})

    def widget_list(self, gc):
        return next(x for x in gc.ok({"cmd": "list_widgets"})["widgets"] if "rows" in x and x["visible"])

    def click_row(self, gc, row, button):
        lst = self.widget_list(gc)
        gc.ok({"cmd": "inject_input", "kind": "click", "x": (lst["x"] + 40) * SCALE,
               "y": (lst["y"] + 8 * row + 4) * SCALE, "button": button})
        time.sleep(0.4)

    def both_show(self, want, wait=6):
        """Both machines' open lists show `want`."""
        return orders.poll(lambda: all(self.shown(gc) == want for gc in self.w.both), wait) or False

    def seen(self):
        own = self.owner()
        return {gc.name: [(i, own.get(i)) for i in self.shown(gc) or []] for gc in self.w.both}


def crew_first(order, crew):
    return [i for i in order if i in crew]


def in_turn(order, owner):
    """`order` dealt in turn among the owners, seat 0 first."""
    of = [[i for i in order if owner[i] == seat] for seat in sorted(set(owner.values()))]
    return [q[n] for n in range(max(map(len, of))) for q in of if n < len(q)]


def moved(order, row, to):
    out = list(order)
    out.insert(to, out.pop(row))
    return out


def set_up(ls):
    """Soldiers of both players aboard and one of each who stays in the base."""
    w = ls.w
    if ls.mode == "separate":
        rows = w.soldiers(w.client, "ClientBase")[:5]
        mine = [s["id"] for s in rows]
        for s in rows:
            if s["craftId"] >= 0:
                w.order(w.client, "craft_assign", "ClientBase", {"craftId": s["craftId"], "craftType": s["craft"],
                                                                 "soldierId": s["id"], "soldierOwner": 1, "onOff": False})
        ok, why = w.order(w.client, "transfer", "ClientBase", {"to": BASE, "soldiers": mine})
        assert ok, ("premise: the second player's soldiers move to the host's base", why)
        orders.poll(lambda: w.host.ok({"cmd": "incoming_transfers", "base": BASE})["soldiers"] == 5)
        w.host.ok({"cmd": "force_transfer_arrivals", "base": BASE})
        assert orders.poll(lambda: all(sum(s["owner"] == 1 for s in ls.roster(gc)) == 5 for gc in w.both)), "premise: arrived"
        for gc in w.both:
            session.drain_host_coop_notice_staged(gc)
    for seat, gc in enumerate(w.both):
        own = [s for s in ls.roster(w.host) if s["owner"] == seat]
        for n, s in enumerate(own):
            aboard = s["craftId"] >= 0
            want = n < min(4, len(own) - 1)
            if aboard != want:
                ok, why = w.order(gc, "craft_assign", BASE, {"craftId": ls.craft, "craftType": SKY, "soldierId": s["id"],
                                                            "soldierOwner": seat, "onOff": want})
                assert ok, ("premise: the crew", s["id"], want, why)
    assert orders.poll(lambda: ls.crew(w.host) == ls.crew(w.client)), "premise: one crew on both machines"
    owner = ls.owner()
    assert {owner[i] for i in ls.crew(w.host)} == {0, 1}, "premise: both players have soldiers aboard"
    assert {owner[i] for i in owner if i not in ls.crew(w.host)} == {0, 1}, "premise: both have one in the base"


def rows_lists(ls):
    everybody = set(ls.owner())
    order = None
    for which in (CRAFT_LIST, BASE_LIST):
        for gc in ls.w.both:
            ls.open(gc, which)
        got = [ls.shown(gc) for gc in ls.w.both]
        order = got[0]
        check(f"{ls.mode}, {which}: both machines show every soldier of the base, in one order",
              got[0] == got[1] and set(got[0]) == everybody and len(got[0]) == len(everybody), ls.seen())
    crew = crew_first(order, ls.crew(ls.host))
    roster = crew_first([s["id"] for s in ls.roster(ls.host)], crew)
    want = roster if ls.mode == "shared" else in_turn(roster, ls.owner())
    if not check(f"{ls.mode}: the default order of the crew", set(order) == everybody and crew == want, (want, ls.seen())):
        return False
    owner = ls.owner()
    for seat, gc in enumerate(ls.w.both):
        rows = gc.ok({"cmd": "crew_rows"})["rows"]
        others = [r for r in rows if owner[r["id"]] != seat]
        mine = [r for r in rows if owner[r["id"]] == seat]
        partner = ("ClientPlayer", "HostPlayer")[seat]
        check(f"{ls.mode}, {gc.name}: another player's soldier is dark and names the player",
              others and mine and all(r["cells"][1] == partner for r in others)
              and not any(r["cells"][1] == partner for r in mine)
              and max(r["bright"] for r in others) < min(r["bright"] for r in mine), rows)
    return True


def rows_order(ls):
    owner = ls.owner()
    for seat, gc in enumerate(ls.w.both):
        for which in (CRAFT_LIST, BASE_LIST):
            for m in ls.w.both:
                ls.open(m, which)
            order = ls.shown(gc)
            row = next(r for r in range(1, len(order)) if owner[order[r]] != seat)
            want = moved(order, row, row - 1)
            ls.move(gc, which, row, up=True)
            check(f"{ls.mode}, {which}: the {gc.name} moves another player's soldier up, both machines show it",
                  ls.both_show(want), (want, ls.seen()))
            order = ls.shown(gc)
            row = next(r for r in range(len(order) - 1) if owner[order[r]] != seat)
            want = moved(order, row, len(order) - 1)
            ls.move(gc, which, row, up=False, whole=True)
            check(f"{ls.mode}, {which}: the {gc.name} moves another player's soldier to the end, both machines show it",
                  ls.both_show(want), (want, ls.seen()))
            check(f"{ls.mode}, {which}: the roster of both machines has the order of the list",
                  all([s["id"] for s in ls.roster(m)] == want for m in ls.w.both), want)


def rows_click(ls):
    owner = ls.owner()
    for seat, gc in enumerate(ls.w.both):
        for which in (CRAFT_LIST, BASE_LIST):
            ls.open(gc, which)
            order, stack, crew = ls.shown(gc), session.states_stripped(gc), ls.crew(gc)
            row = next(r for r in range(len(order)) if owner[order[r]] != seat and order[r] in crew)
            stats = gc.ok({"cmd": "shared_stats"})
            for button in ("left", "right"):
                if which == BASE_LIST and button == "right":
                    continue    # a right click in the base's list opens the equipment screen, wherever it lands
                ls.click_row(gc, row, button)
            now = gc.ok({"cmd": "shared_stats"})
            check(f"{ls.mode}, {which}: a click of the {gc.name} on another player's soldier does nothing",
                  session.states_stripped(gc) == stack and ls.crew(gc) == crew
                  and (now["okCount"], now["failCount"]) == (stats["okCount"], stats["failCount"]),
                  (session.states_stripped(gc), sorted(ls.crew(gc)), sorted(crew)))


def rows_buttons(ls):
    owner = ls.owner()
    for gc, which in ((ls.client, CRAFT_LIST), (ls.host, BASE_LIST)):
        for m in ls.w.both:
            ls.open(m, which)
        crew = ls.crew(gc)
        before = crew_first(ls.shown(gc), crew)
        for caption, want in ((SEQUENCE, sorted(before, key=lambda i: owner[i])), (ALTERNATE, in_turn(before, owner))):
            pressed = ls.press(gc, caption)
            ok = orders.poll(lambda want=want: all(crew_first(ls.shown(m), crew) == want for m in ls.w.both), 6)
            check(f"{ls.mode}, {which}: {caption} by the {gc.name} orders the crew on both machines", ok,
                  (pressed.get("error"), want, ls.seen()))


def rows_only_mine(ls):
    owner = ls.owner()
    for seat, gc in enumerate(ls.w.both):
        for m in ls.w.both:
            ls.open(m, CRAFT_LIST)
        whole = ls.shown(gc)
        pressed = ls.press(gc, MINE)
        own = [i for i in whole if owner[i] == seat]
        ok = orders.poll(lambda: ls.shown(gc) == own, 3)
        if check(f"{ls.mode}: MY SOLDIERS ONLY shows the {gc.name} the own soldiers", ok,
                 (pressed.get("error"), own, ls.seen())):
            check(f"{ls.mode}: with MY SOLDIERS ONLY the {gc.name} has no button that moves other players' soldiers",
                  all(ls.press(gc, c).get("error") for c in (ALTERNATE, SEQUENCE)))
            ls.move(gc, CRAFT_LIST, 0, up=False)
            mine = moved(own, 0, 1)
            places = iter(mine)
            want = [next(places) if owner[i] == seat else i for i in whole]
            other = ls.w.both[1 - seat]
            check(f"{ls.mode}: a move in the own list of the {gc.name} keeps every other soldier's place",
                  orders.poll(lambda: ls.shown(gc) == mine and ls.shown(other) == want, 6), (want, ls.seen()))
            ls.open(gc, BASE_LIST)
            check(f"{ls.mode}: the base's list of the {gc.name} shows only the own soldiers too", ls.shown(gc) == mine,
                  ls.seen())
            ls.press(gc, MINE)
            check(f"{ls.mode}: the button again shows the {gc.name} everybody", orders.poll(lambda: ls.shown(gc) == want, 3),
                  (want, ls.seen()))


def rows_sort(ls):
    owner = ls.owner()
    for m in ls.w.both:
        ls.open(m, BASE_LIST)
    whole = ls.shown(ls.client)
    own = [i for i in whole if owner[i] == 1]
    if own == sorted(own):      # the sort has something to do
        ls.move(ls.client, BASE_LIST, whole.index(own[-1]), up=True, whole=True)
        assert ls.both_show(moved(whole, whole.index(own[-1]), 0)), ("premise: not in the order of the numbers", ls.seen())
        whole = ls.shown(ls.client)
    ls.client.ok({"cmd": "soldiers_reorder", "action": "sort", "sort": 1})      # by the soldier's number
    places = iter(sorted(own))
    want = [next(places) if owner[i] == 1 else i for i in whole]
    check(f"{ls.mode}: sorting sorts the own soldiers on their places, the others stay", ls.both_show(want),
          (want, ls.seen()))


def rows_inventory(ls):
    owner = ls.owner()

    def opened_on(gc):
        """The soldier the equipment screen shows first. Closes the screen."""
        gc.wait_for("the equipment screen", lambda: session.states_stripped(gc)[-1] == "InventoryState" or None, timeout=10)
        soldier = gc.ok({"cmd": "voice_probe"})["battle"]["selectedSoldier"]
        gc.ok({"cmd": "battle_inventory", "action": "ok"})
        gc.wait_for("the screen below", lambda: "InventoryState" not in session.states_stripped(gc) or None, timeout=10)
        return soldier

    for seat, gc in enumerate(ls.w.both):
        for m in ls.w.both:
            ls.open(m, BASE_LIST)
        order, crew = ls.shown(gc), ls.crew(gc)
        row = next(n for n, i in enumerate(order) if i in crew and owner[i] != seat)
        ls.move(gc, BASE_LIST, row, up=True, whole=True)
        order = moved(order, row, 0)
        assert ls.both_show(order), ("premise: another player's soldier of the crew first", order, ls.seen())
        own = [i for i in order if owner[i] == seat]
        for name, n, want in (("another player's row", 0, own[0]), ("an own row", order.index(own[1]), own[1])):
            ls.click_row(gc, n, "right")
            got = opened_on(gc)
            check(f"{ls.mode}: from {name} the equipment screen of the {gc.name} opens on the own soldier", got == want,
                  f"opens on {got} of player {owner.get(got)}, wanted {want}, the list {order}")
        gc.ok({"cmd": "close_screens"})
        gc.ok({"cmd": "open_craft_equipment", "base": BASE, "craft_id": ls.craft})
        gc.ok({"cmd": "craft_inventory"})
        got, want = opened_on(gc), next(i for i in own if i in crew)
        check(f"{ls.mode}: from the craft the equipment screen of the {gc.name} opens on the own soldier", got == want,
              f"opens on {got} of player {owner.get(got)}, wanted {want}, the crew {crew_first(order, crew)}")
        gc.ok({"cmd": "craft_equipment_ok"})


def rows_saved(ls):
    for m in ls.w.both:
        ls.open(m, CRAFT_LIST)
    order = ls.shown(ls.client)
    crew = ls.crew(ls.host)
    ls.move(ls.client, CRAFT_LIST, order.index(crew_first(order, crew)[-1]), up=True, whole=True)
    want = moved(order, order.index(crew_first(order, crew)[-1]), 0)
    if not check(f"{ls.mode}: the last of the crew goes to the front", ls.both_show(want), (want, ls.seen())):
        return
    for gc in ls.w.both:
        r = gc.ok({"cmd": "crew_order", "base": BASE})
        check(f"{ls.mode}, {gc.name}: the order is the same after a save and a load", r["order"] == want == r["saved"], r)


def land(ls):
    """The craft reaches a terror site, and the host is asked."""
    host, client = ls.host, ls.client
    here = ls.w.base(host, BASE)
    lon, lat = here["lon"] + 0.35, here["lat"] + 0.10
    site = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                    "lon": lon, "lat": lat, "race": "STR_SECTOID", "hours": 240})["site_id"]
    at = host.wait_for("the site", lambda: next((s for s in host.ok({"cmd": "geo_state"})["missionSites"]
                                                 if s["id"] == site), None), timeout=30)
    host.ok({"cmd": "craft_force", "craft_id": ls.craft, "status": "STR_OUT", "lon": at["lon"], "lat": at["lat"],
             "dest": f"site:{site}", "fuel": 999999, "lowFuel": False})

    def landing():
        if session.has_state(host, "ConfirmLandingState"):
            return True
        host.cmd({"cmd": "geo_set_speed", "idx": 1})
        client.cmd({"cmd": "geo_set_speed", "idx": 1})
        return None

    host.wait_for("the landing question", landing, timeout=60, interval=0.2)


def enter(ls):
    """YES, then both players through the briefing to the battlescape."""
    host, client = ls.host, ls.client
    host.ok({"cmd": "confirm_landing" if ls.mode == "shared" else "coop_mission_start"})
    host.wait_for("the briefing", lambda: session.has_state(host, "BriefingState") or None, timeout=120, interval=0.2)
    assert session.drive_both_to_tactical(host, client), ("premise: the battle", session.states(host), session.states(client))


def rows_battle(ls):
    host, client = ls.host, ls.client
    for m in ls.w.both:
        ls.open(m, CRAFT_LIST)
    crew = ls.crew(host)
    ls.press(client, SEQUENCE)
    orders.poll(lambda: crew_first(ls.shown(host), crew) == sorted(crew_first(ls.shown(host), crew), key=ls.owner().get), 6)
    order = ls.shown(client)
    row = order.index(crew_first(order, crew)[-1])
    ls.move(client, CRAFT_LIST, row, up=True, whole=True)
    ls.both_show(moved(order, row, 0))
    want = crew_first(ls.shown(host), crew)
    premise = crew_first(ls.shown(client), ls.crew(client)) == want and want != in_turn(want, ls.owner())
    assert premise, ("premise: an order that is not the default one", want, ls.seen())
    for m in ls.w.both:
        m.ok({"cmd": "close_screens"})
    land(ls)
    enter(ls)
    for gc in ls.w.both:
        got = [u["soldierId"] for u in session.battle_state(gc)["units"] if u["faction"] == 0 and u["soldierId"] in want]
        check(f"{ls.mode}, read on the {gc.name}: the soldiers stand in the battle in the order of the list", got == want,
              f"list {want}, battle {got}")


def run(mode):
    kind, ports = MODES[mode]
    js = shared_fixture.bring_up(f"everyone_{mode}", ports, campaign_mode=kind)
    try:
        w = orders.World(js, kind == "coop")
        orders.slow(w)
        ls = Lists(mode, w)
        set_up(ls)
        if not rows_lists(ls):
            return          # nobody's list shows the others: the other rows have nothing to press
        rows_order(ls)
        rows_click(ls)
        rows_buttons(ls)
        rows_only_mine(ls)
        rows_sort(ls)
        rows_inventory(ls)
        rows_saved(ls)
        rows_battle(ls)
    finally:
        js.shutdown()


def main():
    t0 = time.time()
    for mode in sys.argv[1:] or MODES:
        run(mode)
    print(f"test_everyones_soldiers: {'PASS' if not failures else 'FAIL ' + str(failures)} "
          f"in {time.time() - t0:.1f}s", flush=True)
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
