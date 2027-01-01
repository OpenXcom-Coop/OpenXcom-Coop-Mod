"""PvP campaign on the host's one world: both players see the base-defence window.

A UFO that reaches a defended X-COM base opens the base-defence window on both machines. Only the X-COM player can
press "Fire!" or "Let them in..."; the host rolls every shot once and both windows show the same rows; each player
closes its own window with OK; the battle briefing starts once both have, or both return to the globe when the defences
destroyed the UFO. The host plays X-COM (game mode 2) or the aliens (game mode 3).

One campaign per row (host HostPlayer, client ClientPlayer, X-COM base XcomBase) through
pvp_fixture.start_pvp_campaign, then pvp_fixture.stage_base_defense: Missile Defenses built at (0, 3) by the X-COM
player's machine (build time 0 on both), the host's spawn_base_assault, both clocks at speed 1 until the window shows,
then speed 0. Rows:
  alien_host (the host plays the aliens; STR_BATTLESHIP; seed 7: the one shot hits for 639, the UFO survives)
    both_windows         (both) within 8 s both tops are the base-defence window
    xcom_chooses         (both) the client shows "Fire!" and "Let them in..." with "OK" hidden; the host shows none of
                         the three
    no_alert             (both) no "XcomBase under attack!" alert (no CraftErrorState push) from the arrival to the
                         end of the row: the window's title says it
    then the host's set_seed 7 and the client's "Fire!"; "OK" shows on both (<= 6 s)
    same_rows            (both) equal lists, not empty, row 0 = ["Missile Defenses", "FIRING", "HIT!"]
    same_damage          (both) the UFO's damage equal on both and above 0 (<= 2 s)
    then the client's OK
    client_waits         (both) for 3 s no BriefingState on either; then the client's "Waiting for HostPlayer" box
                         (CoopState 3) and the host's window on top
    then the host's OK
    briefing_after_both  (both) BriefingState on both (<= 10 s), missionType STR_BASE_DEFENSE on both, the host's
                         briefing pushed after the client's OK
  xcom_host (the host plays X-COM; the same UFO, defence and seed; the host fires)
    both_windows, xcom_chooses (the host shows "Fire!" and "Let them in..."; the client none of the three)
    alien_cannot_choose  (host) the client's base_defense_choice message (start) changes nothing: 2 s later the host
                         still shows "Fire!", its list is empty and the UFO's damage is 0
    then the host's set_seed 7 and "Fire!"; "OK" shows on both (<= 6 s)
    same_rows            as alien_host
    then the host's OK first
    host_waits           (both) for 3 s no BriefingState on either; then the host's "Waiting for ClientPlayer" box
                         (CoopState 3) and the client's window on top
    then the client's OK
    briefing_after_both  (both) BriefingState on both (<= 10 s), missionType STR_BASE_DEFENSE on both
  destroyed (the host plays the aliens; STR_SMALL_SCOUT; seed 7: the one shot destroys it); the client's "Fire!"
    both_see_destroyed   (both) both lists end with ["UFO DESTROYED!", " "] (<= 6 s)
    ufo_destroyed_both   (both) the UFO destroyed (status 3) or gone on both (<= 2 s after "OK" shows)
    then the client's OK, then the host's
    both_globe           (both) both tops GeoscapeState (<= 5 s), then for 3 s no BriefingState and no box on either
  skip (the host plays the aliens; STR_BATTLESHIP); the client's "Let them in..."
    skip_closes          (both) within 3 s: the client's box (CoopState 3); the host's window shows "OK" only and an
                         empty list; the UFO's damage 0 on the host
    then the host's OK
    skip_battle          (both) BriefingState on both (<= 10 s), missionType STR_BASE_DEFENSE on both
  grav (the host plays X-COM; STR_BATTLESHIP; the grav shield research given to both machines, then Missile Defenses
    at (0, 3) and (1, 2) and a Grav Shield at (4, 2); seed 1: four shots, the UFO survives); the host's "Fire!", "OK"
    on both (<= 6 s)
    grav_rows            (both) equal lists; one "GRAV SHIELD REPELS UFO!" row with two defence rows before it and two
                         after, named in the order of the host's facilities; no "UFO DESTROYED!" row
    same_damage          as alien_host
  drop_before_choice (the host plays the aliens; STR_BATTLESHIP): both windows up and nothing chosen, then the
    client's game is killed
    drop_keeps_window    (host) within 10 s: its window under the partner-lost dialog (CoopState 62), no button
                         shown, an empty list, the UFO's damage 0
    then a new client joins on an empty user dir and the host presses RESUME
    window_again         (both) within 8 s of RESUME the new client's window on top with "Fire!" shown; the host's log
                         has one "[coop] base defence: sent again after the rejoin" line since RESUME
    then the new client's "Let them in...", the host's OK
    battle_after_rejoin  (both) BriefingState on both (<= 10 s), missionType STR_BASE_DEFENSE on both

A step that cannot run (no window on the machine that must press) FAILs the cells after it "blocked: <why>". The first
failing cell of a row prints one CAPTURE line (both stacks, base_defense_view, the UFO on both, coop_dialog_info, the
last 60 engine log lines of each). One PASS / FAIL line per cell, one EVIDENCE and one ROW line per row; every row runs
after a failure. A bring-up miss FAILs that row's cells "boot". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_base_defense_screen.py [row ...]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
import test_stage2_failed_start as S2F  # noqa: E402

SILENT_SKIP = "reads a text for two players: with more players the game names the player who is meant"

HOST, CLIENT, BASE = "HostPlayer", "ClientPlayer", "XcomBase"
# Lobby keys, one per row (replacement: the next free key, `git grep -n -w <key> -- tools/coop_test` empty).
KEYS = {"alien_host": "53370", "xcom_host": "53371", "destroyed": "53372", "skip": "53373", "grav": "53374",
        "drop_before_choice": "53375"}
# Facilities (replacement: none; a different defence changes the rows' names).
DEFENCE, GRAV = "STR_MISSILE_DEFENSES", "STR_GRAV_SHIELD"
DEFENCE_NAMES = {DEFENCE: "Missile Defenses"}  # a defence row's first cell, in English
# XcomBase cells (replacement: the nearest free 1x1 cell touching a built facility that fac_build takes and both
# machines list within 8 s). The default base: hangars (0,4) (2,0) (4,4), radar (1,3), lift (2,2), stores (2,3),
# quarters (3,2), laboratory (3,3), workshop (4,3).
CELLS = [(0, 3), (1, 2), (4, 2)]
# UFO types (replacement: a type with the same outcome under the row's seed: it survives every shot / one hit kills it).
SURVIVOR, ONE_HIT = "STR_BATTLESHIP", "STR_SMALL_SCOUT"
# Seeds set on the host just before the shots (replacement: the first seed in 1..40 whose roll gives the row's outcome,
# measured on a build where the host alone shows the window).
SEED_HIT = 7   # the first shot hits for 639: a STR_BATTLESHIP survives, a STR_SMALL_SCOUT is destroyed
SEED_GRAV = 1  # four shots (missed, hit, hit, hit; 1629 damage): the STR_BATTLESHIP survives
# Waits in seconds (keep each bound; never lengthen one to make a cell pass).
ARRIVE, WINDOW, FIRE_END, BOX, BRIEF, GLOBE = 10, 8, 6, 3, 10, 5
UFO_S, PEER_S, QUIET_S, DROP_S = 2, 2, 3, 10
FIRE, LET_IN, OK = "Fire!", "Let them in...", "OK"
FIRST_ROW = ["Missile Defenses", "FIRING", "HIT!"]
DESTROYED_ROW = ["UFO DESTROYED!", " "]
GRAV_ROW = "GRAV SHIELD REPELS UFO!"
ALERT = "XcomBase under attack!"
WAIT_BOX, LOST_BOX = 3, 62
MISSION = "STR_BASE_DEFENSE"
RESENT = "[coop] base defence: sent again after the rejoin"
SHUT_RC = (0, 1, -9, 9, 15, None)
ROWS = {
    "alien_host": ["both_windows", "xcom_chooses", "no_alert", "same_rows", "same_damage", "client_waits",
                   "briefing_after_both"],
    "xcom_host": ["both_windows", "xcom_chooses", "alien_cannot_choose", "same_rows", "host_waits",
                  "briefing_after_both"],
    "destroyed": ["both_see_destroyed", "ufo_destroyed_both", "both_globe"],
    "skip": ["skip_closes", "skip_battle"],
    "grav": ["grav_rows", "same_damage"],
    "drop_before_choice": ["drop_keeps_window", "window_again", "battle_after_rejoin"],
}
ALIEN_PLAYER = {"alien_host": "host", "xcom_host": "client", "destroyed": "host", "skip": "host", "grav": "client",
                "drop_before_choice": "host"}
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


def view(gc):
    """base_defense_view: found, top, buttons (caption -> visible), texts, rows."""
    v = q(gc, "base_defense_view")
    return v if isinstance(v, dict) else {}


def shown(v):
    return {k for k, on in (v.get("buttons") or {}).items() if on is True}


def ufo_of(gc, coop_id):
    return next(({k: u.get(k) for k in ("damage", "status")} for u in q(gc, "geo_state").get("ufos") or []
                 if u.get("coopId") == coop_id), None)


def box(gc):
    d = q(gc, "coop_dialog_info")
    return {k: d.get(k) for k in ("present", "code", "title")}


def mission(gc):
    return safe(lambda: battle_state(gc), {}).get("missionType")


def log_mark(gc):
    try:
        return os.path.getsize(os.path.join(gc.user_dir, "openxcom.log"))
    except OSError:
        return 0


def log_lines(gc, mark=0):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(mark)
            return f.read().splitlines()
    except OSError:
        return []


def log_has(gc, mark, text):
    return sum(1 for ln in log_lines(gc, mark) if text in ln)


def stamp(ln):
    """Seconds of the day of an engine log line ([dd-mm-yyyy_hh-mm-ss.mmm])."""
    try:
        t = ln[1:ln.index("]")].split("_", 1)[1]
        hh, mm, rest = t.split("-", 2)
        return int(hh) * 3600 + int(mm) * 60 + float(rest)
    except (ValueError, IndexError):
        return None


def pushes(gc, mark, state):
    """Stamps of the [coop-ui] pushes of `state` since the byte mark."""
    return [stamp(ln) for ln in log_lines(gc, mark) if "[coop-ui] push " in ln and f"::{state} depth=" in ln]


def day_s(t):
    lt = time.localtime(t)
    return lt.tm_hour * 3600 + lt.tm_min * 60 + lt.tm_sec + (t % 1)


def wait(pred, timeout, interval=0.05):
    """Polls pred until it is true or timeout; returns (ok, seconds)."""
    t0 = time.time()
    while True:
        ok = bool(safe(pred, False))
        if ok or time.time() - t0 >= timeout:
            return ok, round(time.time() - t0, 2)
        time.sleep(interval)


def alert_shown(gc):
    """True when the alert window is on top of gc with the alert text."""
    if top(gc) != "CraftErrorState":
        return False
    return any(w.get("text") == ALERT for w in q(gc, "list_widgets").get("widgets") or [])


def capture(tag, host, client, coop_id):
    cap = {}
    for gc in (host, client):
        if gc is None:
            continue
        cap[gc.name] = {"stack": stack(gc), "base_defense_view": view(gc), "ufo": ufo_of(gc, coop_id),
                        "coop_dialog_info": q(gc, "coop_dialog_info"), "log_tail": log_lines(gc)[-60:]}
    print(f"CAPTURE {tag}: {json.dumps(cap, sort_keys=True, default=str)}", flush=True)


# ---------------------------------------------------------------- row bookkeeping
class Row:
    def __init__(self, name, cells):
        self.name, self.cells, self.done, self.ev = name, list(cells), [], {"cpu": safe(cpu_load)}
        self.host = self.client = self.ufo = None
        self.captured = False

    def cell(self, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {self.name}.{name}: {detail}", flush=True)
        RESULTS.append((f"{self.name}.{name}", bool(ok)))
        self.done.append(name)
        if not ok and not self.captured and self.host is not None:
            self.captured = True
            capture(f"{self.name}.{name}", self.host, self.client, self.ufo)

    def check(self, name, bad, good):
        self.cell(name, not bad, "; ".join(bad) if bad else good)

    def block(self, names, why):
        for n in names:
            if n not in self.done:
                self.cell(n, False, f"blocked: {why}")

    def finish(self, err=None):
        self.block(self.cells, err or "not reached")
        print(f"EVIDENCE {self.name}: {json.dumps(self.ev, sort_keys=True, default=str)}", flush=True)
        ok = sum(1 for n, r in RESULTS if r and n.startswith(self.name + "."))
        print(f"ROW {self.name}: {ok}/{len(self.cells)} cells PASS, wall {self.ev.get('wallS')} s", flush=True)


# ---------------------------------------------------------------- shared steps and cells
def press(gc, caption):
    """Clicks `caption` on gc's base-defence window when that window is on top and shows it; None when it cannot."""
    v = view(gc)
    if not (v.get("top") and caption in shown(v)):
        return None
    return safe(lambda: session.click_widget_ready(gc, caption))


