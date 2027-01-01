"""test_pvp_campaign_final_mission.py: the final mission's endings in a PvP campaign on the host's one world.

Two layouts: host_xcom (game mode 2, the host plays X-COM, the alien player is the client) and host_aliens (game mode
3, the host plays the aliens, the X-COM client keeps a replica of the host's world). There is one ending, X-COM's: won
or lost, both machines skip the debriefing and show X-COM's cutscene, then the statistics; each machine pushes the
ending cutscene once and the statistics name no faction. test_campaign_gm3_cydonia.py covers the final mission lost
where the host plays the aliens; this file covers the other three: won and lost where the host plays X-COM, won where
the host plays the aliens.

Boots, in order (a boot is a fresh pair of processes; lobby key; user dirs pvp_final_<boot>_host / _client):
  host_xcom_win    53389  host_xcom, X-COM wins part 2
  host_xcom_loss   53399  host_xcom, X-COM aborts part 2, which asks nobody; the ending comes first
  host_aliens_win  53401  host_aliens, X-COM wins part 2; the ending comes first
"The ending comes first": the host sends the battle's last events and then the ending, and on a busy machine the client
handles the ending before those events. The test-only hold_battle_events command forces that order. In host_aliens_win the
events (the turn change and the battle's end) apply in the pass that brought the ending. In host_xcom_loss the battle's
end applies HELD_MS later, when the ending has closed the battle window. Without the fix the client gets a turn window
over the ending and no statistics (host_aliens_win), or reads the closed battle window and crashes (host_xcom_loss).
Bring-up: pvp_fixture.start_pvp_campaign (alien_player "client" / "host"); coop_sides gamemode 2 / 3, playsAliens true
on the alien machine only and oneWorld true on both as preconditions; geo.slow_clock. Setup on the X-COM machine (the
host in host_xcom, the client in host_aliens): SQ = the two lowest-id soldiers of its base with recovery 0, alone on the
Skyranger (its own craft_assign; both machines list SQ aboard <= ABOARD_S); drained to GeoscapeState;
open_select_destination, open_cydonia (stack ROUTE); set_seed 1, confirm_cydonia. Part 1 -> part 2: the host's
kill_unit_real on every alien (test_campaign_battle_gm2.kill_all); with no host BriefingState, END TURN by the machine
whose turn it is and the host's NextTurnState closed; both briefings, the spine. Killing every alien does not end part
2 (its alien brain must be destroyed), so a win sets the battle's objectivesDestroyed to 1 on both machines (field_poke,
client first) and the machine whose turn it is presses END TURN. A loss: the X-COM machine's abort, its
AbortMissionState OK (session.pvp_retreat: no vote).
A bring-up, setup, part-change or ending-step miss prints ONE "CAPTURE <boot>:" line (both stacks, battle_state
phase / side / turn / missionType, coop_dialog_info, the last 40 engine log lines) and FAILs the boot's remaining cells
"blocked: <why>".
Cells (one PASS / FAIL line each, labelled <boot>.<cell>; one EVIDENCE line per boot):
  entry         both inBattle on STR_MARS_CYDONIA_LANDING <= ENTRY_S after the confirm; after the spine the census is
                equal on both: faction 0 = SQ on the X-COM machine's seat, faction 1 on the alien machine's seat with
                hasAI false, no other faction.
  part_two      both on STR_MARS_THE_FINAL_ASSAULT (top BattlescapeState), turn 1, battleId equal and greater than part
                1's; session.assert_hash_clean(full=True) EQUAL.
  ending_both   (both logs marked, the win or loss steps, then a poll of both every POLL_S up to END_S, never a
                dismiss) both ending_state ending 1 (win) / 2 (loss) with statistics true; no DebriefingState on either
                stack at any poll.
  one_cutscene  the "[coop-ui] push" lines of each openxcom.log since the mark: per machine exactly 1 CutsceneState and
                1 StatisticsState; the same end screen class (SlideshowState or VideoState) on both.
  last_events   battle_end_helpers.last_events_cells on the client: battle_end applied, the battle's state reset, no
                desync, no NextTurnState pushed after the first ending screen; where the ending comes first, the client's
                log names the release with at least one event still queued.
  no_faction    ending_state endingFaction "" on both.
  common        0 new crash files since the boot's start; both processes alive until the shutdown.
No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_campaign_final_mission.py [boot ...]   (default: all three, in the order above)
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_campaign_battle_gm3_end as G3E  # noqa: E402
import test_campaign_gm3_cydonia as G3C  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

# ----- pins -----
BOOTS = {"host_xcom_win": ("host_xcom", "win", "53389"),
         "host_xcom_loss": ("host_xcom", "loss", "53399"),
         "host_aliens_win": ("host_aliens", "win", "53401")}
HELD_MS = {"host_xcom_loss": 500, "host_aliens_win": 0}   # the ending comes first; the events apply this much later
SEED = 1                                     # set on the X-COM machine right before confirm_cydonia
SQUAD = 2
MISSION_1, MISSION_2 = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"
ROUTE = ["GeoscapeState", "SelectDestinationState", "ConfirmCydoniaState"]
ENDING = {"win": 1, "loss": 2}
END_SCREENS = ("SlideshowState", "VideoState")
# ----- bounds (s) -----
ENTRY_S, PART_S, ABORT_S, END_S, ABOARD_S, LOG_S = 60, 30, 30, 30, 10, 2
POLL_ENTRY_S, POLL_S = 0.05, 0.5
CELLS = ["entry", "part_two", "ending_both", "one_cutscene", "last_events", "no_faction", "common"]
RESULTS = []          # (label, ok, detail)

stack, has, bview, census, rc, attempt, aboard = (G3C.stack, G3C.has, G3C.bview, G3C.census, G3C.rc, G3C.attempt,
                                                   G3C.aboard)


class FixtureMiss(Exception):
    pass


def ending(gc):
    r = gc.cmd({"cmd": "ending_state"})
    return {k: r.get(k) for k in ("ending", "statistics", "endingFaction", "campaignEnded")}


def pushes(gc, cursor):
    events, _ = geo._read_coop_ui(gc, cursor)
    return [t for op, t, _ in events if op == "push"]


def battle_end(gc):
    be = event_state(gc).get("battleEnd") or {}
    return {k: be.get(k) for k in ("applied", "emitted", "reason", "gameOver", "aborted", "seq")}


class Boot:
    def __init__(self, name):
        self.name = name
        self.layout, self.outcome, self.key = BOOTS[name]
        self.host = GameClient("host", None, make_user_dir(f"pvp_final_{name}_host"))
        self.client = GameClient("client", None, make_user_dir(f"pvp_final_{name}_client"))
        hx = self.layout == "host_xcom"
        # the X-COM player's machine and the alien player's machine, and their battle seats (host 0, client 1)
        self.xcom, self.alien = (self.host, self.client) if hx else (self.client, self.host)
        self.xcom_seat, self.alien_seat = (0, 1) if hx else (1, 0)
        self.gamemode = 2 if hx else 3
        self.ev = {"layout": self.layout, "outcome": self.outcome, "key": self.key}
        self.done = []

    def cell(self, name, bad, ok_text):
        label = f"{self.name}.{name}"
        detail = "; ".join(bad) if bad else ok_text
        RESULTS.append((label, not bad, detail))
        self.done.append(name)
        print(f"{'PASS' if not bad else 'FAIL'} {label}: {detail}", flush=True)

    def block(self, why):
        for n in CELLS:
            if n not in self.done:
                self.cell(n, [f"blocked: {why}"], "")

    def capture(self, err):
        cap = {}
        for gc in (self.host, self.client):
            try:
                bs = battle_state(gc)
                with open(os.path.join(gc.user_dir, "openxcom.log"), "rb") as fh:
                    tail = fh.read().decode("utf-8", errors="replace").splitlines()[-40:]
                cap[gc.name] = {"stack": stack(gc), "rc": rc(gc),
                                "battle": {k: bs.get(k) for k in ("inBattle", "phase", "side", "turn", "missionType")},
                                "coop_dialog_info": gc.cmd({"cmd": "coop_dialog_info"}), "log_tail": tail}
            except Exception as e:  # noqa: BLE001
                cap[gc.name] = f"probe failed: {e!r}"[:300]
        print(f"CAPTURE {self.name}: (missed: {err}): {json.dumps(cap, sort_keys=True, default=str)}", flush=True)
        raise FixtureMiss(err)

    def turn_machine(self):
        """The machine whose side is moving: the X-COM machine on side 0, else the alien machine."""
        return self.xcom if bview(self.host).get("side") == 0 else self.alien


def bring_up(b):
    h, c = b.host, b.client
    h.spawn(); h.connect(); c.spawn(); c.connect()
    try:
        gm = PF.start_pvp_campaign(h, c, b.key, alien_player="client" if b.layout == "host_xcom" else "host")
    except Exception as e:  # noqa: BLE001
        b.capture(f"PF.start_pvp_campaign: {e}")
    sides = {"host": G3E.side_flags(h), "client": G3E.side_flags(c)}
    want = {gc.name: {"gamemode": b.gamemode, "playsAliens": gc is b.alien, "oneWorld": True} for gc in (h, c)}
    b.ev.update(lobbyGamemode=gm, sides=sides)
    if sides != want:
        b.capture(f"bring-up preconditions: coop_sides {sides} (want {want})")
    xg = b.xcom.ok({"cmd": "geo_state"})
    xb = next((x for x in xg.get("bases", []) if not x.get("coopBase") and not x.get("coopIcon")), None)
    sky = next((x for x in (xb or {}).get("crafts", []) if "SKYRANGER" in x.get("type", "") and not x.get("coop")), None)
    sb = next((x for x in b.xcom.ok({"cmd": "get_soldiers"}).get("bases", []) if not x.get("coopBaseFlag")), None)
    sids = sorted(s["id"] for s in (sb or {}).get("soldiers", []))
    b.ev.update(base=xb and xb.get("name"), sky=sky and {"type": sky.get("type"), "id": sky.get("id")}, soldiers=sids)
    if not xb or not sky or len(sids) < SQUAD:
        b.capture(f"the X-COM machine has no real base / Skyranger / {SQUAD} soldiers (base {xb and xb.get('name')}, "
                  f"sky {sky}, soldiers {sids})")
    geo.slow_clock(h, c)
    return xb.get("name"), {"type": sky.get("type"), "id": sky.get("id")}, sids


def board_and_confirm(b, base, sky, sids):
    """SQ aboard, the route and the X-COM machine's confirm_cydonia. Returns (sq, t_confirm)."""
    h, c, x = b.host, b.client, b.xcom
    recs = {sid: G3E.srec(x, sid) for sid in sids}
    sq = [sid for sid in sids if recs[sid].get("where") == "base" and recs[sid].get("recovery") == 0][:SQUAD]
    if len(sq) < SQUAD:
        b.capture(f"fewer than {SQUAD} base soldiers with recovery 0: "
                  f"{ {s: (recs[s].get('where'), recs[s].get('recovery')) for s in sids} }")
    asg = [x.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": base,
                  "soldier_id": sid, "on": False}) for sid in sids]
    asg += [x.cmd({"cmd": "craft_assign", "craft_id": sky["id"], "craft_type": sky["type"], "base": base,
                   "soldier_id": sid, "on": True}) for sid in sq]
    if not all(r.get("ok") for r in asg):
        b.capture(f"craft_assign (SQ {sq}): {[r for r in asg if not r.get('ok')][:2]}")
    ok, b.ev["aboardS"] = BES.wait_until(lambda: aboard(h, base, sky["id"]) == sorted(sq)
                                         and aboard(c, base, sky["id"]) == sorted(sq), ABOARD_S, 0.1)
    if not ok:
        b.capture(f"SQ {sq} not alone on the Skyranger on both within {ABOARD_S} s (host {aboard(h, base, sky['id'])}, "
                  f"client {aboard(c, base, sky['id'])})")
    drained, _hit = geo.drain_popups(x)
    if (stack(x) or [None])[-1] != "GeoscapeState":
        b.capture(f"{x.name} top {stack(x)} after drain_popups {drained} (want GeoscapeState)")
    osd = x.cmd({"cmd": "open_select_destination", "craft_id": sky["id"], "craft_type": "STR_SKYRANGER"})
    oc = x.cmd({"cmd": "open_cydonia", "craft_id": sky["id"]}) if osd.get("ok") else {}
    route = stack(x)
    b.ev.update(SQ=sq, drained=drained, route=route)
    if not osd.get("ok") or not oc.get("ok") or route != ROUTE:
        b.capture(f"the route: open_select_destination {osd}, open_cydonia {oc}, {x.name} stack {route} (want {ROUTE})")
    sd = x.cmd({"cmd": "set_seed", "seed": SEED})
    t_confirm = time.time()
    cf = x.cmd({"cmd": "confirm_cydonia"})
    if not sd.get("ok") or not cf.get("ok"):
        b.capture(f"{x.name} set_seed {sd} / confirm_cydonia {cf}")
    return sq, t_confirm


