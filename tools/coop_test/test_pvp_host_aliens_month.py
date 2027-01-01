"""PvP campaign where the host plays the aliens (game mode 3): the host's month on the host's one world.

The X-COM client is a replica: it never autosaves (the host saves the one world on days 10 and 20). A Geoscape event
with no owner is X-COM's: it fires in the host's world, its reward lands there, and only the X-COM client shows its
window. At the month end there is one wallet: the alien player's report shows a balance of $1,000 and a finance graph
of $1,000, the X-COM player's report the real balance, and the alien player's machine opens no X-COM medal or psi
training window.

One campaign (lobby key 53333, user dirs pvpha_month_host / pvpha_month_client), both machines with the test mod
Coop_EventSync_Test: pvp_fixture.start_pvp_campaign(alien_player="host"), then the clock at its slowest step, set_seed
241 on both machines and every pending Geoscape event of the host's world pushed 90 days out. A bring-up miss prints
one CAPTURE line and FAILs every cell "blocked: boot".

Rows and cells, in order (machine):
  autosave_days  autosave on (both machines), the host's date set to day 9 22:00, then day 19 22:00, each run at speed
                 index 4 past day 11 / 21. clock_runs (the host's date passes both days), client_no_save (the client
                 pushed no SaveGameState and wrote no file), host_saves (the host pushed SaveGameState at least twice
                 and its _autogeo_ file changed).
  event          the host schedules STR_COOP_EV_CERTAIN with no owner (due in an hour), speed index 2 until it fires.
                 event_client (the client pushed GeoscapeEventState), event_host_quiet (the host pushed none),
                 event_reward (the host's funds rose by the event's 100,000, the client's equal the host's, the event's
                 topic researched in the host's world).
  month_funds    a finished psi lab in XcomBase (built through the client's screens, finished on the host), the date set
                 to the 28th, run until the month rolls; both reports read before any OK. one_wallet (host funds = the
                 client's, not 1,000), alien_balance (host report Balance $1,000 and fundsShown 1000), alien_graph (the
                 host's finance graph balance is 1,000 in every month while its history holds the real values),
                 xcom_balance (the client's report balance = its funds). OK on the client, then on the host:
                 alien_no_lists (control: the client pushed PsiTrainingState; the host pushed neither PsiTrainingState
                 nor CommendationState since the row mark; both back on the Geoscape).

Screens pushed are read from the "[coop-ui] push" lines of each instance's openxcom.log after a mark taken at the row
start. One PASS / FAIL line per cell, one EVIDENCE line per row; every row runs after a failure, and a cell whose
precondition was not reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_month.py
"""

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import harness  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

KEY = "53333"
HOST, CLIENT, BASE = "HostPlayer", "ClientPlayer", "XcomBase"
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_EventSync_Test")
SEED = 241
EVENT_PUSH_MIN = 60 * 24 * 90
EVENT, EVENT_TOPIC, REWARD = "STR_COOP_EV_CERTAIN", "STR_COOP_EV_CERTAIN_TOPIC", 100000
PSI_LAB, PSI_TOPIC = "STR_PSIONIC_LABORATORY", "STR_PSI_LAB"  # the facility and the research that allows it
SHOWN = 1000
GRID = 6
DAY_S, STALL_S, EVENT_S, BUILD_S, MONTH_S, SETTLE_S = 60, 20, 60, 10, 60, 30

RESULTS = []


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


def day(gc):
    t = geo_state(gc).get("time") or {}
    return (t.get("month"), t.get("day"), t.get("hour"))


def wait(pred, timeout, interval=0.2):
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
    r = q(gc, "list_widgets")
    texts = [w.get("text") for w in r.get("widgets") or [] if w.get("text") and w.get("visible") is True
             and not str(w.get("type", "")).endswith("::TextButton")]
    return {"state": str(r.get("state", "")).split("::")[-1], "texts": texts}


def balance(win):
    """(the balance line, its digits after '$') of a monthly report window."""
    for t in win["texts"]:
        if str(t).startswith("Balance"):
            after = t.split("$", 1)[1] if "$" in t else ""
            return t, "".join(ch for ch in after if ch.isdigit() or ch == "-")
    return None, ""


