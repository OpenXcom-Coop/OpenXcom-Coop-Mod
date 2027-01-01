"""A co-op host save while the X-COM player names a base, where the host plays the aliens (game mode 3).
The host runs the one world and the X-COM client is its replica, so a host save never asks the client for anything: it
is written at once, and the client's naming window is never covered by a wait dialog. A base being named is not in the
world yet: the first base reaches the host once it is named, a later base once its access lift is placed. A host save
made while the client names its first base therefore holds no base, and it resumes as a new start: the client places
its base again and the host waits in its base wait dialog (60).
One boot (dirs save_naming_host / save_naming_client): spawn + connect both; pvp_fixture.start_pvp_campaign_steps(KEY,
alien_player="host") up to its "started" step (the client on BuildNewBaseState, the host on the 60).
"Growth" = new crash_*.log files in this harness slot's crash folder (harness.CRASH_DIR, both machines) whose text holds
"Error in loopData" (each file read once).
  Row first_base  the client picks its first base's point (place_first_base at LAND_LON / LAND_LAT, else FALLBACK, with
         confirm false: the naming window stays open); the host presses SAVE & QUIT on the 60 and saves as SAVE.
    first_file         SAVE.sav holds 0 bases, monthsPassed -1, coop_gamemode 3, no_bases false, no coopClientSaves, no
                       AlienHQ.
    first_client_left  the host is on its main menu; the client shows a co-op dialog, then its main menu, within MENU_S.
    first_resume       both resume SAVE.sav (the host's menu load, host window, the client's join, the real RESUME
                       CAMPAIGN button): the client's top is BuildNewBaseState within RESUME_S with no world loaded
                       first, and the host's top is the 60 with RESUME hidden.
    first_named        the client picks its point again, types NEWNAME by real key presses and clicks OK: within MERGE_S
                       the host's world holds exactly one base, named NEWNAME, owned by ClientPlayer, and the 60 shows
                       RESUME.
    first_calm         growth over the row is 0.
         Then the host presses RESUME until both machines are on the geoscape; geo.slow_clock; geo.drain_popups; the
         client's window mapping from INTERCEPT + its CANCEL (real clicks).
  Row second_base  funds FUNDS on both machines (a change on the host alone desyncs the replica); client BASES, BUILD NEW
         BASE, ONE real globe click at LAND_PICK (globe_point), OK -> BaseNameState; host save_game_ui {type: quick}
         (the geoscape's quick save); both machines polled every POLL s for HOLD_S; then NAME2 by real key presses, OK,
         a real click on LIFT_TILE.
    second_naming      the save is written at once (_quick_.asav newer than the trigger within SAVE_S) and the host's
                       stack holds no co-op dialog at any poll; the client's top at +HOLD_S is BaseNameState and no poll
                       saw a CoopState on its stack; after the OK and the lift click the host's world holds a base named
                       NAME2 owned by ClientPlayer within MERGE_S and the client's world lists it; growth over the row
                       is 0.
Real key presses type each name and real clicks drive the second base's screens; the first base's point, the start,
SAVE & QUIT, the resume and the quick save go through test commands. One EVIDENCE line per row, one PASS / FAIL line per cell, then the row verdict; a precondition
miss ends its row (later cells "not reached") with ONE CAPTURE line; a missed first_base blocks second_base; a boot
miss fails every cell "boot". The END line counts every new crash file by kind (loopData, other, Unhandled, .dmp).
ONE foreground run, no skip; exit 0 only when every cell passes, else 2.
Run: python tools/coop_test/test_save_during_naming.py   (OXC_HARNESS_SLOT selects the harness slot)"""
import glob, json, math, os, sys, time  # noqa: E401

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import harness  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
import test_pvp_host_aliens_resume as HR  # noqa: E402
import test_pvp_host_aliens_start as HA  # noqa: E402
from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT  # noqa: E402

SILENT_SKIP = "waits for the base of its one client"

