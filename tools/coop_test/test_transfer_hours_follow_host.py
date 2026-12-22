"""Single-world campaigns: the arrival hours of a transfer count down on the second player's machine as they do on the host's.

Only the host counts a transfer's hours down and delivers it. The second player's machine shows the hours the host's clock
leaves, never less than 1, and delivers a transfer only when the host says that it arrived.

One boot per campaign type (Separate, then Shared). A small mod sets the transfer time of smoke grenades and interceptors
to 0 hours: the client buys QTY grenades and one interceptor for the destination base, and they arrive with the next full
hour. Then the client hires HIRES soldiers (72 h) and buys QTY rifle clips (24 h) for that base, and the host moves QTY
rifle clips there from HostBase, so the list holds two equal stacks and the one ordered later arrives first.
  Separate  destination ClientBase, whose owner first sells both interceptors to free the hangars.
  Shared    destination SecondBase, which the host builds with quarters, stores and a hangar.

Row zero_hours: when the host has delivered the 0-hour transfers, both machines hold QTY more grenades and one more
interceptor at the base, and the client did not ask for the host's world to get there.
The other rows per boot each compare (kind, rule, quantity, hours) of every transfer in list order:
  counted   the host's clock runs COUNT_H hours or more, no transfer arrives: same hours on both machines.
  screen    the client's Transfers screen shows the host's hours.
  resync    Shared only: the client loads the host's world again, the clock runs on: same hours again.
  arrived   the clock runs until the moved stack has arrived: the client keeps the bought stack, with the host's hours.
  days      the clock runs at one day per step for DAY_H hours or more, so many hours pass at once: same hours again.
  delivered the clock runs until the last transfer has arrived: no transfer left on either machine, equal worlds.
  host_first over the whole run the client never had fewer transfers left than the host had a moment later.
Without the fixes the client shows the hours each transfer was ordered with, and loses what arrives after 0 hours.

EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if all rows pass, else 2.

Run:  py -3 tools/coop_test/test_transfer_hours_follow_host.py [separate | shared]
"""

import json
import os
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import shared_fixture  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402
from test_transfer_arrival_order import (  # noqa: E402
    INT, NO_REPORT_WINDOW, TRANSFER_CRAFT, GuardMiss, base_index, both, craft_ids, geo_base, stage_separate, wait_until)

BOOT_SEPARATE = ("xferhours_sep", (49377, 49378, 47345))
BOOT_SHARED = ("xferhours", (49379, 49380, 47346))
SOLDIER, CLIP, SMOKE = "STR_SOLDIER", "STR_RIFLE_CLIP", "STR_SMOKE_GRENADE"
ITEM = 0                       # TransferType
HIRES, QTY = 2, 4
FUNDS = 50000000
COUNT_H, DAY_H = 3, 12
SETTLE_S = 10.0                # the client's clock and list after the host's
HALF_HOUR, HOUR, DAY = 3, 4, 5  # geoscape speed index: the game time of one step

METADATA = """\
name: "Coop zero hour transfers test"
version: 1.0
description: "Test-only: smoke grenades and interceptors arrive after 0 hours."
author: coop harness

master: xcom1
"""
RULESET = f"""\
items:
  - type: {SMOKE}
    transferTime: 0
crafts:
  - type: {INT}
    transferTime: 0
"""


def make_mod(root):
    mod = os.path.join(root, "Coop_Zero_Hour_Transfers_Test")
    os.makedirs(os.path.join(mod, "Ruleset"))
    for path, text in (("metadata.yml", METADATA), (os.path.join("Ruleset", "zerohours.rul"), RULESET)):
        with open(os.path.join(mod, path), "w", encoding="utf-8") as f:
            f.write(text)
    return mod


def transfers(gc, base):
    return [(t["type"], t["rule"], t["qty"], t["hours"]) for t in geo_base(gc, base)["transfers"]]


def lists(x):
    return {gc.name: transfers(gc, x.dst) for gc in (x.host, x.client)}


