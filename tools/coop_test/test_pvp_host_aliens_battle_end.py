"""PvP campaign where the host plays the aliens (game mode 3): the X-COM player's craft deployment, the pre-battle
screens, the debriefing's page 3, the forced storage screen and the save rules of a battle on the host's one world.
The host has "Enable XCOM Equipment for Aliens in PVP" on.

The world keeps one craft deployment, the X-COM player's, and the host's battles place the squad by it. The alien host
equips its aliens and sees only the starting Ufopaedia in battle. After the battle the X-COM player works page 3 and the
forced storage screen; the alien host sees none of X-COM's after-battle screens. The X-COM player's machine keeps the
plain pause menu and writes no save in an ironman campaign; the alien host keeps its ironman rules, also before it hosts.

Main campaign (key 53343, host HostPlayer, client ClientPlayer, X-COM base XcomBase) through
pvp_fixture.start_pvp_campaign(alien_player="host"), then geo.slow_clock. D(gc) = base_screen_op {op: craft_deployment,
craft_type: STR_SKYRANGER} (the world's own map); D(gc, ClientPlayer) reads that player's profile.
  deployment: the client saves its default deployment from the Ufopaedia craft preview (test_shared_craft_deployment's
    preview drive), D0 = the client's D after it. F = the lowest facing 0..7 no D0 position has (all eight: F = 4 and
    each unit is compared with its own position's facing). P = D0's positions with every facing F, sent by the client's
    shared_cmd craft_deployment (saved).
    deploy_stored      (both) D returns positions P on host and client <= 6 s
    deploy_no_profile  (host) D(host, ClientPlayer): playerFound false or no STR_SKYRANGER positions
    deploy_kept        (both) after the client's force_resync (a world stream; done = its resync no longer pending and
                       both tops GeoscapeState, <= 30 s) both D still P
  landing (+0.35, +0.10): on the globe first storageLimitsEnforced on both (set_option), STR_ALIEN_ALLOYS into XcomBase
    on both (client first) until its stores are over the limit (the battle's recovery alone leaves it at the
    limit), and one research topic that releases a Ufopaedia article
    discovered on both (the first candidate of test_pvp_campaign_alien_info_screens that needs one topic). Then
    pvp_fixture.stage_landing_host, client set_seed 1 + confirm_landing, both briefings and the equip phase. At turn 1
    the client ends its turn; on its own turn the host opens its in-battle Ufopaedia with its own key, reads it
    (alien_screens with the Ufopaedia open), closes it and ends its turn.
    alien_equip               (host) its alien equip screen opened: an InventoryState push and no "[coop-equip]
                              nothing to equip on this machine" line since the row start
    deploy_used               (both) at turn 1 every faction-0 unit faces F (or its own position's facing), equal on both
    battle_pedia_starting_set (host) with the Ufopaedia open: the released article is not listed and no listed article
                              needs research (the world releases the article)
  page3 (the same battle, turn 2): the host kills every alien (kill_units_real), the client's END TURN, the host's boxes
    closed to its DebriefingState. Then the client's OK (after its display-only debriefing adopted the world), the host's
    OK, the host's screens worked down to its globe, the client's screens read on top and worked down to its globe.
    host_page3_hidden     (host) DebriefingState <= 60 s, displayOnly false, page 3 Sell and Transfer hidden
    client_page3_live     (client) display-only DebriefingState, battleEnd.worldAdopted 1 <= 30 s, page 3 Sell shown
    client_storage_screen (client, after its OK) the "STORAGE SPACE EXCEEDED" box naming XcomBase over SellState, then
                          SellState on top
    client_forced_sale    (both) the fewest STR_ALIEN_ALLOYS whose sale clears the overflow (the forced screen confirms
                          nothing less) sold in the client's forced SellState lower the host's XcomBase count by that
                          many <= 10 s, shared_checksum equal
    host_no_xcom_screens  (host, after its OK) top GeoscapeState <= 30 s and no push of CommendationLateState,
                          CommendationState, PromotionsState, CannotReequipState, ManageAlienContainmentState,
                          ErrorMessageState or SellState since its OK
    one_world_after       (both) shared_checksum equal <= 20 s once both are back on the globe after both OKs; the
                          squad's missions +1 on both; the client's user dir gained no save file
Ironman campaign (key 53352; the ironman alien-host test's campaign start, IRONMAN on, the host plays the aliens):
  ironman_client: land as above (+0.35, +0.10). At (1, 0) the client's pause menu (ESC, read, CANCEL); the client's END
    TURN; at (1, 1) the host's pause menu; both user dirs listed; the host's END TURN; at (2, 0) the client's ABANDON GAME
    and YES (an ironman X-COM client's ABANDON is hidden on the alien turn). Then the host is restarted on its own user
    dir and loads its ironman save before it hosts. That save holds the craft at its target, so a landing prompt opens
    over the globe a moment after the load: it is answered NO before the host's pause menu is read.
    client_pause_plain   (client) ABANDON GAME shown, LOAD / SAVE hidden, no SAVE AND ABANDON GAME
    client_no_autosave   (client) its user dir gained no save file by turn 1
    client_abandon       (both) client MainMenuState <= 10 s with no save file in its user dir; the host shows its
                         partner-lost dialog (code 62) <= 10 s
    host_ironman_pause   (host) its pause menu on its turn reads SAVE AND ABANDON GAME
    host_offline_ironman (host) with no Host role (its ironman save loaded before hosting) its pause menu still reads
                         SAVE AND ABANDON GAME
ROSIGMA campaign (only with OXC_ROSIGMA_MOD set; otherwise the row is not run and the run says so): the campaign start's
  steps up to the host's RESUME, then every window on both machines closed until both globes are clean (the X-COM
  player's month-zero articles included). ROSIGMA's start base has no transport and no soldiers: the host gets a
  STR_SKYRANGER and two STR_SOLDIER at XcomBase when it has none, and the client's force_resync streams the host's world
  to it.
  after_event: a landing at a STR_PDF_ASSAULT_SITE mission site (mission STR_SUPPORT_PDF_ASSAULT, its success event
    STR_PDFSUPPORTREWARD at 100 %), the battle won, both OKs, both machines worked down to the globe.
    event_on_xcom   GeoscapeEventState pushed on the client and never on the host (a record, not a bar)

One PASS / FAIL line per cell, one EVIDENCE and one ROW line per row; every row runs after a failure (a cell whose
precondition was never reached FAILs "blocked: <why>"). A bring-up miss prints one CAPTURE line and FAILs that
campaign's cells "boot". No skip path. Exit 0 only when every cell passes, else 2. Rows can be named on the command
line (default: every row; after_event only with OXC_ROSIGMA_MOD set).

Run:  py -3 tools/coop_test/test_pvp_host_aliens_battle_end.py [row ...]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402
from session import battle_state  # noqa: E402
import battle_end_helpers as BES  # noqa: E402
import repro_atom_side_begin as RSB  # noqa: E402
import test_ironman_host_aliens_battle as IB  # noqa: E402
import test_shared_craft_deployment as SCD  # noqa: E402
import test_shared_page3 as P3  # noqa: E402
from test_inventory_held import read_key  # noqa: E402
from test_pvp_campaign_alien_info_screens import ARTICLE_CANDIDATES  # noqa: E402
from test_pvp_host_aliens_landing import (safe, stack, top, q, in_battle, crash_set, checksum, log_mark,  # noqa: E402
                                          log_count, screens, capture, briefings, x_base, Row, RESULTS)
from test_pvp_host_aliens_after_battle import (wait, settled, live_aliens, err_text, close_host_boxes,  # noqa: E402
                                               client_settle, drain_host)

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

KEY, KEY_IRON, KEY_MOD = "53343", "53352", "53354"
BASE, CP, SKYR = "XcomBase", "ClientPlayer", "STR_SKYRANGER"
POINT = (0.35, 0.10)
ALLOYS, ALLOY_SIZE, OVER = "STR_ALIEN_ALLOYS", 0.1, 0.5   # OVER: stores used past the limit before the landing
N_NOTHING = "[coop-equip] nothing to equip on this machine"
HOST_OPTIONS = {"EnableXcomEquipmentAliensPVP": True}   # off by default
STORAGE_MARK, SELL_OK = "STORAGE SPACE EXCEEDED", "Sell/Sack"
XCOM_SCREENS = ("CommendationLateState", "CommendationState", "PromotionsState", "CannotReequipState",
                "ManageAlienContainmentState", "ErrorMessageState", "SellState")
LEAVE_ALONE = ("SaveGameState", "LoadGameState", "CoopState", "BattlescapeState")
IRON_SAVE = IB.NAME + ".sav"
LANDING_PROMPT = "ConfirmLandingState"
MOD_SITE = {"mission": "STR_SUPPORT_PDF_ASSAULT", "deployment": "STR_PDF_ASSAULT_SITE", "race": "STR_SECTOID",
            "hours": 240}
# the soldier type ROSIGMA's start event hires; the player id of XcomBase's soldiers
MOD_SOLDIER, MOD_PLAYER = "STR_SOLDIER", 1
MOD_STAGING = {}
W, CONV, BOTH_IN_S, SIDE_S, PEDIA_S, DEBRIEF_S, ADOPT_S, PAGE_S = 6.0, 30, 60, 60, 5, 60, 30, 20
HOST_GEO_S, STEADY_S, WALK_S, SALE_S, CLEAN_S, MENU_S, LOAD_S, MOD_CONNECT_S = 30, 1.0, 40, 10, 20, 10, 20, 300
ROWS = {
    "deployment": ["deploy_stored", "deploy_no_profile", "deploy_kept"],
    "landing": ["alien_equip", "deploy_used", "battle_pedia_starting_set"],
    "page3": ["host_page3_hidden", "client_page3_live", "client_storage_screen", "client_forced_sale",
              "host_no_xcom_screens", "one_world_after"],
    "ironman_client": ["client_pause_plain", "client_no_autosave", "client_abandon", "host_ironman_pause",
                       "host_offline_ironman"],
    "after_event": ["event_on_xcom"],
}
MAIN_ROWS, IRON_ROWS, MOD_ROWS = ("deployment", "landing", "page3"), ("ironman_client",), ("after_event",)
SHUT_RC = (0, 1, -9, 9, 15, None, 3221226505, -1073740791)


# ---------------------------------------------------------------- reads (never raise)
def deployment(gc, player=None):
    req = {"op": "craft_deployment", "craft_type": SKYR}
    if player:
        req["player"] = player
    r = q(gc, "base_screen_op", **req)
    return {k: r.get(k) for k in ("saved", "positions", "playerFound", "error")}


def storage(gc):
    r = q(gc, "base_report", base=BASE)
    return {"used": r.get("usedStores"), "available": r.get("availableStores")}


def items(gc):
    return (x_base(gc) or {}).get("items") or {}


def deb(gc):
    return q(gc, "debrief_state")


def page3(gc):
    d = deb(gc)
    return {k: d.get(k) for k in ("page", "onTop", "sellVisible", "transferVisible")}


def missions(gc, squad):
    return {sid: BES.soldier_rec(gc, sid=sid).get("missions") for sid in squad}


def save_files(gc):
    return sorted(safe(lambda: IB.files(gc), {}))


def host_watch(host, cur, names, secs=HOST_GEO_S):
    """After the host's OK: nothing dismissed until its globe is on top STEADY_S or one of names is pushed."""
    t0, since = time.time(), None
    while time.time() - t0 < secs:
        if [e for e in screens(host, cur) if e[1] == "push" and e[2] in names]:
            break
        if top(host) == "GeoscapeState":
            since = since or time.time()
            if time.time() - since >= STEADY_S:
                break
        else:
            since = None
        time.sleep(0.1)
    pushed = [e[2] for e in screens(host, cur) if e[1] == "push" and e[2] in names]
    return pushed, {"secs": round(time.time() - t0, 2), "top": top(host), "pushed": pushed,
                    "events": [e[1:] for e in screens(host, cur)][:16]}