KEY, RELOAD_KEY = "49235", "49236"          # the lobby keys: the start, the resume
CLIENT = "ClientPlayer"
FALLBACK = (0.706, -0.507)                  # pvp_fixture's fallback land point
SAVE = "save_naming"
NEWNAME, NAME2 = "hnew", "hsec"             # lowercase: inject_input key = unicode sym
FUNDS = 50000000
LIFT_TILE = (2, 2)                          # BaseView tile: base (80, 88) in the 192 x 192 view at (0, 8), 32 px tiles
HOLD_S, SAVE_S, MERGE_S, MENU_S, RESUME_S, STATE_S, POLL = 5.0, 3.0, 15.0, 60.0, 60.0, 5.0, 0.2
WAIT_BASES = 60
QK = "_quick_.asav"
ROWS = (("first_base", ("first_file", "first_client_left", "first_resume", "first_named", "first_calm")),
        ("second_base", ("second_naming",)))
# No cell waits for the client's answer to a host save request: a host on one world writes its own world at once.
# No cell reads the client's world inside the host's save: the typed name is read from the host's world.
# No forced stream key miss row: no client stream answers a host save.
OKRC = (0, 1, 3221226505, -1073740791, 3221225477)
T0 = [time.time()]

class Stop(Exception):  # a precondition missed: the row ends here
    pass

# ----- probes and real input -----
def js(v): return json.dumps(v, sort_keys=True, default=str)
def now(): return round(time.time() - T0[0], 2)
def alive(gc): return gc is not None and gc.proc is not None and gc.proc.poll() is None
def q(gc, obj):
    try:
        return gc.cmd(obj)
    except Exception as e:  # noqa: BLE001
        return {"error": ("%s: %s" % (type(e).__name__, e))[:200]}
def stk(gc):
    r = q(gc, {"cmd": "get_state"})
    return [s.split("::")[-1] for s in r["states"]] if "states" in r else ["probe failed: %s" % r.get("error")]
def top(gc): return (stk(gc) or [None])[-1]
def dlg(gc):
    r = q(gc, {"cmd": "coop_dialog_info"})
    return {k: r.get(k) for k in ("present", "code", "title", "backText", "backVisible", "error") if k in r}
def code(gc): return dlg(gc).get("code")
def census(gc):
    g = q(gc, {"cmd": "geo_state"})
    bl = [[b.get("coopBaseId"), b.get("name"), bool(b.get("coopIcon")), bool(b.get("coopBase")), round(b.get("lon", 0), 5),
           round(b.get("lat", 0), 5), b.get("ownerPlayerName")] for b in g.get("bases", [])]
    return {"bases": bl, "funds": g.get("funds"), "worldFunds": g.get("worldFunds"), "monthsPassed": g.get("monthsPassed"),
            "stack": stk(gc), "error": g.get("error")}
def named(c, name): return [b for b in c["bases"] if b[1] == name]
def cpu():
    c = harness.cpu_load()
    return {"t": time.strftime("%H:%M:%S"), "cpu": harness.cpu_text(c["cpu"]), "wardogs": str(len(c["wardogs"]))}
def logl(gc):
    p = os.path.join(gc.user_dir, "openxcom.log")
    return open(p, encoding="utf-8", errors="replace").read().splitlines() if os.path.exists(p) else []
def cw(gc, match, settle=1.0, ready=False):
    if ready:  # a POPUP window (InterceptState) drops a click on a hidden button
        session.wait_widget_ready(gc, match)
    r = q(gc, {"cmd": "click_widget", "match": match})
    time.sleep(settle)
    return {"match": match, "ok": r.get("ok"), "err": r.get("error"), "base": [r.get("baseX"), r.get("baseY")],
            "win": [r.get("winX"), r.get("winY")], "after": stk(gc)}
def affine(r1, r2):
    """window = s * base + o per axis, from two click_widget replies (base / window centres)"""
    out = [(r1["win"][i] - r2["win"][i]) / (r1["base"][i] - r2["base"][i]) if r1["base"][i] != r2["base"][i] else None for i in (0, 1)]
    sc = round(out[0] or out[1], 3)
    return (sc, r1["win"][0] - sc * r1["base"][0], sc, r1["win"][1] - sc * r1["base"][1])