def seats_bad(b, hcen, ccen, sq):
    bad = []
    for nm, cen in (("host", hcen), ("client", ccen)):
        f0 = sorted(u["id"] for u in cen if u.get("faction") == 0)
        bad += [f"{nm}: faction 0 ids {f0} (want SQ {sorted(sq)})"] if f0 != sorted(sq) else []
        bad += [f"{nm}: unit {u['id']} faction 0 seat {u.get('coop')} (want {b.xcom_seat})" for u in cen
                if u.get("faction") == 0 and u.get("coop") != b.xcom_seat]
        bad += [] if any(u.get("faction") == 1 for u in cen) else [f"{nm}: no faction 1 unit"]
        bad += [f"{nm}: unit {u['id']} faction 1 seat {u.get('coop')} hasAI {u.get('hasAI')} (want seat {b.alien_seat}, "
                "hasAI false)" for u in cen
                if u.get("faction") == 1 and (u.get("coop") != b.alien_seat or u.get("hasAI") is not False)]
        bad += [f"{nm}: unit {u['id']} faction {u.get('faction')}" for u in cen if u.get("faction") not in (0, 1)]
    key = lambda cen: sorted((u["id"], u.get("faction"), u.get("coop"), u.get("hasAI")) for u in cen)  # noqa: E731
    if key(hcen) != key(ccen):
        bad.append(f"census (id, faction, seat, hasAI) host {key(hcen)} != client {key(ccen)}")
    return bad


