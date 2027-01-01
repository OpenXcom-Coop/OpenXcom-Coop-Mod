"""PvP campaign where the host plays the aliens (game mode 3): the start on the host's one world.

The host keeps no base of its own. It writes its first save with no base and waits in the base wait dialog (60) with
the player wait words. The X-COM client places and names its first base in a temporary world and sends it to the host
once its base screens are closed. The host merges that base into its world (owned by the client's player), and the
host's RESUME runs month zero once, in the host's world, and streams that world to the client, which is a replica
from then on and never runs month zero itself. A client that drops before it places rejoins into base placement; a
client that drops after the merge rejoins into the host's world.

Every row boots its own campaign (host HostPlayer, client ClientPlayer, base XcomBase at LAND_LON / LAND_LAT, the
fixture's fallback land point when that one is refused) through pvp_fixture.start_pvp_campaign_steps(alien_player=
"host"), which stops after START, after the base is named and after the host's RESUME.

Rows and cells (machine):
  new_start (key 53311)
    window_host      host after START, before naming: 0 bases, none named AlienHQ, monthsPassed -1,
                     top CoopState 60 titled "Waiting for ClientPlayer to load...", SAVE & QUIT and ABANDON shown, the
                     back button hidden
    window_client    client top BuildNewBaseState, no NewGameState on its stack, its world's difficulty = the host's
    merged           host within MERGE_S of naming: exactly 1 base, XcomBase, owner ClientPlayer, coopIcon false,
                     lon / lat within 1e-6 of the client's, the soldier names and craft (type, id) the client's base
                     had at naming; monthsPassed -1; the 60 ready ("All players connected", RESUME shown)
    no_faction       host: no Separate player profile for ClientPlayer or HostPlayer
    client_hold      client top CoopState 65, its world at monthsPassed -1
    month_zero_once  host after RESUME: monthsPassed 0; funds = funds at merged minus XcomBase's month-zero charge
                     (monthly maintenance - personnel maintenance, from base_report at merged; > 0); soldiers with a
                     craft = the client's count at naming; >= 1 alien mission
    one_world        client campaignReplica true; client bases (name, owner) and alien mission ids = the host's;
                     world checksums equal within CHECKSUM_S; host coop_sides.oneWorld true
    running          both tops GeoscapeState; the host's date advances within RUN_S at speed index 1; the client's
                     date lies between two host reads taken around it
    globe_view       client globe centre (globe_point) within GLOBE_RAD of XcomBase
  client_drop_before_placement (key 53313): the client is killed on BuildNewBaseState
    no_freeze        host stack holds exactly one co-op dialog, the 60
    drop_title       the 60's title contains "to reconnect"
    (a fresh client process with the same name joins)
    rejoin_placement client top BuildNewBaseState within REJOIN_S, no load_progress_busy in its log
    no_early_release client world monthsPassed -1 and no campaign_begun handled by the client before the host's RESUME
    (the client places its base; the host presses through)
    merged, month_zero_once, one_world as above
  client_drop_after_merge (key 53315): as new_start up to merged; the client is killed; a fresh client joins; the host
    presses through
    rejoin_after_merge client top GeoscapeState within REJOIN_S with XcomBase in its world
    month_zero_once, one_world as above after the last RESUME
    no_local_month_zero the host process ran month zero exactly once and the client process never (month_zero_runs);
                     client alien mission ids = the host's
  custom_initial_base (key 53317): the client's options.cfg sets customInitialBase; the client names its base, places
    the lift and every start facility through the real screens and closes its base screens
    custom_merged    host XcomBase holds every facility (type, x, y) the client's base held when its base screens
                     closed, the lift among them, and no unfinished facility the client did not have
    custom_one_send  client log: exactly one base send to the host
    month_zero_once, one_world as above

"The host presses through" = press RESUME on whichever host wait dialog (60 or 62) is on top, until the host's top is
GeoscapeState with no CoopState on its stack (bound PRESS_S); the codes pressed are in EVIDENCE.

One PASS / FAIL line per cell, one EVIDENCE line per row; every row runs after a failure, and a cell whose
precondition was not reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_start.py [row ...]
"""

import json
import math
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load, LAND_LON, LAND_LAT  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

HOST, CLIENT, BASE, ALIEN_HQ = "HostPlayer", "ClientPlayer", "XcomBase", "AlienHQ"
FALLBACK = (0.706, -0.507)                 # pvp_fixture's fallback land point
WAIT_BASES, WAIT_PLAYERS, CLIENT_HOLD = 60, 62, 65
TITLE_WAIT, TITLE_READY, RECONNECT = "Waiting for ClientPlayer to load...", "All players connected", "to reconnect"
MERGE_S, DROP_S, REJOIN_S, PRESS_S, CHECKSUM_S, RUN_S, GEO_S = 15, 20, 60, 60, 10, 10, 60
POPUP_S = 15                               # the host's join popup after the rejoined client is on its placement
GLOBE_RAD = 0.2
SEND_LINES = ("[coop-separate] sending initial base contribution to host",)
KEYS = {"new_start": "53311", "client_drop_before_placement": "53313", "client_drop_after_merge": "53315",
        "custom_initial_base": "53317"}