def settled(x):
    """Both lists once they are equal, else as they stand after SETTLE_S."""
    wait_until(lambda: transfers(x.host, x.dst) == transfers(x.client, x.dst), SETTLE_S, 0.1)
    return lists(x)


def run_clock(x, speed, done, seconds):
    """Both clocks at `speed` until done(the host's list), closing every window. Then the slowest step."""
    end = time.time() + seconds
    while True:
        c, h = transfers(x.client, x.dst), transfers(x.host, x.dst)
        if len(c) < len(h):   # read before the host's: the client delivered one the host still has
            x.early.append({"client": c, "host": h})
        if any(t[3] < x.least for t in c):
            x.early.append({"client": c})
        if done(h) or time.time() > end:
            break
        for gc in (x.host, x.client):
            geo.drain_popups(gc)
            if geo.on_geoscape(gc):
                gc.cmd({"cmd": "geo_set_speed", "idx": speed})
        time.sleep(0.05)
    for gc in (x.host, x.client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    if not done(h):
        raise GuardMiss(f"the host's clock did not get there in {seconds} s: {h}")


def day_step(x):
    """One step of a day, or less when a window stops the clock: slow again as soon as the host's hours have moved."""
    ready(x)
    before = transfers(x.host, x.dst)
    end = time.time() + 20
    while not (moved := transfers(x.host, x.dst) != before) and time.time() < end:
        for gc in (x.client, x.host):   # a UFO can be detected at any step: its window stops the clock
            if not geo.on_geoscape(gc):
                geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": DAY})
    for gc in (x.host, x.client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    if not moved:
        raise GuardMiss(f"the host's clock made no step of a day: {before}")


def open_transfers(x):
    x.client.ok({"cmd": "open_screen", "screen": "transfers", "base": x.dst})
    if not wait_until(lambda: x.client.ok({"cmd": "screen_state"})["top"] == "transfers", 5):
        raise GuardMiss(f"the client's Transfers screen is not on top: {geo.top_state(x.client)}")


def shown_hours(x):
    """The arrival time column of the client's open Transfers screen."""
    return [int(r[2]) for r in x.client.ok({"cmd": "screen_state"}).get("rows", [])]


def host_hours(x):
    return [t[3] for t in transfers(x.host, x.dst)]


def ready(x):
    """Both machines on the geoscape, with every window closed."""
    def settle():
        for gc in (x.host, x.client):
            geo.drain_popups(gc)
        return geo.both_ready(x.host, x.client)
    if not wait_until(settle, 30, 0.1):
        raise GuardMiss(f"not on the geoscape: {[geo.top_state(gc) for gc in (x.host, x.client)]}")


# ---- staging ----------------------------------------------------------------------------------------------------------

def stage_shared(x):
    """A second shared base with quarters, stores and a hangar, built at once on both machines."""
    x.dst = "SecondBase"
    x.host.ok({"cmd": "build_new_base", "lon": LAND_LON, "lat": LAND_LAT, "name": x.dst, "liftX": 2, "liftY": 2})
    both(x, "SecondBase not on both machines", lambda gc: geo_base(gc, x.dst) is not None)
    for facility, fx, fy in (("STR_LIVING_QUARTERS", 3, 2), ("STR_GENERAL_STORES", 1, 2), ("STR_HANGAR", 2, 3)):
        def index(gc):
            return next((i for i, f in enumerate(geo_base(gc, x.dst)["facilities"])
                         if (f["type"], f["x"], f["y"]) == (facility, fx, fy)), None)
        x.host.ok({"cmd": "fac_build", "base": x.dst, "facility": facility, "x": fx, "y": fy})
        both(x, f"{facility} at ({fx}, {fy}) not on both machines", lambda gc: index(gc) is not None)
        for gc in (x.client, x.host):
            gc.ok({"cmd": "set_facility_build_time", "baseId": base_index(gc, x.dst), "index": index(gc), "time": 0})


def held(gc, base):
    """What a base holds of the two things the mod delivers after 0 hours."""
    stores = gc.ok({"cmd": "geo_event_probe", "items": [SMOKE], "names": []})["stores"]
    return {SMOKE: stores[base][SMOKE], INT: len([1 for t, _ in craft_ids(gc, base) if t == INT])}


def zero_hours(x):
    """The 0-hour transfers from the order to the arrival: (as expected, evidence)."""
    h, c, dst = x.host, x.client, x.dst
    before = {gc.name: held(gc, dst) for gc in (h, c)}
    c.ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": base_index(c, dst),
          "payload": {"items": [{"type": ITEM, "rule": SMOKE, "qty": QTY}, {"type": TRANSFER_CRAFT, "rule": INT, "qty": 1}]}})
    both(x, "the 0-hour transfers are not on the way on both machines", lambda gc: len(transfers(gc, dst)) == 2)
    ordered = lists(x)
    if before["host"] != before["client"] or ordered["host"] != ordered["client"] or any(t[3] for t in ordered["host"]):
        raise GuardMiss(f"want equal bases and two transfers of 0 hours: {before}, {ordered}")
    asked = c.ok({"cmd": "shared_resync_stats"})["requests"]
    x.least = 0
    run_clock(x, HALF_HOUR, lambda left: not left, 30)
    x.least = 1
    wait_until(lambda: not transfers(c, dst), SETTLE_S)
    after = {gc.name: held(gc, dst) for gc in (h, c)}
    want = {SMOKE: before["host"][SMOKE] + QTY, INT: before["host"][INT] + 1}
    asked = c.ok({"cmd": "shared_resync_stats"})["requests"] - asked
    if after["host"] != want:
        raise GuardMiss(f"the host did not get its 0-hour transfers: {before['host']}, then {after['host']}")
    return after["client"] == want and asked == 0, {"before": before["host"], "after": after, "client asked for a resync": asked}


