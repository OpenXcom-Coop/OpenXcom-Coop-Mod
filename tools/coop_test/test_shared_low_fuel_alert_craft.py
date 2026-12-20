"""SHARED geoscape: the low-fuel notice names the craft that ran low on both machines.

The starting base holds SKYRANGER-1 and INTERCEPTOR-1: two craft with the same id
number, listed Skyranger first. The host sends INTERCEPTOR-1 to a waypoint next to
the base. It arrives, patrols there and runs low on fuel. The host shows
"INTERCEPTOR-1 is low on fuel, returning to base" and relays the notice to the
client, which rebuilds it from the craft it names.

Asserts: the client's LowFuelState title is INTERCEPTOR-1, the same craft as the host's.

Run:  py -3 tools/coop_test/test_shared_low_fuel_alert_craft.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture

CRAFT_TYPE = "STR_INTERCEPTOR"


def _geo(gc):
    return gc.ok({"cmd": "geo_state"})


def _top(gc):
    """(top state class name, every caption on it)."""
    r = gc.ok({"cmd": "list_widgets"})
    return r["state"].split("::")[-1], [w["text"] for w in r["widgets"] if w.get("text")]


def main():
    js = shared_fixture.bring_up("jlowfuel", (48897, 48898, 48197))
    host, client = js.host, js.client
    try:
        # no geoscape event window may stop the clock inside the run
        for event in host.ok({"cmd": "geo_events"})["events"]:
            if not event["over"]:
                host.ok({"cmd": "set_event_countdown", "name": event["name"], "minutes": 100000})

        base = next(b for b in _geo(host)["bases"] if b["name"] == "HostBase")
        crafts = [(c["type"], c["id"]) for c in base["crafts"]]
        interceptor = next(c for c in base["crafts"] if c["type"] == CRAFT_TYPE)
        # precondition: a craft of another type with the same id is listed before it
        assert any(t != CRAFT_TYPE and i == interceptor["id"]
                   for t, i in crafts[:crafts.index((CRAFT_TYPE, interceptor["id"]))]), crafts
        print(f"PASS setup: base crafts {crafts}")

        r = host.ok({"cmd": "craft_order", "order": "target", "craft_id": interceptor["id"],
                     "craft_type": CRAFT_TYPE, "lon": base["lon"] + 0.02, "lat": base["lat"] + 0.01})
        assert r.get("ok"), r

        # Run both clocks; close every other window (the arrival notice, UFO
        # sightings) until the low-fuel notice is on top on both machines.
        titles = {}
        deadline = time.time() + 90
        while time.time() < deadline and len(titles) < 2:
            for gc in (host, client):
                if gc.name in titles:
                    continue
                state, captions = _top(gc)
                if state == "LowFuelState":
                    titles[gc.name] = captions
                elif state != "GeoscapeState":
                    gc.cmd({"cmd": "dismiss_popup"})
            for gc in (host, client):
                if gc.name not in titles:
                    gc.cmd({"cmd": "geo_set_speed", "idx": 3})
            time.sleep(0.3)
        assert len(titles) == 2, f"low-fuel notice not on both machines: {titles}"
        print(f"host notice: {titles[host.name]}")
        print(f"client notice: {titles[client.name]}")

        expected = interceptor["name"]
        assert expected in titles[host.name], f"host notice names {titles[host.name]}, expected {expected}"
        assert expected in titles[client.name], \
            f"client notice names the wrong craft: {titles[client.name]} (host: {titles[host.name]})"
        print(f"PASS client low-fuel notice names {expected}, as the host's does")

        for gc in (host, client):
            gc.cmd({"cmd": "dismiss_popup"})
            gc.cmd({"cmd": "geo_set_speed", "idx": 0})
        js.finish()
        print("ALL SHARED LOW-FUEL ALERT CRAFT TESTS PASSED")
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