def key(gc, sym): return q(gc, {"cmd": "inject_input", "kind": "key", "key": sym})
def click_px(gc, bx, by, sc, until_not, offsets=((0, 0), (1, 0), (0, 1), (-1, 0), (0, -1), (2, 2), (-2, -2))):
    """real clicks at base pixel (bx, by) + offsets through the window mapping until the top leaves `until_not`"""
    tries = []
    for dx, dy in offsets:
        wx, wy = int(round(sc[0] * (bx + dx) + sc[1])), int(round(sc[2] * (by + dy) + sc[3]))
        q(gc, {"cmd": "inject_input", "kind": "click", "x": wx, "y": wy})
        seen, t4 = [], time.time()
        while time.time() - t4 < 1.0:
            t = top(gc)
            e = [t] + ([code(gc)] if t == "CoopState" else [])
            if not seen or seen[-1] != e:
                seen.append(e)
            time.sleep(0.05)
        tries.append({"base": [bx + dx, by + dy], "win": [wx, wy], "seen": seen, "top": top(gc)})
        if tries[-1]["top"] != until_not:
            break
    return tries
def globe(gc, **kw): return q(gc, dict({"cmd": "globe_point"}, **kw))
def dist(a, b): return math.hypot((a[0] - b[0] + math.pi) % (2 * math.pi) - math.pi, a[1] - b[1])
def pick_point(gc, avoid):
    """LAND_PICK: rings 0.20-0.50 rad step 0.05 x 16 around the client's first base, >= 0.15 rad from every base; the point
    and its 8 neighbours at 0.02 rad on land; inside the globe surface (10 px margin, 30 px top)."""
    c = avoid[0]
    for r in (0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50):
        for k in range(16):
            p = (c[0] + r * math.cos(2 * math.pi * k / 16), c[1] + r * math.sin(2 * math.pi * k / 16))
            if any(dist(p, b) < 0.15 for b in avoid):
                continue
            pr = globe(gc, lon=p[0], lat=p[1])
            if not pr.get("land"):
                continue
            nb = [globe(gc, lon=p[0] + dx, lat=p[1] + dy).get("land") for dx in (-0.02, 0, 0.02) for dy in (-0.02, 0, 0.02)]
            if all(nb) and 10 < pr["x"] < pr["globeW"] - 10 and 30 < pr["y"] < pr["globeH"] - 10:
                return {"lon": round(p[0], 5), "lat": round(p[1], 5), "x": pr["x"], "y": pr["y"], "r": r, "k": k}
    return None
def tick(t0, k): time.sleep(max(0.0, t0 + k * POLL - time.time()))
def wait_until(pred, timeout, step=0.1):
    t = time.time()
    while time.time() - t < timeout:
        if pred():
            return round(time.time() - t, 2)
        time.sleep(step)
    return None

# ----- the crash census (both machines write the slot's folder) -----
CACHE = {}
def crashes(): return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))
def kind(p):
    if p.endswith(".dmp"):
        return "dmp"
    if p in CACHE:
        return CACHE[p]
    try:
        with open(p, encoding="utf-8", errors="replace") as fh:
            txt = fh.read()
    except OSError:
        return "unreadable"
    v = "loop" if "Error in loopData" in txt else ("unhandled" if "Unhandled" in txt else "other")
    if v == "loop" or time.time() - os.path.getmtime(p) > 2.0:  # a file still being written is read again later
        CACHE[p] = v
    return v
def growth(since, every=False):
    out = {"loop": 0, "other": 0, "unhandled": 0, "dmp": 0, "unreadable": 0}
    for p in crashes() - since:
        out[kind(p)] += 1
    return out if every else out["loop"]

# ----- the host's save folder -----
def folder(gc):
    out = {}
    for p in glob.glob(os.path.join(gc.user_dir, "xcom1", "*")):
        try:
            if os.path.isfile(p):
                out[os.path.basename(p)] = os.stat(p).st_mtime_ns
        except FileNotFoundError:  # renamed after the listing (the save's .bak -> .asav move)
            pass
    return out
def newer(gc, before):
    f = folder(gc)
    return QK in f and (QK not in before or f[QK] > before[QK])

