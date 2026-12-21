"""PvP campaign where the host plays the aliens (game mode 3): after a battle on the host's one world the X-COM
player gets X-COM's after-battle screens and the alien host shows none of them.

One battle leaves a promotion, a missing item and a full alien containment. The alien host's debriefing OK takes it
straight back to its globe; the X-COM player's OK shows the promotion, the cannot-re-equip list and the forced
containment screen, which closes once one alien is removed.

One campaign (key 53353, host HostPlayer, client ClientPlayer, X-COM base XcomBase) through
pvp_fixture.start_pvp_campaign(alien_player="host") with storageLimitsEnforced on both user dirs, then
geo.slow_clock. Staging on the globe:
  containment  the client's fac_build of STR_ALIEN_CONTAINMENT at (0, 3) in XcomBase; buildTime 0 on both;
               give_items STR_SECTOID_SOLDIER 10 into XcomBase on both (client first): the prison is full.
  missing item the client sells XcomBase's stock of every Skyranger loadout type to 0; squad[0] gets RIFLE_SET and
               squad[1] RIFLE_SET_HANDS as equipment layouts on both machines.
Then pvp_fixture.stage_landing_host at XcomBase + (0.35, 0.10) with the squad, client set_seed 1 + confirm_landing,
both briefings. In battle: squad[0] stripped on both; the host stuns the lowest live alien other than KEEP
(kill_unit_real stun) and dismisses its "has become unconscious" box, the stun settled (isBusy false, pendingStates 0,
the unit unconscious on both); battle_end_helpers.guest_kill for squad[1] at shot seed 2 (the other aliens die by
kill_units_real, then squad[1]'s own shot kills KEEP); the client's END TURN, the host's next-turn boxes closed until
its DebriefingState. Before the cells: the host's debriefing lists one live alien recovered and the shooter has a
kill.
Then the client's OK (after its display-only debriefing adopted the world), the host's OK, and the client's
after-battle screens read on top and worked down to its globe (rows by followup_state, the containment box by its
text, the containment screen by screen_rows; one alien removed with Remove Selected).
  followups
    host_no_followups          (host) after its OK: top GeoscapeState <= 30 s and no push of PromotionsState,
                               CannotReequipState, ManageAlienContainmentState or ErrorMessageState since its OK
    client_promotion           (client) after its OK: PromotionsState lists the shooter
    client_cannot_reequip      (client) CannotReequipState lists the missing Rifle of SKYRANGER-1
    client_containment_screen  (client) ErrorMessageState with the containment-exceeded text naming XcomBase over
                               ManageAlienContainmentState; removing one alien closes the screen <= 10 s
    followups_clean            (both) shared_checksum equal <= 20 s once both are back on the globe after both OKs;
                               no new crash file

One PASS / FAIL line per cell, one EVIDENCE and one ROW line per row; a cell whose precondition was never reached
FAILs "blocked: <why>". A bring-up miss prints one CAPTURE boot line and FAILs every cell "boot". No skip path. Exit
0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_host_aliens_after_battle.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
from session import battle_state  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
from test_pvp_host_aliens_landing import (safe, stack, top, q, in_battle, crash_set, checksum, log_mark, screens,  # noqa: E402
                                          capture, briefings, Row, RESULTS)

KEY = "53353"
BASE = "XcomBase"
OPTS = {"storageLimitsEnforced": True}
POINT = (0.35, 0.10)
CONTAINMENT, CT_X, CT_Y = "STR_ALIEN_CONTAINMENT", 0, 3      # (0, 3) is a free cell of XcomBase
LIVE, LIVE_FILL = "STR_SECTOID_SOLDIER", 10                  # fills the prison (capacity 10); the stun adds one
LOADOUT_TYPES = ("STR_GRENADE", "STR_HC_AP_AMMO", "STR_HC_HE_AMMO", "STR_HEAVY_CANNON", "STR_PISTOL",
                 "STR_PISTOL_CLIP", "STR_RIFLE", "STR_RIFLE_CLIP")   # every Skyranger loadout type, sold to 0
RIFLE_SET = (("STR_RIFLE", "right", 1), ("STR_RIFLE_CLIP", "belt", 3), ("STR_GRENADE", "belt", 1))
RIFLE_SET_HANDS = (("STR_RIFLE", "left", 1), ("STR_RIFLE_CLIP", "belt", 3), ("STR_GRENADE", "belt", 1))
SHOT_SEED = 2                     # squad[1]'s shot kills KEEP at this seed
MISSING = ("Rifle", "SKYRANGER-1")   # a cannot-re-equip row: the stripped rifle of the Skyranger
CONT_MARK = "ALIEN CONTAINMENT LIMITS EXCEEDED"   # en-US STR_CONTAINMENT_EXCEEDED's head
CONT_OK = "Remove Selected"
LIVE_ROW = "LIVE ALIENS RECOVERED"
MACS = "ManageAlienContainmentState"
XCOM_SCREENS = ("PromotionsState", "CannotReequipState", MACS, "ErrorMessageState")
FOLLOWUPS = BES.FOLLOWUPS
LEAVE_ALONE = ("SaveGameState", "LoadGameState", "CoopState", "BattlescapeState")
BOTH_IN_S, BUSY_S, UNIT_S, DEBRIEF_S, ADOPT_S = 60, 30, 10, 60, 20
OK_S, HOST_GEO_S, STEADY_S, WALK_S, PAGE_S, SCREEN_S, CLEAN_S = 10, 30, 1.0, 40, 5, 10, 20
ROWS = {"followups": ["host_no_followups", "client_promotion", "client_cannot_reequip", "client_containment_screen",
                      "followups_clean"]}


# ---------------------------------------------------------------- reads (never raise)
def x_base(gc):
    for i, b in enumerate(q(gc, "geo_state").get("bases") or []):
        if b.get("name") == BASE:
            return i, b
    return None, None


def stock(gc):
    return (x_base(gc)[1] or {}).get("items") or {}


def facility_index(gc):
    facs = (x_base(gc)[1] or {}).get("facilities") or []
    return next((i for i, f in enumerate(facs) if f.get("type") == CONTAINMENT and f.get("x") == CT_X
                 and f.get("y") == CT_Y), None)


def unit_of(gc, uid):
    return next((u for u in safe(lambda: battle_state(gc), {}).get("units") or [] if u.get("id") == uid), {})


def live_aliens(gc):
    return sorted(u["id"] for u in safe(lambda: battle_state(gc), {}).get("units") or []
                  if u.get("faction") == 1 and not u.get("isOut"))


def settled(gc):
    b = safe(lambda: battle_state(gc), {})
    return b.get("isBusy") is False and b.get("pendingStates") == 0


def wait(pred, timeout, interval=0.1):
    t0 = time.time()
    while True:
        v = safe(pred, None)
        if v or time.time() - t0 >= timeout:
            return bool(v), round(time.time() - t0, 2)
        time.sleep(interval)


def err_text(gc):
    """The top ErrorMessageState's text, None when the top is something else."""
    r = q(gc, "list_widgets")
    if "ErrorMessageState" not in (r.get("state") or ""):
        return None
    return " ".join(w.get("text") or "" for w in r.get("widgets") or []
                    if (w.get("type") or "").endswith("::Text") and w.get("text"))


