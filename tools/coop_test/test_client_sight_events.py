"""test_client_sight_events.py: on the co-op second player's machine an alien's `visible` flag and
each X-COM soldier's list of seen units follow vanilla when another soldier opens a door (door_reveal) and when an AI
unit thinks during its own turn (ai_think). The second player's off-turn view follows vanilla: an alien no X-COM soldier
sees stays hidden, and a seen one is shown.

Vanilla refreshes sight through the doorway right after a door opens (TileEngine::unitOpensDoor :4240-:4242) and hides
the acting AI unit, then refreshes sight around it, before each AI action (BattlescapeGame::handleAI :373-:375). The
second player's machine runs neither and computes no sight: the host ships each changed `visible` flag and seen-unit
list in the delta of the event that changed it (connectionTCP.cpp diffSight, applyDelta).

Fixture facts (equal in two boots): after the door opens, the host draws A and lists it in V's seen units; a client that
neither computes sight nor receives the host's does not draw A, and V's list stays empty. With SEED_AI_THINK, A's first
action is an auto shot at W without walking. The host hides A at each think (the first ev of each of A's actions ships
vis false, seq 18 and 25) and draws it again for the short gap after an action that leaves a hit soldier seeing it (the
bt_action_end at seq 24 and 39 ships vis true, the next ev false). The door is a normal barn door, not a UFO door: its
west-wall part leaves the door census and a north-wall part appears when it opens.

ONE classic co-op day boot (lobby key 46640, user dirs client_sight_events_host / client_sight_events_client),
test_client_alien_sight's boot (copied): SEED_ROSTER 1 before open_new_battle, SEED_MAP 1 before newbattle_ok,
seat_count 2, pin_ai_neutral (A = the only alien), reactions 0 for every X-COM unit on both, A base TU 54; A on A_BOOT
facing 5 checked on both.

Rows, in order (every row runs after a failure):
  door_reveal  another soldier opens the door; V can see A through it. tele O (8) to O_TILE facing O_DIR0, V (9) to
      V_DOOR facing V_DOOR_DIR; client turn intent O -> O_OPEN_DIR (a real rotation opens nothing), then the same
      intent again (the zero-tick re-issue opens the door it faces, as in repro_door_deterministic's
      phase_turn_opens_door).
      door_reveal-pre   (after the rotation) the door closed on both, no `door` ev, vis false on both, A in neither
                        machine's list(V) nor list(O), O facing O_OPEN_DIR on both.
      door_reveal-open  (after the door chain: seq barrier, wait_host_idle) the door open on both (census equal), host
                        vis true and A in host list(V) (precondition: vanilla revealed A).
      door_reveal-here  here(client) true.
      door_reveal-list  list(client, V) equal to list(host, V).
  ai_think  the AI alien loses its last viewer during its own turn and acts without walking. tele A to THINK_A_TILE
      facing 5, A base TU 54, W (10) to W_TILE facing W_DIR (A behind W, W in A's cone), V to V_TILE facing 6, client
      turn intent V -> 7; END TURN (client first, host set_seed SEED_AI_THINK right before its press); host held on its
      alien-side NextTurnState, client caught up; tele V to V_AWAY facing 2 (A behind V); screens closed client first,
      then the host's (the AI runs); sampled until side 0 on both and the seq barrier.
      ai_think-pre     while held: side 1 on both; vis true on both; W in host list(A).
      ai_think-host    a host side-1 sample with vis false while A is on THINK_A_TILE (precondition: vanilla's think
                       hid A).
      ai_think-hidden  in every qualifying sample (taken after the client applied the first ev of A's first action, the
                       client's A on THINK_A_TILE, client side 1) here(client) equals A's vis as the host shipped it at
                       a seq the client had applied while the sample read its state (the host's `[coop-delta]` log
                       lines); >= 3 qualifying samples in which A is hidden.
  Every row: <row>-common (hash_now full: every bucket EQUAL; event_state.desyncSeen false on both; 0 new crash files).
"here(gc)" / "vis(gc)" = A's battle_state units[].visibleHere / visible on that machine; "list(gc, U)" = U's
units[].visibleUnits. The sampler polls the host's battle_state, then the client's event_state, battle_state and
event_state again, every 0.25 s under test_client_alien_sight's per-GameClient lock.

A client that neither computes sight nor receives the host's fails door_reveal-here, door_reveal-list and
ai_think-hidden; every other cell passes. With the host's sight, every cell passes.

Each row prints one "EVIDENCE <row>:" line, one PASS / FAIL line per cell and "ROW <row>: PASS|FAIL". A bring-up
failure prints ONE "CAPTURE boot:" line and fails every row "boot"; a staging miss fails that row's cells "staging".
No skip, no second boot, no other fixture; exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_client_sight_events.py
"""

