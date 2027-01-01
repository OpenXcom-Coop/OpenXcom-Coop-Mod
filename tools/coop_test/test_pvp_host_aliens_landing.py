"""PvP campaign where the host plays the aliens (game mode 3): the X-COM player's landings and final mission on the
host's one world.

The X-COM player answers YES to a landing prompt (or confirms the final mission) and waits in its "Waiting for
HostPlayer" box until the host's battle starts; the battle starts only while the host's globe is on top; a target that
is gone when the host starts closes the box and sends the craft home.

One campaign (key 53350, host HostPlayer, client ClientPlayer, X-COM base XcomBase) through
pvp_fixture.start_pvp_campaign(alien_player="host"), then geo.slow_clock. Each landing is staged by
pvp_fixture.stage_landing_host (a mission site in the host's world at XcomBase + offset, the host's Skyranger heading
for it, the client's landing prompt). Rows in order:
  hold (+0.35, +0.10): client set_seed 1 + confirm_landing; a sample every 0.02 s until both inBattle (<= 60 s);
    session.briefings_to_battlescape; then the battle is left (client ABORT, which asks the host nothing, both
    debriefings OK, both on GeoscapeState).
    hold_up              (client) every pre-entry sample is the wait: top CoopState code 3 titled "Waiting for
                         HostPlayer", or code 73 over a CoopState; once 73 shows, 3 is never on top again; never
                         GeoscapeState
    globe_never_top      (client) no [coop-ui] event between the YES and the first BattlescapeState push leaves
                         GeoscapeState on top (an event that leaves the globe on top and is followed by a push in the
                         same frame, within 10 ms, does not count)
    hold_closed_by_entry (client) the CoopState events from the YES's CoopState 3 to the first BattlescapeState push
                         are [push (depth 3), pop (depth 2), pop (depth 1)] with the battle download, else
                         [pop (depth 1)]; no CoopState on the client's stack once in battle
    no_second_prompt     (client) no ConfirmLandingState push after the YES
    entry                (both) inBattle, the briefings passed, census equal (faction 0 = the squad on seat 1,
                         faction 1 on seat 0 without AI, no other faction), mapFingerprint equal, hash_now full EQUAL
    no_handoff           (both) 0 new [coop-pvp] lines since the row start
    briefing_side        the host's briefing says that it commands the aliens, the client's does not
    retreat              the client's confirmed ABORT ends the battle without a vote and the host reads that X-COM left
  waits_for_globe (-0.35, +0.10): the host opens its Graphs (its own key); client confirm_landing; 3 s of samples
    (0.1 s); the host closes its screens; then as hold from the inBattle wait.
    held_off_globe       (both) every sample: host top GraphsState, no inBattle on either, the client's top CoopState
                         code 3
    starts_on_globe      (both) both inBattle <= 60 s after the host's close
    waits_clean          desyncSeen false on both, 0 new crash files
  refused (+0.35, -0.10): host Graphs; client confirm_landing; once the host has answered the YES (shared_stats, <= 10 s)
    host remove_mission_site; host closes its screens. A battle that already started leaves no start to refuse: the
    target stays, the battle is left, craft_home and refused_clean FAIL "blocked: the battle starts at once".
    hold_released        (client) no CoopState 3 on its stack <= 10 s after the host's close, and its log has
                         "[coop] client: the host started no battle" once
    no_battle            (both) no inBattle for 10 s
    craft_home           (both) the Skyranger returning or at its base <= 10 s
    refused_clean        shared_checksum equal <= 10 s and the client's copy of the site gone <= 10 s
  refused_on_globe (-0.35, -0.10): the host on its globe; host remove_mission_site; then client confirm_landing.
    globe_refusal_closes (client) a CoopState 3 push after the YES, then no CoopState 3 on its stack <= 10 s after the
                         YES, and its log has "[coop] client: the host started no battle" once
    globe_no_battle      (both) no inBattle for 10 s
    globe_craft_home     (both) the Skyranger returning or at its base <= 10 s
    globe_clean          shared_checksum equal <= 10 s
  cydonia (last): the squad on the Skyranger at its base; client open_select_destination, open_cydonia; client
    set_seed 1, confirm_cydonia; samples as in hold.
    cydonia_hold         (client) every pre-entry sample's stack is [GeoscapeState, CoopState] (code 3) or
                         [GeoscapeState, CoopState, CoopState] (code 73); never SelectDestinationState
    cydonia_entry        (both) inBattle, missionType STR_MARS_CYDONIA_LANDING, census as entry
    cydonia_host_globe   (host) its stack under the battle holds GeoscapeState

The host's remove_mission_site changes only the host's world: the client's copy of the site goes with the world
repair that follows (a CoopReportState may open on both machines); rows drain it before the next row.

One PASS / FAIL line per cell, one EVIDENCE and one ROW line per row; every row runs after a failure (a cell whose
precondition was never reached FAILs "blocked: <why>"). A bring-up miss prints one CAPTURE boot line and FAILs every
cell "boot". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_landing.py
"""