LIFT = "STR_ACCESS_LIFT"
FACILITY_ROW0 = (230, 68)                  # the first row of the start facility list (320x200 base coordinates)
GRID_LEFT, GRID_TOP, CELL = 0, 8, 32       # the base grid's top-left and cell size (320x200 base coordinates)

RESULTS = []


# ---------------------------------------------------------------- reads (never raise)
def safe(fn, default=None):
    try:
        return fn()
    except Exception as e:  # noqa: BLE001
        return default if default is not None else {"error": f"{type(e).__name__}: {str(e)[:200]}"}


def stack(gc):
    return safe(lambda: session.states_stripped(gc), [])


def top(gc):
    s = stack(gc)
    return s[-1] if s else ""


def q(gc, cmd, **kw):
    return safe(lambda: gc.cmd(dict({"cmd": cmd}, **kw)))


def geo(gc):
    return q(gc, "geo_state")


def bases(g):
    return g.get("bases") or []


def find_base(g, name=BASE):
    return next((b for b in bases(g) if b.get("name") == name), None)


def crafts_of(b):
    return sorted((c.get("type"), c.get("id")) for c in (b or {}).get("crafts") or [])


def soldiers_at(gc, name=BASE):
    r = q(gc, "get_soldiers")
    b = next((x for x in r.get("bases") or [] if x.get("name") == name), None)
    return None if b is None else sorted((s.get("name"), s.get("craftId")) for s in b.get("soldiers") or [])


def missions(gc):
    r = q(gc, "separate_faction_mission_state")
    return sorted(m.get("id") for m in r.get("alienMissions") or []) if r.get("ok") else None


def month_zero_runs(gc):
    """How many times this process ran month zero, or None when the probe failed."""
    return q(gc, "month_zero_runs").get("runs")


def month_zero_runs_bad(host, client, hm, cm):
    """(problems, record): the host process ran month zero exactly once, the client process never, and the client's
    alien mission ids equal the host's."""
    hr, cr = month_zero_runs(host), month_zero_runs(client)
    bad = [] if hr == 1 else [f"host ran month zero {hr!r} times (want 1)"]
    bad += [] if cr == 0 else [f"client ran month zero {cr!r} times (want 0)"]
    bad += [] if hm and hm == cm else [f"client missions {cm} != host missions {hm}"]
    return bad, {"hostRuns": hr, "clientRuns": cr, "hostMissions": hm, "clientMissions": cm}


def date(g):
    t = g.get("time") or {}
    return tuple(t.get(k) or 0 for k in ("year", "month", "day", "hour", "minute"))


def checksum(gc):
    return {k: v for k, v in q(gc, "shared_checksum").items() if k.startswith("chk")}


def dialog(gc):
    d = q(gc, "coop_dialog_info")
    return {k: d.get(k) for k in ("present", "code", "title", "backText", "backVisible", "saveQuitVisible",
                                  "abandonVisible")}


def dialogs(gc):
    return {"all": q(gc, "coop_dialog_count", code=-1).get("count"),
            "60": q(gc, "coop_dialog_count", code=WAIT_BASES).get("count"),
            "62": q(gc, "coop_dialog_count", code=WAIT_PLAYERS).get("count")}


def side(gc):
    c, s, g = q(gc, "get_coop"), q(gc, "coop_sides"), geo(gc)
    return {"stack": stack(gc), "gamemode": c.get("gamemode"),
            "campaignReplica": c.get("campaignReplica"), "saveID": c.get("saveID"), "oneWorld": s.get("oneWorld"),
            "playsAliens": s.get("playsAliens"), "monthsPassed": g.get("monthsPassed"), "funds": g.get("funds"),
            "worldFunds": g.get("worldFunds"), "date": date(g), "difficulty": g.get("difficulty"),
            "bases": [{k: b.get(k) for k in ("name", "ownerPlayerName", "coopIcon", "coopBase", "lon", "lat",
                                              "soldiers")} for b in bases(g)],
            "dialog": dialog(gc)}


def log_lines(gc, cur=0):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(cur)
            return f.read().splitlines()
    except OSError as e:
        return [f"<log read error {e}>"]


def log_mark(gc):
    try:
        return os.path.getsize(os.path.join(gc.user_dir, "openxcom.log"))
    except OSError:
        return 0


