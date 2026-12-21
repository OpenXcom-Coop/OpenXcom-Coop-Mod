"""PvP campaign on the host's one world: what the alien player's own globe shows.

Two layouts, one after the other; both machines turn that game mode's one-world switch on before the campaign starts.
The host runs the world in both: every spawn, base flag, craft move and X-COM detection is made there, and the client
holds the host's world. A host change reaches the client with the world's next snapshot, so the client is polled up to
SYNC_S.
  host_xcom    the host plays X-COM and the client plays the aliens (game mode 2): the client draws the world as the
               alien player sees it, with no forcing; the host draws the same world as X-COM sees it (the control,
               "host:" lines);
  host_aliens  the host plays the aliens and the client plays X-COM (game mode 3): the host draws its own world as the
               alien player sees it, with no forcing; the client draws its copy as X-COM sees it (the control,
               "client:" lines). world_flags_kept compares the client's copy with the host's world (the alien
               machine is the world there), and xcom_base_found_reaches_alien reads the host's own globe. The
               client's copy holds an alien base only once X-COM has found it, so AB1 is not in it: the client's
               AB1 control passes when AB1 is not drawn there or not held at all (the line prints which and the
               alien base ids the client holds).

The rules on the alien player's globe:
  every UFO, every mission site and every alien base is drawn, found by X-COM or not;
  the alien machine's world keeps X-COM's own detection flags (drawing a UFO never marks it detected);
  an X-COM base is drawn once a UFO has found it (its retaliation-target flag, set on the host); its window offers
  Cancel only and lists no craft;
  an X-COM craft in flight is drawn while it is inside a UFO's radar range or an alien base's detection range; its
  window has no orders;
  the X-COM player's bases are the only bases on the alien machine, none a stand-in;
  when X-COM detects a UFO, both machines show that UFO's window with the same number, the alien player's with the
  hyper-wave details.

Cells (one line per assertion; "host:" / "client:" lines are the controls on the X-COM machine):
  ufo_every, world_flags_kept, alien_base_every, no_stand_in, xcom_base_found_reaches_alien, xcom_base_window,
  craft_range, craft_window, site_every, ufo_window_same_ufo.

Setup, all on the host (as test_pvp_campaign_alien_globe_rules.py). P is the antipode of the X-COM base XB. U1 (an
undetected UFO) at P, AB1 (an alien base X-COM has not found) and AB2 (a found one) 2,000 nm from P, U3 (a UFO X-COM
has detected, without hyper-wave details) inside XB's radar. Three X-COM craft are parked in flight: A inside U3's radar
range, C inside AB1's detection range and B where nothing sees it. mods/Coop_AlienBaseRadar_Test (both machines) gives
alien bases a 600 nm range and takes the starting craft's alien base sight away, so a parked craft never finds AB1.
X-COM detects every mission site at the next game hour, so site_every spawns S1 itself early in the hour. U4 (for
ufo_window_same_ufo) is spawned undetected 2,000 nm from P, away from every X-COM radar.

Run:  py -3 tools/coop_test/test_pvp_campaign_alien_player_globe.py
Exit 0 = pass; 1 = failure.
"""

import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
from harness import GameClient, make_user_dir
import geo
import pvp_fixture
import session
from test_pvp_campaign_alien_globe_rules import (BASE, CRAFT_C_NM, EVENT_PUSH_MIN, FAR_NM, MOD_DIR, RACE, SEED, SITE,
                                                 SITE_MARGIN_MIN, STEP_MAX, STEP_NM, SYM_PLUS, UFO, U3_NM, ZOOM_MIN,
                                                 dest)

LAYOUTS = {"host_xcom": {"key": "53244", "alien_player": "client", "gamemode": 2, "dirs": "pvp_alien_player_globe"},
           "host_aliens": {"key": "53347", "alien_player": "host", "gamemode": 3,
                           "dirs": "pvp_alien_player_globe_aliens"}}
STAND_IN = "AlienHQ"

OPEN_S = 5.0       # a window opening after a click
NOTHING_S = 1.5    # a click that must open nothing is watched this long
SYNC_S = 5.0       # a host change reaches the alien machine within this
FLAGS_READS, FLAGS_GAP_S = 5, 2.5  # world_flags_kept: 5 reads over 10 s
QUIET_S = 3.0      # ufo_window_same_ufo: no window for U4 before X-COM detects it
WINDOW_S = 10.0    # ufo_window_same_ufo: both windows within this after the detection
POLL_S = 0.05


