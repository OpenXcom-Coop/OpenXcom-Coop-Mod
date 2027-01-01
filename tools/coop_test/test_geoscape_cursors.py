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

The partner's cursor drawn on the receiver's own globe screens, read with the geo_cursor_marks probe: per partner seat
what was drawn in the receiver's last frame (`none`, `point`, `far`, `off`), where, the circle, the name and the palette
positions of each element, with the receiver's own view (projection centre, radius, rotation, zoom, rects). Expected
places come from the receiver's own view with the game's orthographic projection (Globe::polarToCart). Seat colours on
the geoscape palette: the host's shades 0-4 are 7, 7, 8, 8, 8, the client's 245-249.
  views         before these rows the client's globe is centred 90 degrees of longitude east of the host's, at the host's
                latitude (globe_point centerLon / centerLat), and the host's globe goes one zoom step in (the real zoom
                keys + / -), so the two zooms differ and the client keeps the starting zoom; both views are logged.
  front         the host's mouse over a planet point on the client's visible side (the host's globe centre + FRONT_AT,
                precondition: its projection on the client is inside the client's disc by more than EDGE_PX and inside
                its globe area): within RECV_S the client draws `point` at its own projection of the host's longitude
                and latitude (within 1 px), the point in shade 0, the circle drawn at CIRCLE_NM in shade 1, the name
                "HostPlayer" at the spot + (5, -4) in the host's shades.
  far           the client's globe turned so that point is behind it (centred FAR_TURN east of the point, mirrored
                latitude; precondition: on the client's far side): `far`, the arrow's tip at the radius + 2.5 px from the
                centre (within 1 px), pointing from the centre toward the point's projection (within 3 degrees), fill in
                shade 0, base edge in shade 2, no circle, the name beyond the arrow's base, else past its tip on the
                globe side (within 1 px), the name's box clear of the arrow's box.
  off           the host's mouse over the side panel at fractions OFF_FRACTIONS: `off`, the arrow's top-left at the
                client's panel + those fractions (within 1 px), shades 0-3, the name at the arrow + (10, 4).
  back          the client's view as in `views`; the client's mouse over a planet point on the host's visible side
                (the client's globe centre + BACK_AT, same precondition on the host): the host draws `point` in the
                client's shades, the circle and "ClientPlayer".
  hide          the client's mouse still on that point, the host turns its "Show Other Players' Cursors" option off
                (the harness option setter, SHOW_OPT): within RECV_S the host draws `none` for seat 1 in a fresh frame,
                while both machines keep sending their own cursor (each sent count rises within KEEPALIVE_S) and the
                host still receives seat 1's snapshot over the planet.
  hotkey        the key that flips the option is H (option_values KEY_OPT). The host presses H three times on its
                geoscape (inject_input; precondition: the geoscape on top, it has no text field): the option reads on,
                off, on; within RECV_S the host draws seat 1's point again, nothing, the point again; after each press
                the host's options file keeps the new value.
  popup         the host's mouse over the front point again, then the client opens the interception window (a real
                INTERCEPT click; it changes nothing in the world): the client still draws `point` under it, in a frame
                newer than FRESH_MS.
  pick          the host opens the destination pick for its own Skyranger (open_select_destination) with its mouse on
                the front point: the client draws `point` for the host's `destination` screen. The host goes back to
                the geoscape and opens the Graphs: within RECV_S the client draws `none` for seat 0.
Two rows about what a machine must survive, run between `dropped` and the drawing rows:
  bad_type      each machine sends the other one `geo_cursor` message per entry of BAD_FIELDS (send_peer_message), each
                right but for one field of a wrong type: every one is dropped (the dropped count rises by one each), the
                receiver still draws and answers, the newest snapshot it keeps for that seat is still one with numbers,
                and no crash file appears.
  held_key      on each machine: the left arrow key goes down and the chat key opens the chat in one frame, then the
                arrow key goes up with the chat open. The globe's view then stands still (two reads HELD_S apart) with the
                chat open and after Escape closes it. Precondition: the view turned while the key was down. The same with
                the on-screen rotate-left button held by the mouse. A key pressed and let go in the chat does not turn
                the globe.
A point out of the receiver's view gets an arrow just inside the globe area's border, on the line from the globe's
centre toward the point's projection, pointing out at the screen's edge (`edge`). Each edge row reads a frame drawn
after the client's view or zoom changed, with the host's mouse back on the front point:
  edge_far      the client's view as in `far`, zoomed in (the zoom keys) to each of EDGE_ZOOMS (precondition: the arrow
                beside the globe is not wholly inside the globe area there): `edge`, the arrow's tip and base inside the
                globe area by at least EDGE_SPARE px, the tip EDGE_SPARE to EDGE_SPARE + 1 px from the border the line
                leaves through, farther from the centre than the base's middle (it points out), the direction and the
                tip's bearing from the centre within EDGE_DIR_EPS degrees of the line, fill in shade 0, base edge in
                shade 2, the name "HostPlayer" in the host's shades inside the globe area, on the centre's side of the
                base, its box clear of the arrow's box.
  edge_near     the client at ZOOM_MAX, its view turned so the host's point is on its visible side NEAR_AWAY globe-area
                widths from the centre, NEAR_DEG clockwise from the screen's right (precondition: on the visible side,
                its spot outside the globe area): the same cells, the line from the centre toward the spot.
  edge_corner   the same at CORNER_DEG, a line that leaves the globe area near its bottom-right corner: `edge`, the
                direction, the colours, the arrow and the name inside the globe area, the name clear of the arrow.
An off-planet cursor in the globe area whose spot lands over the receiver's globe moves straight out on the line from
the globe's centre through the spot: its top-left (the arrow's tip) to TIP_GAP outside the globe's edge. Where the
whole 9 x 13 arrow is not inside the globe area there, the edge arrow on that line is drawn instead, as for a point out
of view. The host goes back to its starting zoom with its mouse in space at the globe
area's top-left + OFF_PUSH_AT (precondition: its own mapping is region `globe` off the planet). Each row reads a frame
drawn after the client's zoom changed:
  off_no_push   the client at the host's zoom (precondition: the spot outside the client's disc): `off`, the arrow's
                top-left at the client's globe area + the host's fractions (within 1 px), shades 0-3, the name at the
                arrow + (10, 4).
  off_push_rim  the client at PUSH_RIM_ZOOM (precondition: the spot inside its disc, the moved arrow inside its globe
                area): `off`, the tip at the radius + TIP_GAP from the centre (within 1 px), its bearing from the centre
                the spot's (within EDGE_DIR_EPS degrees), shades 0-3, the name at the arrow + (10, 4).
  off_push_edge the client at ZOOM_MAX (precondition: the spot inside its disc, the moved arrow not inside its globe
                area): `edge` and the same cells as edge_near, on the line from the centre through the spot.