def check_entry(b, sq, t_confirm):
    h, c = b.host, b.client
    ok, _ = BES.wait_until(lambda: bview(h).get("inBattle") and bview(c).get("inBattle"),
                           max(0.0, ENTRY_S - (time.time() - t_confirm)), POLL_ENTRY_S)
    secs = round(time.time() - t_confirm, 2)
    b.ev.update(entryS=secs, stacksAtEntry=[stack(h), stack(c)])
    if not ok:
        why = f"inBattle host/client {[bview(h).get('inBattle'), bview(c).get('inBattle')]} {secs} s after the confirm"
        b.cell("entry", [why], "")
        b.capture(why)
    sp_ok, sp = attempt(lambda: session.briefings_to_battlescape(h, c), "spine passed")
    if not sp_ok:
        b.cell("entry", [f"part-1 briefings_to_battlescape raised {sp}"], "")
        b.capture(f"part-1 spine: {sp}")
    hb, cb = bview(h), bview(c)
    hcen, ccen = census(h), census(c)
    b.ev.update(battle1={"host": hb, "client": cb}, hash1=attempt(
        lambda: session.assert_hash_clean(h, c, full=True, what="part 1"), "EQUAL"),
        census1={"units": len(hcen), "faction1": len([u for u in hcen if u.get("faction") == 1])})
    bad = [f"{nm} missionType {v.get('missionType')!r} (want {MISSION_1!r})" for nm, v in (("host", hb), ("client", cb))
           if v.get("missionType") != MISSION_1]
    bad += seats_bad(b, hcen, ccen, sq)
    b.cell("entry", bad, f"both inBattle {secs} s after the confirm on {MISSION_1}; census equal on both ({len(hcen)} "
           f"units): SQ {sorted(sq)} on seat {b.xcom_seat}, faction 1 on seat {b.alien_seat} without AI")


