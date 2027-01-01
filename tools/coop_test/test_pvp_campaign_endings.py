"""PvP campaign on the host's one world: the endings and the alien player's month end in X-COM's debt months.

Two layouts: host_xcom (game mode 2, the host plays X-COM, the alien player is the client) and host_aliens (game mode
3, the host plays the aliens, the X-COM client keeps a replica of the host's world). There is one ending, X-COM's: both
players see X-COM's cutscene and statistics, and each machine pushes the ending cutscene once. When X-COM is in debt
the alien player's month report reads as an ordinary month (no debt warning, no failure text), its OK on the failure
month returns it to its globe, the world waits for X-COM's player, and X-COM's failure screen ends the campaign for
both. When the aliens destroy X-COM's last base each player is told in a window of its own, and each player's ending
starts only when it closes that window.

host_xcom runs two boots, debt then no_base; host_aliens runs a third, no_base_alien_first, in which the alien player
closes its window before the X-COM player does (in no_base the X-COM player is first). A campaign ends once, so each
closing order needs a campaign of its own. A boot is a fresh pair of processes (lobby keys host_xcom debt 53381,
host_aliens debt 53383, host_xcom no_base 53385, host_aliens no_base 53387, no_base_alien_first 53405; user dirs
pvp_endings_<layout>_<boot>_host / _client), both machines with the test mod Coop_Pvp_Endings_Test made at run time in
a temp dir (performanceBonusFactor 100, so the bonus line shows; a Battleship with missilePower -1, which destroys a
base with no battle): pvp_fixture.start_pvp_campaign, the clock at its slowest step, set_seed 241 on both machines and
every pending Geoscape event of the host's world pushed 90 days out. A bring-up miss prints one CAPTURE line and FAILs
every cell of that boot "blocked: boot".

Month end (both months): the host adds 2,000 research points (rating EXCELLENT, no rating loss) and sets its date to
the 28th 12:00, then speed index 4 until both machines show the month report; any other popup is dismissed.

Boot debt (the host's funds set to -100,000,000 first; a miss blocks every row of the boot):
  month1  both reports read before any OK. alien_balance (the alien report's Balance line shows $1,000), same_lines
          (Income, Maintenance, Monthly Rating and Performance Bonus lines equal on both machines, the bonus above 0),
          xcom_warning (the X-COM report carries the debt warning), alien_no_warning (the alien report carries no debt
          warning and the council's "very pleased" sentence), warned_world (month_report warned true on both machines).
          OK on the X-COM machine, then on the alien machine; both back on the Geoscape.
  month2  xcom_failure_text (the X-COM report starts "You have not succeeded"), alien_no_failure_text (the alien
          report has no failure text and the council's sentence), alien_ok_quiet (OK on the alien machine first: it
          returns to its Geoscape, no "You have failed" screen), world_waits (the host's date unchanged 3 s after the
          alien's OK while the X-COM report is open), xcom_failure_screen (OK on the X-COM machine shows "You have
          failed"), ending_both (its second OK: both machines ending 2, statistics, no faction name), one_cutscene (per
          machine exactly 1 CutsceneState and 1 StatisticsState, the same lose screen class on both).
Boot no_base_alien_busy (host_xcom; the last base falls while the alien player reads its graphs, which stop the clock):
  busy    xcom_ending (the X-COM host's CutsceneState is pushed within 5 s of its OK), alien_waits (the alien machine still
          has its graphs and the base-loss window and pushed no end screen), ending_both (after the alien player closed both).
Boots no_base and no_base_alien_first (the host spawns a Battleship assault on XcomBase, then speed index 2; popups are
dismissed only on the X-COM machine, never an end screen, and in host_aliens never the attack alert or the base-loss
notice):
  nuke    base_gone (XcomBase gone from both machines' lists, or the ending reached), ending_both (as above),
          one_cutscene (per machine exactly 1 CutsceneState), same_screens (per machine exactly 1 StatisticsState, the
          same lose screen class on both), alien_notice (the alien machine shows "Alien missiles have destroyed the
          X-COM base XcomBase" with no end screen pushed, still so after 1 s, and its OK starts its ending; since the
          attack it pushed exactly one ErrorMessageState, before its CutsceneState, and no BaseDestroyedState or
          CommendationState), close_order (host_xcom: the X-COM host's CutsceneState is pushed while the alien
          player's window is still open; host_aliens no_base: after the X-COM player's OK it waits on its globe, the
          host's date stands still and neither machine pushes an end screen until the alien player's OK; host_aliens
          no_base_alien_first: the alien player's OK starts its ending while the X-COM player's attack alert is still
          open with no end screen pushed on the X-COM machine), xcom_notice (host_xcom: the X-COM host pushed
          BaseDestroyedState before its CutsceneState; host_aliens: the X-COM client shows its base-loss notice
          ("Alien missiles have destroyed our base XcomBase") with no end screen pushed, still so after 1 s, and
          its OK starts the ending), xcom_text (host_aliens: that notice reads exactly so), xcom_alert (host_aliens:
          the X-COM client's windows since the attack are "XcomBase under attack!", the base-loss notice, the
          ending, each once and in that order, and no alert is left on its stack; the alien host pushed no alert).
          The EVIDENCE line lists both machines' pushes.
Every boot ends with common.no_crash (no new crash file in this lane's crash folder, both processes alive until the
shutdown).

Screens pushed are read from the "[coop-ui] push" lines of each instance's openxcom.log after a mark taken at the row
start; window texts from list_widgets (visible widgets). One PASS / FAIL line per cell, labelled
<layout>.<boot>.<row>.<cell>, one EVIDENCE line per row; every row runs after a failure, and a cell whose precondition
was not reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_campaign_endings.py [host_xcom] [host_aliens]   (default: both, in that order)
"""