import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

SILENT_SKIP = "expects that nobody but the one X-COM player decides about the last mission: a silent player in the same squad is asked too"

KEY = "53350"
HOST, CLIENT, BASE = "HostPlayer", "ClientPlayer", "XcomBase"
WAIT_TITLE = "Waiting for HostPlayer"
WAIT, DOWNLOAD = 3, 73
REFUSED = "[coop] client: the host started no battle"
CYDONIA = "STR_MARS_CYDONIA_LANDING"
AT_BASE = ("STR_READY", "STR_REFUELLING", "STR_REARMING", "STR_REPAIRS")
POLL_S, BOTH_IN_S, HOLD_S, CLEAN_S, GEO_S, FRAME_S = 0.02, 60, 3.0, 10, 60, 0.01
POINTS = {"hold": (0.35, 0.10), "waits_for_globe": (-0.35, 0.10), "refused": (0.35, -0.10),
          "refused_on_globe": (-0.35, -0.10)}
ROWS = {
    "hold": ["hold_up", "globe_never_top", "hold_closed_by_entry", "no_second_prompt", "entry", "no_handoff",
             "briefing_side", "retreat"],
    "waits_for_globe": ["held_off_globe", "starts_on_globe", "waits_clean"],
    "refused": ["hold_released", "no_battle", "craft_home", "refused_clean"],
    "refused_on_globe": ["globe_refusal_closes", "globe_no_battle", "globe_craft_home", "globe_clean"],
    "cydonia": ["cydonia_hold", "cydonia_entry", "cydonia_host_globe"],
}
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


def in_battle(gc):
    return bool(safe(lambda: battle_state(gc), {}).get("inBattle"))


def crash_set():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def dialog(gc):
    d = q(gc, "coop_dialog_info")
    return {k: d.get(k) for k in ("present", "code", "title")}


def checksum(gc):
    return {k: v for k, v in q(gc, "shared_checksum").items() if k.startswith("chk")}


def answers(gc):
    """The host's answers to this machine's commands so far (shared_stats okCount + failCount)."""
    r = q(gc, "shared_stats")
    return (r.get("okCount") or 0) + (r.get("failCount") or 0)


def x_base(gc):
    return next((b for b in q(gc, "geo_state").get("bases") or [] if b.get("name") == BASE), None)


def sky_of(gc, craft_id):
    b = x_base(gc) or {}
    return next(({k: c.get(k) for k in ("status", "destKind")} for c in b.get("crafts") or []
                 if c.get("id") == craft_id and "SKYRANGER" in (c.get("type") or "")), None)


def home(sk):
    return bool(sk) and ((sk.get("status") == "STR_OUT" and sk.get("destKind") == "base") or sk.get("status") in AT_BASE)


def log_mark(gc):
    try:
        return os.path.getsize(os.path.join(gc.user_dir, "openxcom.log"))
    except OSError:
        return 0


def log_lines(gc, cur=0):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace", newline="") as f:
            f.seek(cur)
            return f.read().splitlines()
    except OSError:
        return []


def log_count(gc, needle, cur=0):
    return sum(1 for ln in log_lines(gc, cur) if needle in ln)


def log_tail(gc, n=40):
    return log_lines(gc)[-n:]