def to_debriefing(host, client):
    """The client's END TURN, then the host's next-turn and info boxes closed until its DebriefingState."""
    q(client, "battle_action", action="end_turn_button")
    t0 = time.time()
    while time.time() - t0 < DEBRIEF_S and "DebriefingState" not in stack(host):
        if top(host) in ("NextTurnState", "InfoboxOKState"):
            q(host, "dismiss_popup")
        time.sleep(0.2)
    return "DebriefingState" in stack(host)


def kill_aliens(host, client):
    aliens = live_aliens(host)
    r = q(host, "battle_action", action="kill_units_real", units=aliens)
    boxes = close_host_boxes(host, 10)
    ok, secs, _s = safe(lambda: BES.chain_settled(host, client, want_live=0, timeout=30), (False, None, None))
    return {"aliens": aliens, "resp": {k: r.get(k) for k in ("ok", "error")}, "boxes": boxes, "settled": ok,
            "live": live_aliens(host)}


def side(gc):
    b = safe(lambda: battle_state(gc), {})
    return (b.get("turn"), b.get("side"))


def wait_idle(gc, secs=30):
    return wait(lambda: IB.idle(gc), secs, 0.2)[0]


# ---------------------------------------------------------------- deployment
def row_deployment(row, host, client, ctx):
    ufo = read_key(client.user_dir, "keyGeoUfopedia")
    miss, row.ev["preview"] = SCD.pv(client, {"ufo": ufo})
    if miss:
        safe(lambda: SCD.leave(client))
        return row.block(ROWS["deployment"], f"the client's preview drive missed at {miss}")
    ok, secs = wait(lambda: deployment(client).get("saved") and len(deployment(client).get("positions") or []) >= 2, W, 0.25)
    d0 = deployment(client).get("positions") or []
    row.ev["d0"] = {"positions": d0, "secs": secs, "host": deployment(host), "hostProfile": deployment(host, CP)}
    if not ok:
        return row.block(ROWS["deployment"], f"the preview saved no default positions on the client: {d0}")
    facings = {p[3] for p in d0}
    free = [f for f in range(8) if f not in facings]
    F = free[0] if free else 4
    P = [[p[0], p[1], p[2], F] for p in d0]
    ctx["F"], ctx["P"], ctx["ownFacing"] = F, P, not free
    row.ev["F"], row.ev["defaultFacings"] = F, sorted(facings)
    a0 = (q(client, "shared_stats").get("okCount") or 0)
    row.ev["send"] = q(client, "shared_cmd", jcmd="craft_deployment", baseId=-1,
                       payload={"craftType": SKYR, "saved": True, "positions": P})
    ok, secs = wait(lambda: deployment(host).get("positions") == P and deployment(client).get("positions") == P, W, 0.25)
    dh, dc = deployment(host), deployment(client)
    row.ev["stored"] = {"host": dh, "client": dc, "secs": secs, "answered": (q(client, "shared_stats").get("okCount") or 0) - a0}
    bad = [f"{n} saved {d.get('saved')} positions {d.get('positions')} (want P)" for n, d in (("host", dh), ("client", dc))
           if d.get("positions") != P]
    row.check("deploy_stored", bad, f"P ({len(P)} positions, facing {F}) on both {secs} s after the client's command")
    pr = deployment(host, CP)
    row.ev["profile"] = pr
    bad = [] if pr.get("playerFound") is False or not pr.get("positions") else [
        f"the host's {CP} profile holds {len(pr.get('positions') or [])} STR_SKYRANGER positions (saved {pr.get('saved')})"]
    row.check("deploy_no_profile", bad, f"playerFound {pr.get('playerFound')}, positions {pr.get('positions')}")
    r0 = q(client, "shared_resync_stats")
    rs = q(client, "force_resync")
    done, secs = wait(lambda: q(client, "shared_resync_stats").get("pending") is False
                      and top(host) == "GeoscapeState" and top(client) == "GeoscapeState", CONV, 0.25)
    r1 = q(client, "shared_resync_stats")
    dh, dc = deployment(host), deployment(client)
    row.ev["kept"] = {"force_resync": rs, "before": r0, "after": r1, "secs": secs, "host": dh, "client": dc}
    if not (rs.get("ok") and rs.get("sent") is True) or (r1.get("requests") or 0) <= (r0.get("requests") or 0) or not done:
        return row.cell("deploy_kept", False, f"blocked: no world stream reached the client (force_resync {rs}, "
                                              f"resync stats {r0} -> {r1})")
    bad = [f"{n} saved {d.get('saved')} positions {d.get('positions')} (want P)" for n, d in (("host", dh), ("client", dc))
           if d.get("positions") != P]
    row.check("deploy_kept", bad, f"both still P after the world stream ({secs} s)")