def saves(gc):
    return {p: os.path.getmtime(p) for p in glob.glob(os.path.join(gc.user_dir, "**", "*.*sav"), recursive=True)}


class Campaign:
    def __init__(self):
        self.host = GameClient("host", None, make_user_dir("pvpha_month_host", mods=[MOD]))
        self.client = GameClient("client", None, make_user_dir("pvpha_month_client", mods=[MOD]))
        self.boot_error = None

    def both(self):
        return (self.host, self.client)

    def xbase(self, gc):
        return next((b for b in geo_state(gc).get("bases") or [] if b.get("name") == BASE), None)

    def speed(self, idx):
        for gc in self.both():
            if top(gc) == "GeoscapeState":
                q(gc, "geo_set_speed", idx=idx)

    def drain(self, gc, keep=()):
        t = top(gc)
        if t and t not in ("GeoscapeState", "SaveGameState") + tuple(keep):
            if t == "CoopState":
                return
            q(gc, "dismiss_popup")

    def to_geoscape(self, gc, timeout=SETTLE_S):
        end = time.time() + timeout
        while time.time() < end:
            t = top(gc)
            if t == "GeoscapeState":
                return True
            if t == "BasescapeState":
                q(gc, "leave_base")
            elif t not in ("SaveGameState", "CoopState"):
                q(gc, "dismiss_popup")
            time.sleep(0.2)
        return top(gc) == "GeoscapeState"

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
        print(f"EVIDENCE boot: {json.dumps({'cpu': safe(cpu_load), 'pinned': pinned})}", flush=True)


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


def row_autosave_days(c, row):
    h, k = c.host, c.client
    for gc in c.both():
        q(gc, "set_option", name="autosave", value=True)
        q(gc, "set_option", name="oxceGeoAutosaveFrequency", value=0)
    hm, km = mark(h), mark(k)
    hs0, ks0 = saves(h), saves(k)
    runs = []
    for start, past in ((9, 11), (19, 21)):
        geo.slow_clock(h, k)
        q(h, "set_geo_day", day=start, hour=22)
        t0, last, moved_at, reached = time.time(), day(h), time.time(), False
        while time.time() - t0 < DAY_S:
            d = day(h)
            if d[1] is not None and d[1] > past:
                reached = True
                break
            if d != last:
                last, moved_at = d, time.time()
            elif time.time() - moved_at > STALL_S:
                break
            for gc in c.both():
                c.drain(gc)
            c.speed(4)
            time.sleep(0.2)
        runs.append({"from": start, "past": past, "reached": reached, "at": day(h), "s": round(time.time() - t0, 1),
                     "hostStack": stack(h), "clientStack": stack(k)})
    geo.slow_clock(h, k)
    hp, kp, hs1, ks1 = pushes(h, hm), pushes(k, km), saves(h), saves(k)
    auto = [p for p in hs1 if "_autogeo_" in os.path.basename(p)]
    changed = [p for p in auto if hs0.get(p) != hs1[p]]
    new_client = sorted(p for p in ks1 if ks0.get(p) != ks1[p])
    row.ev.update(runs=runs, hostSaves=hp.count("SaveGameState"), clientSaves=kp.count("SaveGameState"),
                  hostAuto=[os.path.basename(p) for p in auto], changed=[os.path.basename(p) for p in changed],
                  clientFiles=[os.path.basename(p) for p in new_client])
    bad = [f"the host's date stopped at {r['at']} before passing day {r['past']} ({r['s']} s)" for r in runs
           if not r["reached"]]
    row.check("clock_runs", bad, "the host's date passed days 11 and 21")
    bad = [f"client pushed SaveGameState {kp.count('SaveGameState')} times"] if "SaveGameState" in kp else []
    bad += [f"client wrote {new_client}"] if new_client else []
    row.check("client_no_save", bad, "the client never saved")
    bad = [] if hp.count("SaveGameState") >= 2 else [f"host pushed SaveGameState {hp.count('SaveGameState')} times"]
    bad += [] if changed else [f"host _autogeo_ files unchanged ({[os.path.basename(p) for p in auto]})"]
    row.check("host_saves", bad, f"the host saved {hp.count('SaveGameState')} times, {len(changed)} autosave "
              "file(s) written")
    for gc in c.both():
        c.to_geoscape(gc, 10)