# ----- rows -----
class Row:
    def __init__(self, x, rid, host, client):
        self.x, self.rid, self.host, self.client, self.res, self.s0, self.trig = x, rid, host, client, {}, crashes(), False
        self.ev = {"t": now(), "cpu": cpu()}
    def cell(self, cid, ok, label):
        self.res[cid] = (bool(ok), label)
    def check(self, cid, bad, good):
        self.cell(cid, not bad, "; ".join(bad) if bad else good)
    def need(self, ok, what):
        if not ok:
            raise Stop(what)
    def finish(self, stop=None):
        calm = self.rid.split("_")[0] + "_calm"
        if self.trig and calm in dict(ROWS)[self.rid] and calm not in self.res:  # a whole-row measure, once the save ran
            g = growth(self.s0, True)
            self.cell(calm, g["loop"] == 0, "growth over the row %s (want loop 0)" % js(g))
        self.ev["tEnd"] = now()
        if stop:
            self.ev["stop"] = stop
        print("EVIDENCE %s: %s" % (self.rid, js(self.ev)), flush=True)
        fails = []
        for cid in dict(ROWS)[self.rid]:
            ok, label = self.res.get(cid, (False, "not reached (%s)" % stop))
            print("%s %s: %s" % ("PASS" if ok else "FAIL", cid, label), flush=True)
            fails += [] if ok else [cid]
        if stop:
            print("CAPTURE %s: %s" % (self.rid, js(capture(self.host, self.client))), flush=True)
        print(("PASS %s" % self.rid) if not fails else ("FAIL %s: %s" % (self.rid, " ".join(fails))), flush=True)
        self.x.fails += fails
        return not fails
def capture(*gcs):
    """every live machine's probes and log tail (the setup failure dump)"""
    out = {}
    for gc in gcs:
        if not alive(gc):
            out[gc.name] = {"alive": False, "rc": gc.proc.poll() if gc.proc else None}
            continue
        w = q(gc, {"cmd": "list_widgets"})
        out[gc.name] = {"get_state": q(gc, {"cmd": "get_state"}), "get_coop": q(gc, {"cmd": "get_coop"}), "dialog": dlg(gc), "geo_state": census(gc),
                        "widgets": [w.get("state")] + [[v.get("text"), v.get("visible")] for v in w.get("widgets", []) if v.get("text")],
                        "log": [ln.split("\t")[-1][:300] for ln in logl(gc)[-15:]]}
    return out
def pick_first(c):
    """place_first_base with the naming window left open; LAND_LON / LAND_LAT, else FALLBACK"""
    for lon, lat in ((LAND_LON, LAND_LAT), FALLBACK):
        r = q(c, {"cmd": "place_first_base", "lon": lon, "lat": lat, "name": NEWNAME, "confirm": False})
        if r.get("ok"):
            return {"lon": lon, "lat": lat}
    return None
def edit_ready(gc):
    """the top state's TextEdit shown: a POPUP window hides its surfaces while it opens, and a hidden TextEdit drops
    key presses"""
    w = q(gc, {"cmd": "list_widgets"}).get("widgets", [])
    return any(str(v.get("type", "")).endswith("::TextEdit") and v.get("visible") and v.get("hidden") is False for v in w)
def type_ok(c, name, ev):
    ev.setdefault("editReadyS", []).append(wait_until(lambda: edit_ready(c), STATE_S, 0.05))
    for ch in name:
        key(c, ord(ch))
        time.sleep(0.08)
    time.sleep(0.4)
    t = time.time()
    ev["nameOk"] = cw(c, "OK", 0.0)["after"][-2:]
    return t