OXC_SHOT_EVIDENCE (a folder), when set, gets the client's screen at the front, far and off rows, at edge_far for
each zoom, at edge_near, off_push_rim and off_push_edge.
Every row runs after a failure. A precondition miss ends its own row. Exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_geoscape_cursors.py
"""

import json
import math
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, cpu_load, cpu_text, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402
import test_shared_start_funds as shared_start  # noqa: E402  (main-guarded: bring_up)

SILENT_SKIP = {2: "checks the colour of the second player, and the client is the last one here"}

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

NAMES = {0: "HostPlayer", 1: "ClientPlayer"}            # the bring-up's player names
SHADES = {0: [7, 7, 8, 8, 8], 1: [245, 246, 247, 248, 249]}  # each seat's shades 0-4 on the geoscape palette
CIRCLE_NM = 565           # one third of the smallest base radar (1695 nm in the loaded rules)
ZOOM_MAX = 5
SYM_PLUS, SYM_MINUS = 43, 45
FRONT_AT = [(80, 0), (70, 0), (90, 0), (60, 0), (100, 0), (50, 0), (80, 20), (80, -20)]  # candidates, first that fits
BACK_AT = [(-80, 0), (-70, 0), (-90, 0), (-60, 0), (-100, 0), (-50, 0), (-80, 20), (-80, -20)]
EDGE_PX = 20              # a front point's projection lies this far inside the receiver's disc
FAR_TURN = math.radians(140)
OFF_FRACTIONS = (0.5, 0.25)
TIP_GAP, ARROW_LEN, ARROW_WIDTH, NAME_GAP = 2.5, 7, 8, 3
NAME_DX, NAME_DY = 5, -4  # the point's name from the spot
OFF_NAME = (10, 4)        # the off-planet name from the arrow's top-left
POS_EPS = 1.0
DIR_EPS = 3.0
FRESH_MS = 500
SHOW_OPT = "coopShowPartnerCursors"  # this machine's "Show Other Players' Cursors" option, default on
KEY_OPT = "keyPartnerCursors"        # the key that flips it
SYM_H = 104                          # SDLK_h, that key's default
SYM_LEFT, SYM_ESCAPE = 276, 27        # SDLK_LEFT (the default key to turn the globe left), SDLK_ESCAPE
HELD_S = 0.6
BAD_FIELDS = [("lon", "east"), ("lat", "north"), ("fx", "left"), ("fy", "top"), ("on", [1]), ("planet", "yes"),
              ("screen", ["geoscape"]), ("region", ["globe"]), ("seat", "one")]
KEEPALIVE_S = 2.0                    # an unchanged snapshot is re-sent once a second: a sent count rises within this
EDGE_ZOOMS = (1, ZOOM_MAX)  # zoom 1: the smallest zoom where the arrow beside the globe does not fit; if it does fit
                            # there, the next zoom where it does not
EDGE_SPARE = 2              # the edge arrow keeps this many px clear of the globe area's border
EDGE_DIR_EPS = 1.0
NEAR_AWAY = 1.5             # the near point's spot, in globe-area widths from the centre: well outside the globe area
NEAR_DEG = 8.0              # a mostly sideways line, clockwise from the screen's right
CORNER_DEG = 40.0           # a line that leaves the globe area near its bottom-right corner (the corner of a 256 x 200
                            # globe area is at 38)
OFF_PUSH_AT = (45, 36)      # from the globe area's top-left, on SPACE_AT's line nearer the globe: in the host's space at
                            # its starting zoom (radius 90), inside the client's disc from zoom 1 (SPACE_AT is inside it
                            # only from zoom 2, where the arrow moved past the globe's edge is off the screen)
PUSH_RIM_ZOOM = 1           # the spot inside the client's disc, the arrow moved past the globe's edge inside the area
ARROW_W, ARROW_H = 9, 13    # the off-planet arrow's pixels from its top-left
SHOTS = os.environ.get("OXC_SHOT_EVIDENCE")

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


def crash_files():
    d = harness.CRASH_DIR
    return set(n for n in os.listdir(d) if n.startswith("crash_")) if os.path.isdir(d) else set()


def row_bad_type():
    row = "bad_type"
    for sender, receiver in ((CLIENT, HOST), (HOST, CLIENT)):
        seat, before = SEAT[sender.name], crash_files()
        p0 = probe(receiver)
        good, _ = partner(p0, seat)
        if not cell(f"{row} {receiver.name} precondition: seat {seat}'s cursor is on its geoscape",
                    good.get("on") is True and good.get("screen") == "geoscape", "on true, geoscape", good):
            return False
        p = p0
        # The host puts the sender's own player number into every message, so a wrong one is no wrong field there.
        fields = [x for x in BAD_FIELDS if receiver is not HOST or x[0] != "seat"]
        for i, (field, wrong) in enumerate(fields):
            msg = {k: v for k, v in good.items()}
            msg.update({"state": "geo_cursor", field: wrong})
            r = sender.cmd({"cmd": "send_peer_message", "message": msg})
            want = (num(p0, "dropped") or 0) + i + 1
            t0 = time.time()
            while time.time() - t0 < RECV_S:
                p = probe(receiver)
                if "error" in p or (num(p, "dropped") or 0) >= want:
                    break
                time.sleep(0.02)
            ok = p.get("ok") is True and num(p, "dropped") == want
            if not cell(f"{row} {receiver.name} drops a cursor whose {field} is {json.dumps(wrong)}", ok,
                        f"dropped {want}", {"sent": r.get("ok"), "dropped": p.get("dropped"), "error": p.get("error"),
                                            "exit code": receiver.proc.poll()}):
                return False
        snap, _ = partner(p, seat)
        cell(f"{row} {receiver.name} keeps a snapshot of the right types",
             all(isinstance(snap.get(k), (int, float)) for k in ("lon", "lat", "fx", "fy")) and snap.get("on") is True,
             "numbers, on true", snap)
        new = sorted(crash_files() - before)
        cell(f"{row} {receiver.name} wrote no crash file", not new, [], new)
    return True


def lon_of(gc):
    return (view_of(marks(gc)) or {}).get("lon")


def chat_open(gc):
    return gc.cmd({"cmd": "get_coop"}).get("chatActive")


def wait_chat(gc, want):
    t0 = time.time()
    while time.time() - t0 < RECV_S:
        if chat_open(gc) is want:
            return True
        time.sleep(0.02)
    return False


def turned(gc, start, timeout=RECV_S):
    t0 = time.time()
    while time.time() - t0 < timeout:
        now = lon_of(gc)
        if now is not None and start is not None and abs(now - start) > ANGLE_EPS:
            return True
        time.sleep(0.02)
    return False


def held_press(gc, row, down, up):
    """`down` and the chat key in one frame, `up` with the chat open: the globe must stand still from then on."""
    chat = gc.cmd({"cmd": "get_coop"}).get("keyChat")
    start = lon_of(gc)
    gc.cmd(down)
    moving = turned(gc, start)
    gc.cmd({"cmd": "inject_input", "kind": "key", "key": chat, "unicode": chat})
    opened = wait_chat(gc, True)
    gc.cmd(up)
    time.sleep(0.1)  # one or two frames for the release itself
    a = lon_of(gc)
    time.sleep(HELD_S)
    b = lon_of(gc)
    gc.cmd({"cmd": "inject_input", "kind": "key", "key": SYM_ESCAPE, "unicode": SYM_ESCAPE})
    closed = wait_chat(gc, False)
    c = lon_of(gc)
    time.sleep(HELD_S)
    d = lon_of(gc)
    if cell(f"{row} {gc.name} precondition: the globe turned while it was held, the chat opened and closed",
            moving and opened and closed, "turned, opened, closed", [moving, opened, closed]):
        cell(f"{row} {gc.name} the globe stands still once it is let go, with the chat open", a == b, a, b)
        cell(f"{row} {gc.name} and after the chat is closed", c == d, c, d)
    gc.cmd(down), gc.cmd(up)  # stops a globe that still turns, for the rows that follow
    time.sleep(0.1)


def row_held_key():
    for gc in (HOST, CLIENT):
        held_press(gc, "held_key arrow key", {"cmd": "inject_input", "kind": "keydown", "key": SYM_LEFT},
                   {"cmd": "inject_input", "kind": "keyup", "key": SYM_LEFT})
    # the rotate-left button is the leftmost of the four 12 x 10 arrows on the side panel
    arrows = [w for w in HOST.cmd({"cmd": "list_widgets"}).get("widgets", [])
              if w.get("interactive") and (w.get("w"), w.get("h")) == (12, 10)]
    if cell("held_key precondition: the rotate-left button is on the screen", bool(arrows), "a 12 x 10 control",
            [(w.get("x"), w.get("y")) for w in arrows]):
        s, at = probe(HOST)["scale"], min(arrows, key=lambda w: w["x"])
        x, y = round((at["x"] + 6) * s["x"] + s["left"]), round((at["y"] + 5) * s["y"] + s["top"])
        held_press(HOST, "held_key mouse button", {"cmd": "inject_input", "kind": "down", "x": x, "y": y},
                   {"cmd": "inject_input", "kind": "up", "x": x, "y": y})
    chat = HOST.cmd({"cmd": "get_coop"}).get("keyChat")
    HOST.cmd({"cmd": "inject_input", "kind": "key", "key": chat, "unicode": chat})
    opened = wait_chat(HOST, True)
    a = lon_of(HOST)
    HOST.cmd({"cmd": "inject_input", "kind": "keydown", "key": SYM_LEFT})
    time.sleep(HELD_S)
    b = lon_of(HOST)
    HOST.cmd({"cmd": "inject_input", "kind": "keyup", "key": SYM_LEFT})
    HOST.cmd({"cmd": "inject_input", "kind": "key", "key": SYM_ESCAPE, "unicode": SYM_ESCAPE})
    cell("held_key host an arrow key pressed in the chat does not turn the globe", opened and wait_chat(HOST, False)
         and a == b == lon_of(HOST), a, [b, lon_of(HOST)])


# ---- the partner's cursor drawn on the receiver's own globe screens -------------------------------------------------

STATE = {}  # what later rows reuse: the client's first view, the front point and the host's mapping of it


def marks(gc):
    try:
        return gc.cmd({"cmd": "geo_cursor_marks"})
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def view_of(p):
    return p.get("view") or {}


def seat_marks(p, seat):
    return (p.get("seats") or {}).get(str(seat)) or {}


def watch_marks(gc, seat, pred, timeout=RECV_S):
    """geo_cursor_marks on gc until pred(what it drew for seat, its view) holds, at most `timeout`. (probe, seconds)"""
    t0 = time.time()
    while True:
        p = marks(gc)
        if pred(seat_marks(p, seat), view_of(p)) or time.time() - t0 >= timeout:
            return p, round(time.time() - t0, 3)
        time.sleep(0.02)


def point_at(own):
    """pred for watch_marks: the point drawn at the receiver's own projection of own's longitude and latitude (a point
    from an older snapshot, before the mover's newest arrives, does not count)."""
    def pred(m, v):
        return m.get("drawn") == "point" and bool(v) and near(m.get("at"), project(v, own["lon"], own["lat"])[0])
    return pred


def project(v, lon, lat):
    """The receiver's own Globe::polarToCart of (lon, lat): the floored pixel and the exact point."""
    r, cl, ct = v["radius"], v["lon"], v["lat"]
    dx = r * math.cos(lat) * math.sin(lon - cl)
    dy = r * (math.cos(ct) * math.sin(lat) - math.sin(ct) * math.cos(lat) * math.cos(lon - cl))
    return (v["cenX"] + math.floor(dx), v["cenY"] + math.floor(dy)), (v["cenX"] + dx, v["cenY"] + dy)


def behind(v, lon, lat):
    """Globe::pointBack on the receiver's own view."""
    return math.cos(v["lat"]) * math.cos(lat) * math.cos(lon - v["lon"]) + math.sin(v["lat"]) * math.sin(lat) < 0.0


def front_fits(v, lon, lat):
    """(lon, lat) on v's visible side, its projection inside v's disc by more than EDGE_PX and inside its globe area."""
    if not v or not isinstance(lon, (int, float)) or not isinstance(lat, (int, float)) or behind(v, lon, lat):
        return False
    (x, y), (ex, ey) = project(v, lon, lat)
    g = v.get("globe") or {}
    return (math.hypot(ex - v["cenX"], ey - v["cenY"]) < v["radius"] - EDGE_PX
            and g.get("x", 0) <= x < g.get("x", 0) + g.get("w", 0) and g.get("y", 0) <= y < g.get("y", 0) + g.get("h", 0))


def near(a, b, eps=POS_EPS):
    return (isinstance(a, list) and len(a) == len(b)
            and all(isinstance(x, (int, float)) and abs(x - y) <= eps for x, y in zip(a, b)))


def fresh(m):
    """What was drawn came from a frame newer than FRESH_MS."""
    return isinstance(m.get("ageMs"), int) and m.get("ageMs") < FRESH_MS


def angle_diff(a, b):
    return abs((a - b + 180.0) % 360.0 - 180.0)


def shades(seat, *ks):
    return sorted(set(SHADES[seat][k] for k in ks))


def name_cells(row, gc, seat, m, want_at, eps=0.0):
    nm = m.get("name") or {}
    cell(f"{row} {gc.name} name {NAMES[seat]} at {list(want_at)}" + (f" within {eps} px" if eps else ""),
         nm.get("text") == NAMES[seat] and near(nm.get("at"), want_at, eps), [NAMES[seat], list(want_at)],
         [nm.get("text"), nm.get("at")])
    cols = nm.get("colours") or []
    cell(f"{row} {gc.name} name in seat {seat}'s shades", bool(cols) and set(cols) <= set(SHADES[seat]),
         f"a non-empty subset of {sorted(set(SHADES[seat]))}", cols)


def point_cells(row, gc, seat, own, p, secs):
    """gc drew seat's point at its own projection of the mover's (lon, lat), the circle and the name."""
    m, v = seat_marks(p, seat), view_of(p)
    snap, age = partner(probe(gc), seat)
    print(f"EVIDENCE {row} {gc.name} after {secs}s: {json.dumps(p, sort_keys=True)}; its newest snapshot for seat "
          f"{seat} {json.dumps(snap, sort_keys=True)} age {age}", flush=True)
    cell(f"{row} {gc.name} draws seat {seat}'s point for its geoscape", m.get("drawn") == "point"
         and m.get("screen") == "geoscape", "drawn point, screen geoscape", [m.get("drawn"), m.get("screen")])
    if not v:
        cell(f"{row} {gc.name} has a view", False, "a view", p.get("error") or p.get("top"))
        return
    (x, y), _ = project(v, own.get("lon"), own.get("lat"))
    cell(f"{row} {gc.name} point at its own projection of seat {seat}'s longitude and latitude within {POS_EPS} px",
         near(m.get("at"), (x, y)), [x, y], m.get("at"))
    cell(f"{row} {gc.name} point in seat {seat}'s shade 0", m.get("pointColours") == shades(seat, 0), shades(seat, 0),
         m.get("pointColours"))
    circle = m.get("circle") or {}
    cell(f"{row} {gc.name} circle drawn at {CIRCLE_NM} nm in seat {seat}'s shade 1", circle.get("drawn") is True
         and close(circle.get("nm"), CIRCLE_NM, 1e-9) and circle.get("colours") == shades(seat, 1),
         f"drawn, {CIRCLE_NM} nm, colours {shades(seat, 1)}", circle)
    at = m.get("at") if near(m.get("at"), (x, y)) else [x, y]
    name_cells(row, gc, seat, m, (at[0] + NAME_DX, at[1] + NAME_DY))


def shot(gc, name):
    if not SHOTS:
        return
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, f"partner-cursor-{name}.png")
    try:
        r = gc.cmd({"cmd": "screenshot", "path": path})
    except Exception as e:
        r = {"error": f"{type(e).__name__}: {e}"}
    print(f"EVIDENCE shot {name} {gc.name}: {r}", flush=True)


