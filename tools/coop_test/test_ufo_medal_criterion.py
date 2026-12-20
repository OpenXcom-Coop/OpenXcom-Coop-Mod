"""A commendation with the criterion totalUfosShotDown is earned only by pilots whose craft shoots down UFOs. Before the
engine knew this criterion it skipped it, so any battle gave every surviving soldier that medal at its TOP level
(X-Piratez's "Airgal" went straight to Legendary after a ground mission; X-Com Files 4.2's UFOs Shot Down medal uses the
same criterion). Not co-op specific. No lobby key.

ONE solo boot (ufo_medal_host) with the data-only mod tools/coop_test/mods/Coop_UfoMedal_Test: STR_COOP_UFO_MEDAL_TEST
(criteria totalUfosShotDown [1, 3, 7]) and the control STR_COOP_MISSION_MEDAL_TEST (criteria totalMissions [1]: every
surviving participant earns it, so the medal check provably ran). A settled New Battle (set_seed 1); every hostile killed
in ONE kill_units_real; END TURN; each NextTurnState closed until the debriefing. Then ONE soldier_record per soldier
that fought, read on the debriefing before its OK.
Row debrief:
  control_awarded: every soldier that fought holds STR_COOP_MISSION_MEDAL_TEST.
  ufo_medal_not_awarded: no soldier holds STR_COOP_UFO_MEDAL_TEST (no UFO was shot down).
Without the fix ufo_medal_not_awarded fails (every soldier holds it at level 2, the top level).
One EVIDENCE line, one PASS / FAIL line per cell, the row verdict. A step that misses its precondition fails every cell
"not reached (<step>)" with ONE CAPTURE line. Run in the foreground to completion. ONE run is the result, no skip path;
exit 0 only when every cell passes, else 2.   Run:  python tools/coop_test/test_ufo_medal_criterion.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402

SEED = 1                                                     # set_seed right before newbattle_ok
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_UfoMedal_Test")
UFO_MEDAL, CONTROL_MEDAL = "STR_COOP_UFO_MEDAL_TEST", "STR_COOP_MISSION_MEDAL_TEST"
FACTION_PLAYER, FACTION_HOSTILE = 0, 1                       # BattleUnit::UnitFaction
GEN_S, STEP_S, KILL_S, DEBRIEF_S = 180, 30, 30, 30           # bounds (s)
CELLS = ("control_awarded", "ufo_medal_not_awarded")
stack, bs = session.states_stripped, session.battle_state


class Miss(Exception):
    """A step that missed its precondition (its CAPTURE line is printed by the row)."""

    def __init__(self, step, why):
        super().__init__(f"{step}: {why}")
        self.step, self.why = step, why


def top(gc):
    s = stack(gc)
    return s[-1] if s else None


def wait_until(pred, bound, interval=0.05):
    t = time.time()
    while time.time() - t < bound:
        if pred():
            return True, round(time.time() - t, 2)
        time.sleep(interval)
    return bool(pred()), round(time.time() - t, 2)


def log_tail(gc, n=30):
    p = os.path.join(gc.user_dir, "openxcom.log")
    return open(p, encoding="utf-8", errors="replace").read().splitlines()[-n:] if os.path.exists(p) else []


def capture(tag, err, gc):
    """ONE CAPTURE line: the stack, the battle view, the engine log tail."""
    def probe(fn):
        try:
            return fn()
        except Exception as e:
            return f"probe failed: {type(e).__name__}: {e}"
    cap = {"stack": probe(lambda: stack(gc)),
           "battle": probe(lambda: {k: bs(gc).get(k) for k in ("inBattle", "side", "turn", "pendingStates", "isBusy")}),
           "logTail": probe(lambda: log_tail(gc))}
    print(f"CAPTURE {tag}: missed {err}; {json.dumps(cap, sort_keys=True, default=str)}", flush=True)


def boot(host):
    host.spawn(), host.connect(), host.ok({"cmd": "open_new_battle"})
    host.wait_for("NewBattleState", lambda: session.has_state(host, "NewBattleState"), timeout=60)
    host.ok({"cmd": "set_seed", "seed": SEED}), host.ok({"cmd": "newbattle_ok"})
    host.wait_for("SP battle", lambda: (session.has_state(host, "BriefingState") or session.has_state(
        host, "InventoryState") or session.has_state(host, "BattlescapeState")), timeout=GEN_S, interval=0.1)
    if session.has_state(host, "BriefingState"):
        host.ok({"cmd": "close_briefing"})
    host.wait_for("equip screen", lambda: session.has_state(host, "InventoryState"), timeout=STEP_S, interval=0.05)
    session.dismiss_battle_start_overlays(host)
    ok, secs = wait_until(lambda: top(host) == "BattlescapeState" and bs(host).get("pendingStates") == 0
                          and bs(host).get("side") == 0, STEP_S)
    if not ok:
        raise Miss("boot", f"settle: top BattlescapeState, pendingStates 0, side 0 not reached in {secs} s")


def to_debriefing(host, ev):
    """Kill every hostile in ONE call, END TURN, close each NextTurnState until the debriefing is on the stack."""
    units = bs(host).get("units", [])
    ev["soldiers"] = sorted(u["soldierId"] for u in units if u.get("faction") == FACTION_PLAYER
                            and not u.get("isOut") and (u.get("soldierId") or -1) >= 0)
    hostiles = [u["id"] for u in units if u.get("faction") == FACTION_HOSTILE and not u.get("isOut")]
    ev["hostiles"] = len(hostiles)
    if not ev["soldiers"] or not hostiles:
        raise Miss("battle", f"{len(ev['soldiers'])} soldiers, {len(hostiles)} hostiles (want >= 1 each)")
    host.ok({"cmd": "battle_action", "action": "kill_units_real", "units": hostiles})
    in_debrief = lambda: "DebriefingState" in stack(host)  # noqa: E731
    ok, ev["killSettleS"] = wait_until(lambda: in_debrief() or top(host) == "NextTurnState" or (
        top(host) == "BattlescapeState" and not bs(host).get("isBusy") and bs(host).get("pendingStates") == 0
        and not [u for u in bs(host).get("units", []) if u.get("faction") == FACTION_HOSTILE and not u.get("isOut")]),
        KILL_S)
    if not ok:
        raise Miss("kill", f"the kills did not settle with every hostile out in {KILL_S} s; stack {stack(host)}")
    if top(host) == "BattlescapeState":
        host.ok({"cmd": "battle_action", "action": "end_turn_button"})
    t, closes = time.time(), []
    while not in_debrief() and time.time() - t < DEBRIEF_S:
        if top(host) == "NextTurnState":
            closes.append(host.cmd({"cmd": "dismiss_popup"}).get("type"))
        time.sleep(0.05)
    ev["nextTurnCloses"], ev["debriefS"] = closes, round(time.time() - t, 2)
    if not in_debrief():
        raise Miss("debrief", f"no DebriefingState in {DEBRIEF_S} s after END TURN; stack {stack(host)}")


def medals(host, sid):
    r = host.cmd({"cmd": "soldier_record", "id": sid})
    recs = r.get("records") or []
    if r.get("count") != 1 or not recs:
        raise Miss("record", f"soldier_record id {sid}: count {r.get('count')} error {r.get('error')!r} (want 1)")
    return {c.get("type"): c.get("level") for c in (recs[0].get("diary") or {}).get("commendations") or []}


def row_debrief(host, ev):
    cells = {}
    try:
        to_debriefing(host, ev)
        got = ev["medals"] = {sid: medals(host, sid) for sid in ev["soldiers"]}
        lacking = [sid for sid, m in got.items() if CONTROL_MEDAL not in m]
        cells["control_awarded"] = (not lacking, f"{len(got) - len(lacking)} of {len(got)} soldiers hold "
                                                 f"{CONTROL_MEDAL} (want all: the medal check ran); lacking {lacking}")
        holders = {sid: m[UFO_MEDAL] for sid, m in got.items() if UFO_MEDAL in m}
        cells["ufo_medal_not_awarded"] = (not holders, f"{len(holders)} of {len(got)} soldiers hold {UFO_MEDAL} "
                                                       f"(want 0: no UFO was shot down); levels by soldier {holders}")
    except Miss as e:
        capture(f"debrief {e.step}", e.why, host)
        for c in CELLS:
            cells.setdefault(c, (False, f"not reached ({e.step})"))
    except Exception as e:
        capture("debrief raised", f"{type(e).__name__}: {str(e)[:600]}", host)
        for c in CELLS:
            cells.setdefault(c, (False, "not reached (raised)"))
    print(f"EVIDENCE debrief: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    for name in CELLS:
        print(f"{'PASS' if cells[name][0] else 'FAIL'} {name}: {cells[name][1]}", flush=True)
    fails = sum(1 for name in CELLS if not cells[name][0])
    print(f"debrief {'PASS' if not fails else 'FAIL'} ({fails} of {len(CELLS)} cells failed)", flush=True)
    return fails


def main():
    t0 = time.time()
    host = GameClient("host", 0, make_user_dir("ufo_medal_host", mods=[MOD]))
    ev = {}
    try:
        try:
            boot(host)
        except Exception as e:
            capture("boot", f"{type(e).__name__}: {str(e)[:600]}", host)
            for c in CELLS:
                print(f"FAIL {c}: boot (see the CAPTURE boot line)", flush=True)
            return len(CELLS)
        ev["bootS"] = round(time.time() - t0, 2)
        return row_debrief(host, ev)
    finally:
        try:
            shutdown_clients(host)
        except RuntimeError as e:
            print(f"[ufo_medal] shutdown: {str(e)[:300]}", flush=True)
        print(f"[ufo_medal] wall {time.time() - t0:.1f} s", flush=True)


if __name__ == "__main__":
    n = main()
    print(f"ufo_medal_criterion {'PASS' if not n else 'FAIL'}: {n} of {len(CELLS)} cells failed", flush=True)
    sys.exit(0 if n == 0 else 2)