# ---------------------------------------------------------------- landing (and the page3 staging on the globe)
def setup_globe(host, client, ev):
    """storageLimitsEnforced, the alloys fill and the released article. Raises on a miss."""
    st = {"option": [q(gc, "set_option", name="storageLimitsEnforced", value=True).get("ok") for gc in (client, host)]}
    s0 = storage(host)
    st["storageBefore"] = s0
    if not (isinstance(s0["used"], (int, float)) and s0["available"]):
        raise RuntimeError(f"base_report {BASE}: {s0}")
    n = max(1, int((s0["available"] + OVER - s0["used"]) / ALLOY_SIZE) + 1)
    st["give"] = {gc.name: {k: v for k, v in q(gc, "give_items", item=ALLOYS, count=n, base=BASE).items()
                            if k in ("ok", "stored", "error")} for gc in (client, host)}
    ok, _s = wait(lambda: items(host).get(ALLOYS) == items(client).get(ALLOYS), 10, 0.25)
    s1 = storage(host)
    st["storageAfter"], st["alloys"] = s1, [items(host).get(ALLOYS), items(client).get(ALLOYS)]
    if not (ok and s1["used"] > s1["available"]):
        raise RuntimeError(f"stores not over the limit on both: {st}")
    scr = q(host, "alien_screens", ids=list(ARTICLE_CANDIDATES)).get("ids") or {}
    art = next((a for a in ARTICLE_CANDIDATES if len((scr.get(a) or {}).get("requires") or []) == 1
                and (scr.get(a) or {}).get("worldReleases") is False), None)
    if not art:
        raise RuntimeError(f"no candidate article needs exactly one topic not researched: {scr}")
    topic = scr[art]["requires"][0]
    st["article"], st["topic"] = art, topic
    st["discover"] = [q(gc, "discover_research", topic=topic).get("ok") for gc in (host, client)]
    ok, _s = wait(lambda: (q(host, "alien_screens", ids=[art]).get("ids") or {}).get(art, {}).get("worldReleases"), 5, 0.25)
    if not ok:
        raise RuntimeError(f"the host's world does not release {art} after {topic}")
    ev["globe"] = st
    return art