import glob
import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import harness  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

LAYOUTS = ("host_xcom", "host_aliens")
KEYS = {("host_xcom", "debt"): "53381", ("host_aliens", "debt"): "53383",
        ("host_xcom", "no_base"): "53385", ("host_aliens", "no_base"): "53387",
        ("host_aliens", "no_base_alien_first"): "53405", ("host_xcom", "no_base_alien_busy"): "53407"}
BOOTS = {"host_xcom": ("debt", "no_base", "no_base_alien_busy"), "host_aliens": ("debt", "no_base", "no_base_alien_first")}
BASE = "XcomBase"
SEED = 241
EVENT_PUSH_MIN = 60 * 24 * 90
DEBT_FUNDS = -100000000  # stays below the debt line after two months of income and bonus
SCORE_POINTS = 2000  # a rating above 500 in both months: no rating loss
ASSAULT = {"base": BASE, "type": "STR_BATTLESHIP", "mission": "STR_ALIEN_RESEARCH"}
DEBT_WORDS = "reduce your debts"
FAILURE_WORDS = "You have not succeeded"
FAILED_SCREEN = "You have failed"
PLEASED = "is very pleased"
SHOWN = 1000
REPORT_LINES = ("Income", "Maintenance", "Monthly Rating", "Performance Bonus")
END_SCREENS = ("CutsceneState", "StatisticsState", "SlideshowState", "VideoState")
LOSE_SCREENS = ("SlideshowState", "VideoState")
MONTH_S, OK_S, QUIET_S, END_S, NUKE_S, BACK_S = 60, 5, 3, 20, 120, 10
NOTICE_WORDS = "have destroyed"  # both base-loss notice texts, with the base name
ALIEN_TEXT = "Alien missiles have destroyed the X-COM base " + BASE
XCOM_TEXT = "Alien missiles have destroyed our base " + BASE
ALERT_TEXT = BASE + " under attack!"
NOTICE_S, HOLD_S = 10, 1.0  # bound for the notice to come up; how long it must stay up with no end screen

MOD_NAME = "Coop_Pvp_Endings_Test"
METADATA = ("name: Coop_Pvp_Endings_Test\nversion: 1.0\ndescription: PvP campaign endings test\n"
            "author: coop harness\n\nmaster: xcom1\n")
RULESET = "performanceBonusFactor: 100\nufos:\n  - type: STR_BATTLESHIP\n    missilePower: -1\n"

RESULTS = []


def make_mod(root):
    mod = os.path.join(root, MOD_NAME)
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write(METADATA)
    with open(os.path.join(mod, "Ruleset", "endings.rul"), "w", encoding="utf-8") as f:
        f.write(RULESET)
    return mod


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


def window(gc, buttons=False):
    """The top state's visible widget texts (button captions only when asked)."""
    r = q(gc, "list_widgets")
    texts = [str(w.get("text")) for w in r.get("widgets") or [] if w.get("text") and w.get("visible") is True
             and (buttons or not str(w.get("type", "")).endswith("::TextButton"))]
    return {"state": str(r.get("state", "")).split("::")[-1], "texts": texts}


def line(win, prefix):
    return next((t for t in win["texts"] if t.startswith(prefix)), None)


def digits(text):
    """The digits after the '$' of a report line ('' when it has none)."""
    after = text.split("$", 1)[1] if text and "$" in text else ""
    return "".join(ch for ch in after if ch.isdigit())


def description(win):
    """The report's description text: the visible texts that are neither the title nor a 'Name> value' line."""
    return "\n".join(t for t in win["texts"] if ">" not in t[:24] and t != "X-COM PROJECT MONTHLY REPORT")


def cut(text, n=300):
    return text if len(text) <= n else text[:n] + "..."


def month_report(gc):
    r = q(gc, "month_report")
    return {k: r.get(k) for k in ("monthsPassed", "funds", "warned", "score")}


def date(gc):
    t = q(gc, "geo_state").get("time") or {}
    return [t.get("month"), t.get("day"), t.get("hour"), t.get("minute")]