def stamp(ln):
    """Seconds of the day of an engine log line ([dd-mm-yyyy_hh-mm-ss.mmm])."""
    try:
        t = ln[1:ln.index("]")].split("_", 1)[1]
        hh, mm, rest = t.split("-", 2)
        return int(hh) * 3600 + int(mm) * 60 + float(rest)
    except (ValueError, IndexError):
        return None


def screens(gc, cur):
    """The [coop-ui] push / pop events and co-op dialog opens after cur, in order: (t, op, type, depth) with op push /
    pop / open (type = the dialog code for an open)."""
    out = []
    for ln in log_lines(gc, cur):
        i = ln.find("[coop-ui] ")
        if i >= 0:
            rest = ln[i + len("[coop-ui] "):]
            op = "push" if rest.startswith("push ") else "pop" if rest.startswith("pop ") else None
            j = rest.rfind(" depth=")
            if op and j > 0:
                body = rest[len(op) + 1:j].strip()
                out.append((stamp(ln), op, body.split("::")[-1], int(rest[j + len(" depth="):].strip())))
            continue
        i = ln.find("[coop-dialog] open code=")
        if i >= 0:
            code = ln[i + len("[coop-dialog] open code="):].split()[0]
            out.append((stamp(ln), "open", int(code) if code.lstrip("-").isdigit() else code, None))
    return out


def capture(tag, host, client):
    cap = {}
    for gc in (host, client):
        bs = safe(lambda gc=gc: battle_state(gc), {})
        cap[gc.name] = {"stack": stack(gc), "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn")},
                        "coop_dialog_info": q(gc, "coop_dialog_info"), "get_coop": q(gc, "get_coop"),
                        "coop_sides": q(gc, "coop_sides"), "log_tail": log_tail(gc)}
    print(f"CAPTURE {tag}: {json.dumps(cap, sort_keys=True, default=str)}", flush=True)


# ---------------------------------------------------------------- row bookkeeping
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
        print(f"EVIDENCE {self.name}: {json.dumps(self.ev, sort_keys=True, default=str)}", flush=True)
        ok = sum(1 for n, r in RESULTS if r and n.startswith(self.name + "."))
        print(f"ROW {self.name}: {ok}/{len(self.cells)} cells PASS, wall {self.ev.get('wallS')} s", flush=True)


# ---------------------------------------------------------------- shared steps
def sample_until_both_in(host, client, t0):
    """A sample every POLL_S until both inBattle (<= BOTH_IN_S): the client's dialog first, then its stack."""
    out = []
    while time.time() - t0 < BOTH_IN_S:
        d = dialog(client)
        s = stack(client)
        out.append({"t": round(time.time() - t0, 2), "stack": s, "code": d.get("code") if d.get("present") else None,
                    "title": d.get("title") if d.get("present") else None})
        if in_battle(host) and in_battle(client):
            break
        time.sleep(POLL_S)
    return out


def wait_bad(samples):
    """The wait rule over the pre-entry samples: [] when every one is the wait."""
    bad, seen73 = [], False
    pre = [s for s in samples if "BattlescapeState" not in s["stack"]]
    if not pre:
        return ["no pre-entry sample"]
    for s in pre:
        t, code = (s["stack"] or [""])[-1], s["code"]
        if t == "CoopState" and code == WAIT and not seen73:
            if WAIT_TITLE not in (s["title"] or ""):
                bad.append(f"t {s['t']}: code 3 titled {s['title']!r} (want {WAIT_TITLE!r})")
        elif t == "CoopState" and code == DOWNLOAD and len(s["stack"]) >= 2 and s["stack"][-2] == "CoopState":
            seen73 = True
        else:
            bad.append(f"t {s['t']}: top {t} code {code} stack {s['stack'][-3:]}")
        if len(bad) >= 3:
            break
    return bad


def globe_top_bad(events, n):
    """The first n events that leave GeoscapeState alone on top (depth 1), unless the next event (from all of
    events) is a push in the same frame (within FRAME_S)."""
    bad = []
    for i, (t, op, typ, depth) in enumerate(events[:n]):
        if op in ("push", "pop") and depth == 1:
            nxt = next((e for e in events[i + 1:] if e[1] in ("push", "pop")), None)
            if nxt and nxt[1] == "push" and t is not None and nxt[0] is not None and nxt[0] - t <= FRAME_S:
                continue
            bad.append(f"{op} {typ} depth 1 at {t}")
    return bad