def row_landing(row, host, client, ctx):
    try:
        art = setup_globe(host, client, row.ev)
    except Exception as e:  # noqa: BLE001
        capture("landing globe", host, client)
        ctx["blocked"] = f"globe: {type(e).__name__}: {str(e)[:300]}"
        return row.block(ROWS["landing"], ctx["blocked"])
    cur_h = log_mark(host)
    st = PF.stage_landing_host(host, client, ctx["x"], POINT)
    squad = ctx["squad"] = st["squad"]
    ctx["missions0"] = {gc.name: missions(gc, squad) for gc in (host, client)}
    ctx["files0"] = save_files(client)
    row.ev["landing"] = st
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    row.ev["confirm"] = q(client, "confirm_landing")
    ok, secs = wait(lambda: in_battle(host) and in_battle(client), BOTH_IN_S)
    spine = briefings(host, client) if ok else "not both inBattle"
    row.ev["entry"] = {"bothIn": ok, "secs": secs, "spine": spine, "side": [side(host), side(client)]}
    if spine is not True:
        capture("landing entry", host, client)
        ctx["blocked"] = f"the battle did not start: {spine}"
        return row.block(ROWS["landing"], ctx["blocked"])
    ctx["inBattle"] = True
    inv = [e for e in screens(host, cur_h) if e[1] == "push" and e[2] == "InventoryState"]
    nothing = log_count(host, N_NOTHING, cur_h)
    bad = [] if inv else ["no InventoryState push on the host"]
    bad += [f"{nothing} host line(s) {N_NOTHING!r}"] if nothing else []
    row.check("alien_equip", bad, f"the host's equip screen opened ({len(inv)} push), no nothing-to-equip line")
    if "F" not in ctx:
        row.cell("deploy_used", False, "blocked: no deployment was saved (row deployment)")
    else:
        units = {gc.name: sorted((u["id"], u.get("direction")) for u in battle_state(gc).get("units") or []
                                 if u.get("faction") == 0) for gc in (host, client)}
        row.ev["facings"] = units
        bad = [] if units["host"] == units["client"] else [f"host {units['host']} != client {units['client']}"]
        bad += [] if units["host"] else ["no faction-0 unit"]
        if not ctx["ownFacing"]:
            bad += [f"unit {u} faces {d} (want {ctx['F']})" for u, d in units["host"] if d != ctx["F"]]
        else:
            want = {p[3] for p in ctx["P"]}
            bad += [f"unit {u} faces {d} (want one of the saved facings {sorted(want)})" for u, d in units["host"] if d not in want]
        row.check("deploy_used", bad, f"every faction-0 unit faces {ctx['F']} on both: {units['host']}")
    q(client, "battle_action", action="end_turn_button")
    try:
        RSB.drive_side_change(host, client, 1, timeout=SIDE_S)
    except TimeoutError as e:
        row.ev["side1"] = str(e)[:300]
    row.ev["hostTurn"] = {"side": side(host), "idle": wait_idle(host)}
    pedia = {"key": read_key(host.user_dir, "keyGeoUfopedia")}
    q(host, "inject_input", kind="key", key=pedia["key"])
    opened, pedia["openS"] = wait(lambda: q(host, "pedia_state").get("kind") == "start", PEDIA_S, 0.05)
    s = q(host, "alien_screens", ids=[art])
    e = (s.get("ids") or {}).get(art) or {}
    pedia.update(top=s.get("top"), alienView=s.get("alienView"), needing=s.get("listedNeedingResearch"),
                 articles=len(s.get("articles") or []), startingSet=s.get("startingSet"), article=e)
    if opened:
        if session.wait_widget_ready(host, "OK", timeout=2) is not None:
            q(host, "click_widget", match="OK")
        pedia["closed"] = wait(lambda: top(host) == "BattlescapeState", PEDIA_S, 0.1)[0]
    row.ev["pedia"] = pedia
    if not opened:
        row.cell("battle_pedia_starting_set", False, f"blocked: no UfopaediaStartState on the host's turn (side "
                                                     f"{side(host)}, top {top(host)})")
    else:
        bad = [] if e.get("worldReleases") is True else [f"the world does not release {art}: {e}"]
        bad += [f"{art} listed"] if e.get("listed") is not False else []
        bad += [f"{s.get('listedNeedingResearch')} listed article(s) need research"] if s.get("listedNeedingResearch") != 0 else []
        row.check("battle_pedia_starting_set", bad, f"{art} not listed, no listed article needs research "
                                                    f"({len(s.get('articles') or [])} articles, starting set "
                                                    f"{s.get('startingSet')})")
    q(host, "battle_action", action="end_turn_button")
    try:
        RSB.drive_side_change(host, client, 0, 2, timeout=SIDE_S)
    except TimeoutError as e:
        row.ev["side0"] = str(e)[:300]
    row.ev["turn2"] = [side(host), side(client)]


# ---------------------------------------------------------------- page3
def forced_sale(host, client, rec):
    """The client's top forced SellState: the fewest alloys whose sale shows its OK, Sell/Sack, the host's count."""
    r = q(client, "screen_rows")
    row = next((x for x in r.get("rows") or [] if x.get("item") == ALLOYS), None)
    sr = rec.setdefault("sale", {"texts": r.get("texts"), "row": row and row.get("cells")})
    if not row:
        return [f"no {ALLOYS} row on the client's SellState ({[x.get('item') for x in r.get('rows') or []]})"]
    qty = int((row.get("cells") or ["", "0"])[1] or 0)

    def shows_ok(n):
        return bool(q(client, "screen_set_amount", item=ALLOYS, amount=n).get("okVisible"))
    if not shows_ok(qty):
        q(client, "screen_set_amount", item=ALLOYS, amount=0)
        return [f"selling all {qty} {ALLOYS} does not clear the overflow"]
    lo, hi = 1, qty
    while lo < hi:
        mid = (lo + hi) // 2
        if shows_ok(mid):
            hi = mid
        else:
            lo = mid + 1
    a = q(client, "screen_set_amount", item=ALLOYS, amount=lo)
    h0 = items(host).get(ALLOYS) or 0
    c = q(client, "click_widget", match=SELL_OK)
    ok, secs = wait(lambda: (items(host).get(ALLOYS) or 0) == h0 - lo, SALE_S, 0.2)
    same, csecs = wait(lambda: checksum(host) and checksum(host) == checksum(client), SALE_S, 0.25)
    sr.update(k=lo, qty=qty, set={x: a.get(x) for x in ("after", "okVisible")}, click=c.get("text") or c.get("error"),
              host=[h0, items(host).get(ALLOYS)], secs=secs, checksumS=csecs)
    bad = [] if ok else [f"the host's {ALLOYS} {h0} -> {items(host).get(ALLOYS)} (want {h0 - lo}) {SALE_S} s after the sale"]
    return bad + ([] if same else [f"checksums differ host {checksum(host)} client {checksum(client)}"])