def no_window(gc, who):
    v = view(gc)
    return f"no window on the {who} machine ({gc.name} top {top(gc)}, window found {v.get('found')})"


def windows_cells(row, host, client, xcom):
    """both_windows and xcom_chooses."""
    ok, secs = wait(lambda: view(host).get("top") and view(client).get("top"), WINDOW)
    hv, cv = view(host), view(client)
    row.ev["windows"] = {"secs": secs, "host": hv, "client": cv, "hostStack": stack(host), "clientStack": stack(client)}
    row.check("both_windows", [f"{gc.name} window found {v.get('found')} top {v.get('top')} (stack {stack(gc)})"
                               for gc, v in ((host, hv), (client, cv)) if not v.get("top")],
              f"both windows on top within {secs} s")
    alien = client if xcom is host else host
    xv, av = (hv, cv) if xcom is host else (cv, hv)
    bad = []
    if not xv.get("found"):
        bad.append(f"{xcom.name} (X-COM) has no window (top {top(xcom)})")
    elif {FIRE, LET_IN} - shown(xv) or OK in shown(xv):
        bad.append(f"{xcom.name} (X-COM) buttons {xv.get('buttons')}")
    if not av.get("found"):
        bad.append(f"{alien.name} (aliens) has no window (top {top(alien)})")
    elif shown(av) & {FIRE, LET_IN, OK}:
        bad.append(f"{alien.name} (aliens) shows {sorted(shown(av) & {FIRE, LET_IN, OK})}")
    row.check("xcom_chooses", bad, f"{xcom.name} shows {FIRE!r} and {LET_IN!r}, {alien.name} shows no button")