import glob
import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
from harness import GameClient, make_user_dir
import session
from session import battle_state, event_state, pin_ai_neutral, assert_hash_clean
import repro_atom_walk as raw
from test_delta_core import both, tele_both, settle_on_battlescape
# vis, ua, snap, close_screens, top, states, client_turn, Sampler and the per-GameClient lock (installed on import)
import test_client_alien_sight as cas

# ----- fixture values (equal in two boots) -----
SEED_ROSTER, SEED_MAP = 1, 1
MAP_FP = -4.48310638993e+18
SEATED = [8, 9]
A_ID, A_TYPE = 1000000, "STR_SECTOID_SOLDIER"   # the only alien (pin_ai_neutral)
A_BOOT, A_BOOT_DIR = (27, 12, 0), 5             # A at boot, inside the barn
O_ID, V_ID, W_ID = 8, 9, 10                     # O opens the door, V watches, W is A's target in ai_think
DOOR = (29, 13, 0, 1)                           # the closed barn door's census entry (a normal door, west wall)
DOOR_OPEN = (29, 13, 0, 2)                      # the census entry the opened door leaves on that tile (north wall)
O_TILE, O_DIR0, O_OPEN_DIR = (28, 13, 0), 4, 2  # A never in O's cone through the rotation 4 -> 3 -> 2
V_DOOR, V_DOOR_DIR = (32, 14, 0), 6             # V sees A through the open door (O in place)
THINK_A_TILE, THINK_A_DIR, A_TU = (20, 18, 0), 5, 54  # A base TU (set_stat, no refill: recovered at A's side start)
W_TILE, W_DIR = (19, 20, 0), 5                  # inside A's cone 5; A behind W
V_TILE, V_DIR, V_TURN = (28, 18, 0), 6, 7       # the turn to 7 shows A on both
V_AWAY, V_AWAY_DIR = (29, 18, 0), 2             # A behind V: nobody sees A once the host's think runs
SEED_AI_THINK = 1                               # host set_seed before its END TURN press: A's first action shoots W
MIN_Q = 3                                       # the fewest qualifying samples ai_think-hidden accepts
KEY = "46640"                                   # this file's lobby key

ROWS = (("door_reveal", ("door_reveal-pre", "door_reveal-open", "door_reveal-here", "door_reveal-list",
                         "door_reveal-common")),
        ("ai_think", ("ai_think-pre", "ai_think-host", "ai_think-hidden", "ai_think-common")))
RESULTS = {}
CRASH0 = set()
_BUF = {"ev": [], "lines": []}
ua, short = cas.ua, cas.short


def ev(text):
    _BUF["ev"].append(text)


def cell(name, ok, detail):
    RESULTS[name] = bool(ok)
    _BUF["lines"].append(f"{'PASS' if ok else 'FAIL'} {name}: {detail}")


def flush_row(row, cells):
    print(f"EVIDENCE {row}: {' || '.join(_BUF['ev'])}", flush=True)
    for line in _BUF["lines"]:
        print(line, flush=True)
    print(f"ROW {row}: {'PASS' if all(RESULTS.get(c) for c in cells) else 'FAIL'}", flush=True)
    _BUF["ev"], _BUF["lines"] = [], []