def walk_client(host, client, rec):
    """The client's screens read on top and worked down to its globe (<= WALK_S): the boxes, SellState (one forced
    sale), the rest dismissed."""
    seen, boxes, sells, sale, t0 = [], [], [], None, time.time()
    while time.time() - t0 < WALK_S and top(client) != "GeoscapeState":
        st = stack(client)
        t = st[-1] if st else ""
        if t in LEAVE_ALONE:
            time.sleep(0.25)
            continue
        ent = {"t": round(time.time() - t0, 2), "top": t}
        if t == "ErrorMessageState":
            ent["text"], ent["under"] = err_text(client), st[-2] if len(st) > 1 else None
            boxes.append(ent)
            q(client, "dismiss_popup")
        elif t == "SellState":
            sells.append(ent)
            if sale is None:
                sale = forced_sale(host, client, rec)
                wait(lambda: top(client) != "SellState", 5, 0.2)
            if top(client) == "SellState":
                q(client, "dismiss_popup")
        else:
            q(client, "dismiss_popup")
        seen.append(ent)
        time.sleep(0.3)
    rec["clientWalk"] = {"screens": seen, "stack": stack(client)}
    return boxes, sells, sale


def row_page3(row, host, client, ctx):
    if not ctx.get("inBattle"):
        return row.block(ROWS["page3"], ctx.get("blocked") or "the landing never reached the battle")
    squad, crash0 = ctx["squad"], crash_set()
    row.ev["kill"] = kill_aliens(host, client)
    reached = to_debriefing(host, client)
    hd = deb(host)
    row.ev["hostDebrief"] = {k: hd.get(k) for k in ("shown", "displayOnly", "title", "rows")}
    row.ev["storageAtDebrief"] = over = storage(host)
    if not reached or not hd.get("shown"):
        capture("page3 debriefing", host, client)
        return row.block(ROWS["page3"], f"no host DebriefingState within {DEBRIEF_S} s (stack {stack(host)})")
    overfull = isinstance(over["used"], (int, float)) and over["available"] and over["used"] > over["available"]
    flipped = P3.to_page2(host)
    hp = page3(host)
    row.ev["hostPage3"] = dict(hp, flipped=flipped)
    bad = [] if hd.get("displayOnly") is False else [f"displayOnly {hd.get('displayOnly')}"]
    bad += [f"page 3 not reached (page {hp.get('page')})"] if hp.get("page") != 2 else []
    bad += [f"page 3 {k} {hp.get(k)!r} (want false)" for k in ("sellVisible", "transferVisible") if hp.get(k) is not False]
    row.check("host_page3_hidden", bad, "host DebriefingState, displayOnly false, page 3 Sell and Transfer hidden")
    dok, _s = wait(lambda: deb(client).get("shown") is True and deb(client).get("displayOnly") is True, PAGE_S, 0.25)
    aok, asecs = wait(lambda: (BES.record(client).get("worldAdopted") or 0) >= 1, ADOPT_S, 0.25)
    cflip = P3.to_page2(client) if dok else False
    cp = page3(client)
    row.ev["clientPage3"] = dict(cp, flipped=cflip, displayOnly=dok, adoptS=asecs)
    bad = [] if dok else [f"no client display-only DebriefingState (stack {stack(client)})"]
    bad += [] if aok else [f"battleEnd.worldAdopted {BES.record(client).get('worldAdopted')!r} after {ADOPT_S} s"]
    bad += [f"page 3 not reached (page {cp.get('page')})"] if cp.get("page") != 2 else []
    bad += [f"page 3 sellVisible {cp.get('sellVisible')!r} (want true)"] if cp.get("sellVisible") is not True else []
    row.check("client_page3_live", bad, f"display-only, worldAdopted 1 ({asecs} s), page 3 Sell shown")
    rec = row.ev
    cur_c = log_mark(client)
    rec["clientOk"] = BES.press_ok(client)
    client_settle(client, rec)
    cur_h = log_mark(host)
    rec["hostOk"] = BES.press_ok(host)
    if not rec["hostOk"].get("pressed"):
        row.cell("host_no_xcom_screens", False, f"blocked: {rec['hostOk'].get('note')}")
    else:
        pushed, rec["hostRead"] = host_watch(host, cur_h, XCOM_SCREENS)
        bad = [f"pushed {pushed} since its OK"] if pushed else []
        bad += [f"top {top(host)} {HOST_GEO_S} s after its OK"] if top(host) != "GeoscapeState" and not pushed else []
        row.check("host_no_xcom_screens", bad, f"top GeoscapeState {rec['hostRead']['secs']} s after its OK, no X-COM "
                                               f"screen pushed")
    drain_host(host, rec)
    boxes, sells, sale = walk_client(host, client, rec)
    rec["clientEvents"] = [e[1:] for e in screens(client, cur_c)][:24]
    rec["clientRecord"] = {k: v for k, v in safe(lambda: BES.record(client), {}).items()
                           if k in ("chain", "page3", "forced", "debriefOkBranch", "worldAdopted")}
    if not rec["clientOk"].get("pressed"):
        row.block(["client_storage_screen", "client_forced_sale"], rec["clientOk"].get("note"))
    elif not overfull:
        row.block(["client_storage_screen", "client_forced_sale"], f"{BASE} is not over its storage limit after the "
                                                                   f"battle ({over})")
    else:
        box = next((b for b in boxes if STORAGE_MARK in (b.get("text") or "")), None)
        bad = [] if box else [f"no storage-exceeded box on the client (boxes {[b.get('text') for b in boxes]})"]
        if box:
            bad += [] if BASE in (box.get("text") or "") else [f"the box does not name {BASE}: {box.get('text')!r}"]
            bad += [] if box.get("under") == "SellState" else [f"the box is over {box.get('under')} (want SellState)"]
            bad += [] if sells and sells[0]["t"] >= box["t"] else ["no SellState on top after the box"]
        row.check("client_storage_screen", bad, f"the box names {BASE} over SellState, then SellState on top")
        if sale is None:
            row.cell("client_forced_sale", False, "blocked: no forced screen on the client")
        else:
            row.check("client_forced_sale", sale, f"{(rec.get('sale') or {}).get('k')} {ALLOYS} sold from the client's "
                                                  f"forced screen reached the host; checksums equal")
    on_globe, _g = wait(lambda: top(host) == "GeoscapeState" and top(client) == "GeoscapeState", 10, 0.25)
    same, csecs = wait(lambda: checksum(host) and checksum(host) == checksum(client), CLEAN_S, 0.5)
    m1 = {gc.name: missions(gc, squad) for gc in (host, client)}
    files = save_files(client)
    rec["after"] = {"missions0": ctx["missions0"], "missions1": m1, "clientFiles": [ctx["files0"], files],
                    "newCrash": sorted(crash_set() - crash0)}
    bad = [] if on_globe else [f"not both on the globe (host {stack(host)}, client {stack(client)})"]
    bad += [] if same else [f"checksums differ host {checksum(host)} client {checksum(client)}"]
    for n in ("host", "client"):
        bad += [f"{n} soldier {sid} missions {ctx['missions0'][n].get(sid)} -> {m1[n].get(sid)}" for sid in squad
                if not isinstance(m1[n].get(sid), int) or m1[n].get(sid) != (ctx["missions0"][n].get(sid) or 0) + 1]
    bad += [f"the client's user dir gained {sorted(set(files) - set(ctx['files0']))}"] if set(files) - set(ctx["files0"]) else []
    row.check("one_world_after", bad, f"checksums equal {csecs} s after both are on the globe; missions +1 on both; "
                                      f"no client save file")