def row_first_base(r):
    h, c, ev = r.host, r.client, r.ev
    ev["pick"] = pick_first(c)
    r.need(ev["pick"] and wait_until(lambda: top(c) == "BaseNameState", STATE_S) is not None,
           "client on BaseNameState after place_first_base (pick %s, stack %s)" % (ev["pick"], stk(c)))
    ev["hostDialog"], ev["sid"] = dlg(h), q(h, {"cmd": "get_coop"}).get("saveID")
    r.need(top(h) == "CoopState" and ev["hostDialog"].get("code") == WAIT_BASES, "host top %s dialog %s (want the %d)"
           % (top(h), ev["hostDialog"], WAIT_BASES))
    cmark = HA.log_mark(c)
    r.trig = True
    HR.save_quit(h, SAVE)
    bad, ev["file"] = HR.start_file_bad(os.path.join(h.user_dir, "xcom1", SAVE + ".sav"))
    r.check("first_file", bad, "%s.sav: 0 bases, month -1, game mode 3, no_bases false, no coopClientSaves, no AlienHQ"
            % SAVE)
    ok, d, cp = HR.client_to_menu(c, cmark)
    ev["clientLeft"] = {"menu": ok, "dialog": d, "pushes": cp[-12:]}
    r.check("first_client_left", ([] if top(h) == "MainMenuState" else ["host top %r" % top(h)]) +
            ([] if d else ["no co-op dialog on the client after the host left"]) +
            ([] if ok else ["client top %r after %s s" % (top(c), MENU_S)]),
            "host on its main menu; client dialog %s, then its main menu" % (d and d.get("code")))
    r.need(ok and not bad, "the saved start or the client's leave failed")
    mark = HR.resume_lobby(r, SAVE + ".sav", RELOAD_KEY)
    def settled():
        HA.close_profiles(h, c)
        t = top(c)
        return t if t in ("BuildNewBaseState", "GeoscapeState") or (t == "CoopState" and code(c) == HA.CLIENT_HOLD) else None
    t, s = HA.wait(settled, RESUME_S, 0.25)
    cp = HA.pushes(c, mark)
    before = cp[:cp.index("BuildNewBaseState")] if "BuildNewBaseState" in cp else cp
    hd = dlg(h)
    ev["resume"] = {"clientTop": t, "s": s, "clientPushes": cp[-20:], "hostStack": stk(h), "hostDialog": hd}
    r.check("first_resume", ([] if t == "BuildNewBaseState" else ["client top %r within %s s (%s)" % (t, RESUME_S, stk(c))]) +
            (["the client loaded a world first (LoadGameState)"] if "LoadGameState" in before else []) +
            ([] if top(h) == "CoopState" and hd.get("code") == WAIT_BASES and hd.get("backVisible") is False else
             ["host top %s dialog %s (want the %d, RESUME hidden)" % (top(h), hd, WAIT_BASES)]),
            "client on BuildNewBaseState after %s s, no world loaded first; host waits in the %d, not ready" % (s, WAIT_BASES))
    r.need(t == "BuildNewBaseState", "the resumed client is not placing a base (top %r)" % t)
    ev["pick2"] = pick_first(c)
    r.need(ev["pick2"] and wait_until(lambda: top(c) == "BaseNameState", STATE_S) is not None,
           "resumed client on BaseNameState after place_first_base (pick %s, stack %s)" % (ev["pick2"], stk(c)))
    type_ok(c, NEWNAME, ev)
    seen = {}
    def merged():
        hc, hd = census(h), dlg(h)
        seen.update(host=hc, dialog=hd)
        return (len(hc["bases"]) == 1 and named(hc, NEWNAME) and named(hc, NEWNAME)[0][6] == CLIENT
                and hd.get("code") == WAIT_BASES and hd.get("backVisible") is True)
    ev["mergedS"] = wait_until(merged, MERGE_S, 0.25)
    ev["merged"] = seen
    r.check("first_named", [] if ev["mergedS"] is not None else ["host bases %s dialog %s after %s s (want one base %r "
                                                                 "owned by %s, the %d with RESUME shown)"
                                                                 % (seen.get("host", {}).get("bases"), seen.get("dialog"),
                                                                    MERGE_S, NEWNAME, CLIENT, WAIT_BASES)],
            "host world holds %s after %s s; the %d shows RESUME" % (seen["host"]["bases"], ev["mergedS"], WAIT_BASES))
    r.need(ev["mergedS"] is not None, "the first base never reached the host's world")
    codes, done, ps = HA.press_through(h, c)
    up = wait_until(lambda: top(c) == "GeoscapeState", HA.GEO_S, 0.2)
    ev["pressed"] = {"codes": codes, "done": done, "s": ps, "clientGeoS": up}
    r.need(done and up is not None, "press through %s done %s, client top %r" % (codes, done, top(c)))
def to_geo(r):
    """both machines on the geoscape: slow clock, popups drained, the client's window mapping (INTERCEPT + CANCEL)"""
    h, c = r.host, r.client
    geo.slow_clock(h, c)
    time.sleep(2.0)
    r.ev["drain"] = [str(geo.drain_popups(gc))[:120] for gc in (h, c)]
    r.aff = affine(cw(c, "INTERCEPT", 0.6), cw(c, "CANCEL", 0.6, ready=True))
    r.ev["aff"] = r.aff
