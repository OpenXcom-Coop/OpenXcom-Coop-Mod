"""Two players with different speed buttons on the geoscape: the slowest chosen speed counts, and a screen that one
player opens stops the clock at once. One Shared and one Separate campaign.

The host counts the 5 second steps its clock has made (geo_clock, "stepped"). At 1 Min one step of the clock is 12 of
them, at 5 Mins 60, at 5 Secs one, so the count tells the speed that is in force.

Rows, in each campaign:
  host_slower     host 1 Min, second player 5 Mins: the clock runs at 1 Min.
  client_slower   host 5 Mins, second player 1 Min: the clock runs at 1 Min.
  slowest         host 1 Hour, second player 5 Secs: the clock runs at 5 Secs.
  same            both 5 Mins: the clock runs at 5 Mins.
  base, graphs    both 1 Min, the second player opens BASES (GRAPHS): from the moment the host knows, the clock stands
                  still. Back on the geoscape it runs again.

  * PASS (exit 0): every check holds.
  * FAIL (exit 2): a check failed.

Run:  py -3 tools/coop_test/test_clock_speeds.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_PopupClock_Test")  # no UFO in the first month
OPTS = {"autosave": False}
S5, M1, M5, M30, H1 = range(5)
WATCH_S = 1.0
fails = []


def cell(name, ok, ev):
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, json.dumps(ev, default=str)[:600]), flush=True)
    if not ok:
        fails.append(name)
    return ok


def speeds(js, host, client):
    js.host.ok({"cmd": "geo_set_speed", "idx": host})
    js.client.ok({"cmd": "geo_set_speed", "idx": client})
    name = ("_btn5Secs", "_btn1Min", "_btn5Mins", "_btn30Mins", "_btn1Hour")[client]
    js.host.wait_for("the host knows the second player's button",
                     lambda: js.host.ok({"cmd": "geo_clock"})["peerSpeed"] == name or None, timeout=10, interval=0.02)
    time.sleep(0.2)     # the step that began before the change is over


def steps(gc, seconds):
    """how far the clock went at each change of it, in 5 second steps"""
    out, last, end = [], gc.ok({"cmd": "geo_clock"})["stepped"], time.time() + seconds
    while time.time() < end:
        now = gc.ok({"cmd": "geo_clock"})["stepped"]
        if now != last:
            out.append(now - last)
            last = now
    return out


def runs_at(js, name, ticks):
    seen = steps(js.host, WATCH_S)
    cell(name, len(seen) >= 4 and set(seen) == {ticks}, {"changes": len(seen), "sizes": sorted(set(seen)), "want": ticks})


def screen(js, tag, button, number):
    """the second player opens a screen of the geoscape's buttons"""
    speeds(js, M1, M1)
    session.click_widget_ready(js.client, button)
    js.host.wait_for("the host knows of the screen",
                     lambda: js.host.ok({"cmd": "peer_marks"})["peerScreen"] == number or None, timeout=10, interval=0.005)
    seen = steps(js.host, WATCH_S)
    cell("%s-stops" % tag, not seen, {"changes": len(seen), "sizes": sorted(set(seen)),
                                      "second player": session.top_state(js.client)})
    js.client.ok({"cmd": "close_screens"})
    geo.wait_both_ready(js.host, js.client, timeout=20, interval=0.1)
    speeds(js, M1, M1)      # a screen puts that player's button back to 5 Secs, as in the original game
    runs_at(js, "%s-runs again" % tag, 12)


def campaign(mode, ports):
    js = shared_fixture.bring_up("clkspeed_" + mode, ports, mods=(MOD,), host_options=OPTS, client_options=OPTS,
                                 campaign_mode=mode, client_base="ClientBase")
    try:
        tag = "shared" if mode == "shared" else "separate"
        geo.wait_both_ready(js.host, js.client)
        for row, host, client, ticks in (("host_slower", M1, M5, 12), ("client_slower", M5, M1, 12),
                                         ("slowest", H1, S5, 1), ("same", M5, M5, 60)):
            speeds(js, host, client)
            runs_at(js, "%s-%s" % (tag, row), ticks)
        screen(js, tag + "-base", "BASES", 1)
        screen(js, tag + "-graphs", "GRAPHS", 2)
        geo.slow_clock(js.host, js.client)
        shared_fixture.assert_world_equal(js.host, js.client, tag) if mode == "shared" else None
    finally:
        js.shutdown()


def main():
    campaign("shared", (49970, 49971, 47970))
    campaign("coop", (49972, 49973, 47972))
    print("%d failed: %s" % (len(fails), ", ".join(fails)), flush=True)
    return 2 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