# ---------------------------------------------------------------- ironman campaign
def pause_read(gc):
    btn = safe(lambda: IB.pause_probe(gc), None)
    ab = next(((t, v) for t, v in (btn or {}).items() if "ABANDON" in (t or "").upper()), (None, None))
    return btn, ab


def client_abandon(client, rec):
    q(client, "inject_input", kind="key", key=IB.ESC)
    rec["pause"] = wait(lambda: top(client) == "PauseState", MENU_S, 0.2)[0]
    IB.settled(client, "PauseState", 5)
    rec["abandonClick"] = q(client, "click_widget", match="abandon").get("text")
    rec["box"] = wait(lambda: top(client) == "AbandonGameState", MENU_S, 0.2)[0]
    IB.settled(client, "AbandonGameState", 5)
    rec["yes"] = q(client, "click_widget", match="yes").get("text")


def decline_landing_prompt(host, cur):
    """The landing prompt of the craft the loaded save holds at its target: its push read from the host's log after cur
    (so one that is already closed counts too), its NO (the craft flies home; a prompt closed without an answer opens
    again), then the globe on top STEADY_S with no new prompt. Returns (what went wrong or None, a record)."""
    opened, secs = wait(lambda: any(e[1:3] == ("push", LANDING_PROMPT) for e in screens(host, cur)), LOAD_S)
    rec = {"openS": secs}
    if not opened:
        return f"no landing prompt opened within {LOAD_S} s of the load (stack {stack(host)})", rec
    rec["no"], rec["noS"] = wait(lambda: top(host) == LANDING_PROMPT and q(host, "decline_landing").get("ok"), MENU_S)
    again, rec["globe"] = host_watch(host, log_mark(host), (LANDING_PROMPT,))
    if not rec["no"] or again or top(host) != "GeoscapeState":
        return f"the landing prompt is not gone (NO pressed {rec['no']}, opened again {again}, stack {stack(host)})", rec
    return None, rec


def row_ironman(row, host, client, ctx):
    x = ctx["x"]
    files0 = {"host": safe(lambda: IB.files(host), {}), "client": save_files(client)}
    st = PF.stage_landing_host(host, client, x, POINT)
    row.ev["landing"] = st
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    q(client, "confirm_landing")
    ok, secs = wait(lambda: in_battle(host) and in_battle(client), BOTH_IN_S)
    spine = briefings(host, client) if ok else "not both inBattle"
    idle = wait(lambda: IB.idle(host) and IB.idle(client) and side(host) == (1, 0), 30, 0.2)[0]
    row.ev["entry"] = {"secs": secs, "spine": spine, "idle": idle, "side": [side(host), side(client)]}
    if spine is not True:
        capture("ironman entry", host, client)
        return row.block(ROWS["ironman_client"], f"the battle did not start: {spine}")
    btn, ab = pause_read(client)
    row.ev["clientPause"] = btn
    bad = ["no PauseState on the client"] if btn is None else []
    if btn is not None:
        bad += [f"{k} visible {btn.get(k)} (want hidden)" for k in ("LOAD GAME", "SAVE GAME") if btn.get(k) is not False]
        bad += [f"abandon reads {ab[0]!r} visible {ab[1]} (want {IB.ABANDON!r} shown)"] if ab != (IB.ABANDON, True) else []
    row.check("client_pause_plain", bad, f"{IB.ABANDON!r} shown, LOAD / SAVE hidden")
    q(client, "battle_action", action="end_turn_button")
    try:
        RSB.drive_side_change(host, client, 1, timeout=SIDE_S)
    except TimeoutError as e:
        row.ev["side1"] = str(e)[:300]
    row.ev["hostTurn"] = {"side": side(host), "idle": wait_idle(host)}
    btn, ab = pause_read(host)
    row.ev["hostPause"] = btn
    bad = ["no PauseState on the host"] if btn is None else []
    bad += [f"abandon reads {ab[0]!r} (want {IB.SAVE_AND_ABANDON!r})"] if btn is not None and ab[0] != IB.SAVE_AND_ABANDON else []
    row.check("host_ironman_pause", bad, f"the host's pause menu at {side(host)} reads {IB.SAVE_AND_ABANDON!r} "
                                         f"(visible {ab[1]})")
    files1 = {"host": safe(lambda: IB.diff(host, files0["host"]), []), "client": save_files(client)}
    row.ev["filesTurn1"] = {"turn": side(host), "hostChanged": files1["host"], "client": files1["client"]}
    gained = sorted(set(files1["client"]) - set(files0["client"]))
    row.check("client_no_autosave", [f"the client's user dir gained {gained}"] if gained else [],
              f"the client's user dir gained no save file by turn 1 (host changed {files1['host']})")
    q(host, "battle_action", action="end_turn_button")
    try:
        RSB.drive_side_change(host, client, 0, 2, timeout=SIDE_S)
    except TimeoutError as e:
        row.ev["side0"] = str(e)[:300]
    row.ev["clientTurn"] = {"side": side(client), "idle": wait_idle(client)}
    ab_rec = row.ev.setdefault("abandon", {})
    client_abandon(client, ab_rec)
    menu, msecs = wait(lambda: top(client) == "MainMenuState", MENU_S, 0.2)
    lost, lsecs = wait(lambda: q(host, "coop_dialog_info").get("code") == 62, MENU_S, 0.2)
    files = save_files(client)
    ab_rec.update(menu=menu, menuS=msecs, clientFiles=files, hostDialog=q(host, "coop_dialog_info"), hostStack=stack(host),
                  clientEvents=[e[1:] for e in screens(client, 0) if e[2] in ("SaveGameState", "MainMenuState",
                                                                             "AbandonGameState")][-6:])
    bad = [] if menu else [f"client top {top(client)} {MENU_S} s after its YES"]
    bad += [f"save file(s) in the client's user dir: {files}"] if files else []
    bad += [] if lost else [f"the host shows no partner-lost dialog (code {q(host, 'coop_dialog_info').get('code')})"]
    row.check("client_abandon", bad, f"client MainMenuState {msecs} s, no save file; the host's partner-lost dialog "
                                     f"{lsecs} s")
    off = row.ev.setdefault("offline", {"hostFiles": sorted(safe(lambda: IB.files(host), {}))})
    if IRON_SAVE not in off["hostFiles"]:
        return row.cell("host_offline_ironman", False, f"blocked: no {IRON_SAVE} in the host's user dir {off['hostFiles']}")
    safe(lambda: host.shutdown(expected_returncodes=SHUT_RC), 0)
    host = ctx["host"] = GameClient("host", None, host.user_dir)
    host.spawn()
    host.connect(timeout=240)
    cur = log_mark(host)
    off["load"] = q(host, "load_save", file=IRON_SAVE)
    ok, _s = wait(lambda: top(host) in ("BattlescapeState", "GeoscapeState", "BriefingState", LANDING_PROMPT), LOAD_S, 0.5)
    for _ in range(10):
        if top(host) in ("BattlescapeState", "GeoscapeState", LANDING_PROMPT):
            break
        q(host, "dismiss_popup")
        time.sleep(0.5)
    co = q(host, "get_coop")
    off.update(stack=stack(host), coop={k: co.get(k) for k in ("serverOwner", "campaignReplica", "gamemode")})
    if co.get("serverOwner") is not False or co.get("campaignReplica") is not False or co.get("gamemode") != 3:
        return row.cell("host_offline_ironman", False, f"blocked: the loaded campaign is not an offline game mode 3 "
                                                       f"host ({off['coop']}, stack {off['stack']})")
    miss, off["prompt"] = decline_landing_prompt(host, cur)
    if miss:
        return row.cell("host_offline_ironman", False, f"blocked: {miss}")
    off["stack"] = stack(host)
    btn, ab = pause_read(host)
    off["pause"] = btn
    bad = ["no PauseState on the host"] if btn is None else []
    bad += [f"abandon reads {ab[0]!r} (want {IB.SAVE_AND_ABANDON!r})"] if btn is not None and ab[0] != IB.SAVE_AND_ABANDON else []
    row.check("host_offline_ironman", bad, f"with no Host role ({off['stack'][-1:]}) the pause menu reads "
                                           f"{IB.SAVE_AND_ABANDON!r}")