def check_part_two(b):
    h, c = b.host, b.client
    a = {}
    b1 = bview(h).get("battleId")
    G2F.kill_all(h, c, 1, a, "kills")
    if not has(h, "BriefingState"):
        who = b.turn_machine()
        a["endTurnBy"] = who.name
        a["endTurn"] = who.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        a["closeNext"] = BES.close_host_nextturn(h)
    ok, secs = BES.wait_until(lambda: has(h, "BriefingState") and has(c, "BriefingState"), PART_S, 0.1)
    b.ev["part1End"] = {"kills": len(a["kills"]), "how": sorted({k["how"] for k in a["kills"]}),
                        "killS": round(sum(k["s"] for k in a["kills"]), 1), "endTurnBy": a.get("endTurnBy"),
                        "closeNext": (a.get("closeNext") or {}).get("handled"), "briefingS": secs}
    if not ok:
        why = f"not both part-2 BriefingState within {PART_S} s (stacks host {stack(h)} client {stack(c)})"
        b.cell("part_two", [why], "")
        b.capture(why)
    sp_ok, sp = attempt(lambda: session.briefings_to_battlescape(h, c), "spine passed")
    if not sp_ok:
        b.cell("part_two", [f"part-2 briefings_to_battlescape raised {sp}"], "")
        b.capture(f"part-2 spine: {sp}")
    hb, cb = bview(h), bview(c)
    hok, hdetail = attempt(lambda: session.assert_hash_clean(h, c, full=True, what="part 2"), "EQUAL")
    b.ev.update(battle2={"host": hb, "client": cb}, battleId1=b1, hash2=[hok, hdetail])
    bad = []
    for nm, gc, v in (("host", h, hb), ("client", c, cb)):
        top = (stack(gc) or [None])[-1]
        if top != "BattlescapeState" or v.get("turn") != 1 or v.get("missionType") != MISSION_2:
            bad.append(f"{nm} top {top} turn {v.get('turn')} missionType {v.get('missionType')!r} (want BattlescapeState, "
                       f"1, {MISSION_2!r})")
    if not (isinstance(hb.get("battleId"), int) and isinstance(b1, int) and hb.get("battleId") > b1
            and cb.get("battleId") == hb.get("battleId")):
        bad.append(f"battleId host {hb.get('battleId')} client {cb.get('battleId')} (want equal and > part 1's {b1})")
    bad += [] if hok else [f"hash after the part-2 spine: {hdetail}"]
    b.cell("part_two", bad, f"both turn 1 on {MISSION_2}, battleId {hb.get('battleId')} (> {b1}) equal; hash EQUAL")