def pushes(gc, cur=0):
    tag = "[coop-ui] push class OpenXcom::"
    return [ln.split(tag, 1)[1].split()[0] for ln in log_lines(gc, cur) if tag in ln]


def log_count(gc, needles, cur=0):
    return sum(1 for ln in log_lines(gc, cur) if any(n in ln for n in needles))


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


def ang(lon1, lat1, lon2, lat2):
    c = math.sin(lat1) * math.sin(lat2) + math.cos(lat1) * math.cos(lat2) * math.cos(lon1 - lon2)
    return math.acos(max(-1.0, min(1.0, c)))


# ---------------------------------------------------------------- row bookkeeping
class Row:
    def __init__(self, name, cells):
        self.name, self.cells, self.done, self.ev = name, list(cells), [], {"cpu": safe(cpu_load)}
        self.host = self.client = None

    def cell(self, name, ok, detail):
        if name in self.done:
            name = f"{name}#{self.done.count(name) + 1}"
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
        print(f"EVIDENCE {self.name}: {json.dumps(self.ev, sort_keys=True, default=str)}", flush=True)
        for gc in (self.host, self.client):
            if gc is not None:
                safe(lambda gc=gc: gc.shutdown(expected_returncodes=(0, 1, -9, 9, 15, None)), 0)


def boot(row, client_opts=None):
    row.host = GameClient("host", None, make_user_dir(f"pvpha_{row.name}_host"))
    row.client = GameClient("client", None, make_user_dir(f"pvpha_{row.name}_client", options=client_opts))
    row.host.spawn(); row.host.connect(); row.client.spawn(); row.client.connect()
    return row.host, row.client


def start_steps(row, key):
    """The fixture's start as steps; returns the generator after its "started" step (the client on BuildNewBaseState)."""
    steps = PF.start_pvp_campaign_steps(row.host, row.client, key, alien_player="host")
    step = next(steps)
    if step != "started":
        raise RuntimeError(f"first step {step!r} (want started)")
    return steps


def close_profiles(*gcs):
    """Press OK on each machine's join popup; returns the machines that had one. Only a popup on top is pressed: over the
    one of a machine that rejoins, the state that loads the host's world opens at once, and the press would close that."""
    closed = []
    for gc in gcs:
        if gc is not None and safe(lambda gc=gc: session.has_state(gc, "Profile"), False) is True:
            if q(gc, "profile_ok", top=True).get("ok"):
                closed.append(gc)
    return closed


def place_base(client):
    r = q(client, "place_first_base", lon=LAND_LON, lat=LAND_LAT, name=BASE)
    if not r.get("ok"):
        r = q(client, "place_first_base", lon=FALLBACK[0], lat=FALLBACK[1], name=BASE)
    if not r.get("ok"):
        raise RuntimeError(f"place_first_base refused both points: {r}")


def at_naming(client):
    """The client's base as it is when it is named: point, crafts, soldier names, soldiers with a craft."""
    g = geo(client)
    b = find_base(g) or {}
    sol = soldiers_at(client) or []
    return {"lon": b.get("lon"), "lat": b.get("lat"), "crafts": crafts_of(b), "soldiers": sorted(n for n, _ in sol),
            "withCraft": sum(1 for _, c in sol if c not in (None, -1)), "monthsPassed": g.get("monthsPassed"),
            "funds": g.get("funds"), "bases": [b.get("name") for b in bases(g)]}


def merged_state(host, naming):
    """(problems, record): the host's merged base and its ready wait dialog."""
    g, d = geo(host), dialog(host)
    bl, b = bases(g), find_base(g)
    bad = [] if len(bl) == 1 else [f"host holds {len(bl)} bases {[(x.get('name'), x.get('coopIcon')) for x in bl]} "
                                   "(want 1)"]
    rec = {"funds": g.get("funds"), "worldFunds": g.get("worldFunds"), "monthsPassed": g.get("monthsPassed"),
           "dialog": d}
    if b is None:
        bad.append(f"no {BASE} in the host's world")
    else:
        sol = soldiers_at(host) or []
        rec.update(owner=b.get("ownerPlayerName"), coopIcon=b.get("coopIcon"), lon=b.get("lon"), lat=b.get("lat"),
                   crafts=crafts_of(b), soldiers=sorted(n for n, _ in sol))
        bad += [] if b.get("ownerPlayerName") == CLIENT else [f"owner {b.get('ownerPlayerName')!r} (want {CLIENT!r})"]
        bad += [] if b.get("coopIcon") is False else [f"coopIcon {b.get('coopIcon')!r} (want false)"]
        if naming.get("lon") is None or abs((b.get("lon") or 0) - naming["lon"]) > 1e-6 \
                or abs((b.get("lat") or 0) - naming["lat"]) > 1e-6:
            bad.append(f"point {b.get('lon')}, {b.get('lat')} (client's {naming.get('lon')}, {naming.get('lat')})")
        bad += [] if rec["soldiers"] == naming["soldiers"] else [f"soldiers {rec['soldiers']} (client's at naming "
                                                                  f"{naming['soldiers']})"]
        bad += [] if rec["crafts"] == naming["crafts"] else [f"crafts {rec['crafts']} (client's {naming['crafts']})"]
        r = q(host, "base_report", base=BASE)
        rec.update(monthly=r.get("monthlyMaintenance"), personnel=r.get("personnelMaintenance"))
    bad += [] if g.get("monthsPassed") == -1 else [f"host monthsPassed {g.get('monthsPassed')!r} (want -1)"]
    if not (d.get("code") == WAIT_BASES and d.get("title") == TITLE_READY and d.get("backVisible") is True):
        bad.append(f"host dialog {d} (want code {WAIT_BASES}, {TITLE_READY!r}, RESUME shown)")
    return bad, rec