def until_entry(events):
    """The events up to (not including) the first BattlescapeState push, and whether one was found."""
    for i, e in enumerate(events):
        if e[1] == "push" and e[2] == "BattlescapeState":
            return events[:i], True
    return events, False


def census(gc):
    return [{k: u.get(k) for k in ("id", "faction", "coop", "hasAI")} for u in battle_state(gc).get("units") or []]


def census_bad(host, client, squad):
    bad = []
    hc, cc = census(host), census(client)
    for nm, cen in (("host", hc), ("client", cc)):
        f0 = [u for u in cen if u.get("faction") == 0]
        f1 = [u for u in cen if u.get("faction") == 1]
        if len(f0) != len(squad):
            bad.append(f"{nm}: {len(f0)} faction-0 units (want the squad's {len(squad)})")
        bad += [f"{nm}: unit {u['id']} faction 0 seat {u.get('coop')}" for u in f0 if u.get("coop") != 1]
        if not f1:
            bad.append(f"{nm}: no faction-1 unit")
        bad += [f"{nm}: unit {u['id']} faction 1 seat {u.get('coop')} hasAI {u.get('hasAI')}" for u in f1
                if u.get("coop") != 0 or u.get("hasAI") is not False]
        bad += [f"{nm}: unit {u['id']} faction {u.get('faction')}" for u in cen if u.get("faction") not in (0, 1)]
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop")) for u in cen)  # noqa: E731
    if key(hc) != key(cc):
        bad.append(f"census host {key(hc)} != client {key(cc)}")
    return bad


def entry_bad(host, client, squad, spine):
    bad = [] if spine is True else [f"briefings: {spine}"]
    if not (in_battle(host) and in_battle(client)):
        return bad + [f"inBattle host {in_battle(host)} client {in_battle(client)}"]
    bad += census_bad(host, client, squad)
    fp = [battle_state(gc).get("mapFingerprint") for gc in (host, client)]
    if fp[0] is None or fp[0] != fp[1]:
        bad.append(f"mapFingerprint host {fp[0]!r} client {fp[1]!r}")
    try:
        session.assert_hash_clean(host, client, full=True)
    except Exception as e:  # noqa: BLE001
        bad.append(f"hash_now full: {str(e)[:300]}")
    return bad


def briefings(host, client):
    try:
        session.briefings_to_battlescape(host, client)
        return True
    except Exception as e:  # noqa: BLE001
        return f"{type(e).__name__}: {str(e)[:300]}"


def leave_battle(host, client, ev):
    """The client's ABORT, its AbortMissionState OK (X-COM's retreat asks nobody), both debriefings OK, both on the
    globe (<= GEO_S). Records the steps; never raises."""
    rec = {}
    if in_battle(client):
        rec["abort"] = q(client, "battle_action", action="abort")
        t0 = time.time()
        while time.time() - t0 < 30 and "AbortMissionState" not in stack(client):
            time.sleep(0.25)
        rec["ok"] = q(client, "dismiss_popup").get("handled")
        rec["retreat"] = safe(lambda: session.pvp_retreat(host, host))
    deadline = time.time() + GEO_S
    for gc in (host, client):
        rec[gc.name] = safe(lambda gc=gc: gc.wait_for("back on the geoscape", lambda: session.drain_to_geoscape(
            gc, deadline, 0.4), timeout=GEO_S + 10, interval=1.0))
    settle_globe(host, client)
    rec["stacks"] = [stack(host), stack(client)]
    ev["leave"] = rec


def settle_globe(host, client, timeout=20):
    """Both machines' plain popups drained (a world repair's report window among them) until both tops are
    GeoscapeState."""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if top(host) == "GeoscapeState" and top(client) == "GeoscapeState" and not (in_battle(host) or in_battle(client)):
            return True
        for gc in (host, client):
            if top(gc) not in ("GeoscapeState", "BattlescapeState"):
                safe(lambda gc=gc: geo.drain_popups(gc))
        time.sleep(0.3)
    return False