def set_view(gc, lon, lat):
    """Centres gc's globe on (lon, lat) and waits for its view to show it. (reply, view)"""
    lon = lon % (2 * math.pi)
    r = gc.cmd({"cmd": "globe_point", "centerLon": lon, "centerLat": lat})
    t0, v = time.time(), {}
    while time.time() - t0 < RECV_S:
        v = view_of(marks(gc))
        if close(v.get("lon"), lon, 1e-9) and close(v.get("lat"), lat, 1e-9):
            break
        time.sleep(0.02)
    return r, v


def zoom_to(gc, z):
    """The real zoom keys (+ / -) on gc until its globe's zoom is z. Every zoom read."""
    zs = [view_of(marks(gc)).get("zoom")]
    while zs[-1] != z and len(zs) < 9:
        gc.cmd({"cmd": "inject_input", "kind": "key", "key": SYM_PLUS if (zs[-1] or 0) < z else SYM_MINUS})
        t0 = time.time()
        while time.time() - t0 < RECV_S and view_of(marks(gc)).get("zoom") == zs[-1]:
            time.sleep(0.02)
        zs.append(view_of(marks(gc)).get("zoom"))
    return zs


def planet_point(row, mover, receiver, offsets):
    """The mover's mouse on the first of its globe centre + offsets whose planet point fits on the receiver's view
    (front_fits). (the mover's geo_cursors probe there, the point) or (None, None)."""
    rv = view_of(marks(receiver))
    tries = []
    for off in offsets:
        mv = view_of(marks(mover))
        if not mv:
            tries.append({"offset": list(off), "view": None})
            break
        pt = (mv["cenX"] + off[0], mv["cenY"] + off[1])
        there, moved = move(mover, pt)
        own = (there or {}).get("own") or {}
        fits = own.get("planet") is True and front_fits(rv, own.get("lon"), own.get("lat"))
        tries.append({"offset": list(off), "at": list(pt), "moved": there is not None, "planet": own.get("planet"),
                      "fits": fits})
        if fits:
            if off != offsets[0]:
                print(f"CANDIDATE {row} {mover.name} offset {list(offsets[0])} -> {list(off)}", flush=True)
            print(f"EVIDENCE {row} {mover.name} point tries {tries}; receiver view {json.dumps(rv, sort_keys=True)}",
                  flush=True)
            return there, pt
    cell(f"{row} {mover.name} precondition: a planet point on the {receiver.name}'s visible side, inside its disc by "
         f"more than {EDGE_PX} px", False, "one of the offsets fits", {"tries": tries, "receiver view": rv})
    return None, None