def wait_merged(host, naming):
    seen = {}

    def ok():
        seen["bad"], seen["rec"] = merged_state(host, naming)
        return not seen["bad"]
    _, s = wait(ok, MERGE_S, 0.25)
    return seen["bad"], seen["rec"], s


def no_faction_cell(row, merged_bad):
    if merged_bad:
        row.cell("no_faction", False, "blocked: the client's base never merged into the host's world")
        return
    p = q(row.host, "separate_profile_state")
    names = [x.get("name") for x in p.get("players") or []]
    row.ev["profiles"] = p.get("error") or names
    bad = [f"profile for {n}" for n in (CLIENT, HOST) if n in names]
    row.check("no_faction", bad, f"no player profile for {CLIENT} or {HOST} ({p.get('error') or names})")


def month_zero_bad(host, merged, naming):
    g = geo(host)
    bad = [] if g.get("monthsPassed") == 0 else [f"host monthsPassed {g.get('monthsPassed')!r} (want 0)"]
    m, p, f0 = merged.get("monthly"), merged.get("personnel"), merged.get("funds")
    if isinstance(m, int) and isinstance(p, int) and isinstance(f0, int):
        charge = m - p
        if charge <= 0:
            bad.append(f"{BASE}'s month-zero charge {charge} (monthly {m} - personnel {p}; want > 0)")
        elif g.get("funds") != f0 - charge:
            bad.append(f"host funds {g.get('funds')} (want {f0} - {charge} = {f0 - charge})")
    elif not (isinstance(f0, int) and f0 > (g.get("funds") or 0) > f0 / 2):
        bad.append(f"host funds {g.get('funds')} (want between {f0} / 2 and {f0}; maintenance {m} / {p})")
    sol = soldiers_at(host)
    wc = None if sol is None else sum(1 for _, c in sol if c not in (None, -1))
    bad += [] if wc == naming.get("withCraft") else [f"soldiers with a craft {wc} (client's at naming "
                                                     f"{naming.get('withCraft')})"]
    ms = missions(host)
    bad += [] if ms else [f"host alien missions {ms}"]
    return bad, {"funds": g.get("funds"), "monthsPassed": g.get("monthsPassed"), "withCraft": wc, "missions": ms}


def one_world_bad(host, client):
    c = q(client, "get_coop")
    bad = [] if c.get("campaignReplica") is True else [f"client campaignReplica {c.get('campaignReplica')!r}"]
    hb = sorted((b.get("name"), b.get("ownerPlayerName")) for b in bases(geo(host)))
    cb = sorted((b.get("name"), b.get("ownerPlayerName")) for b in bases(geo(client)))
    bad += [] if hb == cb else [f"client bases {cb} != host bases {hb}"]
    hm, cm = missions(host), missions(client)
    bad += [] if hm and hm == cm else [f"client missions {cm} != host missions {hm}"]
    same, s = wait(lambda: checksum(host) == checksum(client) and checksum(host) != {}, CHECKSUM_S, 0.5)
    if not same:
        h, k = checksum(host), checksum(client)
        bad.append(f"world checksums differ after {CHECKSUM_S} s: {[x for x in h if h.get(x) != k.get(x)] or h}")
    bad += [] if q(host, "coop_sides").get("oneWorld") is True else ["host coop_sides.oneWorld not true"]
    return bad, {"hostBases": hb, "clientBases": cb, "hostMissions": hm, "clientMissions": cm, "checksumS": s}