def ending(gc):
    e = q(gc, "ending_state")
    return {k: e.get(k) for k in ("ending", "statistics", "endingFaction")}


def crash_files():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


class Boot:
    def __init__(self, layout, name, mod):
        self.layout, self.name = layout, name
        tag = f"pvp_endings_{layout}_{name}"
        self.host = GameClient("host", None, make_user_dir(f"{tag}_host", mods=[mod]))
        self.client = GameClient("client", None, make_user_dir(f"{tag}_client", mods=[mod]))
        # the X-COM player's machine and the alien player's machine
        self.xcom, self.alien = ((self.host, self.client) if layout == "host_xcom"
                                 else (self.client, self.host))
        self.error = None
        self.crash0 = crash_files()

    def both(self):
        return (self.host, self.client)

    def role(self, gc):
        return "X-COM" if gc is self.xcom else "alien"

    def start(self):
        for gc in self.both():
            gc.spawn()
            gc.connect()
        PF.start_pvp_campaign(self.host, self.client, KEYS[(self.layout, self.name)],
                              alien_player="client" if self.layout == "host_xcom" else "host")
        geo.slow_clock(*self.both())
        for gc in self.both():
            gc.ok({"cmd": "set_seed", "seed": SEED})
        pinned = []
        for ev in self.host.ok({"cmd": "geo_events"}).get("events", []):
            if not ev.get("over"):
                self.host.ok({"cmd": "set_event_countdown", "name": ev["name"], "minutes": EVENT_PUSH_MIN})
                pinned.append(ev["name"])
        sides = {}
        for gc in self.both():
            r = q(gc, "coop_sides")
            sides[gc.name] = {k: r.get(k) for k in ("gamemode", "oneWorld", "playsAliens")}
        print(f"EVIDENCE {self.layout}.{self.name}.boot: "
              f"{json.dumps({'cpu': safe(cpu_load), 'pinned': pinned, 'sides': sides}, sort_keys=True)}", flush=True)

    def speed(self, idx):
        for gc in self.both():
            if top(gc) == "GeoscapeState":
                q(gc, "geo_set_speed", idx=idx)

    def drain(self, gc, keep=()):
        t = top(gc)
        if t and t not in ("GeoscapeState", "SaveGameState", "CoopState") + END_SCREENS + tuple(keep):
            q(gc, "dismiss_popup")

    def to_month_end(self):
        """Both machines on their month report with its OK ready; the seconds it took, or None."""
        q(self.host, "add_research_score", points=SCORE_POINTS)
        q(self.host, "set_geo_day", day=28, hour=12)
        t0 = time.time()
        while time.time() - t0 < MONTH_S:
            if all(top(gc) == "MonthlyReportState" for gc in self.both()):
                break
            for gc in self.both():
                self.drain(gc, keep=("MonthlyReportState",))
            self.speed(4)
            time.sleep(0.2)
        if not all(top(gc) == "MonthlyReportState" for gc in self.both()):
            return None
        for gc in self.both():
            safe(lambda gc=gc: session.wait_widget_ready(gc, "OK", timeout=OK_S))
        return round(time.time() - t0, 1)


