"""The window of a craft opens for the craft's owner, and the clock stops there, as in a solo game.

A Separate campaign of two players at the fastest clock, one day per step. Rows, each with the second player's craft and,
as the control, with the host's:
  lost     the UFO the craft follows leaves the radar: the owner, and nobody else, is asked where the craft flies now
  goes_on  the owner answers GO TO LAST KNOWN UFO POSITION: the craft flies there on both machines
  arrival  the craft reaches its waypoint: the owner's window opens, and the craft is still there
  fuel     the craft runs low on fuel: the owner's window opens, and the craft is still on its way home
Before, the host was asked about the second player's craft, and up to a day went by before the second player's windows
of arrival and low fuel opened: by then the craft was back home.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 1.
Run:  python tools/coop_test/test_craft_window_owner.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402

KIND = "STR_INTERCEPTOR"
ASKED, ARRIVED, LOW_FUEL = "GeoscapeCraftState", "CraftPatrolState", "LowFuelState"
LATE_MIN = 30       # game minutes the clock may run between the event and the owner's window
RESULTS = []


def row(name, ok, evidence):
    print("EVIDENCE %s: %s" % (name, evidence))
    print("%s %s" % ("PASS" if ok else "FAIL", name), flush=True)
    RESULTS.append(ok)


def until(pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.05)
    return False


def top(gc):
    return gc.cmd({"cmd": "get_state"})["states"][-1].split("::")[-1]


def craft_of(gc, number):
    return next(c for b in gc.ok({"cmd": "geo_state"})["bases"] for c in b["crafts"] if (c["type"], c["id"]) == (KIND, number))


def minutes(gc):
    t = gc.ok({"cmd": "geo_state"})["time"]
    return ((t["month"] * 31 + t["day"]) * 24 + t["hour"]) * 60 + t["minute"]


def run_to(p, window):
    """The fastest clock until `window` is open somewhere. Other windows are closed. Returns {seat: the windows seen}."""
    seen = {seat: [] for seat in range(len(p.all))}
    end = time.monotonic() + 25
    while time.monotonic() < end and not any(window in v for v in seen.values()):
        for seat, gc in enumerate(p.all):
            name = top(gc)
            if name == "GeoscapeState":
                gc.cmd({"cmd": "geo_set_speed", "idx": 5})
            else:
                seen[seat].append(name)
                if name != window:
                    gc.cmd({"cmd": "dismiss_popup"})
    time.sleep(1.0)     # a second window, on the wrong machine, would be there by now
    for seat, gc in enumerate(p.all):
        seen[seat].append(top(gc))
    return {seat: sorted({n for n in v if n == window}) for seat, v in seen.items()}


def quiet(p):
    """Every window closed, a refusal too, and the clock slow."""
    def globe(gc):
        name = top(gc)
        if name != "GeoscapeState":
            gc.cmd({"cmd": "coop_dialog_back" if name == "CoopState" else "dismiss_popup"})
        return name == "GeoscapeState"
    p.slow_clock()
    until(lambda: all([globe(gc) for gc in p.all]), 15)


def owner_rows(p, seat):
    who, me = ("host", "second_player")[seat], p.seat(seat)
    base = next(b for b in p.host.ok({"cmd": "geo_state"})["bases"] if b["ownerPlayerName"] == p.names[seat])
    number = next(c["id"] for c in base["crafts"] if c["type"] == KIND)
    want = {n: [] for n in range(len(p.all))}

    def place(**fields):
        p.host.ok(dict({"cmd": "craft_force", "base": base["name"], "craft_id": number, "craft_type": KIND, "status": "STR_OUT",
                        "fuel": 900, "lowFuel": False, "mission": False, "dest": "patrol"}, **fields))

    def order(**target):
        me.ok(dict({"cmd": "craft_order", "order": "target", "craft_id": number, "craft_type": KIND}, **target))
        return until(lambda: all(craft_of(gc, number)["destKind"] == ("ufo" if "ufo_id" in target else "other")
                                 for gc in p.all), 10)

    # the UFO leaves the radar
    place(lon=base["lon"] + 0.3, lat=base["lat"])
    ufo = p.host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_EUROPE",
                     "trajectory": "P0", "race": "STR_SECTOID", "state": "flying", "speed": 1, "lon": base["lon"] + 2.0,
                     "lat": base["lat"] - 0.6})["ufo_id"]
    until(lambda: any(u["id"] == ufo for u in me.ok({"cmd": "geo_state"})["ufos"]), 10)
    sent = order(ufo_id=ufo)
    p.host.ok({"cmd": "set_ufo_detection", "ufo_id": ufo, "detected": False, "hyperDetected": False})
    seen = run_to(p, ASKED)
    row("%s_lost" % who, sent and seen == {**want, seat: [ASKED]}, {"sent": sent, "asked, by seat": seen})
    p.slow_clock()      # or the craft is there before anybody looks
    for gc in p.all:
        if top(gc) == ASKED and gc is not me:
            gc.cmd({"cmd": "close_geoscape_craft"})
    answer = me.cmd({"cmd": "close_geoscape_craft"})
    there = until(lambda: [craft_of(gc, number)["destKind"] for gc in p.all] == ["other"] * len(p.all), 10)
    row("%s_goes_on" % who, bool(answer.get("ok")) and there,
        {"answer": answer, "flies to": [craft_of(gc, number)["destKind"] for gc in p.all]})
    quiet(p)

    # it reaches a waypoint
    place(lon=base["lon"] + 0.3, lat=base["lat"])
    sent = order(lon=base["lon"] + 0.32, lat=base["lat"])
    start = minutes(p.host)
    seen = run_to(p, ARRIVED)
    craft, late = craft_of(p.host, number), minutes(p.host) - start
    row("%s_arrival" % who, sent and seen == {**want, seat: [ARRIVED]} and craft["status"] == "STR_OUT"
        and not craft["lowFuel"] and late < LATE_MIN,
        {"sent": sent, "windows, by seat": seen, "minutes": late, "craft": [craft["status"], "low fuel: %s" % craft["lowFuel"]]})
    quiet(p)

    # its fuel runs low
    place(lon=base["lon"] + 0.5, lat=base["lat"])
    sent = order(lon=base["lon"] + 1.2, lat=base["lat"])
    p.host.ok({"cmd": "craft_force", "base": base["name"], "craft_id": number, "craft_type": KIND, "fuel": 1})
    start = minutes(p.host)
    seen = run_to(p, LOW_FUEL)
    craft, late = craft_of(p.host, number), minutes(p.host) - start
    row("%s_fuel" % who, sent and seen == {**want, seat: [LOW_FUEL]} and craft["status"] == "STR_OUT" and late < LATE_MIN,
        {"sent": sent, "windows, by seat": seen, "minutes": late, "craft": [craft["status"], craft["destKind"]]})
    quiet(p)


def main():
    with party.Party("craftwindow", players=2) as p:
        p.start_campaign("separate")
        for seat in (0, 1):
            owner_rows(p, seat)
        p.assert_worlds_equal("at the end")
    print("test_craft_window_owner: %d of %d rows passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