def running_bad(host, client):
    bad = [f"{n} top {top(gc)!r}" for n, gc in (("host", host), ("client", client)) if top(gc) != "GeoscapeState"]
    q(host, "geo_set_speed", idx=1)
    d0 = date(geo(host))
    moved, s = wait(lambda: date(geo(host)) > d0, RUN_S, 0.25)
    bad += [] if moved else [f"host date stayed {d0} for {RUN_S} s at speed index 1"]
    # the host's step is on its way for some milliseconds, and the read above can fall right into them
    for _ in range(5):
        h1, c, h2 = date(geo(host)), date(geo(client)), date(geo(host))
        if h1 <= c <= h2:
            break
        time.sleep(0.05)
    bad += [] if h1 <= c <= h2 else [f"client date {c} outside the host reads {h1} .. {h2}"]
    q(host, "geo_set_speed", idx=0)
    return bad, {"d0": d0, "movedS": s, "host": [h1, h2], "client": c}


def globe_bad(client):
    gp, b = q(client, "globe_point"), find_base(geo(client))
    if b is None or gp.get("cenLon") is None:
        return [f"no globe centre ({gp}) or no {BASE} on the client"], {"globe": gp}
    d = ang(gp["cenLon"], gp["cenLat"], b["lon"], b["lat"])
    return ([] if d <= GLOBE_RAD else [f"globe centre {gp['cenLon']:.4f}, {gp['cenLat']:.4f} is {d:.3f} rad from "
                                       f"{BASE} at {b['lon']:.4f}, {b['lat']:.4f} (want <= {GLOBE_RAD})"]), \
        {"globe": [gp.get("cenLon"), gp.get("cenLat")], "base": [b.get("lon"), b.get("lat")], "rad": round(d, 4)}


def press_through(host, client):
    """Press RESUME on whichever host wait dialog (60 / 62) is on top until the host's top is GeoscapeState with no
    CoopState on its stack. Returns (codes pressed, done, seconds)."""
    codes, t0 = [], time.time()
    while time.time() - t0 < PRESS_S:
        close_profiles(host, client)
        st = stack(host)
        if st and st[-1] == "GeoscapeState" and "CoopState" not in st:
            return codes, True, round(time.time() - t0, 2)
        d = dialog(host)
        if st and st[-1] == "CoopState" and d.get("code") in (WAIT_BASES, WAIT_PLAYERS) and d.get("backVisible") is True:
            q(host, "coop_dialog_back")
            codes.append(d.get("code"))
            time.sleep(0.5)
        time.sleep(0.2)
    return codes, False, round(time.time() - t0, 2)


def wait_drop(host):
    """After the client is killed: wait until the host shows the drop (a reconnect title or a second dialog), then
    settle 1 s. Returns what the wait saw."""
    def seen():
        d, n = dialog(host), dialogs(host)
        return {"dialog": d, "count": n} if (RECONNECT in (d.get("title") or "") or (n.get("all") or 0) >= 2) else None
    r, s = wait(seen, DROP_S, 0.2)
    time.sleep(1.0)
    return {"matched": r is not None, "s": s}


def new_client(row, label, key):
    c = GameClient("client", None, make_user_dir(f"pvpha_{row.name}_{label}"))
    row.client = c
    c.spawn(); c.connect()
    c.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": CLIENT})
    return c


def after_resume_cells(row, merged, naming, label=""):
    host, client = row.host, row.client
    bad, ev = month_zero_bad(host, merged, naming)
    row.ev["monthZero" + label] = ev
    row.check("month_zero_once", bad, f"host month 0, funds {ev['funds']} = {merged.get('funds')} - "
              f"({merged.get('monthly')} - {merged.get('personnel')}), {ev['withCraft']} soldiers with a craft, "
              f"missions {ev['missions']}")
    bad, ev = one_world_bad(host, client)
    row.ev["oneWorld" + label] = ev
    row.check("one_world", bad, f"client a replica of the host's world: bases {ev['hostBases']}, missions "
              f"{ev['hostMissions']}, checksums equal after {ev['checksumS']} s, host oneWorld")
    return ev


def finish_start(row, steps):
    """Run the fixture's steps to their end (both machines on the geoscape)."""
    for _ in steps:
        pass