def row_views():
    hv, cv0 = view_of(marks(HOST)), view_of(marks(CLIENT))
    if not cell("views precondition: both machines on a geoscape with a globe", bool(hv) and bool(cv0),
                "a view on both", [hv, cv0]):
        return False
    lon, lat = (hv["lon"] + math.pi / 2) % (2 * math.pi), hv["lat"]
    z = hv["zoom"] + 1 if hv["zoom"] < ZOOM_MAX else hv["zoom"] - 1
    r, _ = set_view(CLIENT, lon, lat)
    zs = zoom_to(HOST, z)
    hv1, cv = view_of(marks(HOST)), view_of(marks(CLIENT))
    STATE["client_view"] = (lon, lat)
    STATE["start_zoom"] = hv["zoom"]
    print(f"EVIDENCE views host before {json.dumps(hv, sort_keys=True)}; host zooms {zs}; host after "
          f"{json.dumps(hv1, sort_keys=True)}; client before {json.dumps(cv0, sort_keys=True)}; globe_point {r}; "
          f"client after {json.dumps(cv, sort_keys=True)}", flush=True)
    turn = ((cv.get("lon") or 0.0) - (hv1.get("lon") or 0.0)) % (2 * math.pi)
    return cell("views the client's globe is centred 90 degrees east of the host's, the two at different zooms",
                close(turn, math.pi / 2, 1e-9) and close(cv.get("lat"), hv1.get("lat"), 1e-9) and hv1.get("zoom") == z
                and cv.get("zoom") != z, [math.pi / 2, lat, f"host zoom {z}, client another"],
                [turn, cv.get("lat"), f"host zoom {hv1.get('zoom')}, client zoom {cv.get('zoom')}"])


def row_front():
    there, pt = planet_point("front", HOST, CLIENT, FRONT_AT)
    if there is None:
        return
    own = there.get("own") or {}
    STATE["front_pt"], STATE["front_own"] = pt, own
    p, secs = watch_marks(CLIENT, 0, point_at(own))
    point_cells("front", CLIENT, 0, own, p, secs)
    shot(CLIENT, "front")


def far_name_at(v, ux, uy, w, h):
    """The far arrow's name (the arrow on the globe area): NAME_GAP beyond its base, beside it when the direction is
    mostly sideways, above or below it otherwise; where that does not fit on the globe area, NAME_GAP past its tip on
    the globe side, its near end (sideways) or near edge (above or below) there, centred on the arrow's line."""
    cx, cy, r = v["cenX"], v["cenY"], v["radius"]
    g = v.get("globe") or {}

    def place(dist, outward):
        ax, ay = cx + dist * ux, cy + dist * uy
        if abs(ux) >= abs(uy):
            tx = ax if (ux > 0) == outward else ax - w
            ty = ay - h / 2
        else:
            tx = ax - w / 2
            ty = ay if (uy > 0) == outward else ay - h
        return math.floor(tx + 0.5), math.floor(ty + 0.5)

    tx, ty = place(r + TIP_GAP + ARROW_LEN + NAME_GAP, True)
    if not (tx >= g.get("x", 0) and tx + w <= g.get("x", 0) + g.get("w", 0) and ty >= g.get("y", 0)
            and ty + h <= g.get("y", 0) + g.get("h", 0)):
        tx, ty = place(r + TIP_GAP - NAME_GAP, False)
    return tx, ty


def arrow_box(tip, ux, uy):
    """The far arrow's bounding box [x0, y0, x1, y1]: its tip and the two ends of its base, ARROW_LEN out along
    (ux, uy) and ARROW_WIDTH wide."""
    bx, by = tip[0] + ARROW_LEN * ux, tip[1] + ARROW_LEN * uy
    half = ARROW_WIDTH / 2
    xs = [tip[0], bx - half * uy, bx + half * uy]
    ys = [tip[1], by + half * ux, by - half * ux]
    return [min(xs), min(ys), max(xs), max(ys)]


def boxes_overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def row_far():
    own = STATE.get("front_own")
    if not cell("far precondition: the front row found the host's point", bool(own), "the host's point", own):
        return
    r, v = set_view(CLIENT, own["lon"] + FAR_TURN, -own["lat"])
    if not cell("far client precondition: the host's point is on the far side of the client's globe",
                bool(v) and behind(v, own["lon"], own["lat"]), "pointBack true", {"globe_point": r, "view": v}):
        return
    p, secs = watch_marks(CLIENT, 0, lambda m, v: m.get("drawn") == "far")
    m, v = seat_marks(p, 0), view_of(p)
    print(f"EVIDENCE far client after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell("far client draws the host's far-side arrow", m.get("drawn") == "far" and m.get("screen") == "geoscape",
         "drawn far, screen geoscape", [m.get("drawn"), m.get("screen")])
    if not v:
        return
    _, (px, py) = project(v, own["lon"], own["lat"])
    dx, dy = px - v["cenX"], py - v["cenY"]
    length = math.hypot(dx, dy)
    ux, uy = (dx / length, dy / length) if length > 0 else (0.0, -1.0)
    want_dir = math.degrees(math.atan2(uy, ux))
    tip = m.get("tip") if isinstance(m.get("tip"), list) and len(m.get("tip")) == 2 else [0.0, 0.0]
    dist = math.hypot(tip[0] - v["cenX"], tip[1] - v["cenY"])
    tip_dir = math.degrees(math.atan2(tip[1] - v["cenY"], tip[0] - v["cenX"]))
    cell(f"far client arrow's tip at the radius + {TIP_GAP} px from the centre within {POS_EPS} px",
         abs(dist - (v["radius"] + TIP_GAP)) <= POS_EPS, v["radius"] + TIP_GAP, [round(dist, 3), tip])
    direction = m.get("direction") if isinstance(m.get("direction"), (int, float)) else 1e9
    cell(f"far client arrow points from the centre toward the point's projection within {DIR_EPS} degrees",
         angle_diff(direction, want_dir) <= DIR_EPS and angle_diff(tip_dir, want_dir) <= DIR_EPS,
         round(want_dir, 3), {"direction": direction, "tip direction": round(tip_dir, 3), "projection": [px, py]})
    cell("far client draws no circle", not (m.get("circle") or {}).get("drawn"), "no circle", m.get("circle"))
    cell("far client arrow filled in the host's shade 0, its base edge in shade 2",
         m.get("arrowColours") == shades(0, 0) and m.get("rimColours") == shades(0, 2),
         [shades(0, 0), shades(0, 2)], [m.get("arrowColours"), m.get("rimColours")])
    name = m.get("name") or {}
    size = name.get("size") or [0, 0]
    name_cells("far", CLIENT, 0, m, far_name_at(v, ux, uy, size[0], size[1]), POS_EPS)
    arrow = arrow_box(tip, ux, uy)
    at = name.get("at") if isinstance(name.get("at"), list) and len(name.get("at")) == 2 else None
    box = [at[0], at[1], at[0] + size[0], at[1] + size[1]] if at else None
    cell("far client name's box clear of the arrow's box", bool(box) and size[0] > 0 and not boxes_overlap(box, arrow),
         "no overlap", {"name": box, "arrow": [round(c, 2) for c in arrow]})
    shot(CLIENT, "far")