def watch(host, client, secs, craft_id, site_id=None):
    """secs of samples (0.2 s): inBattle on both, the client's CoopState 3, the Skyranger home on both, the client's
    copy of the site, checksums equal. Returns the first time each condition held (None = never)."""
    t0, first, seen = time.time(), {}, {"inBattle": False}
    while time.time() - t0 < secs:
        t = round(time.time() - t0, 2)
        ib = in_battle(host) or in_battle(client)
        seen["inBattle"] = seen["inBattle"] or ib
        d = dialog(client)
        if not (d.get("present") and d.get("code") == WAIT):
            first.setdefault("noWait", t)
        if home(sky_of(host, craft_id)) and home(sky_of(client, craft_id)):
            first.setdefault("home", t)
        if site_id is not None and not any(m.get("id") == site_id for m in q(client, "geo_state").get("missionSites") or []):
            first.setdefault("siteGone", t)
        if checksum(host) and checksum(host) == checksum(client):
            first.setdefault("checksumEqual", t)
        time.sleep(0.2)
    first["inBattleSeen"] = seen["inBattle"]
    first["sky"] = [sky_of(host, craft_id), sky_of(client, craft_id)]
    return first


# ---------------------------------------------------------------- rows
def battle_row(row, host, client, ctx, cur_c, cur_h, t_yes, samples_fn=None):
    """The hold-shaped part after the YES: samples to the entry, the briefings, and the cells shared by hold."""
    samples = sample_until_both_in(host, client, t_yes)
    row.ev["samples"] = {"n": len(samples), "first": samples[:3], "last": samples[-2:]}
    spine = briefings(host, client) if in_battle(host) and in_battle(client) else "not both inBattle"
    return samples, spine


def row_hold(row, host, client, ctx):
    st = PF.stage_landing_host(host, client, ctx["x"], POINTS["hold"])
    ctx["squad"] = st["squad"]
    row.ev["stage"] = st
    cur_c, cur_h = log_mark(client), log_mark(host)
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    t_yes = time.time()
    row.ev["confirm"] = q(client, "confirm_landing")
    samples, spine = battle_row(row, host, client, ctx, cur_c, cur_h, t_yes)
    ev_c = screens(client, cur_c)
    win, entered = until_entry(ev_c)
    row.ev["clientScreens"] = [e[1:] for e in ev_c[:14]]
    row.check("hold_up", wait_bad(samples), "every pre-entry sample is the wait (code 3, then 73 over it)")
    gb = globe_top_bad(ev_c, len(win)) if entered else ["no BattlescapeState push on the client"]
    row.check("globe_never_top", gb, "no event between the YES and the entry leaves GeoscapeState on top")
    hold_cells(row, client, ev_c, win, entered, "hold_closed_by_entry")
    pr = [e for e in ev_c if e[1] == "push" and e[2] == "ConfirmLandingState"]
    row.check("no_second_prompt", [f"{len(pr)} ConfirmLandingState push(es) after the YES"] if pr else [],
              "no ConfirmLandingState push after the YES")
    row.check("entry", entry_bad(host, client, ctx["squad"], spine),
              "both in battle, census equal (squad on seat 1, aliens on seat 0 without AI), map and hash equal")
    pvp = log_count(host, "[coop-pvp]", cur_h) + log_count(client, "[coop-pvp]", cur_c)
    row.check("no_handoff", [f"{pvp} new [coop-pvp] line(s)"] if pvp else [], "0 new [coop-pvp] lines on both")
    row.check("briefing_side", session.pvp_briefing_bad(client, host), "only the host's briefing is the aliens'")
    leave_battle(host, client, row.ev)
    left = row.ev["leave"].get("retreat")
    row.check("retreat", [] if isinstance(left, dict) and "toldS" in left else [f"client ABORT: {row.ev['leave']}"],
              f"the battle ended without a vote and the host was told: {left}")