# ---------------------------------------------------------------- rows
def row_new_start(row):
    host, client = boot(row)
    steps = start_steps(row, KEYS[row.name])
    hs, cs = side(host), side(client)
    row.ev.update(windowHost=hs, windowClient=cs)
    names = [b["name"] for b in hs["bases"]]
    d = hs["dialog"]
    bad = [] if not hs["bases"] else [f"host holds {len(hs['bases'])} bases {names} (want 0)"]
    bad += [f"a base named {ALIEN_HQ}"] if ALIEN_HQ in names else []
    bad += [] if hs["monthsPassed"] == -1 else [f"monthsPassed {hs['monthsPassed']!r} (want -1)"]
    bad += [] if hs["stack"][-1:] == ["CoopState"] and d.get("code") == WAIT_BASES else \
        [f"top {hs['stack'][-1:]} code {d.get('code')!r} (want CoopState {WAIT_BASES})"]
    bad += [] if d.get("saveQuitVisible") is True and d.get("abandonVisible") is True and d.get("backVisible") is False \
        else [f"buttons save&quit {d.get('saveQuitVisible')} abandon {d.get('abandonVisible')} back "
              f"{d.get('backVisible')} (want shown, shown, hidden)"]
    bad += [] if d.get("title") == TITLE_WAIT else [f"title {d.get('title')!r} (want {TITLE_WAIT!r})"]
    row.check("window_host", bad, f"0 bases, month -1, the {WAIT_BASES} titled {TITLE_WAIT!r} with "
              "SAVE & QUIT and ABANDON, no back button")
    bad = [] if cs["stack"][-1:] == ["BuildNewBaseState"] else [f"client top {cs['stack'][-1:]}"]
    bad += ["NewGameState on the client's stack"] if "NewGameState" in cs["stack"] else []
    bad += [] if cs["difficulty"] == hs["difficulty"] and cs["difficulty"] is not None else \
        [f"client difficulty {cs['difficulty']!r} != host {hs['difficulty']!r}"]
    row.check("window_client", bad, f"client BuildNewBaseState, no NewGameState, difficulty {cs['difficulty']}")

    if next(steps) != "named":
        raise RuntimeError("second step is not named")
    naming = at_naming(client)
    row.ev["naming"] = naming
    mbad, merged, ms = wait_merged(host, naming)
    row.ev.update(merged=merged, mergedS=ms)
    row.check("merged", mbad, f"host {BASE} owned by {CLIENT}, the client's point, soldiers and crafts, month -1, "
              f"the {WAIT_BASES} ready after {ms} s")
    no_faction_cell(row, mbad)
    cs = side(client)
    row.ev["hold"] = cs
    bad = [] if cs["stack"][-1:] == ["CoopState"] and cs["dialog"].get("code") == CLIENT_HOLD else \
        [f"client top {cs['stack'][-1:]} code {cs['dialog'].get('code')!r} (want CoopState {CLIENT_HOLD})"]
    bad += [] if cs["monthsPassed"] == -1 else [f"client monthsPassed {cs['monthsPassed']!r} (want -1)"]
    row.check("client_hold", bad, f"client holds in the {CLIENT_HOLD}, its world at month -1")

    if next(steps) != "resumed":
        raise RuntimeError("third step is not resumed")
    finish_start(row, steps)
    after_resume_cells(row, merged, naming)
    bad, ev = running_bad(host, client)
    row.ev["running"] = ev
    row.check("running", bad, f"both on the geoscape; host date moved after {ev['movedS']} s; client date {ev['client']}"
              f" within the host reads")
    bad, ev = globe_bad(client)
    row.ev["globe"] = ev
    row.check("globe_view", bad, f"client globe centre {ev.get('rad')} rad from {BASE}")


def row_client_drop_before_placement(row):
    host, client = boot(row)
    key = KEYS[row.name]
    start_steps(row, key)
    client.kill()
    row.ev["drop"] = wait_drop(host)
    hs, n = side(host), dialogs(host)
    row.ev.update(afterDrop=hs, dialogsAfterDrop=n)
    bad = [] if n.get("all") == 1 and n.get("60") == 1 else [f"host co-op dialogs {n} (want exactly one, the "
                                                              f"{WAIT_BASES})"]
    row.check("no_freeze", bad, f"host holds one co-op dialog, the {WAIT_BASES} ({hs['stack']})")
    t = hs["dialog"].get("title") or ""
    row.check("drop_title", [] if RECONNECT in t and hs["dialog"].get("code") == WAIT_BASES else
              [f"host dialog code {hs['dialog'].get('code')!r} title {t!r} (want the {WAIT_BASES} with {RECONNECT!r})"],
              f"the {WAIT_BASES} reads {t!r}")

    c = new_client(row, "rejoin", key)
    popups = []  # the machines whose join popup was closed

    def placement():
        popups.extend(close_profiles(host, c))
        return top(c) == "BuildNewBaseState"

    def host_popup_closed():
        popups.extend(close_profiles(host))
        return host in popups
    on, s = wait(placement, REJOIN_S)
    busy = log_count(c, ["load_progress_busy"])
    row.ev.update(rejoinS=s, rejoinStack=stack(c), rejoinHost=side(host))
    bad = [] if on else [f"client not on BuildNewBaseState within {REJOIN_S} s ({stack(c)})"]
    bad += [f"{busy} load_progress_busy lines in the client log"] if busy else []
    row.check("rejoin_placement", bad, f"rejoined client on BuildNewBaseState after {s} s, no load_progress_busy")
    if not on:
        raise RuntimeError("the rejoined client never reached base placement")
    # The host answers the join first and opens its join popup after that, so the client can be on its placement before
    # the popup is up. Over the wait dialog the popup keeps the client's base from merging: wait until it was closed.
    shown, ps = wait(host_popup_closed, POPUP_S)
    row.ev["hostPopupS"] = ps
    if not shown:
        raise RuntimeError(f"the host's join popup did not show within {POPUP_S} s ({stack(host)})")
    place_base(c)
    naming = at_naming(c)
    row.ev["naming"] = naming
    mbad, merged, ms = wait_merged(host, naming)
    early = log_count(c, ["campaign_begun"])
    cm = geo(c).get("monthsPassed")
    row.ev.update(merged=merged, mergedS=ms, earlyBegun=early, clientMonthBeforeResume=cm)
    row.check("no_early_release", ([] if cm == -1 else [f"client monthsPassed {cm!r} before the host's RESUME"]) +
              ([f"{early} campaign_begun lines in the client log before the host's RESUME"] if early else []),
              "client world at month -1 and no campaign_begun before the host's RESUME")
    row.check("merged", mbad, f"host {BASE} owned by {CLIENT}, the client's point, soldiers and crafts, month -1, the "
              f"{WAIT_BASES} ready after {ms} s")
    codes, done, ps = press_through(host, c)
    up, us = wait(lambda: top(c) == "GeoscapeState", GEO_S)
    row.ev.update(pressed=codes, pressDone=done, pressS=ps, clientGeoS=us, clientStack=stack(c))
    if not (done and up):
        raise RuntimeError(f"press through {codes} done {done}; client top {top(c)!r}")
    after_resume_cells(row, merged, naming)


