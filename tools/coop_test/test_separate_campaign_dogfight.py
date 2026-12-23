"""Separate Campaign: owned intercept rows, owner-only concurrent dogfights, and the second player's interception
window after its globe is built anew (issue #339).

The second player minimises its window, then its globe is replaced twice: by OK in Options, and by a repair of its
world. Each time the window has to come back, minimised as the host holds it, and still command the fight. On the
host's side OK in Options ends the host's own fights: the second player's window has to go with them, and come back
when the craft engages again."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import separate_campaign_fixture as fixture
import session


def craft_at(gc, base_name, craft_id, craft_type):
    base = next(b for b in fixture.geo(gc)["bases"] if b["name"] == base_name)
    return next(c for c in base["crafts"]
                if c["id"] == craft_id and c["type"] == craft_type)


def visible_fights(gc):
    state = gc.ok({"cmd": "dogfight_state"})
    return state, [d for d in state["dogfights"] if d["visible"]]


STANDARD, AGGRESSIVE = 2, 3   # the stance numbers of dogfight_state
GONE_S = 12         # how long the second player's window is watched after its fight ended
AGAIN_S = 40        # bound for the host's fight to start again; measured: 5 to 6 s, the craft's 60 take-off ticks
BREAK_OFF = 200     # dogfight steps until the host's UFO breaks off: the lowest value a small scout rolls (200 to 400)


def fight(gc, ufo_id):
    """This machine's fight with the UFO, or None."""
    return next((d for d in gc.ok({"cmd": "dogfight_state"})["dogfights"]
                 if d["ufoId"] == ufo_id and not d["ended"]), None)


def short(d):
    return d and {k: d[k] for k in ("craftId", "minimized", "mode", "visible", "epoch")}


def wait_until(pred, timeout, interval=0.1):
    """Seconds until pred() is true, or None after `timeout`."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return round(time.time() - t0, 2)
        time.sleep(interval)
    return None


def row_window_back(host, client, craft_id, ufo_id, stance, mode, what):
    """The second player's globe is new. Its window has to come back, minimised as the host holds it, and its order
    has to reach the host's fight. Returns the failures. A window that never comes back is watched for 12 s."""
    def is_back():
        c = fight(client, ufo_id)
        return c and c["visible"] and c["minimized"]
    back = wait_until(is_back, 12)
    h, c = fight(host, ufo_id), fight(client, ufo_id)
    print(f"EVIDENCE {what}: back after {back} s; host {short(h)}, second player {short(c)}, "
          f"second player's stack {session.states_stripped(client)}")
    bad = [] if h and h["minimized"] else [f"{what}: the host's fight is not running minimised: {short(h)}"]
    if back is None:
        return bad + [f"{what}: the second player's window did not come back: host {short(h)}, second player {short(c)}"]
    client.ok({"cmd": "dogfight_action", "action": stance, "craft_id": craft_id, "ufo_id": ufo_id})
    if wait_until(lambda: (fight(host, ufo_id) or {}).get("mode") == mode, 20) is None:
        bad.append(f"{what}: the second player's order did not reach the host's fight: {short(fight(host, ufo_id))}")
    if not bad:
        print(f"PASS {what}: the second player's window is back, minimised, and commands the fight")
    return bad


def host_view(host, client, ufo_id):
    """What decides whether the host's craft fights this UFO: the clock and its pause, both speeds, and the way to go."""
    clock, g = host.ok({"cmd": "geo_clock"}), fixture.geo(host)
    ufo = next((u for u in g["ufos"] if u["id"] == ufo_id), None)
    crafts = [c for b in g["bases"] if b["name"] == "HostBase" for c in b["crafts"]
              if c["type"] == "STR_INTERCEPTOR" and c["status"] == "STR_OUT"]
    return {"clock": "{hour:02d}:{minute:02d}:{second:02d}".format(**clock), "stepped": clock["stepped"],
            "peerAgeMs": clock["peerAgeMs"], "peerSpeed": clock["peerSpeed"],
            "stacks": [session.states_stripped(host), session.states_stripped(client)],
            "crafts": [{k: c.get(k) for k in ("displayStatus", "speed", "speedMax", "lon", "lat")} for c in crafts],
            "ufo": ufo and {k: ufo[k] for k in ("status", "speed", "escapeCountdown", "lon", "lat")}}


