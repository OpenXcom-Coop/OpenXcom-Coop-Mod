"""SEPARATE geoscape: the low-fuel notice shows only on the machine of the player who owns the craft.

One boot, two directions. Each owner sends its own base's interceptor to a waypoint next to the
base; it patrols there and runs low on fuel a few game hours later (30-minute speed).
  host:   the host's INTERCEPTOR from HostBase.
  client: the client's INTERCEPTOR from ClientBase.

Cells per direction:
  <dir>-owner:  the owner's machine shows LowFuelState naming its own craft.
  <dir>-other:  the other machine's state stack holds no LowFuelState at any read of a bounded
                poll (OTHER_S) that starts once the owner's notice is up (a relayed copy arrives
                within moments: 0.01 s measured).
End cells:
  clock: with every popup closed, both machines' clocks run again (no stuck clock).
  popups: both machines are back on the geoscape with no LowFuelState left in the stack.
  world: the full host / client world is identical.

Other popups (the arrival notice, UFO sightings) are closed as they come.
EVIDENCE then PASS / FAIL per cell; every cell runs after a failure; exit 0 only if all pass, else 2.
Run: py -3 tools/coop_test/test_separate_low_fuel_notice_owner.py
"""

import datetime
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import separate_campaign_fixture as fixture  # noqa: E402

CRAFT_TYPE = "STR_INTERCEPTOR"
NOTICE = "LowFuelState"
OWNER_S = 60.0   # the owner's notice is up within this many seconds of the order (measured 3.0 .. 3.4 s)
OTHER_S = 2.0    # bounded poll of the other machine once the owner's notice is up (a relayed copy takes 0.01 s)
FAILS = []


def cell(name, ok, detail):
    print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}", flush=True)
    if not ok:
        FAILS.append(name)


def states(gc):
    return [s.split("::")[-1] for s in gc.cmd({"cmd": "get_state"})["states"]]


def top(gc):
    r = gc.ok({"cmd": "list_widgets"})
    return r["state"].split("::")[-1], [w["text"] for w in r["widgets"] if w.get("text")]


def close_other_popups(gc, keep=NOTICE):
    """Close the top window unless it is the geoscape or the notice under test."""
    state, captions = top(gc)
    if state not in ("GeoscapeState", keep):
        print(f"  {gc.name} closes {state} {captions[:3]}", flush=True)
        gc.cmd({"cmd": "dismiss_popup"})
    return state, captions


def run_direction(tag, owner, other, base_name):
    base = next(b for b in fixture.geo(owner)["bases"] if b["name"] == base_name)
    craft = next(c for c in base["crafts"] if c["type"] == CRAFT_TYPE)
    r = owner.ok({"cmd": "craft_order", "order": "target", "craft_id": craft["id"], "craft_type": CRAFT_TYPE,
                  "lon": base["lon"] + 0.02, "lat": base["lat"] + 0.01})
    assert r.get("ok"), r
    t0 = time.time()
    owner_caps, other_seen = None, []
    # Run both clocks until the owner's notice is on top.
    while time.time() - t0 < OWNER_S and owner_caps is None:
        for gc in (owner, other):
            state, captions = close_other_popups(gc)
            if state == NOTICE and gc is owner:
                owner_caps = captions
            elif state == NOTICE:
                other_seen.append((round(time.time() - t0, 2), captions))
                gc.cmd({"cmd": "dismiss_popup"})
            if gc is other or owner_caps is None:
                gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        time.sleep(0.2)
    t_up = time.time()
    # The bounded poll of the other machine, from the owner's notice onward.
    reads = 0
    while owner_caps is not None and time.time() - t_up < OTHER_S:
        reads += 1
        stack = states(other)
        if NOTICE in stack:
            state, captions = top(other)
            other_seen.append((round(time.time() - t0, 2), captions if state == NOTICE else stack))
            if state == NOTICE:
                other.cmd({"cmd": "dismiss_popup"})
        close_other_popups(other)
        time.sleep(0.1)
    print(f"EVIDENCE {tag}: craft {craft['name']} ordered by {owner.name}; owner notice "
          f"{round(t_up - t0, 2) if owner_caps else None} s after the order {owner_caps}; "
          f"other machine reads {reads}, notices {other_seen}", flush=True)
    cell(f"{tag}-owner", owner_caps is not None and craft["name"] in owner_caps,
         f"{owner.name} shows {NOTICE} {owner_caps} (want {craft['name']})")
    cell(f"{tag}-other", owner_caps is not None and not other_seen,
         f"{other.name} shows no {NOTICE} over {reads} reads in {OTHER_S} s (seen {other_seen})")
    if owner_caps is not None:
        owner.cmd({"cmd": "dismiss_popup"})
    for gc in (owner, other):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})


def minutes(gc):
    r = gc.ok({"cmd": "geo_clock"})
    return (datetime.datetime(r["year"], r["month"], r["day"], r["hour"], r["minute"], r["second"])
            - datetime.datetime(1999, 1, 1)).total_seconds() / 60.0


def check_end(host, client):
    # clock: both run again once every popup is closed
    start = {gc.name: minutes(gc) for gc in (host, client)}
    ran, t0 = {}, time.time()
    while time.time() - t0 < 15 and len(ran) < 2:
        for gc in (host, client):
            close_other_popups(gc, keep="")
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
            if gc.name not in ran and minutes(gc) > start[gc.name]:
                ran[gc.name] = round(time.time() - t0, 2)
        time.sleep(0.2)
    for gc in (host, client):
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    cell("clock", len(ran) == 2, f"clocks ran again after (s) {ran}, start minutes {start}")
    # popups: back on the geoscape, no notice left anywhere in the stack
    for gc in (host, client):
        close_other_popups(gc, keep="")
    stacks = {gc.name: states(gc) for gc in (host, client)}
    cell("popups", all(s[-1] == "GeoscapeState" and NOTICE not in s for s in stacks.values()),
         f"state stacks {stacks}")
    try:
        fixture.assert_same_world(host, client, "end")
        cell("world", True, "host / client world identical")
    except AssertionError as e:
        cell("world", False, str(e)[:2000])


def main():
    t0 = time.time()
    js = fixture.bring_up("sep_lowfuel", (48992, 48993, 48292))
    host, client = js.host, js.client
    try:
        # no geoscape event window may stop the clock inside the run
        for event in host.ok({"cmd": "geo_events"})["events"]:
            if not event["over"]:
                host.ok({"cmd": "set_event_countdown", "name": event["name"], "minutes": 100000})
        run_direction("host_craft", host, client, "HostBase")
        run_direction("client_craft", client, host, "ClientBase")
        check_end(host, client)
    finally:
        js.shutdown()
    print(f"\ntest_separate_low_fuel_notice_owner: fail={FAILS} in {time.time() - t0:.1f}s", flush=True)
    return 0 if not FAILS else 2


if __name__ == "__main__":
    sys.exit(main())