class Row:
    def __init__(self, label, cells):
        self.label, self.cells, self.done, self.ev = label, list(cells), [], {"cpu": safe(cpu_load)}

    def cell(self, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {self.label}.{name}: {detail}", flush=True)
        RESULTS.append((f"{self.label}.{name}", bool(ok)))
        self.done.append(name)

    def check(self, name, bad, good):
        self.cell(name, not bad, "; ".join(bad) if bad else good)

    def block(self, names, why):
        for n in names:
            if n not in self.done:
                self.cell(n, False, f"blocked: {why}")

    def finish(self, err=None):
        self.block(self.cells, err or "not reached")
        print(f"EVIDENCE {self.label}: {json.dumps(self.ev, sort_keys=True, default=str)[:6000]}", flush=True)


def read_reports(b, row):
    """Both machines' report windows and month_report, read before any OK."""
    wins = {b.role(gc): window(gc) for gc in b.both()}
    reps = {b.role(gc): month_report(gc) for gc in b.both()}
    row.ev.update(stacks={b.role(gc): stack(gc) for gc in b.both()},
                  texts={r: [cut(t) for t in w["texts"]] for r, w in wins.items()}, monthReport=reps)
    return wins, reps


def wait_ending(b, row):
    """Poll both machines' ending_state up to END_S (never a dismiss); then the lose screen on both."""
    ends, s = wait(lambda: (lambda e: e if all(v.get("statistics") for v in e.values()) else None)(
        {b.role(gc): ending(gc) for gc in b.both()}), END_S)
    ends = ends or {b.role(gc): ending(gc) for gc in b.both()}
    row.ev.update(ending=ends, endingS=s)
    bad = [f"{r} ending_state {e}" for r, e in ends.items()
           if not (e.get("ending") == 2 and e.get("statistics") is True and e.get("endingFaction") == "")]
    return bad, s


def end_pushes(b, row, marks):
    """Each machine's pushes since the row mark, read once the lose screen is up on both (bound QUIET_S)."""
    wait(lambda: all(any(t in LOSE_SCREENS for t in pushes(gc, marks[gc.name])) for gc in b.both()), QUIET_S)
    time.sleep(1.0)
    got = {b.role(gc): pushes(gc, marks[gc.name]) for gc in b.both()}
    row.ev.update(pushes=got, endStacks={b.role(gc): stack(gc) for gc in b.both()})
    return got


def lose_screen(p):
    return next((t for t in p if t in LOSE_SCREENS), None)


def base_notice(gc):
    """The top window when it is the base-loss notice for BASE, else None."""
    if top(gc) != "ErrorMessageState":
        return None
    win = window(gc)
    return win if any(NOTICE_WORDS in t and BASE in t for t in win["texts"]) else None


def notice_first(b, row, marks):
    """host_aliens: the X-COM client's base-loss notice comes up with no end screen pushed and is still up, with none,
    after HOLD_S; then its OK. Returns the failures."""
    x = b.xcom
    win, s = wait(lambda: base_notice(x), NOTICE_S)
    held = None
    if win:
        time.sleep(HOLD_S)
        held = bool(base_notice(x))
    early = [t for t in pushes(x, marks[x.name]) if t in END_SCREENS]
    ok = safe(lambda: session.click_widget_ready(x, "OK", timeout=OK_S)) if win else None
    row.ev.update(notice={"texts": [cut(t, 120) for t in win["texts"]] if win else None, "noticeS": s, "held": held,
                          "endScreensBefore": early, "ok": ok, "stack": stack(x)})
    bad = [] if win else [f"no base-loss notice on top of the X-COM client within {NOTICE_S} s; stack {stack(x)}"]
    if early:
        bad.append(f"X-COM client pushed {early} before its notice closed")
    if win and not held:
        bad.append(f"the notice left the top within {HOLD_S} s; stack {stack(x)}")
    return bad


def row_month1(b, row):
    took = b.to_month_end()
    row.ev["monthS"] = took
    if took is None:
        row.block(row.cells, f"both reports not open within {MONTH_S} s (host {stack(b.host)}, client "
                             f"{stack(b.client)})")
        return False
    wins, reps = read_reports(b, row)
    xw, aw = wins["X-COM"], wins["alien"]
    bal = line(aw, "Balance")
    row.check("alien_balance", [] if digits(bal) == str(SHOWN) else [f"alien report balance line {bal!r}"],
              f"alien report {bal!r}")
    bad = []
    for p in REPORT_LINES:
        x, a = line(xw, p), line(aw, p)
        if x is None or a is None:
            bad.append(f"{p} line missing (X-COM {x!r}, alien {a!r})")
        elif x != a:
            bad.append(f"{p} differs (X-COM {x!r}, alien {a!r})")
    bonus = line(xw, "Performance Bonus")
    bad += [] if digits(bonus) and int(digits(bonus)) > 0 else [f"bonus line {bonus!r} shows no bonus"]
    row.check("same_lines", bad, f"equal on both: {[line(xw, p) for p in REPORT_LINES]}")
    xd, ad = description(xw), description(aw)
    row.check("xcom_warning", [] if DEBT_WORDS in xd else [f"X-COM report text {cut(xd)!r}"],
              f"the X-COM report says '{DEBT_WORDS}'")
    bad = [f"alien report text has '{DEBT_WORDS}': {cut(ad)!r}"] if DEBT_WORDS in ad else []
    bad += [] if PLEASED in ad else [f"alien report text lacks '{PLEASED}': {cut(ad)!r}"]
    row.check("alien_no_warning", bad, f"the alien report reads as an ordinary month: {cut(ad, 120)!r}")
    bad = [f"{r} warned {v.get('warned')!r}" for r, v in reps.items() if v.get("warned") is not True]
    row.check("warned_world", bad, "warned true on both machines")
    # close both reports: X-COM first, then the alien player
    oks = {}
    for gc in (b.xcom, b.alien):
        oks[b.role(gc)] = safe(lambda gc=gc: session.click_widget_ready(gc, "OK", timeout=OK_S))
        wait(lambda gc=gc: top(gc) != "MonthlyReportState", OK_S)
    def on_globe():
        tops = [top(gc) for gc in b.both()]
        for gc, t in zip(b.both(), tops):
            if t != "GeoscapeState":
                b.drain(gc)
        return all(t == "GeoscapeState" for t in tops)
    back, s = wait(on_globe, BACK_S)
    row.ev.update(oks=oks, backS=s, backStacks={b.role(gc): stack(gc) for gc in b.both()})
    return bool(back)


def row_month2(b, row):
    h, k = b.host, b.client
    marks = {h.name: mark(h), k.name: mark(k)}
    took = b.to_month_end()
    row.ev["monthS"] = took
    if took is None:
        row.block(row.cells, f"both reports not open within {MONTH_S} s (host {stack(h)}, client {stack(k)})")
        return
    wins, _ = read_reports(b, row)
    xd, ad = description(wins["X-COM"]), description(wins["alien"])
    row.check("xcom_failure_text", [] if xd.startswith(FAILURE_WORDS) else [f"X-COM report text {cut(xd)!r}"],
              f"the X-COM report starts '{FAILURE_WORDS}'")
    bad = [f"alien report text has '{FAILURE_WORDS}': {cut(ad)!r}"] if FAILURE_WORDS in ad else []
    bad += [] if PLEASED in ad else [f"alien report text lacks '{PLEASED}': {cut(ad)!r}"]
    row.check("alien_no_failure_text", bad, f"the alien report reads as an ordinary month: {cut(ad, 120)!r}")
    # the alien player answers first
    d0 = date(h)
    t_ok = time.time()
    a_ok = safe(lambda: session.click_widget_ready(b.alien, "OK", timeout=OK_S))
    _, left = wait(lambda: top(b.alien) != "MonthlyReportState", QUIET_S)
    a_win, a_stack = window(b.alien, buttons=True), stack(b.alien)
    failed = [t for t in a_win["texts"] if FAILED_SCREEN in t]
    row.ev.update(alienOk=a_ok, alienLeftS=left, alienStack=a_stack, alienAfterOk=[cut(t) for t in a_win["texts"]])
    bad = [] if a_stack[-1:] == ["GeoscapeState"] else [f"alien top {a_stack[-1:] or a_stack}"]
    bad += [f"alien screen shows {cut(t, 120)!r}" for t in failed]
    row.check("alien_ok_quiet", bad, "the alien player is back on its Geoscape with no failure screen")
    time.sleep(max(0.0, QUIET_S - (time.time() - t_ok)))
    d1 = date(h)
    x_stack = stack(b.xcom)
    row.ev.update(hostDate=[d0, d1], xcomStackAtWait=x_stack)
    bad = [] if x_stack[-1:] == ["MonthlyReportState"] else [f"blocked: the X-COM report is not open ({x_stack})"]
    bad += [] if d0 == d1 and None not in d0 else [f"the host's date moved {d0} -> {d1}"]
    row.check("world_waits", bad, f"the host's date stayed {d0} for {QUIET_S} s")
    # the X-COM player confirms the failure, then ends the campaign
    x_ok = safe(lambda: session.click_widget_ready(b.xcom, "OK", timeout=OK_S))
    time.sleep(1.0)
    x_win = window(b.xcom, buttons=True)
    row.ev.update(xcomOk=x_ok, xcomAfterOk=[cut(t) for t in x_win["texts"]], xcomStackAfterOk=stack(b.xcom))
    shown = any(FAILED_SCREEN in t for t in x_win["texts"])
    row.check("xcom_failure_screen", [] if shown else [f"X-COM screen {x_win}"],
              f"the X-COM machine shows '{FAILED_SCREEN}'")
    x_big = safe(lambda: session.click_widget_ready(b.xcom, "OK", timeout=OK_S))
    row.ev["xcomBigOk"] = x_big
    bad, s = wait_ending(b, row)
    row.check("ending_both", bad, f"both machines ending 2, statistics, no faction name ({s} s)")
    got = end_pushes(b, row, marks)
    bad = []
    for r, p in got.items():
        if p.count("CutsceneState") != 1 or p.count("StatisticsState") != 1:
            bad.append(f"{r} pushed {p.count('CutsceneState')} CutsceneState, {p.count('StatisticsState')} "
                       "StatisticsState")
    screens = {r: lose_screen(p) for r, p in got.items()}
    if None in screens.values() or len(set(screens.values())) != 1:
        bad.append(f"lose screens {screens}")
    row.check("one_cutscene", bad, f"1 CutsceneState and 1 StatisticsState per machine, {screens['X-COM']} on both")


def end_screens(b, gc, marks):
    return [t for t in pushes(gc, marks[gc.name]) if t in END_SCREENS]


def alien_window(b, row, marks):
    """The alien machine's base-loss window comes up with no end screen pushed and is still up, with none, after HOLD_S.
    Returns the failures (its OK is not pressed here)."""
    a = b.alien
    win, s = wait(lambda: base_notice(a), NOTICE_S)
    if win:
        time.sleep(HOLD_S)
    held, early = bool(win and base_notice(a)), end_screens(b, a, marks)
    row.ev["alienWindow"] = {"texts": win["texts"] if win else None, "windowS": s, "held": held, "endScreensBefore": early,
                             "stack": stack(a)}
    if not win:
        return [f"no base-loss window on the alien machine within {NOTICE_S} s; stack {stack(a)}, pushed "
                f"{pushes(a, marks[a.name])}"]
    bad = [] if any(ALIEN_TEXT in t for t in win["texts"]) else [f"the window reads {win['texts']} (want {ALIEN_TEXT!r})"]
    bad += [f"the window left the top within {HOLD_S} s; stack {stack(a)}"] if not held else []
    bad += [f"the alien machine pushed {early} before its window closed"] if early else []
    return bad


def alien_ok(b, row, marks):
    """The alien machine's OK; its ending starts. Returns the failures."""
    a = b.alien
    ok = safe(lambda: session.click_widget_ready(a, "OK", timeout=OK_S))
    started, s = wait(lambda: "CutsceneState" in end_screens(b, a, marks), OK_S)
    row.ev["alienOk"] = {"ok": ok, "endingS": s, "stack": stack(a)}
    return [] if started else [f"no ending on the alien machine {OK_S} s after its OK ({ok}); stack {stack(a)}"]


def attack_alert(b, row):
    """host_aliens: the X-COM client's attack alert comes up on top (it is left open). Returns the failures."""
    win, s = wait(lambda: (lambda w: w if w["state"] == "CraftErrorState" else None)(window(b.xcom)), NOTICE_S)
    row.ev["alert"] = {"texts": win["texts"] if win else None, "alertS": s, "stack": stack(b.xcom)}
    return [] if win and any(ALERT_TEXT in t for t in win["texts"]) else [
        f"no '{ALERT_TEXT}' on top of the X-COM client within {NOTICE_S} s ({win})"]


def close_alert(b):
    if top(b.xcom) == "CraftErrorState":
        safe(lambda: session.click_widget_ready(b.xcom, "OK", timeout=OK_S))


def close_both(b, row, marks):
    """The base-loss windows are closed in this boot's order. Returns (X-COM notice failures or None, alien window
    failures, order failures)."""
    h, a, x = b.host, b.alien, b.xcom
    if b.layout == "host_xcom":
        alien = alien_window(b, row, marks)
        started, s = wait(lambda: "CutsceneState" in end_screens(b, x, marks), OK_S)
        still = bool(base_notice(a))
        row.ev["order"] = {"xcomEndingS": s, "alienWindowStillOpen": still, "xcomEndScreens": end_screens(b, x, marks)}
        order = [] if started else [f"the X-COM host pushed no CutsceneState within {OK_S} s; stack {stack(x)}"]
        order += [] if still else [f"the alien player's window was not open then; stack {stack(a)}"]
        return None, alien + ([] if alien else alien_ok(b, row, marks)), order
    row.alert = attack_alert(b, row)
    if b.name == "no_base":
        close_alert(b)
        notice = notice_first(b, row, marks)
        d0 = date(h)
        alien = alien_window(b, row, marks)
        d1, ends = date(h), {b.role(gc): end_screens(b, gc, marks) for gc in b.both()}
        row.ev["order"] = {"dates": [d0, d1], "endScreensWaiting": ends, "xcomStack": stack(x)}
        order = [f"end screens pushed before the alien player's OK: {ends}"] if any(ends.values()) else []
        order += [f"the host's date moved {d0} -> {d1} while the alien player's window was open"] if d0 != d1 else []
        order += [f"the X-COM client is not waiting on its globe; stack {stack(x)}"] if top(x) != "GeoscapeState" else []
        return notice, alien + ([] if alien else alien_ok(b, row, marks)), order
    alien = alien_window(b, row, marks)
    alien += [] if alien else alien_ok(b, row, marks)
    still, early = top(x) == "CraftErrorState", end_screens(b, x, marks)
    row.ev["order"] = {"xcomAlertStillOpen": still, "xcomEndScreens": early, "alienEndScreens": end_screens(b, a, marks)}
    order = [] if still else [f"the X-COM player's alert was not open when the alien player closed its window; stack {stack(x)}"]
    order += [f"X-COM client pushed {early} while its window was open"] if early else []
    order += alien[:1] if alien else []
    close_alert(b)
    return notice_first(b, row, marks), alien, order


def row_nuke(b, row):
    h, k = b.host, b.client
    marks = {h.name: mark(h), k.name: mark(k)}
    sp = q(h, "spawn_base_assault", **ASSAULT)
    t0, gone = time.time(), False
    while time.time() - t0 < NUKE_S:
        names = [{x.get("name") for x in q(gc, "geo_state").get("bases") or []} for gc in b.both()]
        if all(BASE not in n for n in names) or any(ending(gc).get("ending") for gc in b.both()):
            gone = True
            break
        if not (b.layout == "host_aliens" and base_notice(b.xcom)):
            b.drain(b.xcom, keep=("CraftErrorState",) if b.layout == "host_aliens" else ())
        b.speed(2)
        time.sleep(0.2)
    row.ev.update(spawn=sp, nukeS=round(time.time() - t0, 1),
                  nukeStacks={b.role(gc): stack(gc) for gc in b.both()})
    row.check("base_gone", [] if gone else [f"{BASE} still listed and no ending after {NUKE_S} s"],
              f"{BASE} gone ({row.ev['nukeS']} s)")
    if not gone:
        row.block(row.cells, "the base was never destroyed")
        return
    notice, alien, order = close_both(b, row, marks)
    bad, s = wait_ending(b, row)
    row.check("ending_both", bad, f"both machines ending 2, statistics, no faction name ({s} s)")
    got = end_pushes(b, row, marks)
    bad = [f"{r} pushed {p.count('CutsceneState')} CutsceneState" for r, p in got.items()
           if p.count("CutsceneState") != 1]
    row.check("one_cutscene", bad, "1 CutsceneState per machine")
    bad = [f"{r} pushed {p.count('StatisticsState')} StatisticsState" for r, p in got.items()
           if p.count("StatisticsState") != 1]
    screens = {r: lose_screen(p) for r, p in got.items()}
    if None in screens.values() or len(set(screens.values())) != 1:
        bad.append(f"lose screens {screens}")
    row.check("same_screens", bad, f"1 StatisticsState per machine, {screens['X-COM']} on both")
    p = got["alien"]
    windows = [t for t in p if t in ("BaseDestroyedState", "ErrorMessageState", "CommendationState")]
    once = windows == ["ErrorMessageState"] and "CutsceneState" in p and p.index(windows[0]) < p.index("CutsceneState")
    row.check("alien_notice", alien + ([] if once else [f"alien machine pushed {p} (want one ErrorMessageState, then the "
                                                        "CutsceneState)"]),
              f"the alien machine showed '{ALIEN_TEXT}' once and its ending started after its OK")
    row.check("close_order", order, {
        "host_xcom": "the X-COM host's ending started while the alien player's window was open",
        "no_base": "the X-COM client waited on its globe with the clock stopped until the alien player's OK",
        "no_base_alien_first": "the alien host's ending started while the X-COM player's alert was open"}[
            b.layout if b.layout == "host_xcom" else b.name])
    if "xcom_notice" in row.cells:
        p = got["X-COM"]
        first = "ErrorMessageState" if notice is not None else "BaseDestroyedState"
        ok = first in p and "CutsceneState" in p and p.index(first) < p.index("CutsceneState")
        bad = (notice or []) + ([] if ok else [f"X-COM machine pushed {p}"])
        row.check("xcom_notice", bad, "the X-COM client showed the base-loss notice and its ending started after its OK"
                  if notice is not None else "the X-COM host showed the base-destroyed window before its cutscene")
    if "xcom_text" in row.cells:
        texts = (row.ev.get("notice") or {}).get("texts") or []
        row.check("xcom_text", [] if any(XCOM_TEXT in t for t in texts) else [f"the X-COM client's window reads {texts} (want {XCOM_TEXT!r})"],
                  f"the X-COM client's window reads '{XCOM_TEXT}'")
        p = [t for t in got["X-COM"] if t in ("CraftErrorState", "ErrorMessageState", "CutsceneState")]
        bad = row.alert + ([] if p == ["CraftErrorState", "ErrorMessageState", "CutsceneState"] else [
            f"X-COM client pushed {got['X-COM']} (want the alert, the notice, the cutscene)"])
        left = {r: s for r, s in row.ev["endStacks"].items() if "CraftErrorState" in s}
        bad += [f"an alert is left on {left}"] if left else []
        bad += ["the alien host pushed CraftErrorState"] if "CraftErrorState" in got["alien"] else []
        row.check("xcom_alert", bad, f"the X-COM client showed '{ALERT_TEXT}', then its notice, then the ending; none on the "
                  "alien host")


def row_busy(b, row):
    """The loss of the last base does not wait for a clock that another player's screen has stopped."""
    h, a = b.host, b.alien
    marks = {gc.name: mark(gc) for gc in b.both()}
    q(h, "spawn_base_assault", **ASSAULT)
    b.speed(2)
    up, s = wait(lambda: top(h) == "BaseDestroyedState", NUKE_S)
    q(a, "open_graphs")
    time.sleep(HOLD_S)          # the host has heard of the open screen
    row.ev["before"] = {"windowS": s, "stacks": {b.role(gc): stack(gc) for gc in b.both()}}
    if not up or stack(a)[-1:] != ["GraphsState"]:
        row.block(row.cells, f"no base-destroyed window on the host with the alien player's graphs open: {row.ev['before']}")
        return
    d0 = date(h)
    ok = safe(lambda: session.click_widget_ready(h, "OK", timeout=OK_S))
    started, s = wait(lambda: "CutsceneState" in end_screens(b, h, marks), OK_S)
    row.ev["xcomOk"] = {"ok": ok, "endingS": s, "dates": [d0, date(h)], "hostEnding": ending(h), "stack": stack(h)}
    row.check("xcom_ending", [] if started else [f"no CutsceneState on the X-COM host {OK_S} s after its OK; stack {stack(h)}, "
                                                 f"ending {ending(h)}, date {d0} -> {date(h)}"],
              f"the X-COM host's ending started {s} s after its OK")
    wait(lambda: base_notice(a), NOTICE_S)
    time.sleep(HOLD_S)
    now, early = stack(a), end_screens(b, a, marks)
    bad = [] if "GraphsState" in now and base_notice(a) else [f"the alien machine shows {now}"]
    bad += [f"the alien machine pushed {early} before its window closed"] if early else []
    row.check("alien_waits", bad, f"the alien machine keeps {now}")
    safe(lambda: session.click_widget_ready(a, "OK", timeout=OK_S))
    if top(a) == "GraphsState":
        q(a, "dismiss_popup")
    b.speed(2)
    bad, s = wait_ending(b, row)
    row.check("ending_both", bad, f"both machines ending 2, statistics, no faction name ({s} s)")


def row_common(b, row):
    new = sorted(crash_files() - b.crash0)
    alive = {b.role(gc): bool(gc.proc and gc.proc.poll() is None) for gc in b.both()}
    row.ev.update(newCrash=[os.path.basename(p) for p in new], alive=alive)
    bad = [f"new crash files {[os.path.basename(p) for p in new]}"] if new else []
    bad += [f"{r} process exited" for r, up in alive.items() if not up]
    row.check("no_crash", bad, "no new crash file, both processes alive")


def boot_rows(layout, name):
    if name == "debt":
        return [("month1", row_month1, ["alien_balance", "same_lines", "xcom_warning", "alien_no_warning",
                                        "warned_world"]),
                ("month2", row_month2, ["xcom_failure_text", "alien_no_failure_text", "alien_ok_quiet",
                                        "world_waits", "xcom_failure_screen", "ending_both", "one_cutscene"])]
    if name == "no_base_alien_busy":
        return [("busy", row_busy, ["xcom_ending", "alien_waits", "ending_both"])]
    cells = ["base_gone", "ending_both", "one_cutscene", "same_screens", "alien_notice", "close_order", "xcom_notice"]
    return [("nuke", row_nuke, cells + (["xcom_text", "xcom_alert"] if layout == "host_aliens" else []))]


def run_boot(layout, name, mod):
    b = Boot(layout, name, mod)
    prefix = f"{layout}.{name}"
    rows = boot_rows(layout, name)
    try:
        try:
            b.start()
        except Exception as e:  # noqa: BLE001
            b.error = f"{type(e).__name__}: {str(e)[:300]}"
            cap = {gc.name: {"stack": stack(gc), "dialog": q(gc, "coop_dialog_info"), "coop": q(gc, "get_coop")}
                   for gc in b.both()}
            print(f"CAPTURE boot: {prefix}: {b.error}: {json.dumps(cap, sort_keys=True, default=str)[:3000]}",
                  flush=True)
        blocked = "boot" if b.error else None
        if not blocked and name == "debt":
            r = q(b.host, "set_funds", value=DEBT_FUNDS)
            funds = month_report(b.host).get("funds")
            print(f"EVIDENCE {prefix}.setup: {json.dumps({'setFunds': r, 'hostFunds': funds}, default=str)}",
                  flush=True)
            if funds != DEBT_FUNDS:
                blocked = f"setup: host funds {funds} after set_funds {DEBT_FUNDS} ({r})"
        for row_name, fn, cells in rows:
            row = Row(f"{prefix}.{row_name}", cells)
            t_row, err = time.time(), blocked
            if not err:
                try:
                    if fn(b, row) is False:
                        blocked = f"{row_name} did not end on both Geoscapes"
                except Exception as e:  # noqa: BLE001
                    err = f"{type(e).__name__}: {str(e)[:300]}"
                    print(f"CAPTURE {prefix}.{row_name}: {err}; host {stack(b.host)}; client {stack(b.client)}",
                          flush=True)
            row.ev["wallS"] = round(time.time() - t_row, 1)
            row.finish(err)
        row = Row(f"{prefix}.common", ["no_crash"])
        if b.error:
            row.finish("boot")
        else:
            row_common(b, row)
            row.finish()
    finally:
        safe(lambda: harness.shutdown_clients(b.host, b.client), 0)


def main():
    layouts = [a for a in sys.argv[1:] if a in LAYOUTS] or list(LAYOUTS)
    unknown = [a for a in sys.argv[1:] if a not in LAYOUTS]
    if unknown:
        print(f"unknown layout(s) {unknown}; choose from {list(LAYOUTS)}")
        sys.exit(2)
    t0 = time.time()
    print(f"EVIDENCE run: {json.dumps({'layouts': layouts, 'cpu': safe(cpu_load)})}", flush=True)
    tmp = tempfile.mkdtemp(prefix="coop_pvp_endings_mod_")
    try:
        mod = make_mod(tmp)
        for layout in layouts:
            for name in BOOTS[layout]:
                run_boot(layout, name, mod)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== PvP campaign endings on one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
