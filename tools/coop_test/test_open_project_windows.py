"""Base windows that hold a project or an object of the base while the other player acts.

A window that sets up a new production or research project is not part of the world until its player confirms it, and a
window over something that the other player removes closes before it reads it again.

SHARED boot (mod Coop_OpenWindows_Test; "left open" = the window stays unanswered):
  new_production_open   the client leaves a new production open past the 3 s of the world check: no mismatch, no resync
  new_research_open     the same with a topic that uses up an item: the item stays in the stores until OK
  partner_starts_same   the host leaves a new production and a new topic open, with everybody assigned; the client
                        starts both: accepted, and they still run after the host's CANCEL
  partner_order_arrives the client leaves a new production and a new topic open; the host starts both: they arrive on the
                        client, with what they use up, and still run after the client's CANCEL
  running_unconfirmed   the host leaves a running production open with everybody assigned: the engineers stay free for
                        the client's order. The client's window over a running production takes over the host's new
                        number, and its own OK then lands on both machines
  stopped_production    the production in the window is stopped by the other player (both directions): it closes
  stopped_research      the same with a research project (both directions)
  removed_facility      the facility in the dismantle question is dismantled by the other player: it closes
  craft_list_shift      the other player sells a craft that stands earlier in the list: the crew armor screen keeps its
                        own craft
  sold_craft            the craft in the craft window, with the weapon window over it, is sold: both close
  craft_in_the_air      a production that uses up a craft takes the one at home, not the one that is flying: the first
                        unit (the order) and the second (the production goes on)
  lift_with_facilities  the access lift of a base with another facility is not dismantled, a lone one is
SEPARATE boot:
  separate_open         the client leaves its first research project open past the 3 s of the world check
Every row prints one PASS or FAIL line. A failed row is cleaned up by a fresh world (force_resync), which closes every
window without a click on it. Exit code 0 only when every row passes.

Run:  python tools/coop_test/test_open_project_windows.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import session
import shared_fixture
from harness import LAND_LAT, LAND_LON

HERE = os.path.dirname(os.path.abspath(__file__))
MOD = os.path.join(HERE, "mods", "Coop_OpenWindows_Test")
A, B, CRAFT = "STR_OPENWIN_A", "STR_OPENWIN_B", "STR_OPENWIN_CRAFT"
ALLOYS, ELERIUM, LASER = "STR_ALIEN_ALLOYS", "STR_ELERIUM_115", "STR_LASER_WEAPONS"
SKY, INT, LIVING = "STR_SKYRANGER", "STR_INTERCEPTOR", "STR_LIVING_QUARTERS"
CHECK_S = 4.5           # the world check repairs a difference that lasts 3 s
CLOSE_S = 5.0           # a window closes in the frame that applies the removal; the rest is slack for a busy PC
TRANSFER_CRAFT = 1      # Savegame/Transfer.h


def base(gc, i=0):
    return gc.ok({"cmd": "geo_state"})["bases"][i]


def prod(gc, item, i=0):
    return next((p for p in base(gc, i)["productions"] if p["item"] == item), None)


def topic(gc, name, i=0):
    return next((r for r in base(gc, i)["research"] if r["name"] == name), None)


def crafts(gc, i=0):
    return [(c["type"], c["id"], c["status"]) for c in base(gc, i)["crafts"]]


def stack(gc):
    return [s.split("::")[-1] for s in gc.ok({"cmd": "get_state"})["states"]]


def checks(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def resyncs(gc):
    r = gc.ok({"cmd": "shared_resync_stats"})
    return {k: r[k] for k in ("mismatches", "requests")}


def order(gc, jcmd, payload, base_id=0):
    gc.ok({"cmd": "shared_cmd", "jcmd": jcmd, "baseId": base_id, "payload": payload})


def until(pred, timeout=15.0):
    """The last value of pred(): truthy as soon as it is, else what it was when the time ran out."""
    end = time.monotonic() + timeout
    while True:
        value = pred()
        if value or time.monotonic() > end:
            return value
        time.sleep(0.05)


def open_window(gc, window, **kw):
    gc.ok(dict({"cmd": "window_open", "window": window}, **kw))
    until(lambda: stack(gc)[-1] not in ("GeoscapeState", "ManufactureState"), 5)


def press(gc, text):
    """a real click on the button of the top window, which has to go"""
    top = stack(gc)
    session.click_widget_ready(gc, text)
    assert until(lambda: len(stack(gc)) < len(top), 5), f"{gc.name}: {text} left {top} open"


def home(gc):
    """back to the geoscape over windows whose object is alive (a running project's window has OK, a new one's CANCEL)"""
    for _ in range(8):
        top = stack(gc)[-1]
        if top == "GeoscapeState":
            return
        if top == "CoopReportState":    # the desync report a repair brings up
            gc.ok({"cmd": "dismiss_popup"})
            until(lambda: stack(gc)[-1] != top, 5)
            continue
        texts = [(w.get("text") or "").strip().upper() for w in gc.ok({"cmd": "list_widgets"})["widgets"]]
        press(gc, "CANCEL" if "CANCEL" in texts else "OK")


class Rows:
    def __init__(self, js):
        self.js, self.failed = js, []

    def run(self, name, fn):
        host, client = self.js.host, self.js.client
        try:
            print(f"PASS {name}: {fn(host, client)}")
        except AssertionError as e:
            print(f"FAIL {name}: {e}")
            self.failed.append(name)
            self.recover()

    def recover(self):
        """a fresh world on the client closes its windows; the host's own ones stand on live objects or are closed here"""
        host, client = self.js.host, self.js.client
        home(host)
        client.ok({"cmd": "force_resync"})
        geo.wait_both_ready(host, client)
        for gc in (host, client):
            home(gc)
        if self.js.campaign_mode == "shared":   # a Separate campaign's machines each name their own bases and wallet
            shared_fixture.assert_world_equal(host, client, "after the repair")


