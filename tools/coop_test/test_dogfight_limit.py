"""Four dogfights at once: per player in a Separate campaign, in all in a Shared one.

Boot "separate": the second player's craft and the host's fight at the same time. The fights are held, so none of them ends.
  own_places    each player's only window is in the middle of the screen, as if the other fight did not run.
  own_orders    the host's right click on AGGRESSIVE changes the host's fight and not the second player's.
  fifth         the host has four fights: its fifth craft reaches a UFO and no fight starts.
  other_player  the same four: the second player's craft reaches a UFO and its fight starts, with its window.
Boot "shared":
  four_in_all   four fights run: the second player's craft reaches a UFO and no fight starts.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_dogfight_limit.py [separate] [shared]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import shared_fixture  # noqa: E402

START_S = 15    # bound for a fight to start once its craft is at the UFO; measured: 5 s, 60 steps of the clock
WATCH_S = 6     # how long a craft at its UFO is watched when no fight may start
AGGRESSIVE = 3    # its stance number in dogfight_state
RESULTS = {}


def row(name, checks, evidence):
    fails = [f"{what}: {got}" for what, ok, got in checks if not ok]
    print(f"EVIDENCE {name}: {json.dumps(evidence, sort_keys=True)}", flush=True)
    print(f"PASS {name}" if not fails else f"FAIL {name}: " + " | ".join(fails), flush=True)
    RESULTS[name] = not fails


def base_of(gc, name):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == name)


def fights(gc):
    return [d for d in gc.ok({"cmd": "dogfight_state"})["dogfights"] if not d["ended"]]


def fight_of(gc, craft):
    return next((d for d in fights(gc) if (d["craftId"], d["craftType"], d["base"]) == craft[:3]), None)


def spawn_ufo(host, client, base, n):
    """The n-th UFO near the base. It does not move."""
    b = base_of(host, base)
    ufo = host.ok({"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                   "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                   "speed": 1, "lon": b["lon"] + 0.03 + 0.01 * n, "lat": b["lat"]})["ufo_id"]
    client.wait_for("the UFO on both machines", lambda: any(
        u["id"] == ufo for u in client.ok({"cmd": "geo_state"})["ufos"]) or None, timeout=20, interval=0.1)
    return ufo


def crafts(host, client, base, count):
    """`count` crafts of the base, as (number, type, base). Interceptors are added on both machines when it has too few."""
    have = [(c["id"], c["type"], base) for c in base_of(host, base)["crafts"]]
    have.sort(key=lambda c: c[1] != "STR_INTERCEPTOR")
    while len(have) < count:
        ids = {gc.ok({"cmd": "spawn_craft", "type": "STR_INTERCEPTOR", "base": base})["craft_id"] for gc in (host, client)}
        assert len(ids) == 1, f"setup: the new craft has different numbers: {ids}"
        have.append((ids.pop(), "STR_INTERCEPTOR", base))
    return have


def held_fight(host, client, craft, ufo):
    host.ok({"cmd": "start_test_dogfight", "base": craft[2], "craft_id": craft[0], "craft_type": craft[1], "ufo_id": ufo})
    host.wait_for("the held fight", lambda: fight_of(host, craft), timeout=20, interval=0.1)


def minimize_all(gc):
    """The clock stands still while a full-size window is open."""
    for d in fights(gc):
        if d["visible"] and not d["minimized"]:
            gc.ok({"cmd": "dogfight_action", "action": "minimizeClick" if d["replica"] else "minimize",
                   "craft_id": d["craftId"], "ufo_id": d["ufoId"]})


def reach(host, player, craft, ufo):
    """The craft is in the air at the place of the UFO, and `player` sends it after the UFO."""
    u = next(x for x in host.ok({"cmd": "geo_state"})["ufos"] if x["id"] == ufo)
    host.ok({"cmd": "place_craft", "base": craft[2], "craft_id": craft[0], "craft_type": craft[1],
             "lon": u["lon"], "lat": u["lat"]})
    player.wait_for("the craft in the air", lambda: next(
        c for c in base_of(player, craft[2])["crafts"] if (c["id"], c["type"]) == craft[:2])["status"] == "STR_OUT" or None,
        timeout=20, interval=0.1)
    player.ok({"cmd": "craft_order", "order": "target", "craft_id": craft[0], "craft_type": craft[1], "ufo_id": ufo})


def clock(gc):
    c = gc.ok({"cmd": "geo_clock"})
    return c["hour"] * 3600 + c["minute"] * 60 + c["second"]


def watch(host, craft, limit):
    """Seconds until the craft's fight starts on the host, None when it does not within `limit`; and the steps of five
    seconds that the clock made in that time."""
    t0, c0 = time.time(), clock(host)
    while time.time() - t0 < limit:
        if fight_of(host, craft):
            return round(time.time() - t0, 1), (clock(host) - c0) // 5
        time.sleep(0.05)
    return None, (clock(host) - c0) // 5


def bring_up(mode, tag, ports):
    js = shared_fixture.bring_up(tag, ports, campaign_mode=mode, host_base="HostBase", client_base="ClientBase")
    geo.slow_clock(js.host, js.client)
    return js


def separate():
    js = bring_up("coop", "dogfight_limit_sep", (49894, 49895, 48978))
    host, client = js.host, js.client
    try:
        mine, theirs = crafts(host, client, "HostBase", 5), crafts(host, client, "ClientBase", 2)
        held_fight(host, client, theirs[0], spawn_ufo(host, client, "ClientBase", 0))
        held_fight(host, client, mine[0], spawn_ufo(host, client, "HostBase", 0))
        client.wait_for("the second player's window", lambda: fight_of(client, theirs[0]), timeout=20, interval=0.1)
        h, c = fight_of(host, mine[0]), fight_of(client, theirs[0])
        row("own_places", [("the host's window is where the second player's is", h["window"] == c["window"],
                            (h["window"], c["window"])),
                           ("the second player's window", c["window"][1] > 0, c["window"])],
            {"host": h["window"], "second player": c["window"]})

        before = [fight_of(host, x)["mode"] for x in (mine[0], theirs[0])]
        host.ok({"cmd": "dogfight_action", "action": "aggressiveEverywhere", "craft_id": mine[0][0],
                 "ufo_id": h["ufoId"]})
        after = [fight_of(host, x)["mode"] for x in (mine[0], theirs[0])]
        row("own_orders", [("the host's fight", after[0] == AGGRESSIVE != before[0], (before[0], after[0])),
                           ("the second player's fight", after[1] == before[1], (before[1], after[1]))],
            {"before": before, "after": after})

        for n, craft in enumerate(mine[1:4], 1):
            held_fight(host, client, craft, spawn_ufo(host, client, "HostBase", n))
        minimize_all(host)
        minimize_all(client)
        host.wait_for("all windows minimised", lambda: all(d["minimized"] for d in fights(host)) or None, timeout=20)
        reach(host, host, mine[4], spawn_ufo(host, client, "HostBase", 4))
        fifth, steps = watch(host, mine[4], WATCH_S)
        row("fifth", [("no fight", fifth is None, fifth), ("the clock runs", steps >= 10, steps)],
            {"fight after": fifth, "clock steps": steps, "fights": len(fights(host))})
        reach(host, client, theirs[1], spawn_ufo(host, client, "ClientBase", 1))
        other, steps = watch(host, theirs[1], START_S)
        window = None
        if other is not None:
            window = client.wait_for("its window", lambda: fight_of(client, theirs[1]), timeout=10, interval=0.05)
        row("other_player", [("its fight starts", other is not None, f"no fight after {START_S} s and {steps} clock steps"),
                             ("its window", window and window["visible"], window)],
            {"fight after": other, "clock steps": steps, "fights on the host": len(fights(host))})
    finally:
        js.shutdown()


def shared():
    js = bring_up("shared", "dogfight_limit_shared", (49892, 49893, 48979))
    host, client = js.host, js.client
    try:
        base = base_of(host, "HostBase")["name"]
        mine = crafts(host, client, base, 5)
        for n, craft in enumerate(mine[:4]):
            held_fight(host, client, craft, spawn_ufo(host, client, base, n))
        minimize_all(host)
        reach(host, client, mine[4], spawn_ufo(host, client, base, 4))
        fifth, steps = watch(host, mine[4], WATCH_S)
        row("four_in_all", [("no fight", fifth is None, fifth), ("the clock runs", steps >= 10, steps)],
            {"fight after": fifth, "clock steps": steps, "fights": len(fights(host))})
    finally:
        js.shutdown()


def main():
    boots = {"separate": separate, "shared": shared}
    for name in [a for a in sys.argv[1:] if a in boots] or list(boots):
        boots[name]()
    bad = [name for name, ok in RESULTS.items() if not ok]
    print("test_dogfight_limit:", "PASS" if not bad else f"FAIL {bad}", flush=True)
    sys.exit(2 if bad else 0)


if __name__ == "__main__":
    main()