def row_host_options(host, client, host_ufo, craft, ufo_id):
    """OK in Options on the host ends the host's fights. The host's own craft is still next to its UFO, so that fight
    has to start again. The second player sends its craft home before the host's clock moves again, so that fight
    never starts again, and the second player's window has to close.

    The new fight is a real one, and the UFO is faster than the interceptor once it breaks off, 6 to 16 s later: then
    the fight is over. So the fight counts when it is seen, not when it still runs at the end of the watch."""
    what = "after OK in Options on the host"
    host.ok({"cmd": "dogfight_action", "action": "minimize", "ufo_id": host_ufo})
    assert wait_until(lambda: (fight(host, host_ufo) or {}).get("minimized"), 10) is not None, \
        f"premise: the host's own window is minimised: {host.ok({'cmd': 'dogfight_state'})['dogfights']}"
    session.press_options_ok(host)
    client.ok({"cmd": "craft_order", "order": "return", "base": "ClientBase",
               "craft_id": craft["id"], "craft_type": craft["type"]})
    seen, own, views, t0 = [], None, [], time.time()
    while True:
        t = time.time() - t0
        now = [bool(fight(host, ufo_id)), bool(fight(client, ufo_id))]
        if not seen or seen[-1][1] != now:
            seen.append([round(t, 2), now])
        if own is None and fight(host, host_ufo):
            own = [round(t, 2), short(fight(host, host_ufo))]
        if own is None and t >= 2 * len(views):
            views.append([round(t, 2), host_view(host, client, host_ufo)])
        if t >= (GONE_S if own else AGAIN_S):
            break
        time.sleep(0.1)
    print(f"EVIDENCE {what}: [seconds, [fight on the host, window at the second player]] {seen}")
    bad = [] if seen[-1][1] == [False, False] else [f"{what}: a window without a fight stays: {seen}"]
    print(f"EVIDENCE {what}: the host's own fight, first seen at [seconds, fight] {own}; at the end of the watch "
          f"{short(fight(host, host_ufo))}, {host_view(host, client, host_ufo)}")
    if own is None:
        for view in views:
            print(f"CAPTURE {what}: [seconds, host] {view}")
        bad.append(f"{what}: the host's own fight did not start again in {AGAIN_S} s")
    if not bad:
        print(f"PASS {what}: its own fight starts again, and the second player's window closes with its fight")
    return bad


def rows_new_globe(host, client, host_ufo, craft, ufo_id):
    client.ok({"cmd": "dogfight_action", "action": "minimizeClick", "craft_id": craft["id"], "ufo_id": ufo_id})
    client.wait_for("the second player's window minimised on both machines",
                    lambda: ((fight(client, ufo_id) or {}).get("minimized")
                             and (fight(host, ufo_id) or {}).get("minimized")) or None, timeout=20, interval=0.1)

    session.press_options_ok(client)
    bad = row_window_back(host, client, craft["id"], ufo_id, "standard", STANDARD, "after OK in Options")

    client.ok({"cmd": "force_resync"})
    geo.wait_resync_clear(client)
    client.wait_for("the globe after the repair", lambda: geo.on_geoscape(client) or None, timeout=60, interval=0.1)
    bad += row_window_back(host, client, craft["id"], ufo_id, "aggressive", AGGRESSIVE, "after a repair of the world")
    bad += row_host_options(host, client, host_ufo, craft, ufo_id)
    assert not bad, " | ".join(bad)