def ok_on_both(host, client):
    ok, secs = wait(lambda: OK in shown(view(host)) and OK in shown(view(client)), FIRE_END)
    return ok, secs


def rows_cell(row, host, client):
    hv, cv = view(host), view(client)
    hr, cr = hv.get("rows"), cv.get("rows")
    row.ev["rows"] = {"host": hr, "client": cr}
    bad = [f"{gc.name} has no window (top {top(gc)})" for gc, v in ((host, hv), (client, cv)) if not v.get("found")]
    if not bad:
        bad += [] if hr == cr else [f"rows differ: host {hr}, client {cr}"]
        bad += [] if hr and hr[0] == FIRST_ROW else [f"host row 0 {hr[:1] if hr else hr} (want {FIRST_ROW})"]
    else:
        bad.append(f"host rows {hr}")
    row.check("same_rows", bad, f"both lists {hr}")


def damage_cell(row, host, client, coop_id):
    def same():
        h, c = ufo_of(host, coop_id), ufo_of(client, coop_id)
        return h and c and h.get("damage") == c.get("damage") and (h.get("damage") or 0) > 0
    ok, secs = wait(same, UFO_S)
    h, c = ufo_of(host, coop_id), ufo_of(client, coop_id)
    row.ev["damage"] = {"host": h, "client": c, "secs": secs}
    row.check("same_damage", [] if ok else [f"UFO damage host {h}, client {c} (want equal and above 0)"],
              f"UFO damage {h.get('damage') if h else None} on both")