def end_steps(b):
    """The win (objective destroyed, END TURN) or the loss (abort, OK)."""
    h, c = b.host, b.client
    act = b.ev.setdefault("end", {})
    if b.outcome == "win":
        pk = [gc.cmd({"cmd": "field_poke", "class": "battle", "field": "objectivesDestroyed", "restore": False,
                      "value": 1}) for gc in (c, h)]
        act["poke"] = [{k: r.get(k) for k in ("ok", "error")} for r in pk]
        if not all(r.get("ok") for r in pk):
            b.capture(f"field_poke objectivesDestroyed client / host {act['poke']}")
        who = b.turn_machine()
        act["endTurnBy"] = who.name
        act["endTurn"] = who.cmd({"cmd": "battle_action", "action": "end_turn_button"})
        return
    x = b.xcom
    act["abort"] = x.cmd({"cmd": "battle_action", "action": "abort"})
    ok, act["abortStateS"] = BES.wait_until(lambda: (stack(x) or [None])[-1] == "AbortMissionState", ABORT_S, 0.1)
    if not ok:
        b.capture(f"no {x.name} AbortMissionState within {ABORT_S} s (stack {stack(x)})")
    d = x.cmd({"cmd": "dismiss_popup"})
    act["dismiss"] = d.get("handled")
    if d.get("handled") != "AbortMissionState":
        b.capture(f"{x.name} dismiss_popup {d} (want handled AbortMissionState)")
    try:
        act["retreat"] = session.pvp_retreat(h, b.alien)
    except Exception as e:  # noqa: BLE001
        b.capture(f"session.pvp_retreat(host, {b.alien.name}): {str(e)[:300]}")


