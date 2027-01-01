"""PvP campaign where the host plays the aliens (game mode 3): the host's Geoscape on the host's one world.

The X-COM client is a replica of the host's world and acts only through its own screens, whose commands the host
applies. The host shows only its own windows (UFO and mission sightings, the monthly report, saves, the ending, the
battle starts, an X-COM base its forces destroyed); X-COM's notices go to the X-COM client. The host's own player commands to the X-COM base are refused,
its simulation results pass. The host's UFO detection is the world's own (no UFO outside X-COM's radar is marked
detected). The X-COM client's craft loadout templates are saved into the host world's template slots.

One campaign (lobby key 53331, user dirs pvpha_geo_host / pvpha_geo_client): pvp_fixture.start_pvp_campaign(
alien_player="host"), then the clock at its slowest step, set_seed 241 on both machines and every pending Geoscape event
of the host's world pushed 90 days out. A bring-up miss prints one CAPTURE line and FAILs every cell "blocked: boot".

Rows and cells, in order (machine):
  xcom_actions   each action through the client's own screens, one cell each: buy (5 x STR_ELECTRO_FLARE), sell (one
                 starting item), research (the first available topic, 1 scientist), manufacture (STR_LASER_PISTOL, its
                 research given to both machines first), facility (STR_GENERAL_STORES at the first free connected cell),
                 new_base (the wallet set to 50,000,000 on both machines, SecondBase built at LAND+0.05), transfer (one
                 soldier with no craft XcomBase -> SecondBase, which gets finished living quarters first), soldier (a
                 rename), craft_launch (the Skyranger to a point), craft_redirect (to a second point), craft_return
                 (heading home or back). Each: the host's world holds the result AND the client shows the same AND the
                 world checksums are equal within CHECKSUM_S.
  sim_results    sim_pass: across one game-day boundary at speed index 4 the host's okCount rises and its lastFail is not
                 the refusal; the client's date follows the host's (if okCount does not count the host's own results,
                 the client date alone, logged).
  alien_refused  each X-COM command of the alien world test, submitted on the host at XcomBase: the host refuses it
                 (failCount +1 within FAIL_S, lastFail "alien player command refused"), its world (checksum, base rows)
                 and the client's are unchanged. One cell per command. The landing reply is a simulation result, so
                 the host's base-owner check refuses it instead: its lastFail is "foreign base command rejected".
  templates      the client saves the Skyranger's loadout into slot 0 as XcomLoadout. template_host (the host world's
                 craft slot 0 within TEMPLATE_S), template_no_refusal (no 556 window on the client, host lastFail
                 unchanged), template_client (the client's slot 0 still XcomLoadout after 3 s).
  notices        a research topic completes and a purchase arrives: xcom_notices (client pushed ResearchCompleteState
                 and ItemsArrivingState), research_in_world (host: the topic researched), alien_quiet (host pushed none
                 of the X-COM notices since the row mark).
  base_lost      the client builds EmptyBase (no soldiers, vehicles or defences); the host sends a base assault at it.
                 lost_world (EmptyBase gone from both worlds), lost_host_told (since the attack the host pushed exactly
                 one ErrorMessageState, showing the destroyed-base message, and no BaseDestroyedState; counted 1 s
                 after its OK, both clocks running again), lost_client (client pushed ErrorMessageState showing the
                 destroyed-base message, the window the replica's base-destroyed relay opens), lost_client_alerted (the
                 client's windows since the attack: "EmptyBase under attack!" first, the destroyed-base message after
                 its OK, then nothing left over its globe; the host pushed no such alert).
  ufo_window     a UFO inside X-COM's radar: both machines show its UFO window, INTERCEPT hidden on the host and shown
                 on the client.
  ufo_outside_radar  a UFO outside every X-COM radar, 10 s at speed index 1: hidden_host (host never lists it
                 detected), hidden_client (the client never lists it detected), no_window (no UFO window for it).
  dogfight       the client sends an Interceptor at a UFO beside XcomBase: fight_on_host (host holds the fight, not
                 shown), window_on_client (shown on the client), alien_on_globe (the host's top stays GeoscapeState).
  clock          speed index 1: while the client is in its base screen the host's clock stands still; back on the
                 globe it runs.
  save_layout    the host's save: saveSchema 4, coop_gamemode 3, no_bases false, no coopClientSaves, no
                 coopPvpBorrowed, no AlienHQ, every base owned by ClientPlayer, every soldier owned by player 1.
                 template_saved: its craft loadout slot 0 is XcomLoadout.

Screens pushed are read from the "[coop-ui] push" lines of each instance's openxcom.log after a mark taken at the row
start. One PASS / FAIL line per cell, one EVIDENCE line per row; every row runs after a failure, and a cell whose
precondition was not reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_geoscape.py
"""

import glob
import json
import math
import os
import sys
import time

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load, LAND_LON, LAND_LAT  # noqa: E402
import harness  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

KEY = "53331"
HOST, CLIENT, BASE, ALIEN_HQ = "HostPlayer", "ClientPlayer", "XcomBase", "AlienHQ"
SECOND, EMPTY = "SecondBase", "EmptyBase"
LOST_TEXT = "The aliens have destroyed the undefended base " + EMPTY  # STR_THE_ALIENS_HAVE_DESTROYED_THE_UNDEFENDED_BASE
ALERT_TEXT = EMPTY + " under attack!"  # STR_BASE_UNDER_ATTACK
SEED = 241
EVENT_PUSH_MIN = 60 * 24 * 90
REFUSED = "alien player command refused"
FOREIGN_BASE = "foreign base command rejected"
COMMAND_FAILED = 556
ITEM = "STR_ELECTRO_FLARE"
SELL_PREFER = ("STR_PISTOL", "STR_RIFLE", "STR_GRENADE")
MANUFACTURE = "STR_LASER_PISTOL"
FACILITY = "STR_GENERAL_STORES"
SKYRANGER, INTERCEPTOR = "STR_SKYRANGER", "STR_INTERCEPTOR"
QUARTERS = "STR_LIVING_QUARTERS"
LOADOUT = "XcomLoadout"
RENAME = "Renamed Soldier"
FUNDS = 50000000
POINT1, POINT2 = (LAND_LON + 0.3, LAND_LAT + 0.1), (LAND_LON - 0.3, LAND_LAT + 0.1)
CMDS = ["buy", "sell", "transfer", "fac_build", "res_start", "man_start", "craft_pilots", "land_reply", "base_rename"]
UFO = dict(type="STR_SMALL_SCOUT", mission="STR_ALIEN_RESEARCH", region="STR_NORTH_AMERICA", race="STR_SECTOID",
           trajectory="P0", state="flying", speed=1, detected=False)
