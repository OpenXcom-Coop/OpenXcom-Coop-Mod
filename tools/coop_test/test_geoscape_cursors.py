"""test_geoscape_cursors.py: each co-op player's mouse on a globe screen (the geoscape, the base-site pick, the craft
destination pick) reaches the partner as a `geo_cursor` snapshot on its own conflation slot: last write wins, never the
reliable queue, never hashed. At most one snapshot per 50 ms while the mouse moves, an unchanged one re-sent once a
second, one `on false` when the player leaves the globe screens.

Over the planet a snapshot carries the planet position (longitude and latitude, Globe::cartToPolar). Off the planet it
carries the region the mouse is in (`panel`, the 64 x 200 side panel, else `globe`, the globe area) and the fraction of
that region's width and height left of and above the mouse, clamped to 0..1.

Every read is the geo_cursors probe on the machine asked: snapshots sent, received and dropped; the last one sent; per
partner seat the newest one received and its age in ms; and what its own mouse maps to now (`own`, the sender's own
mapping) with the mouse, the window scale and the globe and side panel rects. A mouse move is one inject_input motion
at the window pixel of a picture point (the probe's scale and black bands), then the probe until the mouse reads that
point, re-injected once (a new screen re-reads the system mouse).

Rows, after the Shared bring-up (test_shared_start_funds.bring_up, its own lobby port) to both machines on the
geoscape. A point is a candidate: each row first checks what the mover's own mapping says about it.
  planet_host   the host's mouse over the planet (the globe's centre + PLANET_HOST): within RECV_S the client's newest
                snapshot for seat 0 is on, on the geoscape, over the planet, at the host's own longitude and latitude
                (within 1e-6).
  panel_host    the host's mouse over the side panel (its top-left + PANEL_AT): the client receives region `panel` and
                the host's own fractions.
  space_host    the host's mouse in space beside the globe (the globe area's top-left + SPACE_AT, off the disc): region
                `globe` and the host's own fractions.
  planet_client the client's mouse over the planet (the globe's centre + PLANET_CLIENT): the host receives seat 1's
                snapshot at the client's own longitude and latitude.
  rate          RATE_N motions across the planet as fast as the harness sends them: the host's sent count rises by at
                least 2 and by at most (elapsed ms / 50) + 2.
  keepalive     no input for REST_S: the host's sent count rises by 2 to 4, and the client's age for seat 0 stays under
                1.5 s throughout.
  leaving       the host opens the Graphs: within RECV_S the client's newest for seat 0 is `on false`. The host closes
                them: `on true` again within RECV_S.
  dropped       neither machine dropped a snapshot.
Every row runs after a failure. A precondition miss ends its own row. Exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_geoscape_cursors.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, cpu_load, cpu_text, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402
import test_shared_start_funds as shared_start  # noqa: E402  (main-guarded: bring_up)

PORT = "48287"            # this test's own lobby port, so it can run beside test_shared_start_funds
SEAT = {"host": 0, "client": 1}
PLANET_HOST = (12, -9)    # from the globe's centre: on the disc, away from its edge
PLANET_CLIENT = (-20, 15)
PANEL_AT = (20, 150)      # from the side panel's top-left: inside the 64 x 200 panel
SPACE_AT = (4, 4)         # from the globe area's top-left: off the disc at the starting zoom
RATE_N = 30               # motions in the rate row, two pixels apart through the globe's centre
MIN_INTERVAL_MS = 50
REST_S = 3.0
MAX_AGE_MS = 1500
RECV_S = 1.0
MOTION_S = 1.0
SCREEN_S = 30.0
ANGLE_EPS = 1e-6
FRACTION_EPS = 1e-9

FAILS = []


def cell(name, ok, expected, actual):
    print(f"{'PASS' if ok else 'FAIL'} {name}: expected {expected}, actual {actual}", flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def probe(gc):
    try:
        return gc.cmd({"cmd": "geo_cursors"})
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def stack(gc):
    try:
        return session.states_stripped(gc)
    except Exception as e:
        return [f"<get_state: {type(e).__name__}: {e}>"]


def wait_top(gc, name, timeout=SCREEN_S):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if name in (stack(gc) or [""])[-1]:
            return True
        time.sleep(0.05)
    return False


def num(p, key):
    v = p.get(key)
    return v if isinstance(v, int) else 0


def centre(p):
    g = p.get("globe") or {}
    return (g.get("x", 0) + g.get("w", 0) // 2, g.get("y", 0) + g.get("h", 0) // 2)


def from_rect(p, name, offset):
    r = p.get(name) or {}
    return (r.get("x", 0) + offset[0], r.get("y", 0) + offset[1])


def window_pixel(p, pt):
    """The window pixel whose picture point is pt (the middle of the scaled pixel, so the game's floor lands on pt)."""
    s = p.get("scale") or {}
    sx, sy = s.get("x") or 1.0, s.get("y") or 1.0
    return (int(s.get("left", 0) + (pt[0] + 0.5) * sx), int(s.get("top", 0) + (pt[1] + 0.5) * sy))


def inject(gc, p, pt):
    wx, wy = window_pixel(p, pt)
    return gc.cmd({"cmd": "inject_input", "kind": "motion", "x": wx, "y": wy})


def move(gc, pt):
    """A real mouse motion to picture point pt on gc. (the probe once the mouse reads pt, else None; every try)"""
    tries = []
    p = probe(gc)
    for _ in range(2):
        r = inject(gc, p, pt)
        t0 = time.time()
        while True:
            p = probe(gc)
            if p.get("mouse") == list(pt):
                tries.append({"inject": r.get("ok") or r.get("error"), "waited": round(time.time() - t0, 3)})
                return p, tries
            if time.time() - t0 >= MOTION_S:
                break
            time.sleep(0.02)
        tries.append({"inject": r.get("ok") or r.get("error"), "mouse": p.get("mouse")})
    return None, tries


def partner(p, seat):
    """The newest snapshot p holds for seat, and its age in ms ({} and None when never heard)."""
    e = (p.get("partners") or {}).get(str(seat)) or {}
    return e.get("snapshot") or {}, e.get("ageMs")


def watch(gc, seat, pred, timeout=RECV_S):
    """The probe on gc until its newest snapshot for seat meets pred, at most `timeout`. (probe, seconds)"""
    t0 = time.time()
    while True:
        p = probe(gc)
        if pred(partner(p, seat)[0]) or time.time() - t0 >= timeout:
            return p, round(time.time() - t0, 3)
        time.sleep(0.02)


def close(a, b, eps):
    return isinstance(a, (int, float)) and isinstance(b, (int, float)) and abs(a - b) <= eps


def same_planet(own):
    return lambda s: (s.get("on") is True and s.get("planet") is True and close(s.get("lon"), own.get("lon"), ANGLE_EPS)
                      and close(s.get("lat"), own.get("lat"), ANGLE_EPS))


def same_region(own):
    return lambda s: (s.get("on") is True and s.get("planet") is False and s.get("region") == own.get("region")
                      and close(s.get("fx"), own.get("fx"), FRACTION_EPS)
                      and close(s.get("fy"), own.get("fy"), FRACTION_EPS))


def pick(gc, row, where):
    """gc's own geometry, the point `where(probe)` names, and the mouse moved there. The probe there, or None."""
    p = probe(gc)
    print(f"EVIDENCE {row} {gc.name} before: {json.dumps(p, sort_keys=True)}", flush=True)
    if not cell(f"{row} {gc.name} precondition: on the geoscape with a globe", p.get("ok") is True and "globe" in p
                and (p.get("own") or {}).get("screen") == "geoscape", "geo_cursors ok, globe rect, screen geoscape",
                {k: p.get(k) for k in ("ok", "globe", "own", "top", "error")}):
        return None
    pt = where(p)
    there, tries = move(gc, pt)
    if not cell(f"{row} {gc.name} precondition: mouse at {list(pt)}", there is not None, list(pt), tries):
        return None
    return there


def row_planet(row, mover, obs):
    there = pick(mover, row, lambda p: (centre(p)[0] + (PLANET_HOST if mover.name == "host" else PLANET_CLIENT)[0],
                                        centre(p)[1] + (PLANET_HOST if mover.name == "host" else PLANET_CLIENT)[1]))
    if there is None:
        return
    own = there.get("own") or {}
    if not cell(f"{row} {mover.name} precondition: its own mapping is over the planet",
                own.get("on") is True and own.get("planet") is True, "on true, planet true", own):
        return
    seat = SEAT[mover.name]
    p, secs = watch(obs, seat, same_planet(own))
    snap, age = partner(p, seat)
    print(f"EVIDENCE {row} {obs.name} after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell(f"{row} {obs.name} receives seat {seat} on the geoscape over the planet",
         snap.get("seat") == seat and snap.get("on") is True and snap.get("screen") == "geoscape"
         and snap.get("planet") is True, f"seat {seat}, on true, screen geoscape, planet true",
         {k: snap.get(k) for k in ("seat", "on", "screen", "planet")})
    cell(f"{row} {obs.name} longitude and latitude equal the {mover.name}'s within {ANGLE_EPS}",
         same_planet(own)(snap), [own.get("lon"), own.get("lat")], [snap.get("lon"), snap.get("lat"), f"age {age}"])


def row_region(row, where, region):
    there = pick(HOST, row, where)
    if there is None:
        return
    own = there.get("own") or {}
    if not cell(f"{row} host precondition: its own mapping is region {region} off the planet",
                own.get("on") is True and own.get("planet") is False and own.get("region") == region,
                f"on true, planet false, region {region}", own):
        return
    p, secs = watch(CLIENT, 0, same_region(own))
    snap, age = partner(p, 0)
    print(f"EVIDENCE {row} client after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell(f"{row} client receives seat 0 off the planet in region {region}",
         snap.get("seat") == 0 and snap.get("on") is True and snap.get("planet") is False
         and snap.get("region") == region, f"seat 0, on true, planet false, region {region}",
         {k: snap.get(k) for k in ("seat", "on", "planet", "region")})
    cell(f"{row} client fractions equal the host's within {FRACTION_EPS}", same_region(own)(snap),
         [own.get("fx"), own.get("fy")], [snap.get("fx"), snap.get("fy"), f"age {age}"])


def row_rate():
    p = probe(HOST)
    c = centre(p)
    pts = [(c[0] - RATE_N + 1 + 2 * i, c[1]) for i in range(RATE_N)]
    s0 = num(p, "sent")
    t0 = time.time()
    replies = [inject(HOST, p, pt) for pt in pts]
    while time.time() - t0 < 5.0 and probe(HOST).get("mouse") != list(pts[-1]):
        time.sleep(0.02)
    time.sleep(0.1)
    p1 = probe(HOST)
    elapsed_ms = (time.time() - t0) * 1000.0
    rose = num(p1, "sent") - s0
    bound = int(elapsed_ms / MIN_INTERVAL_MS) + 2
    print(f"EVIDENCE rate host: {RATE_N} motions {pts[0]}..{pts[-1]}, injects ok "
          f"{sum(1 for r in replies if r.get('ok'))}, sent {s0} -> {num(p1, 'sent')} in {round(elapsed_ms)} ms; "
          f"after: {json.dumps(p1, sort_keys=True)}", flush=True)
    if not cell("rate host precondition: the mouse ends on the last point over the planet",
                p1.get("mouse") == list(pts[-1]) and (p1.get("own") or {}).get("planet") is True,
                f"mouse {list(pts[-1])}, planet true", [p1.get("mouse"), (p1.get("own") or {}).get("planet")]):
        return
    cell("rate host sends snapshots while the mouse moves", rose >= 2, "sent rises by at least 2", rose)
    cell("rate host sends at most one snapshot per 50 ms", rose <= bound,
         f"sent rises by at most {bound} ({round(elapsed_ms)} ms / 50 + 2)", rose)


def row_keepalive():
    time.sleep(0.3)  # the last motion's snapshot has gone
    s0 = num(probe(HOST), "sent")
    t0, ages = time.time(), []
    while time.time() - t0 < REST_S:
        ages.append(partner(probe(CLIENT), 0)[1])
        time.sleep(0.05)
    p1 = probe(HOST)
    rose = num(p1, "sent") - s0
    known = [a for a in ages if isinstance(a, int)]
    print(f"EVIDENCE keepalive: host sent {s0} -> {num(p1, 'sent')} over {REST_S}s; client ages for seat 0 "
          f"({len(ages)} samples, {len(known)} known) max {max(known) if known else None}; host after: "
          f"{json.dumps(p1, sort_keys=True)}", flush=True)
    cell("keepalive host re-sends the unchanged snapshot once a second", 2 <= rose <= 4, "sent rises by 2 to 4", rose)
    cell(f"keepalive client's age for seat 0 stays under {MAX_AGE_MS} ms",
         bool(known) and len(known) == len(ages) and max(known) < MAX_AGE_MS,
         f"every sample known and under {MAX_AGE_MS}", f"max {max(known) if known else None}, "
         f"{len(ages) - len(known)} unknown of {len(ages)}")


def row_leaving():
    r = HOST.cmd({"cmd": "open_graphs"})
    if not cell("leaving host precondition: the Graphs on top", bool(r.get("ok")) and wait_top(HOST, "GraphsState"),
                "open_graphs ok and GraphsState on top", f"reply {r}, stack {stack(HOST)}"):
        return
    print(f"EVIDENCE leaving host on the Graphs: {json.dumps(probe(HOST), sort_keys=True)}", flush=True)
    p, secs = watch(CLIENT, 0, lambda s: s.get("on") is False)
    snap, age = partner(p, 0)
    print(f"EVIDENCE leaving client after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell("leaving client's newest for seat 0 is on false", snap.get("seat") == 0 and snap.get("on") is False,
         "seat 0, on false", [snap.get("seat"), snap.get("on"), f"age {age}"])
    r = HOST.cmd({"cmd": "close_screens"})
    if not cell("leaving host precondition: back on the geoscape", wait_top(HOST, "GeoscapeState"), "GeoscapeState",
                f"reply {r}, stack {stack(HOST)}"):
        return
    p, secs = watch(CLIENT, 0, lambda s: s.get("on") is True)
    snap, age = partner(p, 0)
    print(f"EVIDENCE leaving client back after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell("leaving client's newest for seat 0 is on true again", snap.get("on") is True and snap.get("screen") == "geoscape",
         "on true, screen geoscape", [snap.get("on"), snap.get("screen"), f"age {age}"])


def row_dropped():
    for gc in (HOST, CLIENT):
        p = probe(gc)
        cell(f"dropped {gc.name} dropped no snapshot", p.get("ok") is True and num(p, "dropped") == 0, 0,
             [p.get("dropped"), f"sent {p.get('sent')}, received {p.get('received')}"])


HOST = CLIENT = None


def main():
    global HOST, CLIENT
    host_dir = make_user_dir("geoscape_cursors_host")
    client_dir = make_user_dir("geoscape_cursors_client")
    HOST = GameClient("host", 48287, host_dir)
    CLIENT = GameClient("client", 48288, client_dir)
    t0 = time.time()
    print(f"cpu at start {cpu_text(cpu_load()['cpu'])} %", flush=True)
    try:
        HOST.spawn()
        CLIENT.spawn()
        HOST.connect()
        CLIENT.connect()
        shared_start.PORT = PORT
        shared_start.bring_up(HOST, CLIENT)
        row_planet("planet_host", HOST, CLIENT)
        row_region("panel_host", lambda p: from_rect(p, "panel", PANEL_AT), "panel")
        row_region("space_host", lambda p: from_rect(p, "globe", SPACE_AT), "globe")
        row_planet("planet_client", CLIENT, HOST)
        row_rate()
        row_keepalive()
        row_leaving()
        row_dropped()
    finally:
        shutdown_clients(HOST, CLIENT)
    print(f"cpu at end {cpu_text(cpu_load()['cpu'])} %; wall {round(time.time() - t0, 1)} s", flush=True)
    if FAILS:
        print(f"FAILED {len(FAILS)} cells: {FAILS}", flush=True)
        sys.exit(2)
    print("ALL GEOSCAPE CURSOR CELLS PASSED", flush=True)


if __name__ == "__main__":
    main()