def runs(host, client, item, engineers, qty=1):
    """setup: the production runs on both machines with these numbers"""
    jcmd = "man_alloc" if prod(host, item) else "man_start"
    order(host, jcmd, {"item": item, "engineers": engineers, "qty": qty, "infinite": False})
    assert until(lambda: all((prod(gc, item) or {}).get("engineers") == engineers for gc in (host, client))), \
        f"setup: {item} does not run on both"


# ---- a new project that nobody has confirmed ------------------------------

def left_open(client, host, window, item, base_id=0):
    """the client leaves the window open for longer than the world check waits"""
    def differ():
        mine, theirs = checks(client), checks(host)
        return [k for k in theirs if mine.get(k) != theirs[k]]
    time.sleep(0.3)     # each machine keeps its hash of the stores for 250 ms: compare fresh ones, or the setup's items count below
    assert until(lambda: not differ()), f"setup: the worlds differ in {differ()}"
    before, eng = resyncs(client), base(client, base_id)
    open_window(client, window, item=item, base=base_id, people=2)
    shown = stack(client)
    now = base(client, base_id)
    time.sleep(1.5)     # past the kept hash of the stores
    fields = differ()
    time.sleep(CHECK_S - 1.5)
    after, end = resyncs(client), stack(client)
    seen = f"checksum fields that differ {fields}, resync counters {before} -> {after}, windows {shown} -> {end}"
    assert not fields and after == before and end == shown, seen
    for k in ("items", "freeEngineers", "freeScientists", "freeWorkshop", "freeLab"):
        assert now[k] == eng[k], f"the open window moved {k} of the base: {eng[k]} -> {now[k]}"
    home(client)
    last = base(client, base_id)
    assert last["productions"] == eng["productions"] and last["research"] == eng["research"] \
        and last["items"] == eng["items"], "CANCEL left something behind"
    return seen


def new_production_open(host, client):
    return left_open(client, host, "production", A)


def new_research_open(host, client):
    return left_open(client, host, "research", ALLOYS)


def partner_starts_same(host, client):
    client.ok({"cmd": "shared_reset_stats"})
    out = []
    for window, item, find in (("production", A, prod), ("research", ALLOYS, topic)):
        open_window(host, window, item=item, people=50)
        if window == "production":
            order(client, "man_start", {"item": item, "engineers": 2, "qty": 1})
            key = "engineers"
        else:
            order(client, "res_start", {"project": item})
            order(client, "res_alloc", {"project": item, "assigned": 2})
            key = "assigned"

        def running():
            return all(find(gc, item) and find(gc, item)[key] == 2 for gc in (host, client))
        until(lambda: running() or client.ok({"cmd": "shared_stats"})["failCount"])
        until(running, 3)
        fail = client.ok({"cmd": "shared_stats"})
        got = {gc.name: (find(gc, item) or {}).get(key) for gc in (host, client)}
        press(host, "CANCEL")
        home(host)
        left = {gc.name: (find(gc, item) or {}).get(key) for gc in (host, client)}
        out.append(f"{item}: refusals {fail['failCount']} {fail['lastFail']!r}, assigned {got}, after CANCEL {left}")
        assert fail["failCount"] == 0 and got == left == {"host": 2, "client": 2}, "; ".join(out)
    return "; ".join(out)