def wait_cell(row, name, waiter, other, title, cur_w, cur_o):
    """For BOX seconds no BriefingState on either; then the waiter's box (code WAIT_BOX, `title`) and the other
    machine's window on top."""
    smp, t0 = [], time.time()
    while time.time() - t0 < BOX:
        smp.append({"t": round(time.time() - t0, 2), "w": stack(waiter), "o": stack(other)})
        time.sleep(0.1)
    b, ot = box(waiter), top(other)
    brief = [s for s in smp if "BriefingState" in s["w"] + s["o"]]
    logged = pushes(waiter, cur_w, "BriefingState") + pushes(other, cur_o, "BriefingState")
    brief += [{"logged": logged}] if logged and not brief else []
    row.ev[name] = {"box": b, "otherTop": ot, "first": smp[:1], "last": smp[-1:], "briefing": brief[:1]}
    bad = [] if (b.get("present") and b.get("code") == WAIT_BOX and b.get("title") == title) else \
        [f"{waiter.name} box {b} (want code {WAIT_BOX} {title!r}; stack {stack(waiter)})"]
    bad += [] if ot == "BaseDefenseState" else [f"{other.name} top {ot} (want BaseDefenseState)"]
    bad += [f"BriefingState during the wait: {brief[0]}"] if brief else []
    row.check(name, bad, f"{waiter.name} shows {title!r}, {other.name}'s window on top, no briefing for {BOX} s")