def to_name(r):
    """client: BASES, BUILD NEW BASE, ONE real globe click at LAND_PICK, OK -> BaseNameState"""
    c, ev = r.client, r.ev
    ev["bases"], ev["newBase"] = cw(c, "BASES")["after"], cw(c, "NEW BASE")["after"]
    r.need(top(c) == "BuildNewBaseState", "client top %s after BUILD NEW BASE" % top(c))
    cc = census(c)
    pick = ev["LAND_PICK"] = pick_point(c, [(x[4], x[5]) for x in cc["bases"]])
    r.need(pick, "no land point for LAND_PICK")
    ev["globeClick"] = [t["top"] for t in click_px(c, pick["x"], pick["y"], r.aff, "BuildNewBaseState")]
    r.need(top(c) == "ConfirmNewBaseState", "client top %s after the globe click" % top(c))
    ev["confirmOk"] = cw(c, "OK")["after"][-1:]
    r.need(top(c) == "BaseNameState", "client top %s after the confirm OK (want BaseNameState)" % top(c))
def watch(r, t0, secs, trace, codes, stop=None):
    """poll both machines every POLL s until t0 + secs; trace = changes of [host tail, its co-op code, client tail, its
    co-op code]"""
    k = 0
    while time.time() - t0 < secs and not (stop and stop()):
        k += 1
        tick(t0, k)
        hs, cs = stk(r.host), stk(r.client)
        hc = code(r.host) if "CoopState" in hs else None
        cc = code(r.client) if "CoopState" in cs else None
        codes["host"].add(hc)
        codes["client"].add(cc)
        e = [hs[-2:], hc, cs[-2:], cc]
        if not trace or trace[-1][1:] != e:
            trace.append([round(time.time() - t0, 2)] + e)
def row_second_base(r):
    h, c, ev = r.host, r.client, r.ev
    to_geo(r)
    ev["setFunds"] = [q(gc, {"cmd": "set_funds", "value": FUNDS}).get("funds") for gc in (h, c)]
    to_name(r)
    before = ev["before"] = folder(h)
    r.trig, t_trig = True, time.time()
    ev["trigger"] = q(h, {"cmd": "save_game_ui", "type": "quick"}).get("ok")
    trace, codes, saved = [], {"host": set(), "client": set()}, {}
    def check():
        if "s" not in saved and newer(h, before):
            saved["s"] = round(time.time() - t_trig, 2)
        return False  # the whole HOLD_S is watched
    watch(r, t_trig, HOLD_S, trace, codes, check)
    cs = stk(c)
    bad = [] if saved.get("s") is not None and saved["s"] <= SAVE_S else ["%s newer than the trigger after %s s (want "
                                                                          "<= %s)" % (QK, saved.get("s"), SAVE_S)]
    bad += [] if codes["host"] == {None} else ["host co-op dialogs seen %s (want none)" % sorted(x for x in codes["host"] if x)]
    bad += [] if cs[-1:] == ["BaseNameState"] else ["client top at +HOLD_S %s (want BaseNameState)" % cs[-3:]]
    bad += [] if codes["client"] == {None} else ["client co-op dialogs seen %s (want none)"
                                                 % sorted(x for x in codes["client"] if x is not None)]
    ev["hold"] = {"trace": trace, "saveS": saved.get("s"), "clientStack": cs[-3:], "growth": growth(r.s0, True)}
    if cs[-1:] == ["BaseNameState"]:
        type_ok(c, NAME2, ev)
        lifted = None
        if wait_until(lambda: top(c) == "PlaceLiftState", STATE_S) is not None:
            ev["lift"] = [t["top"] for t in click_px(c, LIFT_TILE[0] * 32 + 16, 8 + LIFT_TILE[1] * 32 + 16, r.aff,
                                                     "PlaceLiftState", offsets=((0, 0),))]
            lifted = wait_until(lambda: "PlaceLiftState" not in stk(c), STATE_S)  # the lift sends the base to the host
        ev["lifted"] = lifted
        seen = {}
        def placed():
            hc, cc = census(h), census(c)
            seen.update(host=named(hc, NAME2), client=named(cc, NAME2))
            return seen["host"] and seen["host"][0][6] == CLIENT and seen["client"]
        ev["namedS"] = wait_until(placed, MERGE_S, 0.25) if lifted is not None else None
        ev["named"] = seen
        bad += [] if lifted is not None else ["client stack %s after the name's OK and the lift click (want the lift "
                                              "placed)" % stk(c)[-2:]]
        bad += [] if ev["namedS"] is not None else ["host bases named %r %s, client %s (want one owned by %s, listed on "
                                                    "the client)" % (NAME2, seen.get("host"), seen.get("client"), CLIENT)]
    else:
        bad.append("not reached: no %r typed (client top %s)" % (NAME2, cs[-1:]))
    g = ev["growth"] = growth(r.s0, True)
    bad += [] if g["loop"] == 0 else ["growth over the row %s (want loop 0)" % js(g)]
    r.check("second_naming", bad, "%s written %s s after the trigger, no co-op dialog on either machine; the client "
            "named its base through the save; the host's world holds %s owned by %s after %s s; growth %s"
            % (QK, saved.get("s"), NAME2, CLIENT, ev.get("namedS"), js(g)))