def partner_order_arrives(host, client):
    before, out = resyncs(client), []
    for window, item, uses, find in (("production", B, ALLOYS, prod), ("research", ELERIUM, ELERIUM, topic)):
        stock = base(client)["items"].get(uses, 0)
        open_window(client, window, item=item, people=1)
        if window == "production":
            order(host, "man_start", {"item": item, "engineers": 1, "qty": 1})
            order(host, "man_alloc", {"item": item, "engineers": 3, "qty": 4, "infinite": False})
            want = {"engineers": 3, "amount": 4}
        else:
            order(host, "res_start", {"project": item})
            order(host, "res_alloc", {"project": item, "assigned": 3})
            want = {"assigned": 3, "cost": topic(host, item)["cost"]}

        def shown():
            p = find(client, item) or {}
            return {k: p.get(k) for k in want}
        until(lambda: shown() == want, 5)
        got, items = shown(), base(client)["items"].get(uses, 0)
        home(client)
        left = shown()
        out.append(f"{item}: on the client {got}, {uses} {stock} -> {items}, after CANCEL {left}, resync counters "
                   f"{before} -> {resyncs(client)}")
        # requests only: a world check between the host's result and its arrival here differs once and closes by itself
        assert got == left == want and items == stock - 1 and resyncs(client)["requests"] == before["requests"], "; ".join(out)
    return "; ".join(out)


def running_unconfirmed(host, client):
    runs(host, client, A, 2)
    runs(host, client, B, 3, 4)
    client.ok({"cmd": "shared_reset_stats"})
    free = base(client)["freeEngineers"]
    open_window(host, "production", item=A, running=True, people=50)
    order(client, "man_alloc", {"item": B, "engineers": 5, "qty": 4, "infinite": False})
    until(lambda: prod(client, B)["engineers"] == 5 or client.ok({"cmd": "shared_stats"})["failCount"])
    fail = client.ok({"cmd": "shared_stats"})
    seen = f"{free} free engineers, all assigned in the host's open window: refusals {fail['failCount']} {fail['lastFail']!r}"
    assert fail["failCount"] == 0 and prod(host, B)["engineers"] == prod(client, B)["engineers"] == 5, seen
    order(client, "man_alloc", {"item": A, "engineers": 1, "qty": 7, "infinite": False})   # over the host's open window
    until(lambda: prod(client, A)["amount"] == 7)
    press(host, "OK")
    until(lambda: all(prod(gc, A)["amount"] == 7 and prod(gc, A)["engineers"] == 1 for gc in (host, client)), 5)
    got = [(prod(gc, A)["engineers"], prod(gc, A)["amount"]) for gc in (host, client)]
    assert got == [(1, 7), (1, 7)], f"the host's OK undid the client's order: {got}"
    open_window(client, "production", item=A, running=True, people=2)
    press(client, "OK")
    until(lambda: all(prod(gc, A)["engineers"] == 3 for gc in (host, client)), 5)
    got = [(prod(gc, A)["engineers"], base(gc)["freeEngineers"]) for gc in (host, client)]
    assert got[0] == got[1] and got[0][0] == 3, f"the client's own OK: {got}"
    return seen + f"; OK keeps the partner's order; the client's OK lands: {got}"


# ---- something the other player removes ------------------------------------

def closes(receiver, classes, remove, gone):
    """remove() on the other machine; every window named in classes has to leave the receiver's stack"""
    before = stack(receiver)
    assert all(c in before for c in classes), f"setup: {classes} not open: {before}"
    remove()
    assert until(gone), f"setup: the removal never reached {receiver.name}"
    until(lambda: not any(c in stack(receiver) for c in classes), CLOSE_S)
    after = stack(receiver)
    assert not any(c in after for c in classes), f"{receiver.name}: still open on the removed object: {before} -> {after}"
    return f"{receiver.name} {before} -> {after}"


def stopped(host, client, window, cls, start, stop, find, item):
    """client is the receiver first; the host's dangling window (without the fix) would not survive a click, so it is last"""
    out = []
    for receiver, other in ((client, host), (host, client)):
        if not find(host, item):
            for jcmd, payload in start:
                order(host, jcmd, payload)
        assert until(lambda: find(host, item) and find(client, item)), f"setup: {item} does not run on both"
        open_window(receiver, window, item=item, running=True, people=1)
        out.append(closes(receiver, [cls], lambda: order(other, *stop), lambda: not find(receiver, item)))
    assert base(host)["freeEngineers"] == base(client)["freeEngineers"], "the engineers differ"
    assert base(host)["freeScientists"] == base(client)["freeScientists"], "the scientists differ"
    return "; ".join(out)