def briefing_cell(row, name, host, client, after=None):
    ok, secs = wait(lambda: "BriefingState" in stack(host) and "BriefingState" in stack(client), BRIEF)
    mt = [mission(host), mission(client)]
    row.ev[name] = {"secs": secs, "mission": mt, "hostStack": stack(host), "clientStack": stack(client)}
    bad = [] if ok else [f"no BriefingState on both within {BRIEF} s (host {stack(host)}, client {stack(client)})"]
    bad += [] if mt == [MISSION, MISSION] else [f"missionType {mt} (want {MISSION} on both)"]
    if after is not None:
        first = (pushes(host, after[0], "BriefingState") or [None])[0]
        row.ev[name]["hostBriefingAt"], row.ev[name]["clientOkAt"] = first, after[1]
        bad += [] if first is not None and first > after[1] else \
            [f"the host's briefing pushed at {first}, the client's OK at {round(after[1], 3)}"]
    row.check(name, bad, f"both briefings {secs} s after the last OK, {MISSION} on both")


# ---------------------------------------------------------------- rows
def row_alien_host(row, host, client, ctx):
    cur_h, cur_c, cid = ctx["cur_h"], ctx["cur_c"], ctx["ufo"]
    alerts = []
    try:
        windows_cells(row, host, client, client)
        alerts.append(alert_shown(client))
        q(host, "set_seed", seed=SEED_HIT)
        if press(client, FIRE) is None:
            return row.block(ROWS["alien_host"][3:], no_window(client, "X-COM"))
        ok, secs = ok_on_both(host, client)
        row.ev["okShown"] = {"ok": ok, "secs": secs}
        rows_cell(row, host, client)
        damage_cell(row, host, client, cid)
        alerts.append(alert_shown(client))
        t_ok = time.time()
        if press(client, OK) is None:
            return row.block(ROWS["alien_host"][5:], f"{OK!r} not shown on the client's window ({view(client)})")
        wait_cell(row, "client_waits", client, host, f"Waiting for {HOST}", cur_c, cur_h)
        if press(host, OK) is None:
            return row.block(["briefing_after_both"], f"{OK!r} not shown on the host's window ({view(host)})")
        briefing_cell(row, "briefing_after_both", host, client, after=(cur_h, day_s(t_ok)))
    finally:
        n = {gc.name: len(pushes(gc, cur, "CraftErrorState")) for gc, cur in ((host, cur_h), (client, cur_c))}
        alerts.append(alert_shown(client))
        row.ev["alert"] = {"pushes": n, "sampled": alerts}
        row.check("no_alert", ([f"CraftErrorState pushes since the arrival {n}"] if any(n.values()) else []) +
                  ([f"the alert on top in {alerts.count(True)} sample(s)"] if any(alerts) else []),
                  "no alert on either machine")


def row_xcom_host(row, host, client, ctx):
    cur_h, cur_c, cid = ctx["cur_h"], ctx["cur_c"], ctx["ufo"]
    windows_cells(row, host, client, host)
    sent = q(client, "send_peer_message", message={"state": "base_defense_choice", "start": True, "attack": cid})
    time.sleep(PEER_S)
    hv, hu = view(host), ufo_of(host, cid)
    row.ev["peerChoice"] = {"sent": sent, "host": hv, "ufo": hu}
    bad = [] if sent.get("ok") else [f"send_peer_message {sent}"]
    bad += [] if FIRE in shown(hv) else [f"host buttons {hv.get('buttons')} (want {FIRE!r} shown)"]
    bad += [] if hv.get("rows") == [] else [f"host rows {hv.get('rows')} (want empty)"]
    bad += [] if hu and hu.get("damage") == 0 else [f"host UFO {hu} (want damage 0)"]
    row.check("alien_cannot_choose", bad, f"the host still shows {FIRE!r}, an empty list and an undamaged UFO "
                                          f"{PEER_S} s after the client's choice")
    q(host, "set_seed", seed=SEED_HIT)
    if press(host, FIRE) is None:
        return row.block(ROWS["xcom_host"][3:], no_window(host, "X-COM"))
    ok, secs = ok_on_both(host, client)
    row.ev["okShown"] = {"ok": ok, "secs": secs}
    rows_cell(row, host, client)
    if OK not in shown(view(host)):
        return row.block(ROWS["xcom_host"][4:], f"{OK!r} not shown on the host's window ({view(host)})")
    press(host, OK)
    wait_cell(row, "host_waits", host, client, f"Waiting for {CLIENT}", cur_h, cur_c)
    if press(client, OK) is None:
        return row.block(["briefing_after_both"], no_window(client, "aliens"))
    briefing_cell(row, "briefing_after_both", host, client)