def stack(gc):
    return [s.split("::")[-1] for s in session.states(gc)]


def top(gc):
    st = stack(gc)
    return st[-1] if st else ""


def wait(pred, timeout, interval=POLL_S):
    t0 = time.time()
    while True:
        v = pred()
        if v or time.time() - t0 >= timeout:
            return v
        time.sleep(interval)


class Stop(Exception):
    pass


class AlienPlayerGlobe:
    def __init__(self, layout):
        self.layout, self.cfg = layout, LAYOUTS[layout]
        self.host = GameClient("host", None, make_user_dir(self.cfg["dirs"] + "_host", mods=[MOD_DIR]))
        self.client = GameClient("client", None, make_user_dir(self.cfg["dirs"] + "_client", mods=[MOD_DIR]))
        # the alien player's machine and X-COM's (the control); the host runs the world in both layouts
        self.alien_host = self.cfg["alien_player"] == "host"
        self.alien, self.xcom = (self.host, self.client) if self.alien_host else (self.client, self.host)
        self.xl = self.xcom.name
        self.fails = []
        self.sc = {}        # machine name -> click affine
        self.obj = {}       # name -> spawn record
        self.crafts = {}    # "A" / "B" / "C" -> {"type", "id", "lon", "lat"}
        self.xb = None
        self.p = None
        self.r3 = None
        self.xcom_seat = None

    # ---- output ---------------------------------------------------------------------------

    def check(self, cell, label, cond, values=""):
        verdict = "PASS" if cond else "FAIL"
        line = f"{verdict} {self.layout} {cell}: {label}" + (f" ({values})" if values != "" else "")
        print(line, flush=True)
        if not cond:
            self.fails.append(line)

    def evidence(self, msg):
        print(f"EVIDENCE {self.layout} {msg}", flush=True)

    # ---- probes ---------------------------------------------------------------------------

    @staticmethod
    def gv(gc):
        return gc.ok({"cmd": "globe_view"})

    @staticmethod
    def ufo(g, uid):
        return next((u for u in g["ufos"] if u["uniqueId"] == uid), None)

    @staticmethod
    def site(g, sid):
        return next((s for s in g["sites"] if s["id"] == sid), None)

    @staticmethod
    def alien_base(g, aid):
        return next((a for a in g["alienBases"] if a["id"] == aid), None)

    @staticmethod
    def xbase(g):
        return next((b for b in g["xcomBases"] if b["name"] == BASE), None)

    def craft(self, g, key):
        c = self.crafts[key]
        return next((k for k in g["crafts"] if k["type"] == c["type"] and k["id"] == c["id"]), None)

    def alien_until(self, pred, timeout=SYNC_S):
        """Poll the alien machine's globe until pred(globe) holds; (globe, seconds) - the last globe on a miss."""
        return self.until(self.alien, pred, timeout)

    def until(self, gc, pred, timeout=SYNC_S):
        """Poll this machine's globe until pred(globe) holds; (globe, seconds, held) - the last globe on a miss. Only
        for a precondition (an object present, a craft at its point), never for an asserted value."""
        t0, g = time.time(), None
        while True:
            g = self.gv(gc)
            try:
                ok = pred(g)
            except (KeyError, TypeError):
                ok = False
            if ok or time.time() - t0 >= timeout:
                return g, round(time.time() - t0, 2), bool(ok)
            time.sleep(0.1)

    # ---- screens --------------------------------------------------------------------------

    def to_geo(self, gc, label):
        """Close whatever popup is on this machine's Geoscape (logged)."""
        for _ in range(12):
            t = top(gc)
            if t == "GeoscapeState":
                return True
            self.evidence(f"{label}: closing {t} on the {gc.name}")
            for caption in ("CANCEL", "OK"):
                if session.wait_widget_ready(gc, caption, timeout=0.5) is not None:
                    gc.cmd({"cmd": "click_widget", "match": caption})
                    break
            else:
                gc.cmd({"cmd": "dismiss_popup"})
            wait(lambda: top(gc) != t, 2.0)
        return top(gc) == "GeoscapeState"

    def close(self, gc, caption):
        session.click_widget_ready(gc, caption, timeout=OPEN_S)
        if not wait(lambda: top(gc) == "GeoscapeState", OPEN_S):
            self.to_geo(gc, f"after {caption}")

    def widget_point(self, gc, match):
        session.wait_widget_ready(gc, match, timeout=OPEN_S)
        r = gc.cmd({"cmd": "click_widget", "match": match})
        return {"base": [r.get("baseX"), r.get("baseY")], "win": [r.get("winX"), r.get("winY")], "ok": r.get("ok")}

    def scale(self, gc, first, second, between):
        """The window affine for injected globe clicks, from two button clicks on this machine."""
        a = self.widget_point(gc, first)
        between()
        b = self.widget_point(gc, second)
        if not wait(lambda: top(gc) == "GeoscapeState", OPEN_S):
            self.to_geo(gc, "after the scale clicks")
        out = [(a["win"][i] - b["win"][i]) / (a["base"][i] - b["base"][i]) if a["base"][i] != b["base"][i] else None
               for i in (0, 1)]
        if not (out[0] or out[1]):
            raise Stop(f"{gc.name}: no click affine from {first} {a} and {second} {b}")
        s = round(out[0] or out[1], 3)
        self.sc[gc.name] = (s, a["win"][0] - s * a["base"][0], s, a["win"][1] - s * a["base"][1])

    def aim(self, gc, lon, lat):
        """Centre this machine's globe on (lon, lat), zoom to ZOOM_MIN; the point's globe pixel."""
        gc.ok({"cmd": "globe_point", "centerLon": lon, "centerLat": lat})
        for _ in range(6):
            if (gc.ok({"cmd": "globe_point"}).get("zoom") or 0) >= ZOOM_MIN:
                break
            gc.cmd({"cmd": "inject_input", "kind": "key", "key": SYM_PLUS})
            time.sleep(0.6)
        g = gc.ok({"cmd": "globe_point", "lon": lon, "lat": lat})
        return g["x"], g["y"]

    def inject(self, gc, bx, by):
        s = self.sc[gc.name]
        gc.cmd({"cmd": "inject_input", "kind": "click", "x": int(round(s[0] * bx + s[1])), "y": int(round(s[2] * by + s[3]))})

    def click(self, gc, lon, lat):
        """A player's click on the marker at (lon, lat) on this machine: the window it opens ('' = none), the pixels."""
        x, y = self.aim(gc, lon, lat)
        tries = []
        for dx, dy in ((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1), (2, 2), (-2, -2)):
            self.inject(gc, x + dx, y + dy)
            opened = wait(lambda: top(gc) != "GeoscapeState", 1.0)
            tries.append((x + dx, y + dy))
            if opened:
                if top(gc) == "MultipleTargetsState":
                    self.evidence(f"{gc.name}: click at {tries[-1]} opened the target chooser: "
                                  f"{[w.get('text') for w in gc.ok({'cmd': 'list_widgets'}).get('widgets', []) if w.get('text')]}")
                return top(gc), tries
        return "", tries

    def click_nothing(self, gc, lon, lat):
        """A click on (lon, lat) that must open nothing: the stack it changed to within NOTHING_S, or None."""
        x, y = self.aim(gc, lon, lat)
        before = stack(gc)
        self.inject(gc, x, y)
        changed = wait(lambda: stack(gc) != before, NOTHING_S)
        if changed:
            after = stack(gc)
            self.to_geo(gc, "after a click that should open nothing")
            return after
        return None

    # ---- setup ----------------------------------------------------------------------------

    def bring_up(self):
        print(f"\n--- {self.layout}: " + ("the host plays the aliens on its one world; the host's globe is the alien "
                                         "player's" if self.alien_host else
                                         "the host plays X-COM on its one world; the client's globe is the alien "
                                         "player's") + " ---", flush=True)
        self.evidence(f"cpu at boot {harness.cpu_load()}")
        mode = self.cfg["gamemode"]
        for gc in (self.host, self.client):
            gc.spawn()
            gc.connect()
        for gc in (self.host, self.client):
            r = gc.ok({"cmd": "pvp_one_world", "gamemode": mode, "on": True})
            if r.get("oneWorldHostPlaysAliens" if self.alien_host else "oneWorldHostPlaysXcom") is not True:
                raise Stop(f"{gc.name}: one-world switch not on: {r}")
        gm = pvp_fixture.start_pvp_campaign(self.host, self.client, self.cfg["key"],
                                            alien_player=self.cfg["alien_player"])
        if gm != mode:
            raise Stop(f"game mode {gm}, expected {mode}")
        geo.slow_clock(self.host, self.client)
        for gc in (self.host, self.client):
            gc.ok({"cmd": "set_seed", "seed": SEED})
            for ev in gc.ok({"cmd": "geo_events"}).get("events", []):
                if not ev.get("over"):
                    gc.ok({"cmd": "set_event_countdown", "name": ev["name"], "minutes": EVENT_PUSH_MIN})
        sides = {gc.name: gc.ok({"cmd": "coop_sides"}) for gc in (self.host, self.client)}
        hs, cs = sides["host"], sides["client"]
        xs, als = sides[self.xcom.name], sides[self.alien.name]
        ag = self.gv(self.alien)
        self.evidence(f"sides host {{oneWorld {hs.get('oneWorld')}, playsAliens {hs.get('playsAliens')}}}, client "
                      f"{{oneWorld {cs.get('oneWorld')}, playsAliens {cs.get('playsAliens')}}}, {self.alien.name} globe "
                      f"alienView {ag.get('alienView')} forced {ag.get('forced')}, seats {als.get('seats')}")
        if not (xs.get("oneWorld") is True and xs.get("playsAliens") is False and als.get("oneWorld") is True
                and als.get("playsAliens") is True and ag.get("alienView") is True and ag.get("forced") is False):
            raise Stop(f"the {self.alien.name} is not the alien player on one world: host {hs}, client {cs}, "
                       f"{self.alien.name} globe alienView {ag.get('alienView')} forced {ag.get('forced')}")
        self.xcom_seat = next((s["name"] for s in als.get("seats") or [] if s.get("playsAliens") is False), None)
        for gc in (self.host, self.client):
            self.to_geo(gc, "after the bring-up")
        # X-COM's machine: INTERCEPT -> CANCEL; the alien machine: INTERCEPT and BASES, which open nothing there
        self.scale(self.xcom, "INTERCEPT", "CANCEL", lambda: wait(lambda: top(self.xcom) == "InterceptState", OPEN_S))
        self.scale(self.alien, "INTERCEPT", "BASES", lambda: self.to_geo(self.alien, "after INTERCEPT"))
        self.evidence(f"click affine {self.sc}")

    def place(self, key, start, nm, bearing, want):
        """Park craft `key` in flight `nm` from `start` along `bearing` (on the host); if its sighting is not `want`,
        move on in STEP_NM steps (at most STEP_MAX)."""
        c = self.crafts[key]
        got = None
        for step in range(STEP_MAX + 1):
            lon, lat = dest(start[0], start[1], nm + step * STEP_NM, bearing)
            self.host.ok({"cmd": "place_craft", "base": BASE, "craft_id": c["id"], "craft_type": c["type"],
                          "lon": lon, "lat": lat})
            got = self.craft(self.gv(self.host), key)
            if got and got["sighting"] == want:
                if step:
                    self.evidence(f"craft {key}: {nm} nm missed sighting {want}; moved to {nm + step * STEP_NM} nm")
                c["lon"], c["lat"] = lon, lat
                return got
        raise Stop(f"craft {key}: no point along bearing {bearing} from {start} gives sighting {want} ({got})")

    def at(self, rec, c):
        return rec is not None and abs(rec["lon"] - c["lon"]) < 1e-4 and abs(rec["lat"] - c["lat"]) < 1e-4

    def place_objects(self):
        g = self.gv(self.host)
        xb = self.xbase(g)
        if not xb:
            raise Stop(f"no {BASE} on the host: {[b['name'] for b in g['xcomBases']]}")
        self.xb = (xb["lon"], xb["lat"])
        if xb["retaliationTarget"]:
            self.host.ok({"cmd": "xcom_base_found", "base": BASE, "on": False})
            self.evidence(f"{BASE} started with its retaliation-target flag on; set off")
        p = (self.xb[0] + math.pi, -self.xb[1])
        self.p = p
        points = {"U1": p, "U3": dest(self.xb[0], self.xb[1], U3_NM, 90), "AB1": dest(p[0], p[1], FAR_NM, 0),
                  "AB2": dest(p[0], p[1], FAR_NM, 180)}
        for name, detected in (("U1", False), ("U3", True)):
            lon, lat = points[name]
            r = self.host.ok({"cmd": "spawn_ufo", **UFO, "detected": detected, "lon": lon, "lat": lat})
            self.obj[name] = {"uniqueId": r["unique_id"], "lon": lon, "lat": lat}
        for name in ("AB1", "AB2"):
            lon, lat = points[name]
            r = self.host.ok({"cmd": "spawn_alien_base", "race": RACE, "lon": lon, "lat": lat})
            self.obj[name] = {"id": r["alien_base_id"], "lon": lon, "lat": lat}
        self.host.ok({"cmd": "host_alien_base_found", "alien_base_id": self.obj["AB2"]["id"]})
        self.to_geo(self.host, "after the spawns")
        g = self.gv(self.host)
        u1, u3 = self.ufo(g, self.obj["U1"]["uniqueId"]), self.ufo(g, self.obj["U3"]["uniqueId"])
        ab1, ab2 = self.alien_base(g, self.obj["AB1"]["id"]), self.alien_base(g, self.obj["AB2"]["id"])
        pre = [("U1 undetected, no details, number 0", u1 and not u1["detected"] and not u1["hyperDetected"] and u1["id"] == 0,
                u1),
               ("U3 detected, no details", u3 and u3["detected"] and not u3["hyperDetected"], u3),
               ("AB1 not found, detection range 600", ab1 and not ab1["discovered"] and ab1["detectionRange"] == 600, ab1),
               ("AB2 found", ab2 and ab2["discovered"], ab2)]
        for label, ok, rec in pre:
            self.evidence(f"setup: {label}: {'met' if ok else 'NOT MET'} {rec}")
            if not ok:
                raise Stop(f"setup precondition not met: {label}: {rec}")
        out = [k for k in g["crafts"] if k["base"] == BASE]
        if len(out) < 3:
            raise Stop(f"{BASE} has {len(out)} craft, the rows need 3: {out}")
        for key, k in zip(("A", "C", "B"), out):
            self.crafts[key] = {"type": k["type"], "id": k["id"]}
        self.r3 = u3["radarRange"]
        u3p = (self.obj["U3"]["lon"], self.obj["U3"]["lat"])
        a = self.place("A", u3p, 0.5 * self.r3, 0, 1)
        c = self.place("C", (self.obj["AB1"]["lon"], self.obj["AB1"]["lat"]), CRAFT_C_NM, 90, 2)
        b = self.place("B", p, FAR_NM, 45, 0)
        self.evidence(f"setup: XB {self.xb}, P {p}; U3 radar range {self.r3} nm; craft A {self.crafts['A']} "
                      f"sighting {a['sighting']}, C {self.crafts['C']} sighting {c['sighting']}, B {self.crafts['B']} "
                      f"sighting {b['sighting']}")

        def replica_holds(ag):
            return (all(self.ufo(ag, self.obj[n]["uniqueId"]) for n in ("U1", "U3"))
                    and all(self.alien_base(ag, self.obj[n]["id"]) for n in (("AB2",) if self.alien_host else ("AB1", "AB2")))
                    and all(self.at(self.craft(ag, k), self.crafts[k]) for k in ("A", "B", "C")))
        ag, s, ok = self.until(self.client, replica_holds)
        self.evidence(f"setup: the client holds U1, U3, {'AB2' if self.alien_host else 'AB1, AB2'} and the three parked "
                      f"craft after {s} s: {ok}; its alien bases {[x['id'] for x in ag['alienBases']]}")
        if not ok:
            raise Stop(f"the client does not hold the placed objects within {SYNC_S} s: ufos "
                       f"{[u['uniqueId'] for u in ag['ufos']]}, alien bases {[a['id'] for a in ag['alienBases']]}, crafts "
                       f"{[(k['type'], k['id'], k['status'], k['lon'], k['lat']) for k in ag['crafts']]}")

    # ---- cells ----------------------------------------------------------------------------

    def ufo_every(self):
        cell = "ufo_every"
        a = self.gv(self.alien)
        h, _, _ = self.until(self.xcom, lambda g: self.ufo(g, self.obj["U1"]["uniqueId"]) is not None)
        au, hu = self.ufo(a, self.obj["U1"]["uniqueId"]), self.ufo(h, self.obj["U1"]["uniqueId"])
        self.check(cell, "alien machine: U1 (undetected) drawn", au is not None and au["drawn"] is True, au)
        self.check(cell, f"{self.xl}: U1 not drawn", hu is not None and hu["drawn"] is False, hu)

    def world_flags_kept(self):
        cell = "world_flags_kept"
        diffs, reads = [], 0
        for i in range(FLAGS_READS):
            if i:
                time.sleep(FLAGS_GAP_S)
            # the host's world against the client's copy (in host_aliens the alien machine is the world itself)
            h, a = self.gv(self.host), self.gv(self.client)
            reads += 1
            au = {u["uniqueId"]: (u["detected"], u["hyperDetected"]) for u in a["ufos"]}
            for u in h["ufos"]:
                got = au.get(u["uniqueId"], "missing")
                if got != (u["detected"], u["hyperDetected"]):
                    diffs.append({"read": i, "uniqueId": u["uniqueId"], "host": (u["detected"], u["hyperDetected"]),
                                  "alien": got})
        who = "client (X-COM)" if self.alien_host else "alien machine"
        self.check(cell, f"{who}: every UFO's detected / hyper-wave flags equal the host's ({reads} reads over "
                   f"{(FLAGS_READS - 1) * FLAGS_GAP_S:.0f} s)", not diffs and len(h["ufos"]) > 0,
                   diffs[:6] if diffs else f"{len(h['ufos'])} UFOs {sorted(u['uniqueId'] for u in h['ufos'])}")

    def alien_base_every(self):
        cell = "alien_base_every"
        a = self.gv(self.alien)
        h = self.gv(self.xcom)
        aa, ha = self.alien_base(a, self.obj["AB1"]["id"]), self.alien_base(h, self.obj["AB1"]["id"])
        self.check(cell, "alien machine: AB1 (not found by X-COM) present and drawn", aa is not None and aa["drawn"] is True,
                   aa)
        if self.alien_host:
            self.check(cell, f"{self.xl}: AB1 not drawn (not held, or held and not drawn)",
                       ha is None or ha["drawn"] is False,
                       f"{ha or 'not held'}; client alien bases {[x['id'] for x in h['alienBases']]}")
            return
        self.check(cell, f"{self.xl}: AB1 not drawn", ha is not None and ha["drawn"] is False, ha)

    def no_stand_in(self):
        cell = "no_stand_in"
        a = self.gv(self.alien)
        bases = [{k: b[k] for k in ("name", "owner", "lon", "lat", "retaliationTarget", "drawn")} for b in a["xcomBases"]]
        bad = [b for b in bases if b["owner"] != self.xcom_seat or b["name"] == STAND_IN
               or (abs(b["lon"]) < 1e-9 and abs(b["lat"]) < 1e-9)]
        self.check(cell, f"alien machine: only bases owned by the X-COM player {self.xcom_seat!r}, none named {STAND_IN}, "
                   f"none at 0/0", bool(bases) and not bad, f"bases {bases}" + (f", wrong {bad}" if bad else ""))
        drawn = [b["name"] for b in bases if b["drawn"]]
        self.check(cell, "alien machine: with no base found by a UFO none is drawn",
                   not drawn and not any(b["retaliationTarget"] for b in bases), f"drawn {drawn}, bases {bases}")

    def set_found(self, on):
        self.host.ok({"cmd": "xcom_base_found", "base": BASE, "on": on})

    def xcom_base_found_reaches_alien(self):
        cell = "xcom_base_found_reaches_alien"
        for on in (True, False):
            self.set_found(on)
            g, s, ok = self.alien_until(lambda ag: self.xbase(ag)["drawn"] is on)
            xb = self.xbase(g)
            self.check(cell, f"host flag {'on' if on else 'off'}: alien machine draws XB {on} within {SYNC_S:.0f} s",
                       ok, f"after {s} s: {xb}")

    def xcom_base_window(self):
        cell = "xcom_base_window"
        self.set_found(True)
        g, s, ok = self.alien_until(lambda ag: self.xbase(ag)["drawn"] is True)
        self.evidence(f"XB drawn on the alien machine {s} s after the host flag: {ok}")
        wins = {}
        for gc in (self.alien, self.xcom):
            opened, tries = self.click(gc, *self.xb)
            wins[gc.name] = self.gv(gc)["window"] if opened == "InterceptState" else \
                {"state": opened or "nothing", "tries": tries}
            if opened == "InterceptState":
                self.close(gc, "CANCEL")
            elif opened:
                self.to_geo(gc, "after the click on XB")
        a, h = wins[self.alien.name], wins[self.xcom.name]
        self.check(cell, "alien machine: XB's window offers Cancel only and lists no craft",
                   a.get("state") == "intercept" and a.get("gotoBase") is False and a.get("crafts") == 0, a)
        self.check(cell, f"{self.xl}: XB's window offers Go to Base and lists its craft",
                   h.get("state") == "intercept" and h.get("gotoBase") is True and (h.get("crafts") or 0) >= 1, h)

    def craft_range(self):
        cell = "craft_range"
        g = self.gv(self.alien)
        a, b, c = self.craft(g, "A"), self.craft(g, "B"), self.craft(g, "C")
        u3 = (self.obj["U3"]["lon"], self.obj["U3"]["lat"])
        lon, lat = dest(u3[0], u3[1], 1.5 * self.r3, 0)
        self.host.ok({"cmd": "place_craft", "base": BASE, "craft_id": self.crafts["A"]["id"],
                      "craft_type": self.crafts["A"]["type"], "lon": lon, "lat": lat})
        g2, s, arrived = self.alien_until(lambda ag: self.at(self.craft(ag, "A"), {"lon": lon, "lat": lat}))
        moved = self.craft(g2, "A")
        self.place("A", u3, 0.5 * self.r3, 0, 1)
        g3, s3, back = self.alien_until(lambda ag: self.at(self.craft(ag, "A"), self.crafts["A"])
                                        and self.craft(ag, "A")["drawn"] is True)
        self.evidence(f"craft A moved out: on the alien machine after {s} s ({arrived}); back in range after {s3} s ({back})")
        self.check(cell, "alien machine: A (inside U3's radar range) drawn", a["drawn"] is True, a)
        self.check(cell, "alien machine: C (inside AB1's detection range) drawn", c["drawn"] is True, c)
        self.check(cell, "alien machine: B (seen by nothing) not drawn", b["drawn"] is False, b)
        self.check(cell, "alien machine: A moved to 1.5 x U3's radar range: not drawn, no sighting",
                   arrived and moved["drawn"] is False and moved["sighting"] == 0, moved)

    def craft_window(self):
        cell = "craft_window"
        wins, b_changed = {}, None
        _, s, held = self.until(self.client, lambda g: self.at(self.craft(g, "A"), self.crafts["A"]))
        self.evidence(f"craft A at its point on the client after {s} s: {held}")
        for gc in (self.alien, self.xcom):
            opened, tries = self.click(gc, self.crafts["A"]["lon"], self.crafts["A"]["lat"])
            if opened == "GeoscapeCraftState":
                wins[gc.name] = gc.ok({"cmd": "geoscape_craft_menu_state"})
                self.close(gc, "CANCEL")
            else:
                wins[gc.name] = {"opened": opened or "nothing", "tries": tries}
                if opened:
                    self.to_geo(gc, "after the click on A")
            if gc is self.alien:
                b_changed = self.click_nothing(gc, self.crafts["B"]["lon"], self.crafts["B"]["lat"])
        a, h = wins[self.alien.name], wins[self.xcom.name]
        self.check(cell, "alien machine: A's window has no orders", a.get("controlButtonsVisible") is False, a)
        self.check(cell, "alien machine: a click on B's point opens nothing", b_changed is None,
                   f"stack became {b_changed}" if b_changed else f"stack unchanged {NOTHING_S}s")
        self.check(cell, f"{self.xl}: A's window has its orders", h.get("controlButtonsVisible") is True, h)

    def site_every(self):
        cell = "site_every"
        t_end = time.time() + 120
        while True:
            minute = geo.game_minutes(self.host)
            if minute is not None and 60 - minute % 60 >= SITE_MARGIN_MIN:
                break
            if time.time() > t_end:
                raise Stop(f"the game clock did not reach a fresh hour (minute {minute})")
            time.sleep(0.5)
        self.to_geo(self.host, "before the site spawn")
        lon, lat = dest(self.p[0], self.p[1], FAR_NM, 270)
        r = self.host.ok({"cmd": "spawn_mission_site", **SITE, "lon": lon, "lat": lat})
        sid = r["site_id"]
        a, s, ok = self.alien_until(lambda ag: self.site(ag, sid) is not None)
        h, _, _ = self.until(self.xcom, lambda g: self.site(g, sid) is not None)
        later = geo.game_minutes(self.host)
        asite, hsite = self.site(a, sid), self.site(h, sid)
        self.evidence(f"S1 spawned at game minute {minute % 60}; on the alien machine after {s} s; read at minute "
                      f"{None if later is None else later % 60}")
        self.check(cell, "alien machine: S1 (undetected) present and drawn",
                   asite is not None and asite["drawn"] is True and asite["detected"] is False, asite)
        self.check(cell, f"{self.xl}: S1 not drawn, still undetected (read in the hour it was spawned in)",
                   hsite is not None and hsite["drawn"] is False and hsite["detected"] is False
                   and later is not None and later // 60 == minute // 60, f"{hsite}, minute {minute} -> {later}")

    def ufo_window_same_ufo(self):
        cell = "ufo_window_same_ufo"
        lon, lat = dest(self.p[0], self.p[1], FAR_NM, 135)
        r = self.host.ok({"cmd": "spawn_ufo", **UFO, "detected": False, "lon": lon, "lat": lat})
        uid = r["unique_id"]
        self.to_geo(self.host, "after the U4 spawn")
        ag, s, held = self.alien_until(lambda g: self.ufo(g, uid) is not None)
        self.evidence(f"U4 {uid} on the alien machine after {s} s: {held}")

        def u4_window(gc):
            w = self.gv(gc)["window"]
            return w if w.get("state") == "ufo" and w.get("ufoUniqueId") == uid else None
        early = wait(lambda: u4_window(self.alien), QUIET_S)
        self.check(cell, f"alien machine: no window for U4 in {QUIET_S:.0f} s before X-COM detects it", not early,
                   early or "none")
        self.host.ok({"cmd": "xcom_detect_ufo", "unique_id": uid})
        t0 = time.time()
        wh = wait(lambda: u4_window(self.xcom), WINDOW_S)
        wa = wait(lambda: u4_window(self.alien), max(0.1, WINDOW_S - (time.time() - t0)))
        hu = self.ufo(self.gv(self.host), uid)
        self.evidence(f"U4 windows {round(time.time() - t0, 2)} s after the detection: {self.xl} {wh}, alien {wa}; host "
                      f"U4 {hu}")
        self.check(cell, "both machines show U4's window with the same nonzero number",
                   bool(wh) and bool(wa) and (wh.get("ufoId") or 0) > 0 and wa.get("ufoId") == wh.get("ufoId"),
                   f"{self.xl} {wh}, alien {wa}")
        self.check(cell, "alien machine: U4's window shows the hyper-wave details", bool(wa) and wa.get("hyperwave") is True,
                   wa)
        self.check(cell, f"{self.xl}: U4's window shows X-COM's own decode (the host's hyper-wave flag)",
                   bool(wh) and hu is not None and wh.get("hyperwave") == hu["hyperDetected"], f"window {wh}, U4 {hu}")
        for gc in (self.alien, self.xcom):
            self.to_geo(gc, "after U4's window")

    def run(self):
        self.bring_up()
        self.place_objects()
        for row in (self.ufo_every, self.world_flags_kept, self.alien_base_every, self.no_stand_in,
                    self.xcom_base_found_reaches_alien, self.xcom_base_window, self.craft_range, self.craft_window,
                    self.site_every, self.ufo_window_same_ufo):
            for gc in (self.host, self.client):
                self.to_geo(gc, f"before {row.__name__}")
            try:
                row()
            except (KeyError, TypeError) as e:
                self.check(row.__name__, "row ran", False, repr(e))
                for gc in (self.host, self.client):
                    self.to_geo(gc, f"after {row.__name__}")


def main():
    t0 = time.time()
    fails = []
    for layout in LAYOUTS:
        run = AlienPlayerGlobe(layout)
        try:
            run.run()
        except Exception as e:  # noqa: BLE001 - reported as the run's failure
            print(f"[ERROR] {layout}: {e!r}", flush=True)
            run.fails.append(f"{layout}: {e!r}")
            for gc in (run.host, run.client):
                try:
                    print(f"CAPTURE {gc.name}: stack {stack(gc)}, coop_sides {gc.cmd({'cmd': 'coop_sides'})}", flush=True)
                except Exception:  # noqa: BLE001 - the process may be gone
                    pass
        finally:
            try:
                harness.shutdown_clients(run.host, run.client)
            except RuntimeError as e:
                run.fails.append(f"{layout}: {e}")
        fails += run.fails
    print(f"\n==== PvP campaign alien player's globe summary ({time.time() - t0:.1f}s) ====")
    if fails:
        for f in fails:
            print(f"  {f}")
        sys.exit(1)
    print("  on the host's one world, in both layouts, the alien player's globe shows every UFO, site and alien base, "
          "X-COM bases and craft once seen, no stand-in, and X-COM's detection window for the same UFO")
    sys.exit(0)


if __name__ == "__main__":
    main()