def hold_cells(row, client, ev_c, win, entered, name):
    """The box's events from the YES's CoopState 3 to the entry end with the entry's unwind."""
    if not entered:
        return row.cell(name, False, "no BattlescapeState push on the client")
    opens = [i for i, e in enumerate(win) if e[1] == "open" and e[2] == WAIT]
    if not opens:
        return row.cell(name, False, f"no CoopState 3 opened after the YES (events {[e[1:] for e in win][:8]})")
    after = [(e[1], e[3]) for e in win[opens[0] + 1:] if e[1] in ("push", "pop") and e[2] == "CoopState"]
    if after and after[0] == ("push", 2):
        after = after[1:]                      # the box's own push
    want = [[("push", 3), ("pop", 2), ("pop", 1)], [("pop", 1)]]
    bad = [] if after in want else [f"CoopState events after the box {after} (want {want[0]} or {want[1]})"]
    if "CoopState" in stack(client):
        bad.append(f"CoopState on the client's stack in battle {stack(client)}")
    row.check(name, bad, f"the entry's unwind closed the box: {after}")


def row_waits_for_globe(row, host, client, ctx):
    st = PF.stage_landing_host(host, client, ctx["x"], POINTS["waits_for_globe"], ctx.get("squad"))
    row.ev["stage"] = st
    crash0 = crash_set()
    row.ev["graphsS"] = PF.open_graphs(host)
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    row.ev["confirm"] = q(client, "confirm_landing")
    t0, samples = time.time(), []
    while time.time() - t0 < HOLD_S:
        d = dialog(client)
        samples.append({"t": round(time.time() - t0, 2), "host": top(host), "client": top(client),
                        "code": d.get("code") if d.get("present") else None,
                        "in": [in_battle(host), in_battle(client)]})
        time.sleep(0.1)
    row.ev["heldSamples"] = samples[:3] + samples[-2:]
    bad = [f"t {s['t']}: host {s['host']} client {s['client']} code {s['code']} inBattle {s['in']}" for s in samples
           if s["host"] != "GraphsState" or any(s["in"]) or s["client"] != "CoopState" or s["code"] != WAIT][:3]
    row.check("held_off_globe", bad, f"{len(samples)} samples: host on Graphs, no battle, the client in the wait")
    if top(host) == "GraphsState":
        row.ev["close"] = q(host, "close_screens")
    else:
        row.ev["close"] = f"not sent: host top {top(host)}"
    t_close = time.time()
    while time.time() - t_close < BOTH_IN_S and not (in_battle(host) and in_battle(client)):
        time.sleep(0.1)
    secs = round(time.time() - t_close, 2)
    both = in_battle(host) and in_battle(client)
    row.check("starts_on_globe", [] if both else [f"inBattle host {in_battle(host)} client {in_battle(client)} {secs} s after the close"],
              f"both inBattle {secs} s after the host's close")
    row.ev["spine"] = briefings(host, client) if both else "not both inBattle"
    ds = [event_state(gc).get("desyncSeen") for gc in (host, client)]
    new = sorted(crash_set() - crash0)
    bad = [f"desyncSeen host/client {ds}"] if ds != [False, False] else []
    bad += [f"{len(new)} new crash file(s)"] if new else []
    row.check("waits_clean", bad, "desyncSeen false on both, 0 new crash files")
    leave_battle(host, client, row.ev)


def refusal_cells(row, host, client, ctx, st, names, t_ref, cur_c, box_after=None):
    w = watch(host, client, CLEAN_S - (time.time() - t_ref), st["craft_id"], st["site_id"])
    row.ev["watch"] = w
    refused = log_count(client, REFUSED, cur_c)
    hold, nobattle, craft, clean = names
    bad = [] if box_after is None else box_after
    if "noWait" not in w:
        bad.append("CoopState 3 still on the client's stack after 10 s")
    if refused != 1:
        bad.append(f"{refused} client log line(s) {REFUSED!r} (want 1)")
    row.check(hold, bad, f"the box closed at {w.get('noWait')} s; the client logged the refusal once")
    row.check(nobattle, ["a battle started"] if w["inBattleSeen"] else [], "no inBattle on either for 10 s")
    if w["inBattleSeen"]:
        row.cell(craft, False, "blocked: the battle starts at once")
    else:
        row.check(craft, [] if "home" in w else [f"Skyranger host/client {w['sky']}"], f"the Skyranger home at {w.get('home')} s")
    bad = [] if "checksumEqual" in w else [f"checksums differ host {checksum(host)} client {checksum(client)}"]
    if clean == "refused_clean" and "siteGone" not in w:
        bad.append(f"the client still holds site {st['site_id']}")
    row.check(clean, bad, f"checksums equal at {w.get('checksumEqual')} s; site gone at {w.get('siteGone')} s")