RADAR_UFO = "STR_BATTLESHIP"   # inside the starting small radar: the largest UFO, the likeliest to be seen
UFO_LON_OFF = 0.6              # 1796 nmi from the starting base: past its small radar's 1695 (0.5 is 1499,
                               # inside it, and seen at 7 % per half hour)
GRID = 6
XCOM_NOTICES = ("ResearchCompleteState", "NewPossibleResearchState", "NewPossibleManufactureState",
                "NewPossiblePurchaseState", "NewPossibleCraftState", "NewPossibleFacilityState",
                "ResearchRequiredState", "ProductionCompleteState", "ItemsArrivingState", "LowFuelState",
                "CraftPatrolState", "UfoLostState", "CraftErrorState", "GeoscapeEventState", "GeoscapeCraftState",
                "DogfightErrorState")
ACTION_S, CHECKSUM_S, DAY_S, FAIL_S, TEMPLATE_S, NOTICE_S, LOST_S = 10, 10, 30, 5, 10, 60, 120
RADAR_S, OUTSIDE_S, FIGHT_S, CLOCK_S, SAVE_S = 60, 10, 60, 8, 15
TOLD_S = 10  # bound for the host's lost-base window and for each of the client's two windows to come up

RESULTS = []


# ---------------------------------------------------------------- reads (never raise)
def safe(fn, default=None):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return default if default is not None else {"error": f"{type(e).__name__}: {str(e)[:200]}"}


def q(gc, cmd, **kw):
    return safe(lambda: gc.cmd(dict({"cmd": cmd}, **kw)))


def stack(gc):
    return safe(lambda: session.states_stripped(gc), [])


def top(gc):
    s = stack(gc)
    return s[-1] if s else ""


def geo_state(gc):
    return q(gc, "geo_state")


def checksum(gc):
    return {k: v for k, v in q(gc, "shared_checksum").items() if k.startswith("chk")}


def diff(a, b):
    return {k: (a.get(k), b.get(k)) for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}


def wait(pred, timeout, interval=0.2):
    """(value, seconds): poll pred until it returns a truthy value or timeout; pred errors count as not yet."""
    t0 = time.time()
    while True:
        v = safe(pred, False)
        if v and not (isinstance(v, dict) and "error" in v and len(v) == 1):
            return v, round(time.time() - t0, 2)
        if time.time() - t0 >= timeout:
            return None, round(time.time() - t0, 2)
        time.sleep(interval)


def mark(gc):
    return geo._log_cursor(gc)


def pushes(gc, cur):
    events, _ = geo._read_coop_ui(gc, cur)
    return [t for op, t, _ in events if op == "push"]


def wrap_lon(lon):
    return lon % (2 * math.pi)


def free_cell(base):
    """First free grid cell (row by row) that shares an edge with a finished facility."""
    used, finished = set(), set()
    for f in base.get("facilities") or []:
        for dx in range(f["sizeX"]):
            for dy in range(f["sizeY"]):
                used.add((f["x"] + dx, f["y"] + dy))
                if f["buildTime"] == 0:
                    finished.add((f["x"] + dx, f["y"] + dy))
    for y in range(GRID):
        for x in range(GRID):
            if (x, y) not in used and any(n in finished for n in ((x - 1, y), (x + 1, y), (x, y - 1), (x, y + 1))):
                return x, y
    return None


def window(gc):
    """The top window: its state, shown and hidden buttons, and texts."""
    r = q(gc, "list_widgets")
    shown, hidden, texts = [], [], []
    for w in r.get("widgets") or []:
        text = w.get("text")
        if not text:
            continue
        if str(w.get("type", "")).endswith("::TextButton"):
            (shown if w.get("visible") is True else hidden).append(text)
        elif w.get("visible") is True:
            texts.append(text)
    return {"state": str(r.get("state", "")).split("::")[-1], "shown": shown, "hidden": hidden, "texts": texts}


def shows(win, caption):
    return any(caption in str(b).upper() for b in win["shown"])