def clean_name(name):
    return BES.strip_prefix(name or "").strip(". ")


def close_host_boxes(host, secs):
    """The host's InfoboxOKState boxes dismissed until its battle is settled on top (<= secs). Returns their texts."""
    seen, t0 = [], time.time()
    while time.time() - t0 < secs:
        t = top(host)
        if t == "InfoboxOKState":
            seen.append([w.get("text") for w in q(host, "list_widgets").get("widgets") or [] if w.get("text")][:3])
            q(host, "dismiss_popup")
        elif t == "BattlescapeState" and settled(host):
            break
        time.sleep(0.2)
    return seen


# ---------------------------------------------------------------- staging (raises on a miss)
def setup_globe(host, client, x, ev):
    """The containment fill and the missing item, on the globe. Returns the squad (soldier ids) and their names."""
    st = {}
    st["facBuild"] = q(client, "fac_build", facility=CONTAINMENT, x=CT_X, y=CT_Y, base=BASE)
    ok, secs = wait(lambda: facility_index(host) is not None and facility_index(client) is not None, 10, 0.25)
    if not ok:
        raise RuntimeError(f"containment not listed on both within 10 s: {st['facBuild']}")
    st["buildTime0"] = {}
    for gc in (client, host):
        bi = x_base(gc)[0]
        r = q(gc, "set_facility_build_time", baseId=bi, index=facility_index(gc), time=0)
        st["buildTime0"][gc.name] = {k: r.get(k) for k in ("ok", "type", "buildTime", "error")}
        if not (r.get("ok") and r.get("buildTime") == 0):
            raise RuntimeError(f"{gc.name} set_facility_build_time {r}")
    st["fill"] = {}
    for gc in (client, host):
        r = q(gc, "give_items", item=LIVE, count=LIVE_FILL, base=BASE)
        st["fill"][gc.name] = {k: r.get(k) for k in ("ok", "stored", "error")}
        if not (r.get("ok") and r.get("stored") == LIVE_FILL):
            raise RuntimeError(f"{gc.name} give_items {LIVE} {r}")
    s0 = stock(host)
    st["sells"] = [(t, s0[t], q(client, "sell", item=t, count=s0[t], base=BASE).get("ok"))
                   for t in LOADOUT_TYPES if s0.get(t, 0) > 0]
    ok, secs = wait(lambda: all(stock(gc).get(t, 0) == 0 for gc in (host, client) for t in LOADOUT_TYPES), 10, 0.25)
    if not ok:
        raise RuntimeError(f"loadout stock not 0 on both within 10 s: {st['sells']}")
    soldiers = PF._soldiers_in(client, BASE)
    squad = sorted(s["id"] for s in soldiers)[:2]
    names = {s["id"]: s["name"] for s in soldiers}
    st["layouts"] = []
    for gc in (host, client):
        for sid, entries in ((squad[0], RIFLE_SET), (squad[1], RIFLE_SET_HANDS)):
            for item, where, qty in entries:
                r = q(gc, "give_layout", base=BASE, item=item, slot=where, qty=qty, name=names[sid])
                st["layouts"].append((gc.name, sid, item, r.get("given"), r.get("entries")))
                if not r.get("ok"):
                    raise RuntimeError(f"{gc.name} give_layout {item} for {sid}: {r}")
    ev["globe"] = st
    return squad, names