def row_refused(row, host, client, ctx):
    st = PF.stage_landing_host(host, client, ctx["x"], POINTS["refused"], ctx.get("squad"))
    row.ev["stage"] = st
    row.ev["graphsS"] = PF.open_graphs(host)
    cur_c = log_mark(client)
    a0 = answers(client)
    row.ev["confirm"] = q(client, "confirm_landing")
    # the host has answered the landing YES before the target goes (else the removal can reach it first)
    t0 = time.time()
    while time.time() - t0 < CLEAN_S and answers(client) <= a0:
        time.sleep(0.05)
    row.ev["answeredS"] = round(time.time() - t0, 2) if answers(client) > a0 else None
    if in_battle(host) or in_battle(client):
        # the battle started at once: no start is left to refuse, so the target stays and the battle is left
        row.ev["remove"] = "not sent: the battle started at once"
        ok, _s = wait_both_in(host, client)
        row.ev["spine"] = briefings(host, client) if ok else "not both inBattle"
        w = watch(host, client, 1.0, st["craft_id"])
        refused = log_count(client, REFUSED, cur_c)
        row.check("hold_released", [f"{refused} client log line(s) {REFUSED!r} (want 1)"] if refused != 1 else [],
                  "the client logged the refusal once")
        row.check("no_battle", ["a battle started"] if w["inBattleSeen"] else [], "no inBattle on either")
        row.block(["craft_home", "refused_clean"], "the battle starts at once")
        leave_battle(host, client, row.ev)
        return
    row.ev["remove"] = q(host, "remove_mission_site", id=st["site_id"])
    if top(host) == "GraphsState":
        row.ev["close"] = q(host, "close_screens")
    else:
        row.ev["close"] = f"not sent: host top {top(host)}"
    refusal_cells(row, host, client, ctx, st, ROWS["refused"], time.time(), cur_c)
    leave_battle(host, client, row.ev)


def wait_both_in(host, client):
    t0 = time.time()
    while time.time() - t0 < BOTH_IN_S and not (in_battle(host) and in_battle(client)):
        time.sleep(0.1)
    return in_battle(host) and in_battle(client), round(time.time() - t0, 2)


def row_refused_on_globe(row, host, client, ctx):
    st = PF.stage_landing_host(host, client, ctx["x"], POINTS["refused_on_globe"], ctx.get("squad"))
    row.ev["stage"] = st
    row.ev["remove"] = q(host, "remove_mission_site", id=st["site_id"])
    cur_c = log_mark(client)
    t_yes = time.time()
    row.ev["confirm"] = q(client, "confirm_landing")
    time.sleep(0.5)
    opens = [e for e in screens(client, cur_c) if e[1] == "open" and e[2] == WAIT]
    box = [] if opens else ["no CoopState 3 opened after the YES"]
    refusal_cells(row, host, client, ctx, st, ROWS["refused_on_globe"], t_yes, cur_c, box)
    leave_battle(host, client, row.ev)