# ---------------------------------------------------------------- the campaign
class Campaign:
    def __init__(self):
        self.host = GameClient("host", None, make_user_dir("pvpha_geo_host"))
        self.client = GameClient("client", None, make_user_dir("pvpha_geo_client"))
        self.base_id = None      # the X-COM base's coop id (a command that got through may have renamed it)
        self.topic = None        # the research topic the client started
        self.boot_error = None

    def both(self):
        return (self.host, self.client)

    def xbase(self, gc):
        for b in geo_state(gc).get("bases") or []:
            if (b.get("coopBaseId") == self.base_id) if self.base_id is not None else (b.get("name") == BASE):
                return b
        return None

    def xname(self, gc):
        return (self.xbase(gc) or {}).get("name", BASE)

    def base_named(self, gc, name):
        return next((b for b in geo_state(gc).get("bases") or [] if b.get("name") == name), None)

    def craft(self, gc, ctype):
        return next((c for c in (self.xbase(gc) or {}).get("crafts") or [] if c.get("type") == ctype), None)

    def soldiers(self, gc, name=None):
        name = name or self.xname(gc)
        r = q(gc, "get_soldiers")
        b = next((x for x in r.get("bases") or [] if x.get("name") == name), None)
        return (b or {}).get("soldiers") or []

    def same_checksum(self, bound=CHECKSUM_S):
        ok, s = wait(lambda: checksum(self.host) == checksum(self.client) and checksum(self.host) != {}, bound, 0.25)
        return ok, s

    def to_geoscape(self, gc, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            t = top(gc)
            if t == "GeoscapeState":
                return True
            if t == "BasescapeState":
                q(gc, "leave_base")
            elif t == "CoopState":
                if q(gc, "coop_dialog_info").get("code") == COMMAND_FAILED:
                    q(gc, "coop_dialog_back")
            elif t not in ("SaveGameState",):
                q(gc, "dismiss_popup")
            time.sleep(0.2)
        return top(gc) == "GeoscapeState"

    def speed(self, idx):
        for gc in self.both():
            if top(gc) == "GeoscapeState":
                q(gc, "geo_set_speed", idx=idx)

    def boot(self):
        for gc in self.both():
            gc.spawn()
            gc.connect()
        PF.start_pvp_campaign(self.host, self.client, KEY, alien_player="host")
        geo.slow_clock(*self.both())
        for gc in self.both():
            gc.ok({"cmd": "set_seed", "seed": SEED})
        pinned = []
        for ev in self.host.ok({"cmd": "geo_events"}).get("events", []):
            if not ev.get("over"):
                self.host.ok({"cmd": "set_event_countdown", "name": ev["name"], "minutes": EVENT_PUSH_MIN})
                pinned.append(ev["name"])
        b = self.xbase(self.host)
        self.base_id = (b or {}).get("coopBaseId")
        print(f"EVIDENCE boot: {json.dumps({'cpu': safe(cpu_load), 'pinned': pinned, 'baseId': self.base_id})}",
              flush=True)


class Row:
    def __init__(self, name, cells):
        self.name, self.cells, self.done, self.ev = name, list(cells), [], {"cpu": safe(cpu_load)}

    def cell(self, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {self.name}.{name}: {detail}", flush=True)
        RESULTS.append((f"{self.name}.{name}", bool(ok)))
        self.done.append(name)

    def check(self, name, bad, good):
        self.cell(name, not bad, "; ".join(bad) if bad else good)

    def block(self, names, why):
        for n in names:
            if n not in self.done:
                self.cell(n, False, f"blocked: {why}")

    def finish(self, err=None):
        self.block(self.cells, err or "not reached")
        print(f"EVIDENCE {self.name}: {json.dumps(self.ev, sort_keys=True, default=str)[:6000]}", flush=True)


# ---------------------------------------------------------------- rows
def row_xcom_actions(c, row):
    h, k = c.host, c.client

    def raw(gc):
        """What a failed read saw: the X-COM base's crafts, the waypoints and the row's soldiers."""
        b = c.xbase(gc) or {}
        return json.dumps({"crafts": [{x: cr.get(x) for x in ("id", "type", "status", "destKind", "destId")}
                                      for cr in b.get("crafts") or []],
                           "waypoints": geo_state(gc).get("waypoints"), "bases": [x.get("name") for x in
                                                                              geo_state(gc).get("bases") or []]},
                          default=str)[:600]

    def action(name, send, read, before=None):
        """send() on the client; read(gc) -> the result's value on one machine (truthy when it holds)."""
        r = safe(send)
        hv, hs = wait(lambda: read(h), ACTION_S, 0.25)
        cv, cs = wait(lambda: read(k), ACTION_S, 0.25)
        same, ss = c.same_checksum()
        bad = [] if isinstance(r, dict) and r.get("ok") else [f"client command {r}"]
        bad += [] if hv else [f"the host's world does not hold it after {ACTION_S} s ({raw(h)})"]
        bad += [] if cv else [f"the client does not show it after {ACTION_S} s ({raw(k)})"]
        if not same:
            bad.append(f"world checksums differ after {CHECKSUM_S} s: {diff(checksum(h), checksum(k))}")
        row.ev[name] = {"sent": r, "host": hv, "client": cv, "s": [hs, cs, ss], "before": before}
        row.check(name, bad, f"host {hv!r}, client {cv!r}, checksums equal after {ss} s")
        c.to_geoscape(k, 10)

    def flares(gc):
        return sum(t.get("qty") or 0 for t in (c.xbase(gc) or {}).get("transfers") or [] if t.get("rule") == ITEM)
    f0 = flares(h)
    action("buy", lambda: k.cmd({"cmd": "buy", "item": ITEM, "count": 5, "base": c.xname(k)}),
           lambda gc: flares(gc) if flares(gc) == f0 + 5 else None, f0)

    items = (c.xbase(k) or {}).get("items") or {}
    sell = next((i for i in SELL_PREFER if items.get(i, 0) > 0), None) or next(
        (i for i, n in sorted(items.items()) if n > 0), None)
    s0 = ((c.xbase(h) or {}).get("items") or {}).get(sell, 0)
    action("sell", lambda: k.cmd({"cmd": "sell", "item": sell, "count": 1, "base": c.xname(k)}),
           lambda gc: {sell: s0 - 1} if ((c.xbase(gc) or {}).get("items") or {}).get(sell, 0) == s0 - 1 else None,
           {sell: s0})

    topics = q(k, "available_research", base=c.xname(k)).get("topics") or []
    c.topic = topics[0] if topics else None
    action("research", lambda: k.cmd({"cmd": "research_start", "topic": c.topic, "scientists": 1,
                                      "base": c.xname(k)}),
           lambda gc: c.topic if any(p.get("name") == c.topic for p in (c.xbase(gc) or {}).get("research") or [])
           else None, topics[:3])

    staged = [q(gc, "discover_research", topic=MANUFACTURE).get("ok") for gc in c.both()]
    action("manufacture", lambda: k.cmd({"cmd": "manufacture_start", "item": MANUFACTURE, "engineers": 1, "qty": 1,
                                         "base": c.xname(k)}),
           lambda gc: MANUFACTURE if any(p.get("item") == MANUFACTURE
                                         for p in (c.xbase(gc) or {}).get("productions") or []) else None,
           {"researchGiven": staged})

    cell = free_cell(c.xbase(k) or {}) or (0, 0)
    action("facility", lambda: k.cmd({"cmd": "fac_build", "facility": FACILITY, "x": cell[0], "y": cell[1],
                                      "base": c.xname(k)}),
           lambda gc: [FACILITY, *cell] if any((f.get("type"), f.get("x"), f.get("y")) == (FACILITY, *cell)
                                               for f in (c.xbase(gc) or {}).get("facilities") or []) else None,
           {"cell": cell})

    funds = [q(gc, "set_funds", value=FUNDS).get("funds") for gc in c.both()]
    action("new_base", lambda: k.cmd({"cmd": "build_new_base", "lon": LAND_LON + 0.05, "lat": LAND_LAT,
                                      "name": SECOND}),
           lambda gc: (c.base_named(gc, SECOND) or {}).get("ownerPlayerName") == CLIENT and SECOND,
           {"setFunds": funds})

    # the soldier needs a bed at SecondBase: living quarters built through the client's screens, finished on both
    # machines; and a soldier with no craft (the transfer screen lists no crew member)
    quarters = q(k, "fac_build", facility=QUARTERS, x=3, y=2, base=SECOND)

    def lq_index(gc):
        bl = geo_state(gc).get("bases") or []
        bi = next((i for i, b in enumerate(bl) if b.get("name") == SECOND), None)
        fi = None if bi is None else next((i for i, f in enumerate(bl[bi].get("facilities") or [])
                                           if f.get("type") == QUARTERS), None)
        return None if fi is None else (bi, fi)
    lq, _ = wait(lambda: lq_index(h) and lq_index(k), ACTION_S)
    finished = [q(gc, "set_facility_build_time", baseId=lq_index(gc)[0], index=lq_index(gc)[1], time=0).get("ok")
                for gc in c.both()] if lq else None
    sky = c.craft(k, SKYRANGER) or {}
    crew = q(k, "craft_deassign", base=c.xname(k), craft_id=sky.get("id"), craft_type=SKYRANGER)
    free, _ = wait(lambda: [s["id"] for s in c.soldiers(h) if s.get("craftId") in (None, -1)]
                   and [s["id"] for s in c.soldiers(k) if s.get("craftId") in (None, -1)], ACTION_S)
    mover = free[0] if free else -1
    t0 = len((c.base_named(h, SECOND) or {}).get("transfers") or [])
    action("transfer", lambda: k.cmd({"cmd": "shared_transfer", "soldier_id": mover, "fromBase": c.xname(k),
                                      "toBase": SECOND}),
           lambda gc: mover if (all(s.get("id") != mover for s in c.soldiers(gc))
                                and len((c.base_named(gc, SECOND) or {}).get("transfers") or []) > t0) else None,
           {"soldier": mover, "transfers": t0, "deassign": crew, "quarters": quarters, "finished": finished})

    sol = [s for s in c.soldiers(k) if s.get("id") != mover]
    renamed = sol[0]["id"] if sol else -1
    action("soldier", lambda: k.cmd({"cmd": "soldier_rename", "soldierId": renamed, "name": RENAME,
                                     "base": c.xname(k)}),
           lambda gc: RENAME if any(s.get("id") == renamed and s.get("name") == RENAME for s in c.soldiers(gc))
           else None, {"soldier": renamed})

    def craft_dest(gc, point):
        """The Skyranger out, flying to a waypoint (geo_state destKind "other") at the point."""
        cr = c.craft(gc, SKYRANGER) or {}
        w = next((w for w in geo_state(gc).get("waypoints") or []
                  if abs(w.get("lon") - point[0]) < 1e-3 and abs(w.get("lat") - point[1]) < 1e-3), None)
        if w and cr.get("status") == "STR_OUT" and cr.get("destKind") == "other":
            return [cr.get("status"), cr.get("destKind"), w.get("id"), round(w["lon"], 4), round(w["lat"], 4)]
        return None
    for name, point in (("craft_launch", POINT1), ("craft_redirect", POINT2)):
        action(name, lambda point=point: k.cmd({"cmd": "craft_order", "order": "target", "craft_id": sky.get("id"),
                                                "craft_type": SKYRANGER, "lon": point[0], "lat": point[1]}),
               lambda gc, point=point: craft_dest(gc, point), {"craft": sky.get("id"), "point": point})
    action("craft_return", lambda: k.cmd({"cmd": "craft_order", "order": "return", "craft_id": sky.get("id"),
                                          "craft_type": SKYRANGER}),
           lambda gc: (lambda cr: [cr.get("status"), cr.get("destKind")]
                       if cr.get("status") != "STR_OUT" or cr.get("destKind") == "base" else None)(
                           c.craft(gc, SKYRANGER) or {}),
           {"craft": sky.get("id")})


def row_sim_results(c, row):
    h, k = c.host, c.client
    st0, d0 = q(h, "shared_stats"), (geo_state(h).get("time") or {}).get("day")
    t0 = time.time()
    while time.time() - t0 < DAY_S and (geo_state(h).get("time") or {}).get("day") == d0:
        c.speed(4)
        for gc in c.both():
            if top(gc) not in ("GeoscapeState", "SaveGameState"):
                q(gc, "dismiss_popup")
        time.sleep(0.2)
    geo.slow_clock(h, k)
    st1, d1 = q(h, "shared_stats"), (geo_state(h).get("time") or {}).get("day")
    follows, fs = wait(lambda: geo_state(k).get("time") == geo_state(h).get("time"), 5, 0.25)
    row.ev.update(stats=[st0, st1], day=[d0, d1], clientFollowsS=fs, hostTime=geo_state(h).get("time"),
                  clientTime=geo_state(k).get("time"))
    bad = [] if d1 != d0 else [f"the host's day stayed {d0} for {DAY_S} s at speed index 4"]
    refused = st1.get("lastFail") == REFUSED
    bad += [f"host lastFail {REFUSED!r} (failCount {st0.get('failCount')} -> {st1.get('failCount')})"] if refused else []
    rose = (st1.get("okCount") or 0) > (st0.get("okCount") or 0)
    if not rose and not refused:
        row.ev["okCountRule"] = "okCount does not count the host's own results: the client date alone"
    bad += [] if follows else [f"client time {geo_state(k).get('time')} != host time {geo_state(h).get('time')}"]
    row.check("sim_pass", bad, f"day {d0} -> {d1}; host okCount {st0.get('okCount')} -> {st1.get('okCount')}, "
              f"lastFail {st1.get('lastFail')!r}; the client's date follows")


def payloads(c):
    """{command: (baseId, payload)}: each an order the X-COM player could give at the X-COM base, aimed at it on the
    host."""
    h = c.host
    bl = geo_state(h).get("bases") or []
    idx = next((i for i, b in enumerate(bl) if b.get("coopBaseId") == c.base_id), 0)
    b = bl[idx] if bl else {}
    items = b.get("items", {}) or {}
    sell = next((i for i in SELL_PREFER if items.get(i, 0) > 0), None) or next(
        (i for i, n in sorted(items.items()) if n > 0), "STR_PISTOL")
    x, y = free_cell(b) or (0, 0)
    topics = q(h, "available_research", base=b.get("name", BASE)).get("topics") or ["STR_LASER_WEAPONS"]
    sky = next((cr for cr in b.get("crafts", []) if cr.get("type") == SKYRANGER), {"id": 1})
    soldiers = [s["id"] for s in c.soldiers(h, b.get("name", BASE))]
    craft = {"craftId": sky.get("id"), "craftType": SKYRANGER}
    return {
        "buy": (idx, {"items": [{"type": 0, "rule": ITEM, "qty": 1}]}),
        "sell": (idx, {"items": [{"rule": sell, "qty": 1}]}),
        "transfer": (idx, {"toBaseId": idx, "items": [{"rule": sell, "qty": 1}], "soldiers": [], "crafts": [],
                           "scientists": 0, "engineers": 0}),
        "fac_build": (idx, {"facilityType": FACILITY, "x": x, "y": y}),
        "res_start": (idx, {"project": topics[0]}),
        "man_start": (idx, {"item": MANUFACTURE, "engineers": 0, "qty": 1, "infinite": False, "sell": False}),
        "craft_pilots": (idx, dict(craft, op="add", soldierId=soldiers[0] if soldiers else -1)),
        "land_reply": (idx, dict(craft, yes=False, patrol=True)),
        "base_rename": (idx, {"name": "Renamed by the aliens"}),
    }


def base_rows(g):
    return [{"name": b.get("name"), "coopBaseId": b.get("coopBaseId"), "ownerPlayerName": b.get("ownerPlayerName"),
             "facilities": len(b.get("facilities") or []), "research": len(b.get("research") or []),
             "productions": len(b.get("productions") or []), "transfers": len(b.get("transfers") or [])}
            for b in g.get("bases") or []]


def row_alien_refused(c, row):
    h, k = c.host, c.client
    pl = payloads(c)
    row.ev["payloads"] = pl
    for name in CMDS:
        base_id, payload = pl[name]
        c.to_geoscape(h, 10)
        chk0, kchk0 = checksum(h), checksum(k)
        rows0, krows0, st0 = base_rows(geo_state(h)), base_rows(geo_state(k)), q(h, "shared_stats")
        sent = q(h, "shared_cmd", jcmd=name, baseId=base_id, payload=payload)
        st1, fs = wait(lambda: (lambda s: s if (s.get("failCount") or 0) > (st0.get("failCount") or 0) else None)(
            q(h, "shared_stats")), FAIL_S, 0.1)
        st1 = st1 or q(h, "shared_stats")
        time.sleep(0.3)  # a command applied after its failure is counted would still change the world here
        chk1, rows1 = checksum(h), base_rows(geo_state(h))
        time.sleep(0.7)
        kchk1, krows1 = checksum(k), base_rows(geo_state(k))
        bad = [] if sent.get("ok") else [f"shared_cmd {sent}"]
        bad += [] if (st1.get("failCount") or 0) == (st0.get("failCount") or 0) + 1 else [
            f"failCount {st0.get('failCount')} -> {st1.get('failCount')} within {FAIL_S} s (okCount "
            f"{st0.get('okCount')} -> {st1.get('okCount')}, applyCount {st0.get('applyCount')} -> "
            f"{st1.get('applyCount')})"]
        want = FOREIGN_BASE if name == "land_reply" else REFUSED
        bad += [] if st1.get("lastFail") == want else [f"lastFail {st1.get('lastFail')!r} (want {want!r})"]
        bad += [] if chk1 == chk0 else [f"host checksum changed {diff(chk0, chk1)}"]
        bad += [] if rows1 == rows0 else [f"host base rows changed {rows0} -> {rows1}"]
        bad += [] if kchk1 == kchk0 and krows1 == krows0 else [
            f"client changed: checksum {diff(kchk0, kchk1)}, base rows {krows0 != krows1}"]
        row.ev[name] = {"stats": [st0, st1], "failS": fs}
        row.check(name, bad, f"the host refused its own {name}; both worlds unchanged")
        c.to_geoscape(h, 10)


def row_templates(c, row):
    h, k = c.host, c.client
    sky = c.craft(k, SKYRANGER) or {}
    st0 = q(h, "shared_stats")
    r = q(k, "template_save", kind="craft", base=c.xname(k), craft_id=sky.get("id"), craft_type=SKYRANGER, index=0,
          name=LOADOUT)
    seen556 = []

    def host_slot():
        if q(k, "coop_dialog_info").get("code") == COMMAND_FAILED and not seen556:
            seen556.append(window(k).get("texts"))
        return next((s for s in q(h, "equipment_templates").get("crafts") or []
                     if s.get("index") == 0 and s.get("name") == LOADOUT), None)
    hs, s = wait(host_slot, TEMPLATE_S, 0.25)
    if q(k, "coop_dialog_info").get("code") == COMMAND_FAILED and not seen556:
        seen556.append(window(k).get("texts"))
    st1 = q(h, "shared_stats")
    row.ev.update(sent=r, craft=sky.get("id"), hostSlot=hs, s=s, refusal=seen556,
                  hostTemplates=q(h, "equipment_templates").get("crafts"), stats=[st0, st1])
    row.check("template_host", [] if hs else [f"host craft slots {q(h, 'equipment_templates').get('crafts')} after "
                                              f"{TEMPLATE_S} s (sent {r})"],
              f"the host world's craft slot 0 is {LOADOUT} after {s} s")
    bad = [f"client showed the 556 window {seen556}"] if seen556 else []
    bad += [] if st1.get("lastFail") == st0.get("lastFail") else [f"host lastFail {st0.get('lastFail')!r} -> "
                                                                   f"{st1.get('lastFail')!r}"]
    row.check("template_no_refusal", bad, "no refusal window on the client, host lastFail unchanged")
    time.sleep(3)
    ks = [s for s in q(k, "equipment_templates").get("crafts") or [] if s.get("index") == 0]
    row.check("template_client", [] if ks and ks[0].get("name") == LOADOUT else [f"client craft slot 0 {ks}"],
              f"the client's craft slot 0 is still {LOADOUT}")
    c.to_geoscape(k, 10)


def row_notices(c, row):
    h, k = c.host, c.client
    hm, km = mark(h), mark(k)
    if not c.topic or not any(p.get("name") == c.topic for p in (c.xbase(h) or {}).get("research") or []):
        topics = q(k, "available_research", base=c.xname(k)).get("topics") or []
        c.topic = topics[0] if topics else None
        q(k, "research_start", topic=c.topic, scientists=1, base=c.xname(k))
        wait(lambda: any(p.get("name") == c.topic for p in (c.xbase(h) or {}).get("research") or []), ACTION_S)
    cost = q(h, "set_research_cost", topic=c.topic, cost=1, base=c.xname(h))
    q(k, "buy", item=ITEM, count=1, base=c.xname(k))
    wait(lambda: any(t.get("rule") == ITEM for t in (c.xbase(h) or {}).get("transfers") or []), ACTION_S)
    arrived = q(h, "force_transfer_arrivals", base=c.xname(h))
    t0 = time.time()
    while time.time() - t0 < NOTICE_S:
        kp = pushes(k, km)
        if "ResearchCompleteState" in kp and "ItemsArrivingState" in kp:
            break
        for gc in c.both():
            if top(gc) not in ("GeoscapeState", "SaveGameState"):
                q(gc, "dismiss_popup")
        c.speed(4)
        time.sleep(0.2)
    geo.slow_clock(h, k)
    for gc in c.both():
        c.to_geoscape(gc, 10)
    kp, hp = pushes(k, km), pushes(h, hm)
    row.ev.update(topic=c.topic, cost=cost, arrived=arrived, clientPushes=kp, hostPushes=hp)
    miss = [t for t in ("ResearchCompleteState", "ItemsArrivingState") if t not in kp]
    row.check("xcom_notices", [f"client never pushed {miss} within {NOTICE_S} s"] if miss else [],
              "the client showed the research-complete and item-arrival windows")
    res = q(h, "is_researched", topic=c.topic).get("researched")
    row.check("research_in_world", [] if res is True else [f"host is_researched {c.topic} {res!r}"],
              f"{c.topic} researched in the host's world")
    shown = [t for t in hp if t in XCOM_NOTICES]
    row.check("alien_quiet", [f"host pushed {shown}"] if shown else [], f"the host pushed no X-COM notice ({hp})")


def row_base_lost(c, row):
    h, k = c.host, c.client
    built = q(k, "build_new_base", lon=LAND_LON + 0.10, lat=LAND_LAT, name=EMPTY)
    there, s = wait(lambda: c.base_named(h, EMPTY) and c.base_named(k, EMPTY), ACTION_S)
    row.ev.update(built=built, builtS=s)
    if not there:
        row.block(row.cells, f"{EMPTY} not in both worlds after {ACTION_S} s ({built})")
        return
    hm, km = mark(h), mark(k)
    assault = q(h, "spawn_base_assault", base=EMPTY)
    t0, battle = time.time(), None
    client_errors = []

    def note_client_error():
        # the client's error window is read before anything closes it
        if top(k) == "ErrorMessageState":
            w = window(k)
            if w["state"] == "ErrorMessageState":
                client_errors.append(w["texts"])

    while time.time() - t0 < LOST_S:
        if not c.base_named(h, EMPTY) and not c.base_named(k, EMPTY):
            break
        hp, kp = pushes(h, hm), pushes(k, km)
        battle = next((t for t in hp + kp if t in ("BaseDefenseState", "BriefingState", "BattlescapeState")), None)
        if battle:
            break
        if top(k) not in ("GeoscapeState", "SaveGameState", "CraftErrorState"):
            note_client_error()
            q(k, "dismiss_popup")
        c.speed(2)
        time.sleep(0.2)
    geo.slow_clock(h, k)
    note_client_error()
    alert, alert_s = wait(lambda: (lambda w: w if w["state"] == "CraftErrorState" else None)(window(k)), TOLD_S)
    alert_stack = stack(k)
    if alert:
        safe(lambda: session.click_widget_ready(k, "OK"))
        wait(lambda: top(k) == "ErrorMessageState", TOLD_S)
        note_client_error()
    hp, kp = pushes(h, hm), pushes(k, km)
    row.ev.update(assault=assault, hostPushes=hp, clientPushes=kp, s=round(time.time() - t0, 2),
                  hostStack=stack(h), clientStack=stack(k), clientErrorTexts=client_errors)
    if battle:
        row.block(row.cells, f"staging: the assault opened {battle} (host {hp}, client {kp})")
        return
    gone = [n for n, gc in (("host", h), ("client", k)) if c.base_named(gc, EMPTY)]
    row.check("lost_world", [f"{EMPTY} still in the {gone} world after {LOST_S} s"] if gone else [],
              f"{EMPTY} gone from both worlds")
    host_win, host_s = wait(lambda: (lambda w: w if any(LOST_TEXT in t for t in w["texts"]) else None)(window(h))
                            if top(h) == "ErrorMessageState" else None, TOLD_S)
    c.to_geoscape(h, 10)
    c.speed(2)
    time.sleep(1.0)
    geo.slow_clock(h, k)
    hp = pushes(h, hm)
    shown = [t for t in hp if t in ("BaseDestroyedState", "ErrorMessageState")]
    row.ev.update(hostWindow=host_win and host_win["texts"], hostWindowS=host_s, hostPushesAfter=hp)
    bad = [] if host_win else [f"no window with '{LOST_TEXT}' on the host within {TOLD_S} s"]
    bad += [f"host pushed {shown} (want one ErrorMessageState)"] if shown != ["ErrorMessageState"] else []
    row.check("lost_host_told", bad, f"the host showed '{LOST_TEXT}' once ({hp})")
    told = any(LOST_TEXT in str(t) for texts in client_errors for t in texts)
    row.check("lost_client", [] if "ErrorMessageState" in kp and told else
              [f"client pushed {kp}, error window texts {client_errors} (want ErrorMessageState with '{LOST_TEXT}')"],
              f"the client showed ErrorMessageState with '{LOST_TEXT}'")
    q(k, "dismiss_popup") if top(k) == "ErrorMessageState" else None
    wait(lambda: top(k) == "GeoscapeState", 2)
    time.sleep(0.5)
    kp, left = pushes(k, km), stack(k)
    seen = [t for t in kp if t in ("CraftErrorState", "ErrorMessageState", "BaseDestroyedState")]
    row.ev.update(clientAlert=alert and alert["texts"], clientAlertS=alert_s, clientAlertStack=alert_stack,
                  clientPushesAfter=kp, clientStackAfter=left)
    bad = [] if alert and any(ALERT_TEXT in t for t in alert["texts"]) else [
        f"no window with '{ALERT_TEXT}' on top of the client within {TOLD_S} s ({alert})"]
    bad += [f"client pushed {seen} (want CraftErrorState, then ErrorMessageState)"] if seen != [
        "CraftErrorState", "ErrorMessageState"] else []
    bad += [f"client stack {left} after both windows closed"] if left != ["GeoscapeState"] else []
    bad += ["the host pushed CraftErrorState"] if "CraftErrorState" in hp else []
    row.check("lost_client_alerted", bad, f"the client showed '{ALERT_TEXT}', then the destroyed-base message; the host "
              "showed no alert")
    for gc in c.both():
        c.to_geoscape(gc, 10)


def display_id(c, unique_id):
    """The UFO's display id in the host's world (0 until X-COM first detects it)."""
    return next((u.get("id") for u in geo_state(c.host).get("ufos") or [] if u.get("uniqueId") == unique_id), None)


def ufo_windows(c, unique_id, seen):
    """Read and close a UFO window on top of either machine; record each one that names the UFO (UFO-<id>, the
    display id it got when it was detected)."""
    for gc in c.both():
        t = top(gc)
        if t == "UfoDetectedState":
            session.wait_widget_ready(gc, "CANCEL", timeout=3)
            win = window(gc)
            uid = display_id(c, unique_id)
            win["displayId"] = uid
            win["ours"] = bool(uid) and any(str(x).upper().endswith(f"-{uid}") for x in win["texts"])
            seen[gc.name].append(win)
            q(gc, "dismiss_popup")
        elif t not in ("GeoscapeState", "SaveGameState"):
            q(gc, "dismiss_popup")


def row_ufo_window(c, row):
    h, k = c.host, c.client
    b = c.xbase(h) or {}
    hm, km = mark(h), mark(k)
    ufo = q(h, "spawn_ufo", **dict(UFO, type=RADAR_UFO), lon=wrap_lon(b.get("lon", 0) + 0.05),
            lat=b.get("lat", 0) + 0.03)
    seen = {"host": [], "client": []}
    uq = ufo.get("unique_id")

    def detected():
        return {n: [(u.get("id"), u.get("detected")) for u in geo_state(gc).get("ufos") or [] if u.get("uniqueId") == uq]
                for n, gc in (("host", h), ("client", k))}
    row.ev["detectedAtSpawn"] = detected()
    t0 = time.time()
    while time.time() - t0 < RADAR_S:
        ufo_windows(c, uq, seen)
        if any(w["ours"] for w in seen["host"]) and any(w["ours"] for w in seen["client"]):
            break
        c.speed(4)
        time.sleep(0.2)
    geo.slow_clock(h, k)
    row.ev.update(ufo=ufo, windows=seen, hostPushes=pushes(h, hm), clientPushes=pushes(k, km),
                  s=round(time.time() - t0, 2), detectedAtEnd=detected())
    hw, kw = [w for w in seen["host"] if w["ours"]], [w for w in seen["client"] if w["ours"]]
    bad = [] if hw else [f"host showed no window for UFO {uq} ({len(seen['host'])} UFO windows; host and client "
                         f"(id, detected) at spawn {row.ev['detectedAtSpawn']})"]
    bad += [] if kw else [f"client showed no window for UFO {uq} ({len(seen['client'])} UFO windows)"]
    bad += [f"host window shows INTERCEPT {w['shown']}" for w in hw if shows(w, "INTERCEPT")]
    bad += [f"client window hides INTERCEPT {w['hidden']}" for w in kw if not shows(w, "INTERCEPT")]
    row.check("ufo_window", bad, f"both machines showed the UFO window for UFO {uq}, INTERCEPT hidden "
              "on the host and shown on the client")
    for gc in c.both():
        c.to_geoscape(gc, 10)


def row_ufo_outside_radar(c, row):
    h, k = c.host, c.client
    b = c.xbase(h) or {}
    ufo = q(h, "spawn_ufo", **UFO, lon=wrap_lon(b.get("lon", 0) + UFO_LON_OFF), lat=b.get("lat", 0))
    uid = ufo.get("unique_id")
    seen, hdet, kdet, polls = {"host": [], "client": []}, [], [], 0
    t0 = time.time()
    while time.time() - t0 < OUTSIDE_S:
        ufo_windows(c, uid, seen)
        hu = [u for u in geo_state(h).get("ufos") or [] if u.get("uniqueId") == uid]
        ku = [u for u in geo_state(k).get("ufos") or [] if u.get("uniqueId") == uid]
        if not hu or hu[0].get("detected") is not False:
            hdet.append(round(time.time() - t0, 2) if hu else "absent")
        if ku and ku[0].get("detected") is not False:
            kdet.append(round(time.time() - t0, 2))
        polls += 1
        c.speed(1)
        time.sleep(0.2)
    geo.slow_clock(h, k)
    row.ev.update(ufo=ufo, polls=polls, hostDetectedAt=hdet[:10], clientDetectedAt=kdet[:10], windows=seen)
    row.check("hidden_host", [f"host lists UFO {uid} detected (or absent) at {len(hdet)} of {polls} polls, first "
                              f"{hdet[:3]}"] if hdet else [], f"host lists UFO {uid} undetected at all {polls} polls")
    row.check("hidden_client", [f"client lists UFO {uid} detected at {len(kdet)} polls, first {kdet[:3]}"]
              if kdet else [], "the client never lists it detected")
    ours = [(n, w["texts"][:3]) for n in seen for w in seen[n] if w["ours"]]
    row.check("no_window", [f"UFO windows for it: {ours}"] if ours else [], "no machine showed a UFO window for it")
    for gc in c.both():
        c.to_geoscape(gc, 10)


def row_dogfight(c, row):
    h, k = c.host, c.client
    b = c.xbase(h) or {}
    ufo = q(h, "spawn_ufo", **dict(UFO, detected=True), lon=wrap_lon(b.get("lon", 0) + 0.03), lat=b.get("lat", 0))
    wait(lambda: any(u.get("id") == ufo.get("ufo_id") for u in geo_state(k).get("ufos") or []), 5)
    icpt = c.craft(k, INTERCEPTOR) or {}
    order = q(k, "craft_order", order="target", craft_id=icpt.get("id"), craft_type=INTERCEPTOR,
              ufo_id=ufo.get("ufo_id"))
    t0, tops, fight = time.time(), set(), None
    while time.time() - t0 < FIGHT_S:
        tops.add(top(h))
        hd, kd = q(h, "dogfight_state"), q(k, "dogfight_state")
        if (kd.get("visibleCount") or 0) >= 1:
            fight = {"host": {x: hd.get(x) for x in ("count", "visibleCount")},
                     "client": {x: kd.get(x) for x in ("count", "visibleCount")}, "s": round(time.time() - t0, 2)}
            break
        if top(k) not in ("GeoscapeState", "SaveGameState"):
            q(k, "dismiss_popup")
        c.speed(1)
        time.sleep(0.2)
    tops.add(top(h))
    row.ev.update(ufo=ufo, order=order, fight=fight, hostTops=sorted(tops))
    if fight is None:
        hd, kd = q(h, "dogfight_state"), q(k, "dogfight_state")
        row.cell("fight_on_host", (hd.get("count") or 0) >= 1 and hd.get("visibleCount") == 0,
                 f"host dogfights {hd.get('count')} visible {hd.get('visibleCount')} (the client never showed one)")
        row.cell("window_on_client", False, f"client showed no dogfight within {FIGHT_S} s (order {order}, client "
                 f"{kd.get('count')} / {kd.get('visibleCount')})")
    else:
        row.check("fight_on_host", [] if fight["host"]["count"] >= 1 and fight["host"]["visibleCount"] == 0 else [
            f"host dogfights {fight['host']}"], f"the host holds the fight, not shown ({fight['host']})")
        row.check("window_on_client", [], f"the client shows the fight after {fight['s']} s ({fight['client']})")
    row.check("alien_on_globe", [] if tops == {"GeoscapeState"} else [f"host tops {sorted(tops)}"],
              "the host's top stayed GeoscapeState")
    q(k, "dogfight_action", action="disengage")
    wait(lambda: not q(h, "dogfight_state").get("count") and not q(k, "dogfight_state").get("count"), 30, 0.5)
    geo.slow_clock(h, k)
    for gc in c.both():
        c.to_geoscape(gc, 10)


def row_clock(c, row):
    h, k = c.host, c.client
    c.speed(1)
    click = session.click_widget_ready(k, "BASES")
    inside, s = wait(lambda: top(k) == "BasescapeState", 5)
    m0 = geo.game_minutes(h)
    time.sleep(CLOCK_S)
    m1 = geo.game_minutes(h)
    q(k, "leave_base")
    back, _ = wait(lambda: top(k) == "GeoscapeState", 5)
    m2 = geo.game_minutes(h)

    def runs():
        c.speed(1)
        return (geo.game_minutes(h) or 0) > (m2 or 0)
    moved, ms = wait(runs, CLOCK_S, 0.25)
    geo.slow_clock(h, k)
    row.ev.update(click=click, inside=inside, minutes=[m0, m1, m2, geo.game_minutes(h)], movedS=ms)
    bad = [] if inside else [f"client top {top(k)!r} after BASES ({click})"]
    bad += [] if m0 is not None and m1 == m0 else [f"host minutes {m0} -> {m1} while the client was in its base"]
    bad += [] if back and moved else [f"host minutes stayed {m2} for {CLOCK_S} s after the client returned (client "
                                      f"top {top(k)!r})"]
    row.check("clock", bad, f"host clock stood still at {m0} for {CLOCK_S} s while the client was in its base; it ran "
              f"again {ms} s after the client returned")


def row_save_layout(c, row):
    h = c.host
    name = "pvp_host_aliens_geo.sav"
    r = q(h, "save_game", file=name)
    path, s = wait(lambda: next(iter(glob.glob(os.path.join(h.user_dir, "**", name), recursive=True)), None), SAVE_S)
    row.ev.update(saved=r, path=path, s=s)
    if not path:
        row.block(row.cells, f"no {name} under the host's user dir after {SAVE_S} s ({r})")
        return
    time.sleep(0.3)
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        text = f.read()
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    docs = [d for d in yaml.load_all(text, Loader=loader) if isinstance(d, dict)]
    header, body = (docs[0], docs[-1]) if docs else ({}, {})
    bases = body.get("bases") or []
    owners = [b.get("ownerplayername") for b in bases]
    sol = [s.get("ownerplayerid") for b in bases for s in b.get("soldiers") or []]
    row.ev.update(saveSchema=header.get("saveSchema"), gamemode=body.get("coop_gamemode"),
                  noBases=body.get("no_bases"), bases=[b.get("name") for b in bases], owners=owners,
                  soldierOwners=sorted(set(sol)), loadout=body.get("globalCraftLoadoutName0"))
    bad = [] if header.get("saveSchema") == 4 else [f"saveSchema {header.get('saveSchema')!r} (want 4)"]
    bad += [] if body.get("coop_gamemode") == 3 else [f"coop_gamemode {body.get('coop_gamemode')!r} (want 3)"]
    bad += [] if body.get("no_bases") is False else [f"no_bases {body.get('no_bases')!r} (want false)"]
    bad += [f"{t} present" for t in ("coopClientSaves", "coopPvpBorrowed", ALIEN_HQ) if t in text]
    bad += [] if bases and all(o == CLIENT for o in owners) else [f"base owners {owners}"]
    bad += [] if sol and all(o == 1 for o in sol) else [f"soldier owners {sorted(set(sol))}"]
    row.check("save_layout", bad, f"saveSchema 4, game mode 3, no_bases false, {len(bases)} bases owned by {CLIENT}, "
              f"{len(sol)} soldiers owned by player 1")
    row.check("template_saved", [] if body.get("globalCraftLoadoutName0") == LOADOUT else [
        f"craft loadout slot 0 named {body.get('globalCraftLoadoutName0')!r}"], f"craft loadout slot 0 is {LOADOUT}")


ROWS = [
    ("xcom_actions", row_xcom_actions, ["buy", "sell", "research", "manufacture", "facility", "new_base", "transfer",
                                        "soldier", "craft_launch", "craft_redirect", "craft_return"]),
    ("sim_results", row_sim_results, ["sim_pass"]),
    ("alien_refused", row_alien_refused, list(CMDS)),
    ("templates", row_templates, ["template_host", "template_no_refusal", "template_client"]),
    ("notices", row_notices, ["xcom_notices", "research_in_world", "alien_quiet"]),
    ("base_lost", row_base_lost, ["lost_world", "lost_host_told", "lost_client", "lost_client_alerted"]),
    ("ufo_window", row_ufo_window, ["ufo_window"]),
    ("ufo_outside_radar", row_ufo_outside_radar, ["hidden_host", "hidden_client", "no_window"]),
    ("dogfight", row_dogfight, ["fight_on_host", "window_on_client", "alien_on_globe"]),
    ("clock", row_clock, ["clock"]),
    ("save_layout", row_save_layout, ["save_layout", "template_saved"]),
]


def main():
    t0 = time.time()
    c = Campaign()
    try:
        try:
            c.boot()
        except Exception as e:  # noqa: BLE001
            c.boot_error = f"{type(e).__name__}: {str(e)[:300]}"
            cap = {gc.name: {"stack": stack(gc), "dialog": q(gc, "coop_dialog_info"), "coop": q(gc, "get_coop")}
                   for gc in c.both()}
            print(f"CAPTURE boot: {c.boot_error}: {json.dumps(cap, sort_keys=True, default=str)[:3000]}", flush=True)
        for name, fn, cells in ROWS:
            row = Row(name, cells)
            t_row, err = time.time(), None
            if c.boot_error:
                err = "boot"
            else:
                try:
                    fn(c, row)
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {str(e)[:300]}"
                    print(f"CAPTURE {name}: {err}; host {stack(c.host)}; client {stack(c.client)}", flush=True)
                    for gc in c.both():
                        c.to_geoscape(gc, 10)
            row.ev["wallS"] = round(time.time() - t_row, 1)
            row.finish(err)
    finally:
        safe(lambda: harness.shutdown_clients(c.host, c.client), 0)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: the host's Geoscape on its one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