def crash_files():
    return set(glob.glob(os.path.join(harness.CRASH_DIR, "crash_*")))


def common(host, client, row):
    try:
        assert_hash_clean(host, client, full=True, what=f"client_sight_events {row}")
        h = "EQUAL"
    except AssertionError as e:
        h = str(e)[:600]
    ds = (event_state(host).get("desyncSeen"), event_state(client).get("desyncSeen"))
    new = sorted(crash_files() - CRASH0)
    cell(f"{row}-common", h == "EQUAL" and ds == (False, False) and not new,
         f"hash_now full {h}; desyncSeen h/c {ds}; new crash files {new}")


def staging_miss(cells, detail):
    """A staging step off its pin: the row's cells FAIL "staging" (its common cell is still measured)."""
    ev(f"staging miss: {detail}")
    for c in cells:
        if c not in RESULTS and not c.endswith("-common"):
            cell(c, False, f"staging: {detail}")


def evs_a(gc, seq0):
    return [(e.get("seq"), e.get("kind"), e.get("actionId"))
            for e in (gc.cmd({"cmd": "event_log", "tail": 400}).get("events") or []) if (e.get("seq") or 0) > seq0]


def door_state(gc):
    keys = {(d["x"], d["y"], d["z"], d["part"]) for d in session.find_doors(gc)}
    if DOOR in keys and DOOR_OPEN not in keys:
        return "closed"
    return "open" if DOOR_OPEN in keys and DOOR not in keys else f"other {sorted(keys)}"


def at(s, uid, pos, d):
    return all(ua(s[m], uid).get("pos") == pos and ua(s[m], uid).get("dir") == d for m in ("h", "c"))


def lists(s, uid):
    return ua(s["h"], uid).get("sees"), ua(s["c"], uid).get("sees")