def row_cydonia(row, host, client, ctx):
    x = ctx["x"]
    sky = next(c for c in x.get("crafts") or [] if "SKYRANGER" in (c.get("type") or ""))
    q(host, "craft_force", craft_id=sky["id"], craft_type=sky["type"], status="STR_READY", lon=x["lon"], lat=x["lat"])
    settle_globe(host, client)
    ids = sorted(s["id"] for s in PF._soldiers_in(client, BASE))
    squad = ctx.get("squad") or ids[:2]
    for sid in ids:
        q(client, "craft_assign", craft_id=sky["id"], craft_type=sky["type"], base=BASE, soldier_id=sid, on=sid in squad)
    row.ev["route"] = [q(client, "open_select_destination", craft_id=sky["id"], craft_type=sky["type"]),
                       q(client, "open_cydonia", craft_id=sky["id"]), stack(client)]
    route = ["GeoscapeState", "SelectDestinationState", "ConfirmCydoniaState"]
    if stack(client) != route:
        raise RuntimeError(f"the route: client stack {stack(client)} (want {route})")
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    t_yes = time.time()
    row.ev["confirm"] = q(client, "confirm_cydonia")
    samples = sample_until_both_in(host, client, t_yes)
    row.ev["samples"] = {"n": len(samples), "first": samples[:3], "last": samples[-2:]}
    host_stack = stack(host)
    row.ev["hostStackAtEntry"] = host_stack
    pre = [s for s in samples if "BattlescapeState" not in s["stack"]]
    bad = [f"t {s['t']}: stack {s['stack']} code {s['code']}" for s in pre
           if not ((s["stack"] == ["GeoscapeState", "CoopState"] and s["code"] == WAIT)
                   or (s["stack"] == ["GeoscapeState", "CoopState", "CoopState"] and s["code"] == DOWNLOAD))][:3]
    row.check("cydonia_hold", bad or ([] if pre else ["no pre-entry sample"]),
              "every pre-entry sample is [GeoscapeState, CoopState 3] or [.., CoopState 73]")
    spine = briefings(host, client) if in_battle(host) and in_battle(client) else "not both inBattle"
    bad = entry_bad(host, client, squad, spine)
    mt = [battle_state(gc).get("missionType") for gc in (host, client)]
    bad += [f"missionType {mt} (want {CYDONIA} on both)"] if mt != [CYDONIA, CYDONIA] else []
    row.check("cydonia_entry", bad, "both in the final mission, census as entry")
    hs = stack(host)
    row.check("cydonia_host_globe", [] if "GeoscapeState" in hs and in_battle(host) else [f"host stack {hs}"],
              f"the host's stack under the battle holds GeoscapeState ({hs[:2]})")


ROW_FNS = {"hold": row_hold, "waits_for_globe": row_waits_for_globe, "refused": row_refused,
           "refused_on_globe": row_refused_on_globe, "cydonia": row_cydonia}


def bring_up(host, client):
    """The campaign, then the X-COM base and the one-world sides; raises on a miss."""
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    geo.slow_clock(host, client)
    hs, cs = q(host, "coop_sides"), q(client, "coop_sides")
    x = x_base(client)
    soldiers = PF._soldiers_in(client, BASE)
    bad = [] if gm == 3 else [f"gamemode {gm}"]
    bad += [] if hs.get("oneWorld") and hs.get("playsAliens") else [f"host coop_sides {hs}"]
    bad += [] if q(client, "get_coop").get("campaignReplica") else ["client is not a campaign replica"]
    bad += [] if x and any("SKYRANGER" in (c.get("type") or "") for c in x.get("crafts") or []) else [f"no {BASE} Skyranger"]
    bad += [] if len(soldiers) >= 2 else [f"{len(soldiers)} soldiers at {BASE}"]
    if bad:
        raise RuntimeError("; ".join(bad))
    return x


def main():
    host = GameClient("host", None, make_user_dir("pvp_ha_landing_host"))
    client = GameClient("client", None, make_user_dir("pvp_ha_landing_client"))
    wanted = sys.argv[1:] or list(ROWS)
    t0 = time.time()
    ctx = {}
    try:
        ctx["x"] = bring_up(host, client)
    except Exception as e:  # noqa: BLE001
        capture("boot", host, client)
        for name in wanted:
            row = Row(name, ROWS[name])
            row.block(ROWS[name], f"boot: {type(e).__name__}: {str(e)[:300]}")
            row.finish()
        ctx = None
    if ctx is not None:
        for name in wanted:
            row = Row(name, ROWS[name])
            t_row = time.time()
            err = None
            try:
                ROW_FNS[name](row, host, client, ctx)
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {str(e)[:400]}"
                capture(name, host, client)
                safe(lambda: leave_battle(host, client, row.ev))
            row.ev["wallS"] = round(time.time() - t_row, 1)
            row.finish(err)
    for gc in (host, client):
        safe(lambda gc=gc: gc.shutdown(expected_returncodes=(0, 1, -9, 9, 15, None)), 0)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: landings on the host's one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