def main():
    js = fixture.bring_up("sep_dogfight", (48970, 48971, 48270))
    host, client = js.host, js.client
    try:
        fixture.assert_fresh_named_world(host, client)

        # The real InterceptState must list only locally owned craft.
        host_rows = host.ok({"cmd": "intercept_list"})["rows"]
        client_rows = client.ok({"cmd": "intercept_list"})["rows"]
        assert host_rows and {r["base"] for r in host_rows} == {"HostBase"}, host_rows
        assert client_rows and {r["base"] for r in client_rows} == {"ClientBase"}, client_rows

        hg = fixture.geo(host)
        host_base = next(b for b in hg["bases"] if b["name"] == "HostBase")
        client_base = next(b for b in hg["bases"] if b["name"] == "ClientBase")
        host_craft = next(c for c in host_base["crafts"]
                          if c["type"] == "STR_INTERCEPTOR")
        client_craft = next(c for c in client_base["crafts"]
                            if c["type"] == "STR_INTERCEPTOR")

        def spawn_near(base):
            return host.ok({
                "cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT",
                "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
                "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                "speed": 1, "lon": base["lon"] + 0.03, "lat": base["lat"]
            })["ufo_id"]

        host_ufo = spawn_near(host_base)
        client_ufo = spawn_near(client_base)
        client.wait_for(
            "both UFOs replicated",
            lambda: (len([u for u in fixture.geo(client)["ufos"]
                          if u["id"] in (host_ufo, client_ufo)]) == 2) or None,
            timeout=30, interval=0.3)

        # Enter both pairs through the real DogfightState lane in one host tick.
        # The deterministic hook avoids tiny scouts ending between harness polls.
        host.ok({"cmd": "start_test_dogfight",
                 "base": "HostBase", "craft_id": host_craft["id"],
                 "craft_type": host_craft["type"],
                 "ufo_id": host_ufo, "escape_countdown": BREAK_OFF})
        host.ok({"cmd": "start_test_dogfight",
                 "base": "ClientBase", "craft_id": client_craft["id"],
                 "craft_type": client_craft["type"],
                 "ufo_id": client_ufo})

        deadline = time.time() + 120
        while time.time() < deadline:
            time.sleep(0.15)
            hs, hv = visible_fights(host)
            cs, cv = visible_fights(client)
            if hs["count"] >= 2 and len(hv) == 1 and len(cv) == 1:
                break
        else:
            raise AssertionError(
                f"owner-only concurrent dogfights did not open: "
                f"host={visible_fights(host)} client={visible_fights(client)}")

        assert hv[0]["craftId"] == host_craft["id"], hv
        assert cv[0]["craftId"] == client_craft["id"], cv
        assert hv[0]["base"] == "HostBase", hv
        assert cv[0]["base"] == "ClientBase", cv
        assert hs["visibleCount"] == cs["visibleCount"] == 1, (hs, cs)

        # The host remains the sole simulator even for the client's hidden-on-host
        # fight. Damage written to its live authoritative objects must replicate.
        host.ok({"cmd": "craft_force", "base": "ClientBase",
                 "craft_id": client_craft["id"],
                 "craft_type": client_craft["type"], "damage": 7})
        host.ok({"cmd": "set_ufo_damage", "ufo_id": client_ufo, "damage": 11})

        def damage_synced():
            hc = craft_at(host, "ClientBase", client_craft["id"], client_craft["type"])
            cc = craft_at(client, "ClientBase", client_craft["id"], client_craft["type"])
            hu = next(u for u in fixture.geo(host)["ufos"] if u["id"] == client_ufo)
            cu = next(u for u in fixture.geo(client)["ufos"] if u["id"] == client_ufo)
            return (hc["damage"] == cc["damage"] and hc["damage"] >= 7
                    and hu["damage"] == cu["damage"] and hu["damage"] >= 11)

        client.wait_for("host-authoritative dogfight damage", damage_synced,
                        timeout=30, interval=0.3)
        print("PASS Separate dogfight: owned intercept rows, concurrent owner-only "
              "windows, and host-authoritative damage sync")

        rows_new_globe(host, client, host_ufo, client_craft, client_ufo)
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