def row_destroyed(row, host, client, ctx):
    cid = ctx["ufo"]
    ok, _ = wait(lambda: FIRE in shown(view(client)) and view(client).get("top"), WINDOW)
    q(host, "set_seed", seed=SEED_HIT)
    if not ok or press(client, FIRE) is None:
        return row.block(ROWS["destroyed"], no_window(client, "X-COM"))

    def ended():
        hr, cr = view(host).get("rows") or [], view(client).get("rows") or []
        return hr and cr and hr[-1] == DESTROYED_ROW and cr[-1] == DESTROYED_ROW
    ok, secs = wait(ended, FIRE_END)
    hv, cv = view(host), view(client)
    row.ev["destroyed"] = {"secs": secs, "host": hv.get("rows"), "client": cv.get("rows")}
    row.check("both_see_destroyed", [] if ok else [f"last rows host {(hv.get('rows') or [None])[-1:]}, client "
                                                   f"{(cv.get('rows') or [None])[-1:]} (want {DESTROYED_ROW})"],
              f"both lists end with {DESTROYED_ROW} within {secs} s")
    wait(lambda: OK in shown(view(host)) and OK in shown(view(client)), FIRE_END)

    def gone():
        h, c = ufo_of(host, cid), ufo_of(client, cid)
        return (h is None or h.get("status") == 3) and (c is None or c.get("status") == 3)
    ok, secs = wait(gone, UFO_S)
    h, c = ufo_of(host, cid), ufo_of(client, cid)
    row.ev["ufo"] = {"host": h, "client": c, "secs": secs}
    row.check("ufo_destroyed_both", [] if ok else [f"UFO host {h}, client {c} (want status 3 or gone on both)"],
              f"the UFO destroyed or gone on both (host {h}, client {c})")
    if press(client, OK) is None or press(host, OK) is None:
        return row.block(["both_globe"], f"{OK!r} not pressed on both (host {view(host)}, client {view(client)})")
    ok, secs = wait(lambda: top(host) == "GeoscapeState" and top(client) == "GeoscapeState", GLOBE)
    smp, t0 = [], time.time()
    while ok and time.time() - t0 < QUIET_S:
        smp.append({"t": round(time.time() - t0, 2), "host": stack(host), "client": stack(client),
                    "hostBox": box(host).get("present"), "clientBox": box(client).get("present")})
        time.sleep(0.2)
    noisy = [s for s in smp if "BriefingState" in s["host"] + s["client"] or s["hostBox"] or s["clientBox"]]
    row.ev["globe"] = {"secs": secs, "noisy": noisy[:2], "host": stack(host), "client": stack(client)}
    bad = [] if ok else [f"tops host {top(host)}, client {top(client)} after {GLOBE} s (want GeoscapeState)"]
    bad += [f"a briefing or a box in the {QUIET_S} s after: {noisy[0]}"] if noisy else []
    row.check("both_globe", bad, f"both on the globe {secs} s after the OKs, no briefing and no box for {QUIET_S} s")


def row_skip(row, host, client, ctx):
    cid = ctx["ufo"]
    ok, _ = wait(lambda: LET_IN in shown(view(client)) and view(client).get("top"), WINDOW)
    if not ok or press(client, LET_IN) is None:
        return row.block(ROWS["skip"], no_window(client, "X-COM"))

    def closed():
        b, hv, hu = box(client), view(host), ufo_of(host, cid)
        return (b.get("present") and b.get("code") == WAIT_BOX and shown(hv) == {OK} and hv.get("rows") == []
                and hu and hu.get("damage") == 0)
    ok, secs = wait(closed, BOX)
    b, hv, hu = box(client), view(host), ufo_of(host, cid)
    row.ev["skip"] = {"secs": secs, "clientBox": b, "host": hv, "ufo": hu}
    bad = [] if b.get("present") and b.get("code") == WAIT_BOX else [f"client box {b} (want code {WAIT_BOX})"]
    bad += [] if shown(hv) == {OK} else [f"host buttons {hv.get('buttons')} (want {OK!r} only)"]
    bad += [] if hv.get("rows") == [] else [f"host rows {hv.get('rows')} (want empty)"]
    bad += [] if hu and hu.get("damage") == 0 else [f"host UFO {hu} (want damage 0)"]
    row.check("skip_closes", [] if ok else bad or ["not all at once"],
              f"client box {WAIT_BOX}, host shows {OK!r} only with an empty list, UFO undamaged ({secs} s)")
    if press(host, OK) is None:
        return row.block(["skip_battle"], f"{OK!r} not shown on the host's window ({view(host)})")
    briefing_cell(row, "skip_battle", host, client)