# ---------------------------------------------------------------- ROSIGMA campaign
def kill_converted(host, client, passes=5):
    """ROSIGMA aliens that turn into another unit when they die: kill_units_real again on every live alien until none
    is left (<= passes). Returns each pass's aliens and the aliens still alive."""
    out = []
    for _ in range(passes):
        aliens = live_aliens(host)
        if not aliens:
            break
        r = q(host, "battle_action", action="kill_units_real", units=aliens)
        boxes = close_host_boxes(host, 10)
        safe(lambda: BES.chain_settled(host, client, want_live=0, timeout=30), None)
        out.append({"aliens": aliens, "resp": {k: r.get(k) for k in ("ok", "error")}, "boxes": boxes})
    return {"passes": out, "live": live_aliens(host)}


def row_after_event(row, host, client, ctx):
    x = ctx["x"]
    row.ev["staging"] = dict(MOD_STAGING)
    cur = {"host": log_mark(host), "client": log_mark(client)}
    keep = PF.LANDING_SITE
    PF.LANDING_SITE = MOD_SITE
    try:
        st = PF.stage_landing_host(host, client, x, POINT)
    finally:
        PF.LANDING_SITE = keep
    row.ev["landing"] = st
    q(host, "set_seed", seed=1)
    q(client, "set_seed", seed=1)
    q(client, "confirm_landing")
    ok, secs = wait(lambda: in_battle(host) and in_battle(client), BOTH_IN_S)
    spine = briefings(host, client) if ok else "not both inBattle"
    row.ev["entry"] = {"secs": secs, "spine": spine, "missionType": battle_state(host).get("missionType") if ok else None}
    if spine is not True:
        capture("after_event entry", host, client)
        return row.block(ROWS["after_event"], f"the battle did not start: {spine}")
    row.ev["kill"] = kill_aliens(host, client)
    row.ev["killAgain"] = kill_converted(host, client)
    if not to_debriefing(host, client):
        capture("after_event debriefing", host, client)
        return row.block(ROWS["after_event"], f"no host DebriefingState within {DEBRIEF_S} s")
    wait(lambda: (BES.record(client).get("worldAdopted") or 0) >= 1, ADOPT_S, 0.25)
    row.ev["clientOk"] = BES.press_ok(client)
    client_settle(client, row.ev)
    row.ev["hostOk"] = BES.press_ok(host)
    for gc in (host, client):
        safe(lambda gc=gc: BES.drain(gc, timeout=WALK_S))
    pushes = {n: [e for e in screens(gc, cur[n]) if e[1] == "push" and e[2] == "GeoscapeEventState"]
              for n, gc in (("host", host), ("client", client))}
    row.ev["eventPushes"] = pushes
    bad = [] if pushes["client"] else ["no GeoscapeEventState push on the client"]
    bad += [f"{len(pushes['host'])} GeoscapeEventState push(es) on the host"] if pushes["host"] else []
    row.check("event_on_xcom", bad, f"the event window opened on the client ({len(pushes['client'])}) and never on the host")


# ---------------------------------------------------------------- boots
def bring_up_main(host, client):
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    gm = PF.start_pvp_campaign(host, client, KEY, alien_player="host")
    geo.slow_clock(host, client)
    return check_sides(host, client, gm)


def bring_up_iron(host, client):
    for gc in (host, client):
        gc.spawn()
        gc.connect(timeout=240)
    IB.KEY = KEY_IRON
    IB.start_campaign(host, client, {}, True)
    return check_sides(host, client, q(host, "get_coop").get("gamemode"))