def row_off():
    there = pick(HOST, "off", lambda p: from_rect(p, "panel", (int((p.get("panel") or {}).get("w", 0) * OFF_FRACTIONS[0]),
                                                                int((p.get("panel") or {}).get("h", 0) * OFF_FRACTIONS[1]))))
    if there is None:
        return
    own = there.get("own") or {}
    if not cell("off host precondition: its own mapping is the side panel at the fractions",
                own.get("planet") is False and own.get("region") == "panel"
                and close(own.get("fx"), OFF_FRACTIONS[0], FRACTION_EPS)
                and close(own.get("fy"), OFF_FRACTIONS[1], FRACTION_EPS), ["panel", list(OFF_FRACTIONS)], own):
        return
    p, secs = watch_marks(CLIENT, 0, lambda m, v: m.get("drawn") == "off")
    m, v = seat_marks(p, 0), view_of(p)
    print(f"EVIDENCE off client after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell("off client draws the host's off-planet arrow", m.get("drawn") == "off" and m.get("screen") == "geoscape",
         "drawn off, screen geoscape", [m.get("drawn"), m.get("screen")])
    panel = v.get("panel") or {}
    want = (panel.get("x", 0) + OFF_FRACTIONS[0] * panel.get("w", 0), panel.get("y", 0) + OFF_FRACTIONS[1] * panel.get("h", 0))
    cell(f"off client arrow at its own panel + the fractions within {POS_EPS} px", near(m.get("at"), want), list(want),
         m.get("at"))
    cell("off client arrow in the host's shades 0-3", m.get("arrowColours") == shades(0, 0, 1, 2, 3),
         shades(0, 0, 1, 2, 3), m.get("arrowColours"))
    at = m.get("at") if near(m.get("at"), want) else [round(want[0]), round(want[1])]
    name_cells("off", CLIENT, 0, m, (at[0] + OFF_NAME[0], at[1] + OFF_NAME[1]))
    shot(CLIENT, "off")


def row_back():
    lon, lat = STATE.get("client_view") or (None, None)
    if not cell("back precondition: the client's first view is known", lon is not None, "a view", lon):
        return
    set_view(CLIENT, lon, lat)
    there, _ = planet_point("back", CLIENT, HOST, BACK_AT)
    if there is None:
        return
    own = there.get("own") or {}
    STATE["back_own"] = own
    p, secs = watch_marks(HOST, 1, point_at(own))
    point_cells("back", HOST, 1, own, p, secs)


def show_option(gc, value=None):
    """gc's live SHOW_OPT through the harness option setter: a pure read without value. The reply."""
    req = {"cmd": "set_option", "name": SHOW_OPT}
    if value is not None:
        req["value"] = value
    try:
        return gc.cmd(req)
    except Exception as e:  # a dead socket is evidence, not a test error
        return {"error": f"{type(e).__name__}: {e}"}


def kept_option(gc):
    """SHOW_OPT as gc's options file keeps it ('true' / 'false'), None when the file has no such line."""
    try:
        with open(os.path.join(gc.user_dir, "options.cfg"), encoding="utf-8") as f:
            m = re.search(r"^\s*%s:\s*(\S+)\s*$" % SHOW_OPT, f.read(), re.M)
    except OSError as e:
        return f"<{type(e).__name__}: {e}>"
    return m.group(1) if m else None


def wait_option(gc, want, timeout=RECV_S):
    """gc's live SHOW_OPT read until it is `want`, at most `timeout`. (the last reply, seconds)"""
    t0 = time.time()
    while True:
        r = show_option(gc)
        if r.get("value") is want or time.time() - t0 >= timeout:
            return r, round(time.time() - t0, 3)
        time.sleep(0.02)


def sent_after(gc, s0, timeout=KEEPALIVE_S):
    """gc's geo_cursors sent count once it is above s0, at most `timeout`."""
    t0 = time.time()
    while True:
        s = num(probe(gc), "sent")
        if s > s0 or time.time() - t0 >= timeout:
            return s
        time.sleep(0.05)


def drawn_none(m, v):
    return m.get("drawn") == "none" and fresh(m)


def row_hide():
    own = STATE.get("back_own")
    if not cell("hide precondition: the back row found the client's point", own is not None, "a point", own):
        return
    p, secs = watch_marks(HOST, 1, lambda m, v: point_at(own)(m, v) and fresh(m))
    m = seat_marks(p, 1)
    if not cell("hide host precondition: draws seat 1's point now", m.get("drawn") == "point" and fresh(m),
                "drawn point, fresh", [m.get("drawn"), m.get("ageMs"), secs]):
        return
    s_host, s_client = num(probe(HOST), "sent"), num(probe(CLIENT), "sent")
    r = show_option(HOST, False)
    print(f"EVIDENCE hide host set_option {SHOW_OPT} false: {r}", flush=True)
    cell("hide host turns its option off through the option setter", r.get("ok") is True and r.get("value") is False,
         "ok, value false", r)
    p, secs = watch_marks(HOST, 1, drawn_none)
    m = seat_marks(p, 1)
    print(f"EVIDENCE hide host after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell(f"hide host draws nothing for seat 1 within {RECV_S} s of the option off", drawn_none(m, None),
         "drawn none in a fresh frame", [m.get("drawn"), m.get("ageMs"), secs])
    sc, sh = sent_after(CLIENT, s_client), sent_after(HOST, s_host)
    hp = probe(HOST)
    snap, age = partner(hp, 1)
    m = seat_marks(marks(HOST), 1)
    print(f"EVIDENCE hide sent client {s_client} -> {sc}, host {s_host} -> {sh}; host after: "
          f"{json.dumps(hp, sort_keys=True)}", flush=True)
    cell("hide client keeps sending its cursor", sc > s_client, f"sent rises from {s_client}", sc)
    cell("hide host keeps sending its own cursor", sh > s_host, f"sent rises from {s_host}", sh)
    cell("hide host still receives seat 1's cursor over the planet", snap.get("on") is True
         and snap.get("planet") is True and isinstance(age, int) and age < MAX_AGE_MS,
         f"on, planet, age under {MAX_AGE_MS} ms", [snap.get("on"), snap.get("planet"), age])
    cell("hide host still draws nothing for seat 1", drawn_none(m, None), "drawn none in a fresh frame",
         [m.get("drawn"), m.get("ageMs")])