def row_grav(row, host, client, ctx):
    cid = ctx["ufo"]
    q(host, "set_seed", seed=SEED_GRAV)
    if press(host, FIRE) is None:
        return row.block(ROWS["grav"], no_window(host, "X-COM"))
    ok, secs = ok_on_both(host, client)
    hv, cv = view(host), view(client)
    hr, cr = hv.get("rows") or [], cv.get("rows")
    facs = (PF._base_of(host, BASE) or {}).get("facilities") or []
    names = [DEFENCE_NAMES[f.get("type")] for f in facs if f.get("type") in DEFENCE_NAMES]
    grav = [i for i, r in enumerate(hr) if r and r[0] == GRAV_ROW]
    row.ev["grav"] = {"okShown": ok, "secs": secs, "host": hr, "client": cr, "names": names}
    bad = [f"{gc.name} has no window (top {top(gc)})" for gc, v in ((host, hv), (client, cv)) if not v.get("found")]
    bad += [] if hr == cr else [f"rows differ: host {hr}, client {cr}"]
    if len(grav) != 1:
        bad.append(f"{len(grav)} {GRAV_ROW!r} rows in the host's list {hr} (want 1)")
    else:
        g = grav[0]
        before, after = [r[0] for r in hr[:g]], [r[0] for r in hr[g + 1:]]
        bad += [] if before == names and after == names else \
            [f"defence rows before {before}, after {after} (want {names} on each side)"]
    bad += [f"a {DESTROYED_ROW[0]!r} row in {hr}"] if any(r and r[0] == DESTROYED_ROW[0] for r in hr) else []
    row.check("grav_rows", bad, f"both lists {hr}")
    damage_cell(row, host, client, cid)


def row_drop_before_choice(row, host, client, ctx):
    cid, cells = ctx["ufo"], ROWS["drop_before_choice"]
    ok, _ = wait(lambda: FIRE in shown(view(client)) and view(client).get("top"), WINDOW)
    if not ok:
        return row.block(cells, no_window(client, "X-COM"))
    n_k = len(S2F.log(host))
    client.kill()
    ctx["client_gone"] = True

    def kept():
        hs, b, hv, hu = stack(host), box(host), view(host), ufo_of(host, cid)
        return (hs[-2:] == ["BaseDefenseState", "CoopState"] and b.get("code") == LOST_BOX and not shown(hv)
                and hv.get("rows") == [] and hu and hu.get("damage") == 0)
    ok, secs = wait(kept, DROP_S, 0.2)
    hs, b, hv, hu = stack(host), box(host), view(host), ufo_of(host, cid)
    row.ev["drop"] = {"secs": secs, "hostStack": hs, "box": b, "host": hv, "ufo": hu}
    bad = [] if hs[-2:] == ["BaseDefenseState", "CoopState"] else [f"host stack {hs} (want its window under the dialog)"]
    bad += [] if b.get("code") == LOST_BOX else [f"host box {b} (want code {LOST_BOX})"]
    bad += [] if not shown(hv) else [f"host buttons {hv.get('buttons')} (want none shown)"]
    bad += [] if hv.get("rows") == [] else [f"host rows {hv.get('rows')} (want empty)"]
    bad += [] if hu and hu.get("damage") == 0 else [f"host UFO {hu} (want damage 0)"]
    row.check("drop_keeps_window", [] if ok else bad or ["not all at once"],
              f"the host's window kept under the partner-lost dialog {secs} s after the kill")
    s2 = {"name": CLIENT}
    evd = row.ev.setdefault("rejoin", {})
    evd["verdict"] = S2F.rejoin(host, s2, KEYS["drop_before_choice"], ctx["tag"], n_k, evd)
    c2 = ctx["client2"] = s2.get("client2")
    row.client = c2
    if "t_resume" not in s2 or c2 is None:
        return row.block(cells[1:], f"no RESUME: {evd.get('wait') or evd.get('join') or evd.get('RESUME')}")
    n_r = s2["n_resume"]
    ok, secs = wait(lambda: view(c2).get("top") and FIRE in shown(view(c2)), WINDOW)
    resent = S2F.since(host, n_r, RESENT)
    cv = view(c2)
    row.ev["again"] = {"secs": secs, "client2": cv, "resent": resent, "client2Stack": stack(c2)}
    bad = [] if ok else [f"client2 window found {cv.get('found')} top {cv.get('top')} buttons {cv.get('buttons')} "
                         f"(stack {stack(c2)})"]
    bad += [] if len(resent) == 1 else [f"{len(resent)} {RESENT!r} line(s) on the host since RESUME (want 1)"]
    row.check("window_again", bad, f"client2's window with {FIRE!r} {secs} s after RESUME, one re-send line")
    if press(c2, LET_IN) is None:
        return row.block(["battle_after_rejoin"], no_window(c2, "X-COM"))
    wait(lambda: OK in shown(view(host)), BOX)
    if press(host, OK) is None:
        return row.block(["battle_after_rejoin"], f"{OK!r} not shown on the host's window ({view(host)})")
    briefing_cell(row, "battle_after_rejoin", host, c2)