def stopped_production(host, client):
    return stopped(host, client, "production", "ManufactureInfoState",
                   [("man_start", {"item": A, "engineers": 2, "qty": 1})], ("man_cancel", {"item": A}), prod, A)


def stopped_research(host, client):
    return stopped(host, client, "research", "ResearchInfoState",
                   [("res_start", {"project": LASER})], ("res_cancel", {"project": LASER}), topic, LASER)


def free_cell(b):
    """a free cell next to a finished facility of the base"""
    size = {"STR_HANGAR": 2}
    used = {(f["x"] + dx, f["y"] + dy): f["buildTime"] for f in b["facilities"]
            for dx in range(size.get(f["type"], 1)) for dy in range(size.get(f["type"], 1))}
    for x in range(6):
        for y in range(6):
            if (x, y) not in used and any(used.get(n) == 0 for n in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1))):
                return x, y
    raise AssertionError("setup: no free cell")


def at(gc, x, y, i=0):
    return next((f for f in base(gc, i)["facilities"] if f["x"] == x and f["y"] == y), None)


def build(host, client, x, y, i=0):
    order(host, "fac_build", {"facilityType": LIVING, "x": x, "y": y}, i)
    assert until(lambda: at(host, x, y, i) and at(client, x, y, i)), f"setup: no {LIVING} at {(x, y)} of base {i}"


def removed_facility(host, client):
    x, y = free_cell(base(host))
    build(host, client, x, y)
    open_window(client, "dismantle", x=x, y=y)
    return closes(client, ["DismantleFacilityState"], lambda: order(host, "fac_dismantle", {"x": x, "y": y}),
                  lambda: not at(client, x, y))


def craft_ids(gc, kind):
    return [c[1] for c in crafts(gc) if c[0] == kind]


def sell_craft(gc, kind, cid):
    order(gc, "sell", {"items": [], "soldiers": [], "crafts": [{"type": kind, "id": cid}]})


def craft_list_shift(host, client):
    names = [c[:2] for c in crafts(client)]
    assert names[0][0] == SKY and len(names) == 3, f"setup: crafts {names}"
    want = names[1]
    open_window(client, "craft_armor", craft_type=want[0], craft_id=want[1])
    sell_craft(host, *names[0])
    assert until(lambda: len(crafts(client)) == 2), "setup: the sale never arrived"
    time.sleep(0.3)     # the screen's own refresh runs in the next frames
    assert "CraftArmorState" in stack(client), f"the screen closed, its craft is still there: {crafts(client)}"
    now = client.ok({"cmd": "window_craft"})
    seen = f"opened on {want}, after the sale of {names[0]} it works on {(now['craftType'], now['craftId'])}"
    assert (now["craftType"], now["craftId"]) == want, seen
    home(client)
    return seen


def sold_craft(host, client):
    cid = craft_ids(client, INT)[-1]
    open_window(client, "craft_info", craft_type=INT, craft_id=cid)
    open_window(client, "craft_weapons", craft_type=INT, craft_id=cid)
    return closes(client, ["CraftInfoState", "CraftWeaponsState"], lambda: sell_craft(host, INT, cid),
                  lambda: cid not in craft_ids(client, INT))


def craft_in_the_air(host, client):
    """[flying, home, home]: the order takes one, the second unit of the running production the other"""
    order(host, "buy", {"items": [{"type": TRANSFER_CRAFT, "rule": INT, "qty": 2}]})
    first = craft_ids(host, INT)[0]
    host.ok({"cmd": "craft_order", "order": "target", "craft_id": first, "craft_type": INT,
             "lon": LAND_LON + 0.2, "lat": LAND_LAT})
    assert until(lambda: (INT, first, "STR_OUT") in crafts(host)), f"setup: craft {first} did not start: {crafts(host)}"
    geo.skip_ingame_time(host, client, minutes=70, speed_idx=2, real_timeout=60)
    geo.slow_clock(host, client)
    assert until(lambda: len(crafts(host)) == len(crafts(client)) == 3), f"setup: {crafts(host)} / {crafts(client)}"
    out, wrong = [f"{crafts(host)}"], []
    for unit in ("the order", "the second unit"):
        now = crafts(host)
        if now[0][2] != "STR_OUT":  # the craft in the air is gone: the next one in the list takes its place
            host.ok({"cmd": "craft_force", "craft_id": now[0][1], "craft_type": INT, "fuel": 1000, "checkup": True})
            host.ok({"cmd": "craft_order", "order": "target", "craft_id": now[0][1], "craft_type": INT,
                     "lon": LAND_LON + 0.2, "lat": LAND_LAT})
            until(lambda: crafts(host)[0][2] == "STR_OUT")
            now = crafts(host)
        want = [c[:2] for i, c in enumerate(now) if i != 1]
        assert now[0][2] == "STR_OUT" and all(c[2] != "STR_OUT" for c in now[1:]), f"setup: {now}"
        if unit == "the order":
            order(client, "man_start", {"item": CRAFT, "engineers": 1, "qty": 3})
        else:
            for gc in (host, client):
                gc.ok({"cmd": "set_production_progress", "item": CRAFT, "timeSpent": 9})
            geo.skip_ingame_time(host, client, minutes=65, speed_idx=2, real_timeout=60)
            geo.slow_clock(host, client)
        assert until(lambda: len(crafts(host)) == len(crafts(client)) == len(now) - 1), f"setup: {unit} took no craft"
        got = [[c[:2] for c in crafts(gc)] for gc in (host, client)]
        out.append(f"{unit}: left {got}")
        if got != [want, want]:
            wrong.append(f"{unit}: {now} -> {got}, want {want}")
    assert not wrong, "; ".join(wrong)
    return "; ".join(out)