def row_hotkey():
    own = STATE.get("back_own")
    if not cell("hotkey precondition: the back row found the client's point", own is not None, "a point", own):
        return
    try:
        key = (HOST.cmd({"cmd": "option_values", "ids": [KEY_OPT]}).get("values") or {}).get(KEY_OPT)
    except Exception as e:
        key = f"{type(e).__name__}: {e}"
    cell("hotkey host's key to show or hide other players' cursors is H", key == SYM_H, SYM_H, key)
    for n, want in enumerate((True, False, True), 1):
        top = (stack(HOST) or [""])[-1]
        if not cell(f"hotkey press {n} host precondition: its geoscape on top (no text field)", "GeoscapeState" in top,
                    "GeoscapeState", stack(HOST)):
            break
        r = HOST.cmd({"cmd": "inject_input", "kind": "key", "key": SYM_H, "mod": "none"})
        got, secs = wait_option(HOST, want)
        print(f"EVIDENCE hotkey press {n}: inject {r}; option after {secs}s {got}", flush=True)
        word = "on" if want else "off"
        cell(f"hotkey press {n} host's option reads {word}", got.get("value") is want, want, got.get("value"))
        if want:
            p, secs = watch_marks(HOST, 1, lambda m, v: point_at(own)(m, v) and fresh(m))
        else:
            p, secs = watch_marks(HOST, 1, drawn_none)
        m = seat_marks(p, 1)
        print(f"EVIDENCE hotkey press {n} host after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
        if want:
            cell(f"hotkey press {n} host draws seat 1's point again within {RECV_S} s",
                 point_at(own)(m, view_of(p)) and fresh(m), "drawn point at the client's spot, fresh",
                 [m.get("drawn"), m.get("at"), m.get("ageMs"), secs])
        else:
            cell(f"hotkey press {n} host draws nothing for seat 1 within {RECV_S} s", drawn_none(m, None),
                 "drawn none in a fresh frame", [m.get("drawn"), m.get("ageMs"), secs])
        kept = kept_option(HOST)
        cell(f"hotkey press {n} host's options file keeps {word}", kept == ("true" if want else "false"),
             f"{SHOW_OPT}: {'true' if want else 'false'}", kept)
    if show_option(HOST).get("value") is False:  # a row that ended early leaves the cursors shown for the later rows
        print(f"EVIDENCE hotkey host option back on: {show_option(HOST, True)}", flush=True)


def host_on_front(row):
    """The host's mouse on the front row's point again. Its own mapping there, or None."""
    pt, own0 = STATE.get("front_pt"), STATE.get("front_own") or {}
    if not cell(f"{row} precondition: the front row found the host's point", pt is not None, "a point", pt):
        return None
    there, tries = move(HOST, pt)
    own = (there or {}).get("own") or {}
    ok = own.get("planet") is True and close(own.get("lon"), own0.get("lon"), ANGLE_EPS) \
        and close(own.get("lat"), own0.get("lat"), ANGLE_EPS)
    if not cell(f"{row} host precondition: its mouse on the front point over the planet", ok,
                [own0.get("lon"), own0.get("lat")], {"own": own, "tries": tries}):
        return None
    return own


def row_popup():
    own = host_on_front("popup")
    if own is None:
        return
    r = session.click_widget_ready(CLIENT, "INTERCEPT")
    if not cell("popup client precondition: the interception window on top of its geoscape",
                bool(r.get("ok")) and wait_top(CLIENT, "InterceptState", 5.0), "InterceptState on top",
                f"click {r}, stack {stack(CLIENT)}"):
        CLIENT.cmd({"cmd": "close_screens"})
        return
    time.sleep(FRESH_MS / 1000.0)  # every frame from here on is drawn with the window on top
    p, secs = watch_marks(CLIENT, 0, lambda m, v: point_at(own)(m, v) and fresh(m))
    m = seat_marks(p, 0)
    print(f"EVIDENCE popup client stack {stack(CLIENT)} after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell(f"popup client still draws the host's point under the window, in a frame newer than {FRESH_MS} ms",
         m.get("drawn") == "point" and isinstance(m.get("ageMs"), int) and m.get("ageMs") < FRESH_MS
         and "InterceptState" in (stack(CLIENT) or [""])[-1], "drawn point, fresh, InterceptState on top",
         [m.get("drawn"), m.get("ageMs"), (stack(CLIENT) or [""])[-1]])
    r = CLIENT.cmd({"cmd": "close_screens"})
    cell("popup client precondition: back on the geoscape", wait_top(CLIENT, "GeoscapeState"), "GeoscapeState",
         f"reply {r}, stack {stack(CLIENT)}")


def row_pick():
    crafts = HOST.cmd({"cmd": "base_report", "base": shared_start.BASE_NAME}).get("crafts") or []
    sky = next((c.get("id") for c in crafts if c.get("type") == "STR_SKYRANGER"), None)
    r = HOST.cmd({"cmd": "open_select_destination", "craft_id": sky, "craft_type": "STR_SKYRANGER"}) \
        if sky is not None else {}
    if not cell("pick host precondition: the destination pick for its Skyranger on top",
                bool(r.get("ok")) and wait_top(HOST, "SelectDestinationState", 5.0), "SelectDestinationState",
                f"crafts {crafts}, reply {r}, stack {stack(HOST)}"):
        HOST.cmd({"cmd": "close_screens"})
        return
    if host_on_front("pick") is not None:
        p, secs = watch_marks(CLIENT, 0, lambda m, v: m.get("drawn") == "point" and m.get("screen") == "destination")
        m = seat_marks(p, 0)
        print(f"EVIDENCE pick client after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
        cell("pick client draws the host's point for its destination pick",
             m.get("drawn") == "point" and m.get("screen") == "destination", "drawn point, screen destination",
             [m.get("drawn"), m.get("screen")])
    r = HOST.cmd({"cmd": "close_screens"})
    if not cell("pick host precondition: back on the geoscape", wait_top(HOST, "GeoscapeState"), "GeoscapeState",
                f"reply {r}, stack {stack(HOST)}"):
        return
    r = HOST.cmd({"cmd": "open_graphs"})
    if not cell("pick host precondition: the Graphs on top", bool(r.get("ok")) and wait_top(HOST, "GraphsState"),
                "open_graphs ok and GraphsState on top", f"reply {r}, stack {stack(HOST)}"):
        return
    p, secs = watch_marks(CLIENT, 0, lambda m, v: m.get("drawn") == "none")
    m = seat_marks(p, 0)
    print(f"EVIDENCE pick client with the host on the Graphs after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
    cell(f"pick client draws nothing for the host within {RECV_S} s of the Graphs", m.get("drawn") == "none"
         and isinstance(m.get("ageMs"), int) and m.get("ageMs") < FRESH_MS, "drawn none in a fresh frame",
         [m.get("drawn"), m.get("ageMs"), secs])
    HOST.cmd({"cmd": "close_screens"})


def drawn_since(t0, kind):
    """pred for watch_marks: `kind` drawn in a frame after t0 (time.time()), the probe's round trip aside."""
    return lambda m, v: (m.get("drawn") == kind and isinstance(m.get("ageMs"), int)
                         and (time.time() - t0) * 1000.0 > m["ageMs"] + 5)


def inside(box, g, spare):
    """box [x0, y0, x1, y1] inside the rect g with at least `spare` px to each of its borders."""
    return (box[0] >= g.get("x", 0) + spare and box[2] <= g.get("x", 0) + g.get("w", 0) - spare
            and box[1] >= g.get("y", 0) + spare and box[3] <= g.get("y", 0) + g.get("h", 0) - spare)


def line_of(v, px, py):
    """The unit line from v's centre toward (px, py), straight up when that is the centre."""
    dx, dy = px - v["cenX"], py - v["cenY"]
    length = math.hypot(dx, dy)
    return (dx / length, dy / length) if length > 1e-9 else (0.0, -1.0)


def beside_fits(v, ux, uy):
    """The arrow beside the globe on the line (ux, uy), its tip TIP_GAP outside the globe's edge, wholly inside v's
    globe area."""
    tip = (v["cenX"] + (v["radius"] + TIP_GAP) * ux, v["cenY"] + (v["radius"] + TIP_GAP) * uy)
    return inside(arrow_box(tip, ux, uy), v.get("globe") or {}, 0)


def border_gap(v, tip, ux, uy):
    """The border of v's globe area that the line from the centre along (ux, uy) leaves through, and tip's distance
    from it. (border, px)"""
    g = v.get("globe") or {}
    cx, cy = v["cenX"], v["cenY"]
    tx = ((g["x"] + g["w"] - cx) / ux if ux > 0 else (g["x"] - cx) / ux) if abs(ux) > 1e-12 else math.inf
    ty = ((g["y"] + g["h"] - cy) / uy if uy > 0 else (g["y"] - cy) / uy) if abs(uy) > 1e-12 else math.inf
    if tx <= ty:
        return ("right", g["x"] + g["w"] - tip[0]) if ux > 0 else ("left", tip[0] - g["x"])
    return ("bottom", g["y"] + g["h"] - tip[1]) if uy > 0 else ("top", tip[1] - g["y"])


def view_for(lon, lat, r, dx, dy):
    """The view centre at which (lon, lat) projects to (dx, dy) from the projection centre at radius r (`project`,
    solved by Newton's method). (centre longitude, centre latitude)"""
    def off(cl, ct):
        return (r * math.cos(lat) * math.sin(lon - cl),
                r * (math.cos(ct) * math.sin(lat) - math.sin(ct) * math.cos(lat) * math.cos(lon - cl)))
    cl = lon - math.asin(max(-1.0, min(1.0, dx / (r * math.cos(lat)))))
    ct = lat - math.asin(max(-1.0, min(1.0, dy / r)))
    for _ in range(30):
        fx, fy = off(cl, ct)
        ex, ey = fx - dx, fy - dy
        if abs(ex) < 1e-7 and abs(ey) < 1e-7:
            break
        h = 1e-7
        (lx, ly), (tx, ty) = off(cl + h, ct), off(cl, ct + h)
        a, b, c, d = (lx - fx) / h, (tx - fx) / h, (ly - fy) / h, (ty - fy) / h
        det = a * d - b * c
        cl -= (ex * d - b * ey) / det
        ct -= (a * ey - ex * c) / det
    return cl, ct


def edge_cells(row, m, v, ux, uy, at_border=True):
    """The client's edge arrow for the host, on the line (ux, uy) from its globe's centre, and its name."""
    cell(f"{row} client draws the host's arrow at the edge of its globe area",
         m.get("drawn") == "edge" and m.get("screen") == "geoscape", "drawn edge, screen geoscape",
         [m.get("drawn"), m.get("screen")])
    if not v:
        cell(f"{row} client has a view", False, "a view", m)
        return
    g = v.get("globe") or {}
    cx, cy = v["cenX"], v["cenY"]
    tip = m.get("tip") if isinstance(m.get("tip"), list) and len(m.get("tip")) == 2 else [0.0, 0.0]
    base = m.get("base") if isinstance(m.get("base"), list) and len(m.get("base")) == 2 else [[0.0, 0.0], [0.0, 0.0]]
    pts = [tip] + base
    arrow = [min(q[0] for q in pts), min(q[1] for q in pts), max(q[0] for q in pts), max(q[1] for q in pts)]
    cell(f"{row} client arrow inside the globe area by at least {EDGE_SPARE} px", inside(arrow, g, EDGE_SPARE),
         f"inside {g} by {EDGE_SPARE} px", {"tip": tip, "base": base})
    if at_border:
        side, gap = border_gap(v, tip, ux, uy)
        cell(f"{row} client arrow's tip {EDGE_SPARE} to {EDGE_SPARE + 1} px from the border it points at",
             EDGE_SPARE - 1e-6 <= gap <= EDGE_SPARE + 1 + 1e-6, f"{EDGE_SPARE}..{EDGE_SPARE + 1} px",
             {"border": side, "gap": round(gap, 3), "tip": tip})
    mid = ((base[0][0] + base[1][0]) / 2.0, (base[0][1] + base[1][1]) / 2.0)
    d_tip, d_base = math.hypot(tip[0] - cx, tip[1] - cy), math.hypot(mid[0] - cx, mid[1] - cy)
    cell(f"{row} client arrow points out: its tip farther from the centre than its base", d_tip > d_base,
         "tip farther", {"tip": round(d_tip, 3), "base": round(d_base, 3)})
    want_dir = math.degrees(math.atan2(uy, ux))
    direction = m.get("direction") if isinstance(m.get("direction"), (int, float)) else 1e9
    tip_dir = math.degrees(math.atan2(tip[1] - cy, tip[0] - cx))
    cell(f"{row} client arrow on the line from the centre toward the point within {EDGE_DIR_EPS} degrees",
         angle_diff(direction, want_dir) <= EDGE_DIR_EPS and angle_diff(tip_dir, want_dir) <= EDGE_DIR_EPS,
         round(want_dir, 3), {"direction": direction, "tip bearing": round(tip_dir, 3)})
    cell(f"{row} client arrow filled in the host's shade 0, its base edge in shade 2",
         m.get("arrowColours") == shades(0, 0) and m.get("rimColours") == shades(0, 2),
         [shades(0, 0), shades(0, 2)], [m.get("arrowColours"), m.get("rimColours")])
    name = m.get("name") or {}
    size = name.get("size") if isinstance(name.get("size"), list) and len(name.get("size")) == 2 else [0, 0]
    at = name.get("at") if isinstance(name.get("at"), list) and len(name.get("at")) == 2 else None
    box = [at[0], at[1], at[0] + size[0], at[1] + size[1]] if at else None
    cols = name.get("colours") or []
    cell(f"{row} client name {NAMES[0]} in the host's shades", name.get("text") == NAMES[0] and bool(cols)
         and set(cols) <= set(SHADES[0]), [NAMES[0], f"a non-empty subset of {sorted(set(SHADES[0]))}"],
         [name.get("text"), cols])
    cell(f"{row} client name inside the globe area", bool(box) and size[0] > 0 and inside(box, g, 0),
         f"inside {g}", box)
    if box:
        d_name = math.hypot((box[0] + box[2]) / 2.0 - cx, (box[1] + box[3]) / 2.0 - cy)
        cell(f"{row} client name on the centre's side of the arrow's base", d_name < d_base,
             f"nearer the centre than {round(d_base, 3)}", round(d_name, 3))
    cell(f"{row} client name's box clear of the arrow's box", bool(box) and size[0] > 0
         and not boxes_overlap(box, arrow), "no overlap", {"name": box, "arrow": [round(c, 2) for c in arrow]})


def edge_ready(row):
    """Both machines on the geoscape, the host's mouse on the front point. The host's mapping there, or None."""
    if not cell(f"{row} precondition: both machines on the geoscape",
                wait_top(HOST, "GeoscapeState", 5.0) and wait_top(CLIENT, "GeoscapeState", 5.0), "GeoscapeState",
                [stack(HOST), stack(CLIENT)]):
        return None
    return host_on_front(row)


def row_edge_far():
    own = edge_ready("edge_far")
    if own is None:
        return
    r, v = set_view(CLIENT, own["lon"] + FAR_TURN, -own["lat"])
    if not cell("edge_far client precondition: the host's point on the far side of the client's globe",
                bool(v) and behind(v, own["lon"], own["lat"]), "pointBack true", {"globe_point": r, "view": v}):
        return
    for z in EDGE_ZOOMS:
        while True:
            zs = zoom_to(CLIENT, z)
            v = view_of(marks(CLIENT))
            ux, uy = line_of(v, *project(v, own["lon"], own["lat"])[1]) if v else (0.0, -1.0)
            if not v or not beside_fits(v, ux, uy) or z >= ZOOM_MAX:
                break
            print(f"CANDIDATE edge_far zoom {z} -> {z + 1}: the arrow beside the globe fits at zoom {z}", flush=True)
            z += 1
        row = f"edge_far zoom {z}"
        t0 = time.time()
        if not cell(f"{row} client precondition: zoom {z}, the arrow beside the globe not wholly inside its globe area",
                    bool(v) and v.get("zoom") == z and not beside_fits(v, ux, uy), f"zoom {z}, does not fit",
                    {"zooms": zs, "view": v}):
            continue
        p, secs = watch_marks(CLIENT, 0, drawn_since(t0, "edge"))
        m, v = seat_marks(p, 0), view_of(p)
        print(f"EVIDENCE {row} client after {secs}s: {json.dumps(p, sort_keys=True)}", flush=True)
        edge_cells(row, m, v, ux, uy)
        shot(CLIENT, f"edge-far-z{z}")


def row_edge_near(row, deg, at_border, shot_name=None):
    own = edge_ready(row)
    if own is None:
        return
    zs = zoom_to(CLIENT, ZOOM_MAX)
    v0 = view_of(marks(CLIENT))
    if not cell(f"{row} client precondition: zoom {ZOOM_MAX}", v0.get("zoom") == ZOOM_MAX, ZOOM_MAX, zs):
        return
    g = v0.get("globe") or {}
    away = NEAR_AWAY * g.get("w", 0)
    cl, ct = view_for(own["lon"], own["lat"], v0["radius"], away * math.cos(math.radians(deg)),
                      away * math.sin(math.radians(deg)))
    r, v = set_view(CLIENT, cl, ct)
    t0 = time.time()
    (sx, sy), (ex, ey) = project(v, own["lon"], own["lat"]) if v else ((0, 0), (0.0, 0.0))
    out = not (g.get("x", 0) <= sx < g.get("x", 0) + g.get("w", 0) and g.get("y", 0) <= sy < g.get("y", 0) + g.get("h", 0))
    if not cell(f"{row} client precondition: the host's point on its visible side, its spot outside the globe area",
                bool(v) and not behind(v, own["lon"], own["lat"]) and out, "visible side, outside",
                {"globe_point": r, "view": v, "spot": [sx, sy], "exact": [ex, ey]}):
        return
    ux, uy = line_of(v, ex, ey)
    p, secs = watch_marks(CLIENT, 0, drawn_since(t0, "edge"))
    m, v = seat_marks(p, 0), view_of(p)
    print(f"EVIDENCE {row} client after {secs}s (spot {[sx, sy]}, exact {[ex, ey]}): {json.dumps(p, sort_keys=True)}",
          flush=True)
    edge_cells(row, m, v, ux, uy, at_border)
    if shot_name:
        shot(CLIENT, shot_name)


def round_px(c):
    return math.floor(c + 0.5)


def off_spot(v, own):
    """The spot of an off-planet cursor in the globe area on view v, unmoved: v's globe area + own's fractions."""
    g = v.get("globe") or {}
    return g.get("x", 0) + own["fx"] * g.get("w", 0), g.get("y", 0) + own["fy"] * g.get("h", 0)


def arrow_inside(g, at, spare):
    """The off-planet arrow with its top-left pixel at `at` inside the rect g, `spare` px clear of each border."""
    return (at[0] >= g.get("x", 0) + spare and at[0] + ARROW_W - 1 <= g.get("x", 0) + g.get("w", 0) - 1 - spare
            and at[1] >= g.get("y", 0) + spare and at[1] + ARROW_H - 1 <= g.get("y", 0) + g.get("h", 0) - 1 - spare)


def pushed(v, spot):
    """The spot on view v moved out on the line from the centre to TIP_GAP outside the globe's edge.
    (inside the disc, the line, the moved tip, the whole arrow inside the globe area there)"""
    ux, uy = line_of(v, *spot)
    d = v["radius"] + TIP_GAP
    tip = (v["cenX"] + d * ux, v["cenY"] + d * uy)
    over = math.hypot(spot[0] - v["cenX"], spot[1] - v["cenY"]) < v["radius"]
    return over, (ux, uy), tip, arrow_inside(v.get("globe") or {}, (round_px(tip[0]), round_px(tip[1])), 0)


def client_off_at(row, z, kind="off"):
    """The client at zoom z, then what it draws for the host in a frame after that, waiting for `kind`. (marks for
    seat 0, view, zooms)"""
    zs = zoom_to(CLIENT, z)
    t0 = time.time()
    p, secs = watch_marks(CLIENT, 0, drawn_since(t0, kind))
    print(f"EVIDENCE {row} client after {secs}s (zooms {zs}): {json.dumps(p, sort_keys=True)}", flush=True)
    return seat_marks(p, 0), view_of(p), zs


def off_cells(row, m, at_ok):
    """The client's off-planet arrow for the host: kind, the host's shades 0-3, the name at the arrow + OFF_NAME."""
    cell(f"{row} client draws the host's off-planet arrow", m.get("drawn") == "off" and m.get("screen") == "geoscape",
         "drawn off, screen geoscape", [m.get("drawn"), m.get("screen")])
    cell(f"{row} client arrow in the host's shades 0-3", m.get("arrowColours") == shades(0, 0, 1, 2, 3),
         shades(0, 0, 1, 2, 3), m.get("arrowColours"))
    if at_ok:
        name_cells(row, CLIENT, 0, m, (m["at"][0] + OFF_NAME[0], m["at"][1] + OFF_NAME[1]))


def drawn_at(m):
    at = m.get("at")
    return at if isinstance(at, list) and len(at) == 2 and all(isinstance(c, (int, float)) for c in at) else None


def row_off_push():
    if not cell("off_push precondition: both machines on the geoscape",
                wait_top(HOST, "GeoscapeState", 5.0) and wait_top(CLIENT, "GeoscapeState", 5.0), "GeoscapeState",
                [stack(HOST), stack(CLIENT)]):
        return
    z0 = STATE.get("start_zoom")
    zs = zoom_to(HOST, z0)
    if not cell(f"off_push host precondition: its starting zoom {z0}", z0 is not None
                and view_of(marks(HOST)).get("zoom") == z0, z0, zs):
        return
    there = pick(HOST, "off_push", lambda p: from_rect(p, "globe", OFF_PUSH_AT))
    if there is None:
        return
    own = there.get("own") or {}
    if not cell("off_push host precondition: its own mapping is region globe off the planet",
                own.get("planet") is False and own.get("region") == "globe", "planet false, region globe", own):
        return

    row = "off_no_push"
    m, v, zs = client_off_at(row, z0)
    spot = off_spot(v, own) if v else (0.0, 0.0)
    if cell(f"{row} client precondition: at the host's zoom {z0}, the spot outside its globe's disc",
            bool(v) and v.get("zoom") == z0 and not pushed(v, spot)[0], f"zoom {z0}, outside",
            {"zooms": zs, "view": v, "spot": spot}):
        at = drawn_at(m)
        cell(f"{row} client arrow at its own globe area + the host's fractions within {POS_EPS} px",
             near(at, spot), [round(c, 3) for c in spot], at)
        off_cells(row, m, near(at, spot))

    row = "off_push_rim"
    m, v, zs = client_off_at(row, PUSH_RIM_ZOOM)
    spot = off_spot(v, own) if v else (0.0, 0.0)
    over, (ux, uy), tip, fits = pushed(v, spot) if v else (False, (0.0, -1.0), (0.0, 0.0), False)
    if cell(f"{row} client precondition: zoom {PUSH_RIM_ZOOM}, the spot inside its globe's disc, the arrow moved "
            f"{TIP_GAP} px past the globe's edge inside its globe area", bool(v) and v.get("zoom") == PUSH_RIM_ZOOM
            and over and fits, f"zoom {PUSH_RIM_ZOOM}, inside, fits",
            {"zooms": zs, "view": v, "spot": spot, "moved tip": tip}):
        at = drawn_at(m) or [0.0, 0.0]
        cx, cy = v["cenX"], v["cenY"]
        dist = math.hypot(at[0] - cx, at[1] - cy)
        cell(f"{row} client arrow's tip at the radius + {TIP_GAP} px from the centre within {POS_EPS} px",
             abs(dist - (v["radius"] + TIP_GAP)) <= POS_EPS, v["radius"] + TIP_GAP, [round(dist, 3), at])
        want_dir = math.degrees(math.atan2(uy, ux))
        tip_dir = math.degrees(math.atan2(at[1] - cy, at[0] - cx))
        cell(f"{row} client arrow's tip on the line from the centre through the spot within {EDGE_DIR_EPS} degrees",
             angle_diff(tip_dir, want_dir) <= EDGE_DIR_EPS, round(want_dir, 3),
             {"tip bearing": round(tip_dir, 3), "spot": [round(c, 3) for c in spot]})
        off_cells(row, m, drawn_at(m) is not None)
        shot(CLIENT, "off-push-rim")

    row = "off_push_edge"
    m, v, zs = client_off_at(row, ZOOM_MAX, "edge")
    spot = off_spot(v, own) if v else (0.0, 0.0)
    over, (ux, uy), tip, fits = pushed(v, spot) if v else (False, (0.0, -1.0), (0.0, 0.0), True)
    if cell(f"{row} client precondition: zoom {ZOOM_MAX}, the spot inside its globe's disc, the arrow moved "
            f"{TIP_GAP} px past the globe's edge not inside its globe area", bool(v) and v.get("zoom") == ZOOM_MAX
            and over and not fits, f"zoom {ZOOM_MAX}, inside, does not fit",
            {"zooms": zs, "view": v, "spot": spot, "moved tip": tip}):
        edge_cells(row, m, v, ux, uy)
        shot(CLIENT, "off-push-edge")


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
        if row_bad_type():
            row_held_key()
        if row_views():
            row_front()
            row_far()
            row_off()
            row_back()
            row_hide()
            row_hotkey()
            row_popup()
            row_pick()
            row_edge_far()
            row_edge_near("edge_near", NEAR_DEG, True, "edge-near")
            row_edge_near("edge_corner", CORNER_DEG, False)
            row_off_push()
    finally:
        shutdown_clients(HOST, CLIENT)
    print(f"cpu at end {cpu_text(cpu_load()['cpu'])} %; wall {round(time.time() - t0, 1)} s", flush=True)
    if FAILS:
        print(f"FAILED {len(FAILS)} cells: {FAILS}", flush=True)
        sys.exit(2)
    print("ALL GEOSCAPE CURSOR CELLS PASSED", flush=True)


if __name__ == "__main__":
    main()