def row_event(c, row):
    h, k = c.host, c.client

    def pending():
        return sum(1 for e in q(h, "geo_events").get("events") or [] if e.get("name") == EVENT and not e.get("over"))
    n0, f0, kf0 = pending(), geo_state(h).get("funds"), geo_state(k).get("funds")
    hm, km = mark(h), mark(k)
    sp = q(h, "spawn_event", name=EVENT, owner="")
    n1 = pending()
    t0, fired = time.time(), False
    while time.time() - t0 < EVENT_S:
        if pending() < n1:
            fired = True
            break
        c.drain(h)
        if top(k) not in ("GeoscapeState", "SaveGameState", "CoopState"):
            q(k, "dismiss_popup")
        c.speed(2)
        time.sleep(0.2)
    geo.slow_clock(h, k)
    time.sleep(1.0)
    hp, kp = pushes(h, hm), pushes(k, km)
    f1, kf1 = geo_state(h).get("funds"), geo_state(k).get("funds")
    res = q(h, "is_researched", topic=EVENT_TOPIC).get("researched")
    row.ev.update(spawn=sp, pending=[n0, n1, pending()], fired=fired, s=round(time.time() - t0, 1),
                  funds={"host": [f0, f1], "client": [kf0, kf1]}, topic=res, hostPushes=hp, clientPushes=kp)
    if not fired:
        row.block(row.cells, f"the event never left the host's pending list within {EVENT_S} s ({sp})")
        return
    row.check("event_client", [] if "GeoscapeEventState" in kp else [f"client pushed {kp}"],
              "the client showed the event window")
    row.check("event_host_quiet", [f"host pushed {hp}"] if "GeoscapeEventState" in hp else [],
              "the host showed no event window")
    bad = [] if isinstance(f0, int) and isinstance(f1, int) and f1 - f0 == REWARD else [
        f"host funds {f0} -> {f1} (want +{REWARD})"]
    bad += [] if kf1 == f1 else [f"client funds {kf1} != host funds {f1}"]
    bad += [] if res is True else [f"host is_researched {EVENT_TOPIC} {res!r}"]
    row.check("event_reward", bad, f"host funds +{REWARD}, client equal, {EVENT_TOPIC} researched in the host's world")
    for gc in c.both():
        c.to_geoscape(gc, 10)