def lift_with_facilities(host, client):
    n = len(host.ok({"cmd": "geo_state"})["bases"])
    host.ok({"cmd": "build_new_base", "lon": LAND_LON + 0.1, "lat": LAND_LAT + 0.03, "name": "SecondBase"})

    def count():
        return [len(gc.ok({"cmd": "geo_state"})["bases"]) for gc in (host, client)]
    assert until(lambda: count() == [n + 1, n + 1]), f"setup: bases {count()}"
    until(lambda: stack(host)[-1] == "BasescapeState", 3)
    if stack(host)[-1] == "BasescapeState":
        press(host, "GEOSCAPE")
    lift = base(host, n)["facilities"][0]
    where = {"x": lift["x"], "y": lift["y"]}
    build(host, client, lift["x"] + 1, lift["y"], n)
    client.ok({"cmd": "shared_reset_stats"})
    order(client, "fac_dismantle", where, n)
    until(lambda: client.ok({"cmd": "shared_stats"})["failCount"] or count() != [n + 1, n + 1])
    st = client.ok({"cmd": "shared_stats"})
    seen = f"bases {[n + 1, n + 1]} -> {count()}, refusal {st['lastFail']!r}"
    assert count() == [n + 1, n + 1] and st["lastFail"] == "STR_CANNOT_DISMANTLE_FACILITY", seen
    press(client, "OK")     # the refusal's box
    order(client, "fac_dismantle", {"x": lift["x"] + 1, "y": lift["y"]}, n)
    assert until(lambda: len(base(client, n)["facilities"]) == 1), "the living quarters stayed"
    order(client, "fac_dismantle", where, n)
    assert until(lambda: count() == [n, n]), f"a lone access lift was not dismantled: {count()}"
    return seen + "; a lone lift goes with its base"


SHARED_ROWS = (new_production_open, new_research_open, partner_starts_same, partner_order_arrives, running_unconfirmed,
               stopped_production, stopped_research, removed_facility, craft_list_shift, sold_craft, craft_in_the_air,
               lift_with_facilities)


def separate_open(host, client):
    bases = client.ok({"cmd": "geo_state"})["bases"]
    own = next(i for i, b in enumerate(bases) if not b["coopBase"] and not b["coopIcon"])
    return left_open(client, host, "research", LASER, own)


def boot(tag, ports, rows, only, **kw):
    js = shared_fixture.bring_up(tag, ports, mods=(MOD,), **kw)
    try:
        r = Rows(js)
        if js.campaign_mode == "shared":
            for gc in (js.host, js.client):
                gc.ok({"cmd": "set_funds", "value": 50000000})
                for item in (ALLOYS, ELERIUM):
                    gc.ok({"cmd": "give_items", "item": item, "count": 5})
        for fn in rows:
            if not only or fn.__name__ in only:
                r.run(fn.__name__, lambda h, c, fn=fn: fn(h, c))
        if not r.failed and js.campaign_mode == "shared":
            js.assert_world_equal("final")
        return r.failed
    finally:
        js.shutdown()


def main():
    only = sys.argv[1:]
    failed = boot("openwin_shared", (48708, 48709, 48008), SHARED_ROWS, only)
    if not only or "separate_open" in only:
        failed += boot("openwin_separate", (48742, 48743, 48042), (separate_open,), only, campaign_mode="coop")
    if failed:
        print(f"FAILED: {', '.join(failed)}")
        return 2
    print("ALL ROWS PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