ROW_FNS = {"alien_host": row_alien_host, "xcom_host": row_xcom_host, "destroyed": row_destroyed, "skip": row_skip,
           "grav": row_grav, "drop_before_choice": row_drop_before_choice}


# ---------------------------------------------------------------- boots
def bring_up(name, host, client):
    """The campaign, the one-world sides, then the UFO at the defended base; returns the row's context."""
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    alien = ALIEN_PLAYER[name]
    gm = PF.start_pvp_campaign(host, client, KEYS[name], alien_player=alien)
    hs = q(host, "coop_sides")
    bad = [] if gm == (3 if alien == "host" else 2) else [f"gamemode {gm}"]
    bad += [] if hs.get("oneWorld") and hs.get("playsAliens") == (alien == "host") else [f"host coop_sides {hs}"]
    if bad:
        raise RuntimeError("; ".join(bad))
    facs = [(DEFENCE,) + CELLS[0]]
    if name == "grav":
        for gc in (host, client):
            r = q(gc, "discover_research", topic=GRAV)
            if not r.get("researched"):
                raise RuntimeError(f"{gc.name} discover_research {GRAV}: {r}")
        facs = [(DEFENCE,) + CELLS[0], (DEFENCE,) + CELLS[1], (GRAV,) + CELLS[2]]
    ctx = {"cur_h": log_mark(host), "cur_c": log_mark(client)}
    st = PF.stage_base_defense(host, client, alien, ONE_HIT if name == "destroyed" else SURVIVOR, facs,
                               base=BASE, arrive_s=ARRIVE)
    ctx.update(ufo=st["ufo"], arrive=st["arrive s"], stacks=[st["host stack"], st["client stack"]])
    return ctx


def run_row(name):
    tag = f"pvp_bdscreen_{name}"
    host = GameClient("host", None, make_user_dir(f"{tag}_host"))
    client = GameClient("client", None, make_user_dir(f"{tag}_client"))
    row, t_row, err, ctx = Row(name, ROWS[name]), time.time(), None, None
    try:
        ctx = bring_up(name, host, client)
        ctx.update(tag=tag, client2=None)
        row.ev["arrival"] = {"s": ctx["arrive"], "stacks": ctx["stacks"], "ufo": ctx["ufo"]}
    except Exception as e:  # noqa: BLE001
        capture(f"boot {name}", host, client, None)
        row.block(ROWS[name], f"boot: {type(e).__name__}: {str(e)[:300]}")
    if ctx is not None:
        row.host, row.client, row.ufo = host, client, ctx["ufo"]
        try:
            ROW_FNS[name](row, host, client, ctx)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:400]}"
            capture(name, host, row.client, row.ufo)
    row.ev["wallS"] = round(time.time() - t_row, 1)
    row.finish(err)
    gone = ctx is not None and ctx.get("client_gone")
    for gc in ((ctx or {}).get("client2"), None if gone else client, host):
        if gc is not None:
            safe(lambda gc=gc: gc.shutdown(expected_returncodes=SHUT_RC), 0)


def main():
    wanted = sys.argv[1:] or list(ROWS)
    t0 = time.time()
    for name in ROWS:
        if name in wanted:
            run_row(name)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== PvP base defence on the host's one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