def first_cue(host, seq):
    """The host's `[coop-cue] <kind> seq <seq> ...` line (actor / unit evidence)."""
    try:
        with open(os.path.join(host.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                if f"seq {seq} actionId" in line and "[coop-cue]" in line:
                    return line.split("[coop-cue]", 1)[1].strip()[:300]
    except OSError as e:
        return short(e, 120)
    return None


DELTA_LINE = re.compile(r"\[coop-delta\] attached to seq (\d+) kind=\S+ \(\d+ bytes\): (.*)$")


def host_vis_shipped(host, uid, seq0):
    """(seq, vis) for each delta the host shipped after seq0 that sets unit uid's `vis`, read from the host's
    `[coop-delta] attached to seq N kind=K (B bytes): <json>` log lines, and the seqs whose logged json does not parse
    (the log keeps the first 1500 characters)."""
    shipped, unread = [], []
    try:
        with open(os.path.join(host.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                m = DELTA_LINE.search(line)
                if not m or int(m.group(1)) <= seq0:
                    continue
                try:
                    d = json.loads(m.group(2))
                except ValueError:
                    unread.append(int(m.group(1)))
                    continue
                for u in d.get("units") or []:
                    if u.get("id") == uid and "vis" in u:
                        shipped.append((int(m.group(1)), u["vis"]))
    except OSError as e:
        unread.append(short(e, 120))
    return shipped, unread


class Sampler(cas.Sampler):
    """test_client_alien_sight's sampler plus the client's event_state.lastSeqApplied read before (cSeq0) and after
    (cSeq) the client's battle_state in each sample."""

    def run(self):
        while not self.stop_ev.is_set():
            ts = time.time()
            try:
                h = cas.vis(self.host)
                c_seq0 = event_state(self.client).get("lastSeqApplied")
                c = cas.vis(self.client)
                self.rows.append({"t": round(ts - self.t0, 2), "h": h, "c": c, "cSeq0": c_seq0,
                                  "cSeq": event_state(self.client).get("lastSeqApplied")})
            except Exception as e:  # recorded, never retried
                self.rows.append({"t": round(ts - self.t0, 2), "error": short(e, 200)})
            dt = cas.PERIOD - (time.time() - ts)
            if dt > 0:
                self.stop_ev.wait(dt)


# ===================== rows =====================


def row_door_reveal(host, client):
    cells = dict(ROWS)["door_reveal"]
    tele_both(host, client, O_ID, O_TILE, O_DIR0)
    tele_both(host, client, V_ID, V_DOOR, V_DOOR_DIR)
    s0 = cas.snap(host, client)
    if not (at(s0, O_ID, O_TILE, O_DIR0) and at(s0, V_ID, V_DOOR, V_DOOR_DIR) and at(s0, A_ID, A_BOOT, A_BOOT_DIR)):
        staging_miss(cells, cas.fmt(s0))
        return common(host, client, "door_reveal")
    seq0 = event_state(host).get("lastSeqEmitted") or 0
    de0 = event_state(host).get("coopDoorEvsEmitted")
    r1, s1 = cas.client_turn(host, client, O_ID, O_OPEN_DIR)
    de1 = event_state(host).get("coopDoorEvsEmitted")
    d1 = (door_state(host), door_state(client))
    rot = evs_a(host, seq0)
    seq1 = event_state(host).get("lastSeqEmitted") or 0
    r2 = client.cmd({"cmd": "battle_intent", "kind": "turn", "actor": O_ID, "toDir": O_OPEN_DIR})
    host.wait_for("host door ev", lambda: (event_state(host).get("coopDoorEvsEmitted") or 0) > (de1 or 0) or None,
                  timeout=20)
    session.wait_seq_barrier(host, client, timeout=30)
    session.wait_host_idle(host, client, timeout=30)
    s2 = cas.snap(host, client)
    d2 = (door_state(host), door_state(client))
    census_eq = session.door_census(host) == session.door_census(client)
    hev, cev = evs_a(host, seq1), evs_a(client, seq1)
    ev(f"door_reveal: rotation intent {r1} evs {rot}; door intent {r2} host evs {hev} client evs {cev} | door h/c "
       f"{d1} -> {d2} (census equal {census_eq}) | O dir h/c {ua(s2['h'], O_ID).get('dir')}/"
       f"{ua(s2['c'], O_ID).get('dir')} V dir h/c {ua(s2['h'], V_ID).get('dir')}/{ua(s2['c'], V_ID).get('dir')} | "
       f"client selected {s2['c']['sel']} | list(O) h/c {lists(s2, O_ID)} | after {cas.fmt(s2)}")
    v1, lv1, lo1 = (ua(s1["h"]).get("vis"), ua(s1["c"]).get("vis")), lists(s1, V_ID), lists(s1, O_ID)
    no_a = all(A_ID not in (x or []) for x in lv1 + lo1)
    o_dirs = (ua(s1["h"], O_ID).get("dir"), ua(s1["c"], O_ID).get("dir"))
    cell("door_reveal-pre", d1 == ("closed", "closed") and de1 == de0 and not any(k == "door" for _, k, _a in rot)
         and v1 == (False, False) and no_a and o_dirs == (O_OPEN_DIR, O_OPEN_DIR),
         f"door h/c {d1}; coopDoorEvsEmitted {de0} -> {de1}; evs {rot}; vis h/c {v1}; list(V) h/c {lv1}; list(O) h/c "
         f"{lo1}; O dir h/c {o_dirs} (want closed, no door ev, False, no A, {O_OPEN_DIR})")
    hv, lv2 = ua(s2["h"]).get("vis"), lists(s2, V_ID)
    cell("door_reveal-open", d2 == ("open", "open") and census_eq and any(k == "door" for _, k, _a in hev)
         and hv is True and A_ID in (lv2[0] or []),
         f"door h/c {d2} census equal {census_eq}; host vis {hv}; host list(V) {lv2[0]} (precondition: open, True, "
         f"holds {A_ID})")
    here = ua(s2["c"]).get("here")
    cell("door_reveal-here", here is True, f"here(client) {here} (want True)")
    cell("door_reveal-list", lv2[1] == lv2[0], f"list(V) host {lv2[0]} client {lv2[1]} (want equal)")
    common(host, client, "door_reveal")


def ai_think_cycle(host, client):
    rec = {"seq0": event_state(host).get("lastSeqEmitted") or 0}
    turn0 = battle_state(host).get("turn")
    smp = Sampler(host, client)
    smp.start()
    try:
        client.ok({"cmd": "battle_action", "action": "end_turn_button"})
        host.wait_for("host END TURN 1/2", lambda: battle_state(host).get("coopEndTurnText") == "END TURN 1/2" or None,
                      timeout=20)
        host.ok({"cmd": "set_seed", "seed": SEED_AI_THINK})
        host.ok({"cmd": "battle_action", "action": "end_turn_button"})
        host.wait_for("alien side on both, host held on its turn screen",
                      lambda: (battle_state(host).get("side") == 1 and "NextTurnState" in (cas.top(host) or "")
                               and battle_state(client).get("side") == 1) or None, timeout=30)

        def caught():
            c, h = event_state(client), event_state(host)
            return (c.get("lastSeqApplied") == h.get("lastSeqEmitted") and c.get("queueDepth") == 0) or None
        try:
            client.wait_for("client applied every host ev while the host is held", caught, timeout=10)
            rec["caught"] = True
        except TimeoutError as e:
            rec["caught"] = short(e, 200)
        rec["held"], rec["heldTop"] = cas.snap(host, client), cas.top(host)
        rec["heldSeq"] = event_state(host).get("lastSeqEmitted") or 0
        tele_both(host, client, V_ID, V_AWAY, V_AWAY_DIR)
        rec["screens"] = (cas.close_screens(client), cas.close_screens(host))
        deadline = time.time() + 60
        while time.time() < deadline:
            hs = battle_state(host)
            if hs.get("side") == 0 and hs.get("turn", -1) >= turn0 + 1 and "NextTurnState" not in (cas.top(host) or ""):
                break
            if "NextTurnState" in (cas.top(host) or ""):
                cas.close_screens(host)
            time.sleep(0.05)
        session.wait_seq_barrier(host, client, timeout=30)
    finally:
        rec["rows"], rec["errors"] = smp.stop()
    rec["hev"] = evs_a(host, rec["seq0"])
    settle_on_battlescape(client)
    settle_on_battlescape(host)
    session.wait_host_idle(host, client, timeout=30)
    rec["post"] = cas.snap(host, client)
    w = session.units_by_id(battle_state(host)).get(W_ID) or {}
    rec["w"] = (w.get("health"), w.get("isOut"))
    return rec


def row_ai_think(host, client):
    cells = dict(ROWS)["ai_think"]
    tele_both(host, client, A_ID, THINK_A_TILE, THINK_A_DIR)
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": A_ID, "stat": "tu", "value": A_TU},
         ("tu",))
    tele_both(host, client, W_ID, W_TILE, W_DIR)
    tele_both(host, client, V_ID, V_TILE, V_DIR)
    r, s = cas.client_turn(host, client, V_ID, V_TURN)
    if not (at(s, A_ID, THINK_A_TILE, THINK_A_DIR) and at(s, W_ID, W_TILE, W_DIR) and at(s, V_ID, V_TILE, V_TURN)):
        staging_miss(cells, f"intent {r}; {cas.fmt(s)}")
        return common(host, client, "ai_think")
    rec = ai_think_cycle(host, client)
    held, rows = rec["held"], rec["rows"]
    sb = [q for q, k, _a in rec["hev"] if k == "side_begin"]
    first = next(((q, k, a) for q, k, a in rec["hev"] if sb and q > sb[0] and a), None)
    a_evs = [(q, k, a) for q, k, a in rec["hev"] if a]
    host_false = [r["t"] for r in rows if r["h"]["side"] == 1 and ua(r["h"]).get("vis") is False
                  and ua(r["h"]).get("pos") == THINK_A_TILE]
    qual = [r for r in rows if first and (r.get("cSeq") or 0) >= first[0] and r["c"]["side"] == 1
            and ua(r["c"]).get("pos") == THINK_A_TILE]
    shipped, unread = host_vis_shipped(host, A_ID, rec.get("heldSeq") or 0)
    held_vis = ua(held["h"]).get("vis")

    def shipped_at(seq):
        v = held_vis
        for q, x in shipped:
            if q <= seq:
                v = x
        return v
    checks = []                                 # (t, cSeq0, cSeq, here(client), the vis values shipped in between)
    for r in qual:
        lo, hi = r.get("cSeq0") or 0, r.get("cSeq") or 0
        checks.append((r["t"], lo, hi, ua(r["c"]).get("here"),
                       sorted({shipped_at(q) for q in range(min(lo, hi), hi + 1)}, key=str)))
    mism = [c for c in checks if c[3] not in c[4]]
    hidden = [c for c in checks if c[4] == [False] and c[3] is False]
    top_seq = max([c[2] for c in checks] or [0])
    unread_in = [q for q in unread if not isinstance(q, int) or q <= top_seq]
    ev(f"ai_think: staged {cas.fmt(s)} | held (caught {rec['caught']}, host top {rec['heldTop']}) {cas.fmt(held)} | "
       f"first ev of A's first action {first} cue {first_cue(host, first[0]) if first else None} | A evs {a_evs} | W "
       f"health/out {rec['w']} | samples {len(rows)}, host side-1 false-on-tile {len(host_false)}, qualifying "
       f"{len(qual)} (t, cSeq0, cSeq, here(client), shipped) {checks} | host shipped vis(A) after seq "
       f"{rec.get('heldSeq')} {shipped} | sampler errors {rec['errors']} | after {cas.fmt(rec['post'])}")
    hv = (ua(held["h"]).get("vis"), ua(held["c"]).get("vis"))
    a_list = ua(held["h"]).get("sees") or []
    sides = (held["h"]["side"], held["c"]["side"])
    cell("ai_think-pre", sides == (1, 1) and rec["caught"] is True and "NextTurnState" in (rec["heldTop"] or "")
         and hv == (True, True) and W_ID in a_list,
         f"side h/c {sides}; caught {rec['caught']}; host top {rec['heldTop']}; vis h/c {hv}; host list(A) {a_list} "
         f"(want 1/1, True, NextTurnState, True/True, holds {W_ID})")
    cell("ai_think-host", len(host_false) >= 1,
         f"host side-1 samples with vis False while A on {THINK_A_TILE}: {len(host_false)} at t {host_false[:6]} "
         f"(precondition >= 1: vanilla's think hid A)")
    cell("ai_think-hidden", len(hidden) >= MIN_Q and not mism and not unread_in,
         f"{len(qual)} qualifying samples (after seq {first[0] if first else None}, client A on {THINK_A_TILE}, "
         f"client side 1): {len(hidden)} with A hidden, here(client) vs host-shipped vis mismatches "
         f"(t, cSeq0, cSeq, here, shipped) {mism[:6]}; unread delta lines {unread_in} (want >= {MIN_Q} hidden, no "
         f"mismatch, none unread)")
    common(host, client, "ai_think")


ROW_FNS = {"door_reveal": row_door_reveal, "ai_think": row_ai_think}


# ===================== bring-up =====================


def boot(host, client):
    """test_client_alien_sight's boot with this file's key (copied): SEED_ROSTER on the host before open_new_battle,
    SEED_MAP before newbattle_ok, seat_count 2, pin_ai_neutral, every live X-COM unit's reactions 0 on both (client
    first), A base TU 54; A on A_BOOT facing A_BOOT_DIR on both."""
    host.spawn(); host.connect()
    client.spawn(); client.connect()
    host.ok({"cmd": "set_seed", "seed": SEED_ROSTER})
    raw.skirmish_host(host, KEY)
    raw.skirmish_client_at_browser(client)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEY, "player": raw.CLIENT_PLAYER})
    host.wait_for("host popup", lambda: session.has_state(host, "Profile"))
    client.wait_for("client popup", lambda: session.has_state(client, "Profile"))
    host.ok({"cmd": "profile_ok"})
    client.ok({"cmd": "profile_ok"})
    host.wait_for("start offered", lambda: raw.lobby(host).get("buttonVisible") or None)
    seated = {}
    session.drive_to_battlescape(host, client, seated, seat_count=2,
                                 pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": SEED_MAP}))
    hs, cs = battle_state(host), battle_state(client)
    assert hs.get("mapFingerprint") == MAP_FP and cs.get("mapFingerprint") == MAP_FP, (
        f"mapFingerprint host={hs.get('mapFingerprint')!r} client={cs.get('mapFingerprint')!r} (baked {MAP_FP!r})")
    assert seated.get("soldierIds") == SEATED, f"seated {seated.get('soldierIds')} (baked {SEATED})"
    pinned = pin_ai_neutral(host, client, tag="client_sight_events")
    assert pinned == [A_ID], f"pin_ai_neutral pinned {pinned} (baked [{A_ID}])"
    uh, uc = session.units_by_id(hs), session.units_by_id(cs)
    types = ((uh.get(A_ID) or {}).get("type"), (uc.get(A_ID) or {}).get("type"))
    assert types == (A_TYPE, A_TYPE), f"A type host/client {types} (want {A_TYPE})"
    for uid, u in sorted(uh.items()):
        if u.get("faction") == 0 and not u.get("isOut"):  # FACTION_PLAYER
            both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "reactions",
                                "value": 0}, ("tu",))
    session.wait_host_idle(host, client, timeout=30)
    assert_hash_clean(host, client, full=True, what="client_sight_events bring-up")
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": A_ID, "stat": "tu", "value": A_TU},
         ("tu",))
    s = cas.snap(host, client)
    assert at(s, A_ID, A_BOOT, A_BOOT_DIR), f"A at boot: {cas.fmt(s)} (baked {A_BOOT} facing {A_BOOT_DIR})"