def setup_battle(host, client, x, squad, ev):
    """The landing, the strip, the stun, squad[1]'s kill and the ending to the host's DebriefingState."""
    bt = {"landing": PF.stage_landing_host(host, client, x, POINT, squad)}
    q(client, "set_seed", seed=1)
    bt["confirm"] = q(client, "confirm_landing")
    ok, secs = wait(lambda: in_battle(host) and in_battle(client), BOTH_IN_S)
    if not ok:
        raise RuntimeError(f"not both inBattle within {BOTH_IN_S} s")
    spine = briefings(host, client)
    if spine is not True:
        raise RuntimeError(f"briefings: {spine}")
    uid = {u.get("soldierId"): u["id"] for u in battle_state(host).get("units") or [] if u.get("faction") == 0}
    bt["units"] = uid
    rh, rc = BES.both(host, client, {"cmd": "battle_strip_unit", "unit": uid.get(squad[0])})
    bt["strip"] = {"host": rh.get("deleted"), "client": rc.get("deleted")}
    if not (rh.get("ok") and rc.get("ok")):
        raise RuntimeError(f"battle_strip_unit host {rh} client {rc}")
    stun = next((a for a in live_aliens(host) if a != BES.KEEP), None)
    r = q(host, "battle_action", action="kill_unit_real", unit=stun, stun=True)
    bt["stun"] = {"unit": stun, "resp": {k: r.get(k) for k in ("ok", "killed", "error")},
                  "boxes": close_host_boxes(host, BUSY_S)}
    ok, secs = wait(lambda: settled(host) and unit_of(host, stun).get("status") == 7
                    and unit_of(client, stun).get("status") == 7, UNIT_S)
    bt["stun"]["unconscious"] = [unit_of(gc, stun).get("status") for gc in (host, client)]
    if not ok:
        raise RuntimeError(f"the stun: {bt['stun']}")
    ctx = {}
    shot = BES.guest_kill(host, client, uid[squad[1]], ctx, shot_seed=SHOT_SEED, raise_on_miss=False)
    bt["shot"] = {"killed": ctx["construction"].get("killed"), "keep": shot.get("keepHost"),
                  "boxes": close_host_boxes(host, 5)}
    if not ctx["construction"].get("killed"):
        raise RuntimeError(f"squad[1]'s shot at seed {SHOT_SEED} did not kill KEEP: {bt['shot']}")
    bt["endTurn"] = q(client, "battle_action", action="end_turn_button")
    t0 = time.time()
    while time.time() - t0 < DEBRIEF_S and "DebriefingState" not in stack(host):
        if top(host) in ("NextTurnState", "InfoboxOKState"):
            q(host, "dismiss_popup")
        time.sleep(0.2)
    hd = q(host, "debrief_state")
    bt["hostDebrief"] = {k: hd.get(k) for k in ("shown", "displayOnly", "title", "rows")}
    shooter = BES.soldier_rec(host, sid=squad[1])
    bt["shooter"] = {k: shooter.get(k) for k in ("id", "name", "rankString", "kills")}
    live = [r for r in hd.get("rows") or [] if r.get("item") == LIVE_ROW]
    if not hd.get("shown") or hd.get("displayOnly") is not False:
        raise RuntimeError(f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
    if not live or (live[0].get("qty") or 0) < 1:
        raise RuntimeError(f"the host's debriefing lists no live alien recovered: {hd.get('rows')}")
    if (shooter.get("kills") or 0) < 1:
        raise RuntimeError(f"the shooter has no kill: {bt['shooter']}")
    ev["battle"] = bt


# ---------------------------------------------------------------- after the battle
def client_settle(client, rec):
    """After the client's OK: its stack until unchanged for 1.5 s with a top other than DebriefingState (<= OK_S)."""
    tops, t0, last, since = [], time.time(), None, time.time()
    while time.time() - t0 < OK_S:
        st = stack(client)
        if st != last:
            last, since = st, time.time()
            tops.append((round(time.time() - t0, 2), st[-3:]))
        elif st and st[-1] != "DebriefingState" and time.time() - since >= 1.5:
            break
        time.sleep(0.1)
    rec["clientAfterOk"] = tops[:12]


def host_after_ok(host, rec, cur):
    """host_no_followups' read: no screen dismissed until the host is on its globe STEADY_S or an X-COM screen pushed."""
    t0, geo_since = time.time(), None
    while time.time() - t0 < HOST_GEO_S:
        pushed = [e for e in screens(host, cur) if e[1] == "push" and e[2] in XCOM_SCREENS]
        if pushed:
            break
        if top(host) == "GeoscapeState":
            geo_since = geo_since or time.time()
            if time.time() - geo_since >= STEADY_S:
                break
        else:
            geo_since = None
        time.sleep(0.1)
    pushed = [e[2] for e in screens(host, cur) if e[1] == "push" and e[2] in XCOM_SCREENS]
    rec["hostRead"] = {"secs": round(time.time() - t0, 2), "top": top(host), "pushed": pushed,
                       "events": [e[1:] for e in screens(host, cur)][:16]}
    return pushed


def drain_host(host, rec):
    """The host's screens worked down to its globe (each X-COM screen read first). Never raises."""
    seen, t0 = [], time.time()
    while time.time() - t0 < WALK_S and top(host) != "GeoscapeState":
        t = top(host)
        if t in LEAVE_ALONE:
            time.sleep(0.25)
            continue
        ent = {"top": t}
        if t in FOLLOWUPS:
            fu = q(host, "followup_state")
            ent["rows"] = fu.get("rows") if fu.get("isTop") else None
        elif t == "ErrorMessageState":
            ent["text"] = err_text(host)
        q(host, "dismiss_popup")
        seen.append(ent)
        time.sleep(0.3)
    rec["hostDrain"] = {"screens": seen, "stack": stack(host)}


def work_containment(client, rec):
    """The client's top ManageAlienContainmentState: its totals, then one alien removed with Remove Selected; the
    screen gone from the stack <= SCREEN_S. Returns the failures."""
    ok, _s = wait(lambda: top(client) == MACS and len(q(client, "screen_rows").get("rows") or []) > 0, PAGE_S)
    r = q(client, "screen_rows")
    cr = rec.setdefault("containment", {})
    cr["texts"], cr["rows"] = r.get("texts"), [row.get("cells") for row in r.get("rows") or []]
    if not ok:
        return [f"the containment screen never listed its aliens (stack {stack(client)})"]
    a = q(client, "screen_set_amount", item=LIVE, amount=1)
    cr["set"] = {k: a.get(k) for k in ("ok", "after", "okVisible", "error")}
    if not (a.get("ok") and a.get("after") == 1):
        return [f"screen_set_amount {LIVE} 1: {cr['set']}"]
    c = q(client, "click_widget", match=CONT_OK)
    cr["click"] = {k: c.get(k) for k in ("ok", "text", "error")}
    gone, secs = wait(lambda: MACS not in stack(client), SCREEN_S)
    cr["closed"], cr["closeS"] = gone, secs
    if not gone:
        q(client, "dismiss_popup")
        return [f"the containment screen stayed {SCREEN_S} s after removing one alien (stack {stack(client)})"]
    return []


def walk_client(client, rec):
    """The client's after-battle screens read on top and worked down to its globe (<= WALK_S)."""
    seen, rows, boxes, cont_bad, t0 = [], {}, [], None, time.time()
    while time.time() - t0 < WALK_S and top(client) != "GeoscapeState":
        st = stack(client)
        t = st[-1] if st else ""
        if t in LEAVE_ALONE:
            time.sleep(0.25)
            continue
        ent = {"t": round(time.time() - t0, 2), "top": t}
        if t in FOLLOWUPS:
            fu = q(client, "followup_state")
            if fu.get("isTop") and fu.get("state") == t:
                rows.setdefault(t, fu.get("rows"))
            ent["rows"] = fu.get("rows")
            q(client, "dismiss_popup")
        elif t == "ErrorMessageState":
            ent["text"] = err_text(client)
            ent["under"] = st[-2] if len(st) > 1 else None
            boxes.append(ent)
            q(client, "dismiss_popup")
        elif t == MACS:
            cont_bad = work_containment(client, rec)
            ent["containment"] = cont_bad or "closed"
        else:
            q(client, "dismiss_popup")
        seen.append(ent)
        time.sleep(0.3)
    rec["clientWalk"] = {"screens": seen, "stack": stack(client)}
    return rows, boxes, cont_bad


def row_followups(row, host, client, ctx):
    x = ctx["x"]
    crash0 = crash_set()
    try:
        squad, names = setup_globe(host, client, x, row.ev)
        setup_battle(host, client, x, squad, row.ev)
    except Exception as e:  # noqa: BLE001
        capture("followups staging", host, client)
        row.block(ROWS["followups"], f"staging: {type(e).__name__}: {str(e)[:300]}")
        return
    shooter = clean_name(names[squad[1]])
    rec = row.ev
    ok, secs = wait(lambda: q(client, "debrief_state").get("shown") and q(client, "debrief_state").get("displayOnly"),
                    ADOPT_S, 0.25)
    adopted, asecs = wait(lambda: safe(lambda: BES.record(client), {}).get("worldAdopted") == 1, ADOPT_S, 0.25)
    rec["clientDebrief"] = {"displayOnly": ok, "secs": secs, "adopted": adopted, "adoptS": asecs}
    cur_c = log_mark(client)
    rec["clientOk"] = BES.press_ok(client)
    client_settle(client, rec)
    cur_h = log_mark(host)
    rec["hostOk"] = BES.press_ok(host)
    if not rec["hostOk"].get("pressed"):
        row.cell("host_no_followups", False, f"blocked: {rec['hostOk'].get('note')}")
    else:
        pushed = host_after_ok(host, rec, cur_h)
        bad = [f"pushed {pushed} since its OK"] if pushed else []
        if top(host) != "GeoscapeState" and not pushed:
            bad.append(f"top {top(host)} {HOST_GEO_S} s after its OK")
        row.check("host_no_followups", bad, f"top GeoscapeState {rec['hostRead']['secs']} s after its OK, "
                                            f"no X-COM screen pushed")
    drain_host(host, rec)
    rows, boxes, cont_bad = walk_client(client, rec)
    rec["clientEvents"] = [e[1:] for e in screens(client, cur_c)][:24]
    rec["clientRecord"] = {k: v for k, v in safe(lambda: BES.record(client), {}).items()
                           if k in ("chain", "page3", "forced", "debriefOkBranch", "worldAdopted")}
    if not rec["clientOk"].get("pressed"):
        row.block(["client_promotion", "client_cannot_reequip", "client_containment_screen"],
                  rec["clientOk"].get("note"))
    else:
        pr = rows.get("PromotionsState")
        names_pr = [clean_name(r[0]) for r in pr or [] if r]
        row.check("client_promotion", [] if shooter in names_pr else
                  [f"PromotionsState rows {pr} do not list the shooter {shooter!r}" if pr is not None
                   else "the client showed no PromotionsState"], f"PromotionsState lists {shooter!r}")
        cr = rows.get("CannotReequipState")
        hit = [r for r in cr or [] if len(r) >= 3 and r[0] == MISSING[0] and r[2] == MISSING[1]]
        row.check("client_cannot_reequip", [] if hit else
                  [f"CannotReequipState rows {cr} lack {MISSING[0]} of {MISSING[1]}" if cr is not None
                   else "the client showed no CannotReequipState"], f"CannotReequipState lists {hit}")
        box = next((b for b in boxes if CONT_MARK in (b.get("text") or "")), None)
        bad = []
        if box is None:
            bad.append(f"no containment-exceeded box on the client (boxes {[b.get('text') for b in boxes]})")
        else:
            if BASE not in (box.get("text") or ""):
                bad.append(f"the box does not name {BASE}: {box.get('text')!r}")
            if box.get("under") != MACS:
                bad.append(f"the box is over {box.get('under')} (want {MACS})")
        if cont_bad is None:
            bad.append("the client showed no ManageAlienContainmentState")
        else:
            bad += cont_bad
        row.check("client_containment_screen", bad, f"the box names {BASE} over the containment screen; one "
                                                    f"removal closed it in {(rec.get('containment') or {}).get('closeS')} s")
    on_globe, gsecs = wait(lambda: top(host) == "GeoscapeState" and top(client) == "GeoscapeState", 10, 0.25)
    same, csecs = wait(lambda: checksum(host) and checksum(host) == checksum(client), CLEAN_S, 0.5)
    new = sorted(crash_set() - crash0)
    bad = [] if on_globe else [f"not both on the globe (host {stack(host)}, client {stack(client)})"]
    bad += [] if same else [f"checksums differ host {checksum(host)} client {checksum(client)}"]
    bad += [f"{len(new)} new crash file(s) {new}"] if new else []
    row.check("followups_clean", bad, f"checksums equal {csecs} s after both are on the globe; 0 new crash files")


def bring_up(host, client):
    """The campaign, then the X-COM base and the one-world sides; raises on a miss."""
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    geo.slow_clock(host, client)
    hs = q(host, "coop_sides")
    _i, x = x_base(client)
    bad = [] if gm == 3 else [f"gamemode {gm}"]
    bad += [] if hs.get("oneWorld") and hs.get("playsAliens") else [f"host coop_sides {hs}"]
    bad += [] if q(client, "get_coop").get("campaignReplica") else ["client is not a campaign replica"]
    bad += [] if x and any("SKYRANGER" in (c.get("type") or "") for c in x.get("crafts") or []) else [f"no {BASE} Skyranger"]
    bad += [] if len(PF._soldiers_in(client, BASE)) >= 2 else [f"fewer than 2 soldiers at {BASE}"]
    if bad:
        raise RuntimeError("; ".join(bad))
    return x


def main():
    host = GameClient("host", None, make_user_dir("pvp_ha_after_battle_host", options=OPTS))
    client = GameClient("client", None, make_user_dir("pvp_ha_after_battle_client", options=OPTS))
    t0 = time.time()
    ctx = {}
    try:
        ctx["x"] = bring_up(host, client)
    except Exception as e:  # noqa: BLE001
        capture("boot", host, client)
        row = Row("followups", ROWS["followups"])
        row.block(ROWS["followups"], f"boot: {type(e).__name__}: {str(e)[:300]}")
        row.finish()
        ctx = None
    if ctx is not None:
        row = Row("followups", ROWS["followups"])
        t_row, err = time.time(), None
        try:
            row_followups(row, host, client, ctx)
        except Exception as e:  # noqa: BLE001
            err = f"{type(e).__name__}: {str(e)[:400]}"
            capture("followups", host, client)
        row.ev["wallS"] = round(time.time() - t_row, 1)
        row.finish(err)
    for gc in (host, client):
        safe(lambda gc=gc: gc.shutdown(expected_returncodes=(0, 1, -9, 9, 15, None)), 0)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: after-battle screens on the host's one world: {passed}/{len(RESULTS)} cells "
          f"PASS, wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