def order_transfers(x):
    h, c, dst = x.host, x.client, x.dst
    c.ok({"cmd": "buy", "item": SOLDIER, "count": HIRES, "kind": "soldier", "base": dst})
    both(x, "hires not on the way on both machines", lambda gc: len(transfers(gc, dst)) == HIRES)
    c.ok({"cmd": "buy", "item": CLIP, "count": QTY, "base": dst})
    both(x, "bought clips not on the way on both machines", lambda gc: len(transfers(gc, dst)) == HIRES + 1)
    h.ok({"cmd": "shared_transfer", "item": CLIP, "count": QTY, "fromBase": "HostBase", "toBase": dst})
    both(x, "moved clips not on the way on both machines", lambda gc: len(transfers(gc, dst)) == HIRES + 2)
    x.start = settled(x)
    stacks = [t for t in x.start["host"] if t[0] == ITEM]
    if x.start["host"] != x.start["client"] or stacks[0][:3] != stacks[1][:3] or not stacks[1][3] + 4 < stacks[0][3]:
        raise GuardMiss(f"want equal lists, and two equal stacks with the later one due first: {x.start}")


# ---- one campaign -----------------------------------------------------------------------------------------------------

def boot(spec, mode, stage, results, root):
    tag, ports = spec
    name = "separate" if mode == "coop" else "shared"
    names = ["zero_hours", "counted", "screen", "arrived", "days", "delivered", "host_first"]
    if mode == "shared":
        names.insert(3, "resync")

    def verdict(row, ok, evidence, why):
        rid = f"{name}_{row}"
        results[rid] = ok
        print(f"EVIDENCE {rid}: {json.dumps(evidence, sort_keys=True)}", flush=True)
        print(f"PASS {rid}" if ok else f"FAIL {rid}: {why}", flush=True)

    def same_hours(row, why):
        v = settled(x)
        verdict(row, bool(v["host"]) and v["host"] == v["client"], v, why)

    js = None
    try:
        js = shared_fixture.bring_up(tag, ports, campaign_mode=mode, mods=(make_mod(root),),
                                     host_options=NO_REPORT_WINDOW, client_options=NO_REPORT_WINDOW)
        x = SimpleNamespace(host=js.host, client=js.client, early=[], least=1)
        geo.slow_clock(x.host, x.client)
        for gc in (x.client, x.host):
            for player in ("HostPlayer", "ClientPlayer") if mode == "coop" else (None,):
                gc.ok({"cmd": "set_funds", "value": FUNDS, **({"player": player} if player else {})})
        stage(x)
        ok, v = zero_hours(x)
        verdict("zero_hours", ok, v, "the client does not hold what arrived after 0 hours")
        ready(x)
        order_transfers(x)
        count = len(x.start["host"])
        moved_h = x.start["host"][-1][3]
        print(f"SETUP {name}: destination {x.dst}, (type, rule, quantity, hours) {json.dumps(x.start['host'])}", flush=True)

        run_clock(x, HALF_HOUR, lambda h: h[-1][3] <= moved_h - COUNT_H, 30)
        if len(transfers(x.host, x.dst)) != count:
            raise GuardMiss(f"a transfer arrived while the hours were counted: {lists(x)}")
        same_hours("counted", "the client's hours differ from the host's")

        ready(x)
        open_transfers(x)
        shown, want = shown_hours(x), host_hours(x)
        x.client.ok({"cmd": "close_screens"})
        verdict("screen", bool(want) and shown == want, {"client shows": shown, "host has": want},
                "the client's Transfers screen shows other hours than the host has")

        if mode == "shared":
            ready(x)
            x.client.ok({"cmd": "force_resync"})
            wait_until(lambda: not x.client.ok({"cmd": "shared_resync_stats"})["pending"], 30)
            ready(x)
            left = transfers(x.host, x.dst)[-1][3]
            run_clock(x, HALF_HOUR, lambda h: len(h) < count or h[-1][3] < left, 30)
            same_hours("resync", "the client's hours differ from the host's after it loaded the host's world")

        run_clock(x, HOUR, lambda h: len(h) == count - 1, 60)
        same_hours("arrived", "the client's list or hours differ from the host's after the moved stack arrived")
        before, steps = host_hours(x)[0], 0
        while steps < 5 and host_hours(x) and before - host_hours(x)[0] < DAY_H:
            day_step(x)
            steps += 1
        ready(x)
        if len(host_hours(x)) < HIRES or before - host_hours(x)[0] < DAY_H:
            raise GuardMiss(f"want {DAY_H} h or more passed and the hires still on the way: {before} h, then {lists(x)}")
        same_hours("days", "the client's hours differ from the host's after a step of a day")
        run_clock(x, DAY, lambda h: not h, 60)
        v = settled(x)
        verdict("delivered", v == {"host": [], "client": []}, v, "a transfer is left on one machine")
        verdict("host_first", not x.early, x.early[:3], "the client delivered, or showed 0 hours for, a transfer before the host")
        ready(x)
        if mode == "coop":
            separate_campaign_fixture.assert_same_world(x.host, x.client, "final Separate world")
        else:
            js.finish()
    except Exception as e:  # noqa: BLE001
        print(f"FAIL {name}: {type(e).__name__}: {str(e)[:1500]}", flush=True)
        results[f"{name}_boot"] = False
        for row in names:
            results.setdefault(f"{name}_{row}", False)
    finally:
        if js is not None:
            js.shutdown()


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else ""
    results = {}
    for name, spec, mode, stage in (("separate", BOOT_SEPARATE, "coop", stage_separate),
                                    ("shared", BOOT_SHARED, "shared", stage_shared)):
        if only in ("", name):
            with tempfile.TemporaryDirectory(prefix="oxc-zero-hours-") as root:
                boot(spec, mode, stage, results, root)
    bad = [k for k, v in results.items() if not v]
    print(f"SUMMARY: {len(results) - len(bad)}/{len(results)} rows passed" + (f"; failed {bad}" if bad else ""), flush=True)
    sys.exit(0 if results and not bad else 2)


if __name__ == "__main__":
    main()