def capture_boot(host, client, err):
    cap = {"error": short(err, 600)}
    for gc in (host, client):
        d = {}
        for k, fn in (("states", lambda: cas.states(gc)),
                      ("battle", lambda: {k2: battle_state(gc).get(k2) for k2 in ("side", "turn")}),
                      ("phase", lambda: event_state(gc).get("phase")),
                      ("dialog", lambda: gc.cmd({"cmd": "coop_dialog_info"}))):
            try:
                d[k] = fn()
            except Exception as e:
                d[k] = short(e, 120)
        try:
            with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace") as f:
                d["log"] = [ln.rstrip() for ln in f.readlines()[-40:]]
        except OSError as e:
            d["log"] = short(e, 120)
        cap[gc.name] = d
    print(f"CAPTURE boot: {json.dumps(cap, default=str)}", flush=True)


def main():
    global CRASH0
    t0 = time.time()
    host = GameClient("host", 49852, make_user_dir("client_sight_events_host"))
    client = GameClient("client", 49853, make_user_dir("client_sight_events_client"))
    blocked = None
    try:
        try:
            boot(host, client)
            CRASH0 = crash_files()
        except Exception as e:  # a bring-up failure fails every row
            capture_boot(host, client, e)
            blocked = "boot"
        for row, cells in ROWS:
            if blocked:
                ev(f"not run ({blocked})")
                for c in cells:
                    cell(c, False, blocked)
            else:
                try:
                    ROW_FNS[row](host, client)
                except Exception as e:  # every row runs after a failure
                    ev(f"row raised {short(e)}")
                    for c in cells:
                        if c not in RESULTS:
                            cell(c, False, f"row {row} raised {short(e)}")
            flush_row(row, cells)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[client_sight_events] shutdown {gc.name}: {short(e, 200)}", flush=True)
    names = [c for _, cells in ROWS for c in cells]
    failed = [c for c in names if not RESULTS.get(c)]
    print(f"\ntest_client_sight_events: {len(names) - len(failed)}/{len(names)} cells passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