def row_client_drop_after_merge(row):
    host, client = boot(row)
    key = KEYS[row.name]
    steps = start_steps(row, key)
    if next(steps) != "named":
        raise RuntimeError("second step is not named")
    naming = at_naming(client)
    mbad, merged, ms = wait_merged(host, naming)
    row.ev.update(naming=naming, merged=merged, mergedS=ms, mergedProblems=mbad)
    client.kill()
    row.ev["drop"] = wait_drop(host)
    hs = side(host)
    row.ev.update(afterDrop=hs, dialogsAfterDrop=dialogs(host))
    c = new_client(row, "rejoin", key)
    codes, done, ps = press_through(host, c)
    up, us = wait(lambda: top(c) == "GeoscapeState" and find_base(geo(c)) is not None, REJOIN_S)
    row.ev.update(pressed=codes, pressDone=done, pressS=ps, clientGeoS=us, clientAfter=side(c), hostAfter=side(host))
    row.check("rejoin_after_merge", [] if up else [f"client top {top(c)!r}, {BASE} in its world "
                                                   f"{find_base(geo(c)) is not None} after {REJOIN_S} s"],
              f"rejoined client on the geoscape with {BASE} after {us} s (host pressed {codes})")
    if not done:
        raise RuntimeError(f"the host never got back to a clean geoscape (pressed {codes}, stack {stack(host)})")
    ev = after_resume_cells(row, merged, naming)
    bad, mz = month_zero_runs_bad(host, c, ev["hostMissions"], ev["clientMissions"])
    row.ev["monthZeroRuns"] = mz
    row.check("no_local_month_zero", bad, f"host ran month zero {mz['hostRuns']} time, client {mz['clientRuns']}; "
              f"client alien missions {mz['clientMissions']} = the host's")


def states_of(gc):
    return stack(gc)