def check_ending(b):
    h, c = b.host, b.client
    want = ENDING[b.outcome]
    marks = {gc.name: geo._log_cursor(gc) for gc in (h, c)}
    if b.name in HELD_MS:
        BES.hold_events_past_ending(c, HELD_MS[b.name])
    end_steps(b)
    polls, debrief, reached, tv = [], {}, {}, time.time()
    while True:
        ts = round(time.time() - tv, 2)
        for gc in (h, c):
            st, e = stack(gc), ending(gc)
            polls.append([ts, gc.name, st, e])
            if isinstance(st, list) and any("DebriefingState" in s for s in st):
                debrief.setdefault(gc.name, ts)
            if e.get("ending") == want and e.get("statistics") is True:
                reached.setdefault(gc.name, ts)
        if len(reached) == 2 or ts >= END_S:
            break
        time.sleep(max(0.0, POLL_S - (time.time() - tv - ts)))
    b.ev["poll"] = {"n": len(polls) // 2, "first": polls[:2], "last": polls[-2:], "reached": reached, "debrief": debrief}
    b.ev["battleEnd"] = {"host": battle_end(h), "client": battle_end(c)}
    bad = [] if len(reached) == 2 else [f"ending {want} + statistics not on both within {END_S} s: {reached} (last host "
                                        f"{ending(h)} client {ending(c)})"]
    bad += [f"a DebriefingState on a stack (s after the last step): {debrief}"] if debrief else []
    b.cell("ending_both", bad, f"both ending {want} with statistics at {reached} s; no DebriefingState at any of "
           f"{len(polls) // 2} polls")
    got, t0 = {gc.name: pushes(gc, marks[gc.name]) for gc in (h, c)}, time.time()
    while any("StatisticsState" not in p for p in got.values()) and time.time() - t0 < LOG_S:
        time.sleep(0.1)
        got = {gc.name: pushes(gc, marks[gc.name]) for gc in (h, c)}
    b.ev["pushes"] = got
    bad = [f"{nm} pushed {p.count('CutsceneState')} CutsceneState, {p.count('StatisticsState')} StatisticsState"
           for nm, p in got.items() if p.count("CutsceneState") != 1 or p.count("StatisticsState") != 1]
    screens = {nm: sorted({s for s in p if s in END_SCREENS}) for nm, p in got.items()}
    if any(len(v) != 1 for v in screens.values()) or screens["host"] != screens["client"]:
        bad.append(f"end screen classes {screens} (want the same one on both)")
    b.cell("one_cutscene", bad, f"1 CutsceneState and 1 StatisticsState per machine, {screens['host']} on both")
    bad, b.ev["lastEvents"] = BES.last_events_cells(c, marks["client"], b.name in HELD_MS)
    b.cell("last_events", bad, f"client battle_end applied, battle state reset; queued when the ending was there: "
           f"{b.ev['lastEvents']['queuedAtRelease']}")
    e = {gc.name: ending(gc) for gc in (h, c)}
    b.ev["endings"] = e
    bad = [f"{nm} endingFaction {v.get('endingFaction')!r} (want '')" for nm, v in e.items() if v.get("endingFaction") != ""]
    b.cell("no_faction", bad, "endingFaction '' on both")


def check_common(b, crash0):
    new = sorted(G3C.crash_set() - crash0)
    bad = [f"{len(new)} new crash file(s) since the boot's start (first {os.path.basename(new[0])})"] if new else []
    bad += [f"{gc.name} process exited rc={rc(gc)}" for gc in (b.host, b.client) if rc(gc) is not None]
    b.cell("common", bad, "0 new crash files; both processes alive")


def run_boot(name):
    b = Boot(name)
    t0, crash0 = time.time(), G3C.crash_set()
    try:
        try:
            base, sky, sids = bring_up(b)
            sq, t_confirm = board_and_confirm(b, base, sky, sids)
            check_entry(b, sq, t_confirm)
            check_part_two(b)
            check_ending(b)
            check_common(b, crash0)
        finally:
            b.ev["wall"] = round(time.time() - t0, 1)
            print(f"EVIDENCE {name}: {json.dumps(b.ev, sort_keys=True, default=str)}", flush=True)
    except FixtureMiss as e:
        b.block(str(e)[:200])
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] {name}: {type(e).__name__}: {e}", flush=True)
        b.block(f"error {type(e).__name__}: {str(e)[:200]}")
    finally:
        try:
            b.host.shutdown()
        finally:
            b.client.shutdown()


def main():
    boots = sys.argv[1:] or list(BOOTS)
    unknown = [x for x in boots if x not in BOOTS]
    if unknown:
        print(f"unknown boot(s) {unknown}; known: {list(BOOTS)}", flush=True)
        sys.exit(2)
    t0 = time.time()
    cpu_load()
    for name in boots:
        print(f"---- {name}", flush=True)
        run_boot(name)
    fails = [n for n, ok, _ in RESULTS if not ok]
    print(f"\n==== PvP campaign final mission on one world: {len(RESULTS) - len(fails)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {cpu_load()} ====", flush=True)
    for n in fails:
        print(f"  FAIL {n}", flush=True)
    sys.exit(0 if not fails and len(RESULTS) == len(CELLS) * len(boots) else 2)


if __name__ == "__main__":
    main()
