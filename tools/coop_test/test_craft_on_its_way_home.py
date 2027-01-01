"""A craft that has to go home, for want of fuel or because its mission is over, goes home: nobody can hold it up, whoever
owns it, as in the solo game, where its globe window has no buttons for an order then.

Before, only the host's machine knew why the craft flew home. The second player's window still offered BASE, TARGET and
PATROL, and PATROL was obeyed: the craft stayed in the air until its tank was empty and never turned back.

One campaign Shared, one Separate with the second player's craft. Rows per campaign, each for low_fuel and mission:
  reason   both machines know the reason
  window   the second player's window of the craft has no buttons for an order
  patrol   the second player's PATROL, sent as if that window were older than the reason: the craft still flies home
  free     control: without a reason the window has the buttons, and PATROL is obeyed
One more row per campaign:
  landed   a craft flies to a point, turns round for want of fuel and lands, all in one step of the fastest clock: it has
           no destination any more on both machines. The second player's machine kept the point.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 1.
Run:  python tools/coop_test/test_craft_on_its_way_home.py [shared] [separate]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402

KIND = "STR_INTERCEPTOR"
REASONS = {"low_fuel": "lowFuel", "mission": "mission"}
APPLY_S = 10.0
RESULTS = []


def craft_of(gc, number):
    return next(c for b in gc.ok({"cmd": "geo_state"})["bases"] for c in b["crafts"] if (c["type"], c["id"]) == (KIND, number))


def until(pred, timeout=APPLY_S):
    end = time.monotonic() + timeout
    while not pred():
        if time.monotonic() > end:
            return False
        time.sleep(0.1)
    return True


def row(name, ok, evidence):
    print("EVIDENCE %s: %s" % (name, evidence))
    print("%s %s" % ("PASS" if ok else "FAIL", name), flush=True)
    RESULTS.append(ok)


def send(p, base, number, **fields):
    """The host's craft in the air next to its base, on its way home or not."""
    p.host.ok(dict({"cmd": "craft_force", "base": base["name"], "craft_id": number, "craft_type": KIND, "status": "STR_OUT",
                    "fuel": 400, "lon": base["lon"] + 0.3, "lat": base["lat"] + 0.1, "lowFuel": False, "mission": False,
                    "dest": "base"}, **fields))
    until(lambda: craft_of(p.seat(1), number)["status"] == "STR_OUT"
          and craft_of(p.seat(1), number)["destKind"] == craft_of(p.host, number)["destKind"])


def buttons(gc, base, number):
    return gc.ok({"cmd": "geo_craft_buttons", "base": base["name"], "craft_id": number})["buttons_visible"]


def campaign(p, kind):
    me = p.seat(1)
    base = next(b for b in p.host.ok({"cmd": "geo_state"})["bases"] if kind == "shared" or b["ownerPlayerName"] == p.names[1])
    # numbers are counted per type, and the command that reads the window takes the first craft with the number
    number = next(c["id"] for c in base["crafts"] if c["type"] == KIND
                  and [x["id"] for x in base["crafts"]].count(c["id"]) == 1)
    patrol = {"cmd": "craft_order", "order": "patrol", "craft_id": number, "craft_type": KIND}

    send(p, base, number)
    shown = buttons(me, base, number)
    me.ok(patrol)
    row("%s_free" % kind, until(lambda: craft_of(p.host, number)["destKind"] != "base") and shown,
        {"buttons": shown, "host": craft_of(p.host, number)["destKind"]})

    for name, field in REASONS.items():
        send(p, base, number, **{field: True})
        known = until(lambda: craft_of(me, number)[field], 3)
        row("%s_%s_reason" % (kind, name), known and craft_of(p.host, number)[field],
            {"host": craft_of(p.host, number)[field], "second player": craft_of(me, number)[field]})
        shown = buttons(me, base, number)
        row("%s_%s_window" % (kind, name), not shown, {"buttons of the second player": shown})
        before = me.ok({"cmd": "shared_stats"})
        me.ok(patrol)
        # the host has dealt with the order when it has answered it
        answered = until(lambda: (lambda s: s["okCount"] + s["failCount"] > before["okCount"] + before["failCount"])(
            me.ok({"cmd": "shared_stats"})))
        goal = [craft_of(gc, number)["destKind"] for gc in p.all]
        row("%s_%s_patrol" % (kind, name), answered and goal == ["base", "base"], {"answered": answered, "flies to": goal})

    # the answer to the refused PATROL: an open window stops the clock
    until(lambda: "CoopState" not in me.cmd({"cmd": "get_state"})["states"][-1] or me.cmd({"cmd": "coop_dialog_back"}) is None)
    send(p, base, number, dest="patrol")
    me.ok({"cmd": "craft_order", "order": "target", "craft_id": number, "craft_type": KIND, "lon": base["lon"] + 0.6,
           "lat": base["lat"] + 0.2})
    on_its_way = until(lambda: [craft_of(gc, number)["destKind"] for gc in p.all] == ["other", "other"])
    p.host.ok({"cmd": "craft_force", "base": base["name"], "craft_id": number, "craft_type": KIND, "fuel": 1,
               "lon": base["lon"] + 0.01, "lat": base["lat"]})

    def home():
        for gc in p.all:
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 5})
        return craft_of(p.host, number)["status"] != "STR_OUT"
    landed = until(home, 20)
    p.slow_clock()
    same = until(lambda: craft_of(me, number)["destKind"] == craft_of(p.host, number)["destKind"] == "none")
    row("%s_landed" % kind, on_its_way and landed and same,
        {"was on its way": on_its_way, "the host": [craft_of(p.host, number)[k] for k in ("status", "destKind")],
         "second player": [craft_of(me, number)[k] for k in ("status", "destKind")]})


def main():
    for kind in sys.argv[1:] or ("shared", "separate"):
        with party.Party("wayhome_%s" % kind, players=2) as p:
            p.start_campaign(kind)
            campaign(p, kind)
    print("test_craft_on_its_way_home: %d of %d rows passed" % (sum(RESULTS), len(RESULTS)))
    return 0 if all(RESULTS) else 1


if __name__ == "__main__":
    sys.exit(main())