def settle_top(gc, before, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        t = top(gc)
        if t != before:
            return t
        time.sleep(0.05)
    return top(gc)


def click_base(gc, scale, bx, by):
    gc.ok({"cmd": "inject_input", "kind": "click", "x": int(bx * scale[0]), "y": int(by * scale[1])})


def place_custom_base(gc):
    """Place the lift and every start facility through the real screens (the start facility list closes only once it
    is empty). Returns the number of start facilities placed."""
    if top(gc) != "PlaceLiftState":
        raise RuntimeError(f"lift screen not on top: {stack(gc)}")
    r = gc.ok({"cmd": "click_widget"})          # the BaseView is the first interactive surface; its centre is (3, 3)
    scale = (r["winX"] / r["baseX"], r["winY"] / r["baseY"])
    gc.wait_for(f"{gc.name} start facility list", lambda: top(gc) == "SelectStartFacilityState" or None, timeout=20,
                interval=0.1)
    cells = sorted(((x, y) for x in range(6) for y in range(6) if (x, y) != (3, 3)),
                   key=lambda c: (abs(c[0] - 3) + abs(c[1] - 3), c))
    placed, tries = 0, 0
    while top(gc) == "SelectStartFacilityState" and tries < 300:
        for cell in list(cells):
            if top(gc) != "SelectStartFacilityState":
                break
            tries += 1
            click_base(gc, scale, *FACILITY_ROW0)
            if settle_top(gc, "SelectStartFacilityState") != "PlaceStartFacilityState":
                continue
            click_base(gc, scale, GRID_LEFT + cell[0] * CELL + CELL // 2, GRID_TOP + cell[1] * CELL + CELL // 2)
            t = settle_top(gc, "PlaceStartFacilityState")
            if t == "ErrorMessageState":
                gc.cmd({"cmd": "dismiss_popup"})
                settle_top(gc, t)
                continue
            placed += 1
            cells.remove(cell)
    if top(gc) == "SelectStartFacilityState":
        raise RuntimeError(f"start facility list still open after {placed} placements ({tries} tries)")
    return placed


def close_base_screens(gc):
    """Leave the base view and close popups until the geoscape or a co-op dialog is on top."""
    def step():
        t = top(gc)
        if t in ("GeoscapeState", "CoopState"):
            return True
        if t == "BasescapeState":
            q(gc, "leave_base")
        else:
            q(gc, "dismiss_popup")
        return None
    return wait(step, 30, 0.3)


def facilities(gc, name=BASE):
    b = find_base(geo(gc)) if name == BASE else None
    return sorted((f["type"], f["x"], f["y"], f["buildTime"]) for f in (b or {}).get("facilities") or [])


def row_custom_initial_base(row):
    host, client = boot(row, client_opts={"customInitialBase": "true"})
    steps = start_steps(row, KEYS[row.name])
    if next(steps) != "named":
        raise RuntimeError("second step is not named")
    naming = at_naming(client)
    row.ev.update(naming=naming, afterNaming=side(client))
    err = None
    try:
        row.ev["startFacilities"] = place_custom_base(client)
        row.ev["closed"] = close_base_screens(client)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {str(e)[:300]}"
    mine = facilities(client)
    row.ev.update(driveError=err, clientFacilities=mine, clientAfterScreens=side(client))
    sends = log_count(client, SEND_LINES)
    if err:
        row.cell("custom_merged", False, f"blocked: the client's base screens could not be driven ({err})")
    else:
        def held():
            hf = facilities(host)
            want = {(t, x, y) for t, x, y, _ in mine}
            have = {(t, x, y) for t, x, y, _ in hf}
            extra = [f for f in hf if f[3] > 0 and (f[0], f[1], f[2]) not in want]
            return (want <= have and any(t == LIFT for t, _, _ in have) and not extra and want) or None
        ok, s = wait(held, MERGE_S, 0.5)
        hf = facilities(host)
        row.ev.update(hostFacilities=hf, customS=s)
        row.check("custom_merged", [] if ok else [f"host {BASE} facilities {hf} (client's when its screens closed {mine})"],
                  f"host {BASE} holds the client's {len(mine)} facilities with the lift after {s} s")
    sends = log_count(client, SEND_LINES)
    row.check("custom_one_send", [] if sends == 1 else [f"{sends} base sends in the client log (want 1)"],
              "the client sent its base once")
    _, merged, ms = wait_merged(host, naming)
    row.ev.update(merged=merged, mergedS=ms)
    if next(steps) != "resumed":
        raise RuntimeError("third step is not resumed")
    finish_start(row, steps)
    after_resume_cells(row, merged, naming)


ROWS = {
    "new_start": (row_new_start, ["window_host", "window_client", "merged", "no_faction", "client_hold",
                                  "month_zero_once", "one_world", "running", "globe_view"]),
    "client_drop_before_placement": (row_client_drop_before_placement,
                                     ["no_freeze", "drop_title", "rejoin_placement", "no_early_release",
                                      "merged", "month_zero_once", "one_world"]),
    "client_drop_after_merge": (row_client_drop_after_merge,
                                ["rejoin_after_merge", "month_zero_once", "one_world", "no_local_month_zero"]),
    "custom_initial_base": (row_custom_initial_base, ["custom_merged", "custom_one_send", "month_zero_once",
                                                      "one_world"]),
}


def run_rows(rows, wanted, title):
    unknown = [r for r in wanted if r not in rows]
    if unknown:
        print(f"unknown rows {unknown}; rows are {list(rows)}")
        sys.exit(2)
    t0 = time.time()
    for name in wanted:
        fn, cells = rows[name]
        row = Row(name, cells)
        t_row = time.time()
        err = None
        try:
            fn(row)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:400]}"
            print(f"CAPTURE {name}: {err}; host {side(row.host) if row.host else None}; client "
                  f"{side(row.client) if row.client else None}", flush=True)
        row.ev["wallS"] = round(time.time() - t_row, 1)
        row.finish(err)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== {title}: {passed}/{len(RESULTS)} cells PASS, wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    run_rows(ROWS, sys.argv[1:] or list(ROWS), "host plays the aliens: the start on the host's one world")