def give_mod_force(host, client, rec):
    """A STR_SKYRANGER and two STR_SOLDIER into the host's XcomBase when it has none, then the client's force_resync
    (done: its resync no longer pending, both tops GeoscapeState, the craft and the soldiers in the client's
    XcomBase, <= CONV). Raises on a miss."""
    hb = next((b for b in q(host, "geo_state").get("bases") or [] if b.get("name") == BASE), None)
    if not hb:
        raise RuntimeError(f"no {BASE} on the host")
    rec["before"] = {"crafts": [c.get("type") for c in hb.get("crafts") or []],
                     "soldiers": len(PF._soldiers_in(host, BASE))}
    if not any("SKYRANGER" in (c.get("type") or "") for c in hb.get("crafts") or []):
        rec["craft"] = q(host, "spawn_craft", base=BASE, type=SKYR, weapon="STR_NONE")
    n = rec["before"]["soldiers"]
    if n < 2:
        rec["soldiers"] = q(host, "spawn_soldier", base=BASE, type=MOD_SOLDIER, owner=MOD_PLAYER, count=2 - n)

    def ready():
        xb = x_base(client) or {}
        return (any("SKYRANGER" in (c.get("type") or "") for c in xb.get("crafts") or [])
                and len(PF._soldiers_in(client, BASE)) >= 2)
    r0 = q(client, "shared_resync_stats")
    rec["resync"] = q(client, "force_resync")
    done, secs = wait(lambda: q(client, "shared_resync_stats").get("pending") is False
                      and (q(client, "shared_resync_stats").get("requests") or 0) > (r0.get("requests") or 0)
                      and top(host) == "GeoscapeState" and top(client) == "GeoscapeState" and ready(), CONV, 0.25)
    rec.update(done=done, secs=secs, stats=[r0, q(client, "shared_resync_stats")],
               client={"crafts": [c.get("type") for c in (x_base(client) or {}).get("crafts") or []],
                       "soldiers": len(PF._soldiers_in(client, BASE))})
    if not done:
        raise RuntimeError(f"the client's {BASE} has no Skyranger and two soldiers {CONV} s after its force_resync: {rec}")


def bring_up_mod(host, client):
    for gc in (host, client):
        gc.spawn()
        gc.connect(timeout=MOD_CONNECT_S)
    steps = PF.start_pvp_campaign_steps(host, client, KEY_MOD, alien_player="host")
    for want in ("started", "named", "resumed"):
        got = next(steps)
        if got != want:
            raise RuntimeError(f"campaign start step {got!r} (want {want!r})")
    from test_pvp_host_aliens_rosigma import settle
    seen, done, secs = settle(host, client)
    MOD_STAGING.update(windows=seen, settled=done, settleS=secs)
    if not done:
        raise RuntimeError(f"no clean globe on both machines {secs} s after the host's RESUME (windows {seen[-8:]})")
    geo.slow_clock(host, client)
    give_mod_force(host, client, MOD_STAGING.setdefault("force", {}))
    return check_sides(host, client, q(host, "get_coop").get("gamemode"))


def check_sides(host, client, gm):
    hs, x = q(host, "coop_sides"), x_base(client)
    bad = [] if gm == 3 else [f"gamemode {gm}"]
    bad += [] if hs.get("oneWorld") and hs.get("playsAliens") else [f"host coop_sides {hs}"]
    bad += [] if q(client, "get_coop").get("campaignReplica") else ["client is not a campaign replica"]
    bad += [] if x and any("SKYRANGER" in (c.get("type") or "") for c in x.get("crafts") or []) else [f"no {BASE} Skyranger"]
    bad += [] if len(PF._soldiers_in(client, BASE)) >= 2 else [f"fewer than 2 soldiers at {BASE}"]
    if bad:
        raise RuntimeError("; ".join(bad))
    return x


def run_boot(tag, names, up, mods=()):
    host = GameClient("host", None, make_user_dir(f"pvp_ha_battle_end_{tag}_host", mods=mods, options=HOST_OPTIONS))
    client = GameClient("client", None, make_user_dir(f"pvp_ha_battle_end_{tag}_client", mods=mods))
    ctx = {"host": host}
    try:
        ctx["x"] = up(host, client)
    except Exception as e:  # noqa: BLE001
        capture(f"boot {tag}", host, client)
        for name in names:
            row = Row(name, ROWS[name])
            row.block(ROWS[name], f"boot: {type(e).__name__}: {str(e)[:300]}")
            row.finish()
        ctx = None
    if ctx is not None:
        for name in names:
            row = Row(name, ROWS[name])
            t_row, err = time.time(), None
            try:
                ROW_FNS[name](row, ctx["host"], client, ctx)
            except Exception as e:  # noqa: BLE001
                err = f"{type(e).__name__}: {str(e)[:400]}"
                capture(name, ctx["host"], client)
            row.ev["wallS"] = round(time.time() - t_row, 1)
            row.finish(err)
        host = ctx["host"]
    for gc in (host, client):
        safe(lambda gc=gc: gc.shutdown(expected_returncodes=SHUT_RC), 0)


ROW_FNS = {"deployment": row_deployment, "landing": row_landing, "page3": row_page3, "ironman_client": row_ironman,
           "after_event": row_after_event}


def main():
    mod_set = bool(os.environ.get("OXC_ROSIGMA_MOD"))
    wanted = sys.argv[1:] or [r for r in ROWS if r not in MOD_ROWS or mod_set]
    t0 = time.time()
    main_rows = [r for r in MAIN_ROWS if r in wanted]
    if main_rows:
        run_boot("main", main_rows, bring_up_main)
    if "ironman_client" in wanted:
        run_boot("iron", list(IRON_ROWS), bring_up_iron)
    if "after_event" in wanted and mod_set:
        from test_separate_campaign_three_month_factions import MOD_40K, MOD_ROSIGMA, require_mods
        require_mods()
        run_boot("mod", list(MOD_ROWS), bring_up_mod, (MOD_40K, MOD_ROSIGMA))
    elif not mod_set:
        print("NOTE after_event: not run - OXC_ROSIGMA_MOD is not set (the row needs the 40K and ROSIGMA mods)", flush=True)
    passed = sum(1 for _, ok in RESULTS if ok)
    print(f"\n==== host plays the aliens: battle end on the host's one world: {passed}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {safe(cpu_load)} ====")
    for n, ok in RESULTS:
        if not ok:
            print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and passed == len(RESULTS) else 2)


if __name__ == "__main__":
    main()