class X:  # the file's run state: failing cells, every process's alive-until-shutdown record
    def __init__(self): self.fails, self.alive = [], []
def run(x):
    host = GameClient("host", None, make_user_dir("save_naming_host"))
    client = GameClient("client", None, make_user_dir("save_naming_client"))
    procs = [host, client]
    try:
        ev = {"key": KEY, "slot": harness.HARNESS_SLOT, "cpu": cpu(), "t": now()}
        try:
            for gc in (host, client):
                gc.spawn()
                gc.connect(timeout=240)
            step = next(PF.start_pvp_campaign_steps(host, client, KEY, alien_player="host"))
            ev.update(step=step, host=census(host), client=census(client), hostDialog=dlg(host))
            ok = step == "started" and top(client) == "BuildNewBaseState" and ev["hostDialog"].get("code") == WAIT_BASES
        except Exception as e:  # noqa: BLE001 - a boot that raises is a boot miss
            ok, ev["error"] = False, ("%s: %s" % (type(e).__name__, e))[:400]
        print("EVIDENCE boot: %s" % js(ev), flush=True)
        if not ok:
            print("CAPTURE boot: %s" % js(capture(host, client)), flush=True)
            for rid, cs in ROWS:
                for cid in cs:
                    print("FAIL %s: boot" % cid, flush=True)
                    x.fails.append(cid)
                print("FAIL %s: boot" % rid, flush=True)
            return
        go = True
        for rid, fn in (("first_base", row_first_base), ("second_base", row_second_base)):
            r = Row(x, rid, host, client)
            if not go:
                r.finish("blocked: first_base did not reach the geoscape")
                continue
            try:
                fn(r)
                r.finish()
            except Stop as e:
                r.finish(str(e))
                go = False
            except Exception as e:  # noqa: BLE001 - an unexpected exception ends the row like a precondition miss
                r.finish("exception %s: %s" % (type(e).__name__, str(e)[:300]))
                go = False
    finally:
        for gc in (client, host):
            rec = [gc.name, alive(gc)]
            try:
                if alive(gc):
                    gc.shutdown(expected_returncodes=OKRC)
                rec.append(gc.proc.poll() if gc.proc else None)
            except Exception as e:  # noqa: BLE001
                rec.append(str(e)[:200])
            x.alive.append(rec)
def main():
    x, crash0 = X(), crashes()
    T0[0] = time.time()
    run(x)
    new = crashes() - crash0
    kinds = {}
    for p in new:
        kinds[kind(p)] = kinds.get(kind(p), 0) + 1
    print("EVIDENCE END: %s" % js({"newCrashByKind": kinds, "dmp": sorted(os.path.basename(p) for p in new if p.endswith(".dmp")),
                                   "aliveAndShutdownRc": x.alive, "crashDir": harness.CRASH_DIR, "cpu": cpu()}), flush=True)
    cl = [cid for _r, cs in ROWS for cid in cs]
    print("SUMMARY test_save_during_naming: %d/%d cells pass; failing %s; wall %.1f s"
          % (len(cl) - len(set(x.fails)), len(cl), sorted(set(x.fails)) or "none", now()), flush=True)
    return 0 if not x.fails else 2
if __name__ == "__main__":
    sys.exit(main())