def row_month_funds(c, row):
    h, k = c.host, c.client
    hm, km = mark(h), mark(k)
    cell = free_cell(c.xbase(k) or {})
    steps = []

    def lab(gc):
        b = c.xbase(gc) or {}
        return next(((i, f) for i, f in enumerate(b.get("facilities") or []) if f.get("type") == PSI_LAB), None)
    for given in ([], [h], [k]):
        for gc in given:
            steps.append({"discover": gc.name, "r": q(gc, "discover_research", topic=PSI_TOPIC).get("ok")})
        r = q(k, "fac_build", facility=PSI_LAB, x=cell[0], y=cell[1], base=BASE) if cell else {"error": "no free cell"}
        got, _ = wait(lambda: lab(h), BUILD_S, 0.25)
        steps.append({"fac_build": r, "onHost": bool(got)})
        c.to_geoscape(k, 5)
        if got:
            break
    found = lab(h)
    if not found:
        row.ev.update(steps=steps, cell=cell)
        row.block(row.cells, f"staging: no {PSI_LAB} in the host's {BASE} ({steps})")
        return
    bases = geo_state(h).get("bases") or []
    bidx = next((i for i, b in enumerate(bases) if b.get("name") == BASE), 0)
    steps.append({"buildTime": q(h, "set_facility_build_time", baseId=bidx, index=found[0], time=1)})
    q(h, "set_geo_day", day=28, hour=12)
    mp0 = geo_state(h).get("monthsPassed")
    t0 = time.time()
    while time.time() - t0 < MONTH_S:
        if top(h) == "MonthlyReportState" and top(k) == "MonthlyReportState":
            break
        for gc in c.both():
            c.drain(gc, keep=("MonthlyReportState",))
        c.speed(4)
        time.sleep(0.2)
    reports = {gc.name: top(gc) == "MonthlyReportState" for gc in c.both()}
    labs = {gc.name: (lab(gc) or (None, {}))[1].get("buildTime") for gc in c.both()}
    row.ev.update(steps=steps, cell=cell, reports=reports, psiLabBuildTime=labs,
                  monthsPassed=[mp0, geo_state(h).get("monthsPassed")], s=round(time.time() - t0, 1))
    if not all(reports.values()):
        row.block(row.cells, f"both reports not open within {MONTH_S} s (host {stack(h)}, client {stack(k)})")
        return
    for gc, label in ((h, "OK"), (k, "OK")):
        session.wait_widget_ready(gc, label, timeout=5)
    hw, kw = window(h), window(k)
    hf, kf = geo_state(h).get("funds"), geo_state(k).get("funds")
    shown = q(h, "pvp_funds_shown")
    (hline, hdig), (kline, kdig) = balance(hw), balance(kw)
    row.ev.update(hostReport=hw["texts"][:8], clientReport=kw["texts"][:8], funds=[hf, kf],
                  shown={x: shown.get(x) for x in ("funds", "fundsShown", "fundsList", "fundsListShown")})
    row.check("one_wallet", [] if hf == kf and hf not in (None, SHOWN) else [f"host funds {hf}, client funds {kf}"],
              f"one wallet {hf} on both machines")
    bad = [] if hdig == str(SHOWN) else [f"host report balance line {hline!r}"]
    bad += [] if shown.get("fundsShown") == SHOWN else [f"host fundsShown {shown.get('fundsShown')!r}"]
    row.check("alien_balance", bad, f"host report {hline!r}, fundsShown {SHOWN}")
    fl, fls = shown.get("fundsList") or [], shown.get("fundsListShown") or []
    bad = [] if fls and fls == [SHOWN] * len(fl) else [f"host graph balance {fls} (want {SHOWN} in each of {len(fl)})"]
    bad += [] if len(fl) >= 2 and any(v != SHOWN for v in fl) else [f"host funds history {fl} (want real values)"]
    row.check("alien_graph", bad, f"the host's graph shows {SHOWN} in every month, its history {fl}")
    row.check("xcom_balance", [] if kdig and kdig == str(kf) else [f"client report balance line {kline!r} (funds {kf})"],
              f"client report {kline!r} = its funds")
    session.click_widget_ready(k, "OK")
    wait(lambda: top(k) != "MonthlyReportState", 5)
    session.click_widget_ready(h, "OK")
    wait(lambda: top(h) != "MonthlyReportState", 5)
    time.sleep(3)
    hp_now, kp_now = pushes(h, hm), pushes(k, km)
    back = [c.to_geoscape(gc) for gc in c.both()]
    row.ev.update(hostPushes=hp_now, clientPushes=kp_now, back=back)
    bad = [] if "PsiTrainingState" in kp_now else [f"control: the client never pushed PsiTrainingState ({kp_now})"]
    shown_lists = [t for t in hp_now if t in ("PsiTrainingState", "CommendationState")]
    bad += [f"host pushed {shown_lists}"] if shown_lists else []
    bad += [] if all(back) else [f"not both back on the Geoscape (host {stack(h)}, client {stack(k)})"]
    row.check("alien_no_lists", bad, "the client opened psi training; the host opened no psi training or medal "
              "window; both back on the Geoscape")


ROWS = [
    ("autosave_days", row_autosave_days, ["clock_runs", "client_no_save", "host_saves"]),
    ("event", row_event, ["event_client", "event_host_quiet", "event_reward"]),
    ("month_funds", row_month_funds, ["one_wallet", "alien_balance", "alien_graph", "xcom_balance",
                                      "alien_no_lists"]),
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
    print(f"\n==== host plays the aliens: the host's month on its one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
