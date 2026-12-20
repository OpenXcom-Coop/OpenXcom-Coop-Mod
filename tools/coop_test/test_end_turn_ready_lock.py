"""test_end_turn_ready_lock.py: in a parallel-turn co-op battle, a player who has pressed END TURN cannot give orders
until they press END TURN again.

While a machine's own END TURN is pressed (battle_state.coopReadyLock), its bottom bar is drawn gray like the
traditional off-turn bar except the END TURN button, and every order is refused with "Waiting to end turn - press
END TURN again to act" (the co-op banner line; the inventory's own line inside the inventory). Selecting another own
soldier stays allowed, and the partner who has not pressed keeps playing. Pressing END TURN again unlocks at once and
the message goes with the lock. An order given before the press (held while the host is busy) still runs after it.

ONE boot: the seated parallel-turn fixture of test_end_turn_tally.py (STR_SMALL_SCOUT, `set_seed 1`, seat_count=2,
AI-neutral pin). Host leg, then the client leg, then a held order that runs after its player pressed, then the side end. Every cell
prints one PASS/FAIL line with its evidence and runs after an earlier failure; the exit code is 0 only when every cell
passes.

Run:  py -3 tools/coop_test/test_end_turn_ready_lock.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
from session import battle_state, event_state, pin_ai_neutral, assert_hash_clean, FACTION_PLAYER
from test_end_turn_tally import bring_up_lobby, MISSION
from test_turn_baton import drive_full_cycle
from test_input_gating import tile_click
from test_seat_pacing import tab_select, SDLK_HOME
from test_client_shoot import give_both, set_tu_both, TU_MAX
from test_client_items import strip_both
import test_inventory as inv

TEXT = "Waiting to end turn - press END TURN again to act"
PORT = "48169"

ICONS_RECT = (0, 144, 320, 56)
END_TURN_RECT = (240, 144, 32, 16)
# The bar outside the END TURN button: left of it, right of it, and below it.
BAR_RECTS = ((0, 144, 240, 56), (272, 144, 48, 16), (240, 160, 80, 40))

# click_widget indices (the battlescape's visible interactive surfaces in add() order), each verified by its centre.
KNEEL_NTH, KNEEL_CENTRE = 7, (128, 168)
NEXT_SOLDIER_NTH, NEXT_SOLDIER_CENTRE = 10, (192, 152)
RHAND_NTH, RHAND_CENTRE = 25, (296, 172)

KEY_SNAP = 50              # keyBattleActionItem2: the rifle's snap shot row
CURSOR_AIM = 2
CURSOR_TARGETING = (2, 3, 4, 5)
SETTLE_S = 0.3
BANNER_CLEAR_S = 2.0
SLOW_XCOM_DIAL = 200       # the host's walk pace while the client's order is held (vanilla ms per step)
HOLD_RUN = 2               # the host's walk length in tiles: long enough to hold the client's order

RESULTS = []


def cell(name, ok, detail):
    RESULTS.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}: {name}: {detail}", flush=True)


def guarded(name, fn):
    """Run one cell body; an exception fails that cell only."""
    try:
        fn()
    except Exception as e:
        cell(name, False, f"{type(e).__name__}: {e}")


# ----- probes -----

def bs_view(gc):
    bs = battle_state(gc)
    return {k: bs.get(k) for k in ("coopReadyLock", "coopEndTurnArmed", "coopEndTurnPressedShown",
                                   "coopEndTurnButtonCrc", "coopWaitText", "selectedId", "isBusy", "cursorType")}


def blocked(gc):
    return event_state(gc).get("coopLocalExecBlocked")


def unit(gc, uid):
    return next((u for u in battle_state(gc)["units"] if u["id"] == uid), None)


def upos(u):
    return (u["x"], u["y"], u["z"]) if u else None


def pixels(gc, rect):
    r = gc.cmd({"cmd": "screen_pixels", "x": rect[0], "y": rect[1], "w": rect[2], "h": rect[3]})
    assert r.get("ok"), f"screen_pixels {rect} failed on {gc.name}: {r}"
    return r


def outside_ramp(r):
    return sum(1 for p in r["pixels"] if not (0 <= p <= 15))


def bar_mode(gc):
    return pixels(gc, ICONS_RECT).get("mode")


def own_units(gc, seat):
    return [u["id"] for u in battle_state(gc)["units"]
            if u.get("coop") == seat and u.get("faction") == FACTION_PLAYER and not u.get("isOut")]


def click_nth(gc, nth, centre, button="left"):
    r = gc.ok({"cmd": "click_widget", "nth": nth, "button": button})
    assert (r.get("baseX"), r.get("baseY")) == centre, f"click_widget nth={nth} landed off {centre}: {r}"
    time.sleep(SETTLE_S)
    return r


def press_end_turn(gc):
    gc.ok({"cmd": "battle_action", "action": "end_turn_button"})


def wait_lock(gc, want, what):
    gc.wait_for(what, lambda: (battle_state(gc).get("coopReadyLock") is want) or None, timeout=10)


def wait_idle(host, client):
    session.wait_host_idle(host, client, timeout=30)


def cancel_targeting(gc):
    if battle_state(gc).get("cursorType") in CURSOR_TARGETING:
        click_nth(gc, RHAND_NTH, RHAND_CENTRE)


def turn_tile(gc, u):
    """A tile two steps away in a direction other than the unit's facing (opposite first)."""
    d0 = u["direction"]
    for k in (4, 2, 6):
        d = (d0 + k) % 8
        t = (u["x"] + 2 * session.DIR_DX[d], u["y"] + 2 * session.DIR_DY[d], u["z"])
        if gc.cmd({"cmd": "tile_info", "x": t[0], "y": t[1], "z": t[2]}).get("ok"):
            return t
    return None


def stage_step(host, client, uid, tag):
    """`uid` on open ground with a free straight step ahead. Returns (unit, the step's tile)."""
    u, tile, run_dir = session.stage_open_ground_actor(host, client, [uid], tag, run_length=1)
    wait_idle(host, client)
    return unit(host, uid), (tile[0] + session.DIR_DX[run_dir], tile[1] + session.DIR_DY[run_dir], tile[2])


# ----- the cells, parameterised by the acting machine -----

def cell_gray(prefix, me, other):
    """`me` is readied: its bar (outside END TURN) is on the gray ramp, the button keeps its colours."""
    bars = [pixels(me, r) for r in BAR_RECTS]
    btn = pixels(me, END_TURN_RECT)
    o = pixels(other, ICONS_RECT)
    v = bs_view(me)
    ev = {"barOutside": [outside_ramp(r) for r in bars], "barMode": [r.get("mode") for r in bars],
          "buttonOutside": outside_ramp(btn), "pressedShown": v["coopEndTurnPressedShown"],
          "otherMode": o.get("mode"), "otherOutside": outside_ramp(o)}
    ok = (all(n == 0 for n in ev["barOutside"]) and all(m == "lut" for m in ev["barMode"])
          and ev["buttonOutside"] > 0 and ev["pressedShown"] is True
          and ev["otherMode"] == "off" and ev["otherOutside"] > 0)
    cell(f"{prefix}gray", ok, ev)


def cell_walk_refused(prefix, me, host, client, uid, tile, client_side):
    u0 = unit(me, uid)
    b0 = blocked(me)
    e0 = event_state(me)
    # One click, the same order walk-works gives: a second click on the host stops a walk that has started.
    tile_click(me, *tile)
    time.sleep(SETTLE_S)
    wait_idle(host, client)
    e1 = event_state(me)
    v = bs_view(me)
    ev = {"tile": tile, "pos": (upos(u0), upos(unit(host, uid)), upos(unit(client, uid))),
          "banner": v["coopWaitText"], "blocked": (b0, e1.get("coopLocalExecBlocked")),
          "walkArm": (e0.get("coopWalkArmEntered"), e1.get("coopWalkArmEntered"))}
    ok = (upos(unit(host, uid)) == upos(u0) and upos(unit(client, uid)) == upos(u0)
          and v["coopWaitText"] == TEXT and (e1.get("coopLocalExecBlocked") or 0) > (b0 or 0))
    if client_side:
        ev["walkIntents"] = ((e0.get("coopIntentsSent") or {}).get("walk"), (e1.get("coopIntentsSent") or {}).get("walk"))
        ev["walkIntentsFromClick"] = (e0.get("coopWalkIntentsSent"), e1.get("coopWalkIntentsSent"))
        ok = ok and ev["walkIntents"][0] == ev["walkIntents"][1] and ev["walkIntentsFromClick"][0] == ev["walkIntentsFromClick"][1]
    cell(f"{prefix}walk-refused", ok, ev)


def cell_turn_refused(prefix, me, host, client, uid):
    u0 = unit(me, uid)
    t = turn_tile(me, u0)
    assert t is not None, f"no tile on the map two steps from {upos(u0)} off facing {u0['direction']}"
    b0 = blocked(me)
    tile_click(me, *t, button="right")
    time.sleep(SETTLE_S)
    wait_idle(host, client)
    v = bs_view(me)
    dirs = (u0["direction"], unit(host, uid)["direction"], unit(client, uid)["direction"])
    ev = {"tile": t, "dir": dirs, "banner": v["coopWaitText"], "blocked": (b0, blocked(me))}
    cell(f"{prefix}turn-refused", dirs[0] == dirs[1] == dirs[2] and v["coopWaitText"] == TEXT
         and (blocked(me) or 0) > (b0 or 0), ev)


def cell_kneel_refused(prefix, me, host, client, uid):
    k0 = (unit(host, uid)["kneeled"], unit(client, uid)["kneeled"])
    b0 = blocked(me)
    click_nth(me, KNEEL_NTH, KNEEL_CENTRE)
    wait_idle(host, client)
    k1 = (unit(host, uid)["kneeled"], unit(client, uid)["kneeled"])
    v = bs_view(me)
    ev = {"kneeled": (k0, k1), "banner": v["coopWaitText"], "blocked": (b0, blocked(me))}
    cell(f"{prefix}kneel-refused", k1 == (False, False) and k0 == k1 and v["coopWaitText"] == TEXT
         and (blocked(me) or 0) > (b0 or 0), ev)


def cell_fire_refused(prefix, me, host, client, uid, target):
    rifle, clip = give_both(host, client, uid, "STR_RIFLE", "STR_RIFLE_CLIP")
    tu = set_tu_both(host, client, uid, TU_MAX)
    q0 = {i["id"]: i.get("qty") for i in me.cmd({"cmd": "battle_items"})["items"] if i["id"] == clip}
    seq0 = event_state(host).get("lastSeqEmitted")
    b0 = blocked(me)
    ev = {"rifle": rifle, "clip": clip, "tu": tu, "target": target}
    cancel_targeting(me)
    click_nth(me, RHAND_NTH, RHAND_CENTRE)
    me.wait_for(f"{me.name} action menu", lambda: session.top_state(me) == "ActionMenuState" or None, timeout=5)
    me.ok({"cmd": "inject_input", "kind": "key", "key": KEY_SNAP})
    me.wait_for(f"{me.name} back on the battlescape", lambda: session.top_state(me) == "BattlescapeState" or None,
                timeout=5)
    ev["cursor"] = battle_state(me).get("cursorType")
    me.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_HOME})
    time.sleep(0.15)
    pr = me.cmd({"cmd": "map_tile_click", "x": target[0], "y": target[1], "z": target[2]})
    ev["click"] = {k: pr.get(k) for k in ("verified", "clicked")}
    time.sleep(SETTLE_S)
    wait_idle(host, client)
    v = bs_view(me)
    q1 = {i["id"]: i.get("qty") for i in me.cmd({"cmd": "battle_items"})["items"] if i["id"] == clip}
    ev.update({"qty": (q0, q1), "tuAfter": (unit(host, uid)["tu"], unit(client, uid)["tu"]),
               "seq": (seq0, event_state(host).get("lastSeqEmitted")), "banner": v["coopWaitText"],
               "blocked": (b0, blocked(me))})
    cancel_targeting(me)
    ok = (ev["cursor"] == CURSOR_AIM and pr.get("verified") and pr.get("clicked") and q0 == q1
          and ev["tuAfter"] == (tu, tu) and ev["seq"][0] == ev["seq"][1] and v["coopWaitText"] == TEXT
          and (blocked(me) or 0) > (b0 or 0))
    cell(f"{prefix}fire-refused", ok, ev)


def cell_lock_off(prefix, me, host, client, uid, tile, base_crc):
    """A refused walk puts the message up, then the second press unlocks and the message goes within 2 s."""
    assert tab_select(me, uid), f"TAB never selected {uid} on {me.name}"
    tile_click(me, *tile)
    time.sleep(SETTLE_S)
    wait_idle(host, client)
    banner0 = bs_view(me)["coopWaitText"]
    press_end_turn(me)
    wait_lock(me, False, f"{me.name} unlocked after the second press")
    t0 = time.time()
    cleared = False
    while time.time() - t0 < BANNER_CLEAR_S:
        if bs_view(me)["coopWaitText"] == "":
            cleared = True
            break
        time.sleep(0.05)
    cleared_s = round(time.time() - t0, 2)
    time.sleep(SETTLE_S)
    v = bs_view(me)
    r = pixels(me, ICONS_RECT)
    ev = {"lock": v["coopReadyLock"], "mode": r.get("mode"), "outside": outside_ramp(r),
          "pressedShown": v["coopEndTurnPressedShown"], "crc": (base_crc, v["coopEndTurnButtonCrc"]),
          "bannerBefore": banner0, "bannerAfter": v["coopWaitText"], "clearedS": cleared_s}
    cell(f"{prefix}lock-off", v["coopReadyLock"] is False and r.get("mode") == "off" and outside_ramp(r) > 0
         and v["coopEndTurnPressedShown"] is False and v["coopEndTurnButtonCrc"] == base_crc
         and banner0 == TEXT and cleared and v["coopWaitText"] == "", ev)


def cell_walk_works(prefix, me, host, client, uid, tile):
    tile_click(me, *tile)
    try:
        host.wait_for(f"{prefix}walk reaches {tile} on both",
                      lambda: (upos(unit(host, uid)) == tuple(tile) and upos(unit(client, uid)) == tuple(tile)) or None,
                      timeout=15)
    except Exception:
        pass
    wait_idle(host, client)
    ev = {"tile": tile, "pos": (upos(unit(host, uid)), upos(unit(client, uid))), "banner": bs_view(me)["coopWaitText"]}
    cell(f"{prefix}walk-works", ev["pos"] == (tuple(tile), tuple(tile)), ev)


def leg(prefix, me, other, host, client, uid, base_crc, inventory=None, between=None):
    """Cells 2 to 7, the optional inventory / selection / partner cells, then 11 and 12 for machine `me`.
    The soldier is staged on open ground with a free straight step (its walk and shot tile)."""
    _, walk_tile = stage_step(host, client, uid, f"ready_lock_{me.name}")
    assert tab_select(me, uid), f"TAB never selected {uid} on {me.name}"

    def lock_on():
        press_end_turn(me)
        wait_lock(me, True, f"{me.name} locked after its press")
        time.sleep(SETTLE_S)
        ev = {me.name: bs_view(me)["coopReadyLock"], other.name: bs_view(other)["coopReadyLock"]}
        cell(f"{prefix}lock-on", ev[me.name] is True and ev[other.name] is False, ev)
    guarded(f"{prefix}lock-on", lock_on)
    guarded(f"{prefix}gray", lambda: cell_gray(prefix, me, other))
    guarded(f"{prefix}walk-refused", lambda: cell_walk_refused(prefix, me, host, client, uid, walk_tile,
                                                                 me is client))
    guarded(f"{prefix}turn-refused", lambda: cell_turn_refused(prefix, me, host, client, uid))
    guarded(f"{prefix}kneel-refused", lambda: cell_kneel_refused(prefix, me, host, client, uid))
    guarded(f"{prefix}fire-refused", lambda: cell_fire_refused(prefix, me, host, client, uid, walk_tile))
    if between:
        between()
    guarded(f"{prefix}lock-off", lambda: cell_lock_off(prefix, me, host, client, uid, walk_tile, base_crc))
    assert tab_select(me, uid), f"TAB never selected {uid} on {me.name}"
    guarded(f"{prefix}walk-works", lambda: cell_walk_works(prefix, me, host, client, uid, walk_tile))


# ----- host-only cells -----

def cell_inventory_look(host, client, uid):
    ev = {"strip": strip_both(host, client, uid)}
    g = inv.give(host, client, uid, inv.GRENADE, inv.BELT, 1, 0)
    wait_idle(host, client)
    b0 = blocked(host)
    ro = host.cmd({"cmd": "battle_open_inventory", "unit": uid})
    hv = inv.inv_view(host)
    ev["open"] = {"resp": {k: ro.get(k) for k in ("ok", "opened", "error")}, "top": hv.get("top"),
                  "unitId": hv.get("unitId")}
    opened = bool(ro.get("opened")) and hv.get("top") is True and hv.get("unitId") == uid
    picked = returned = False
    if opened:
        picked = inv.pick(host, ev, "pick", inv.BELT, 1, 0, g)
        if picked:
            gc0 = inv.guard_counts(inv.probes(host))
            ev["drop"] = inv.click(host, slot=inv.LH, x=0, y=0)
            inv.wait_until(lambda: inv.guard_counts(inv.probes(host)) != gc0, 2.0)
            eh = event_state(host)
            ev["afterDrop"] = {"cursor": inv.selected(host), "invLastWarning": eh.get("invLastWarning"),
                               "blocked": (b0, eh.get("coopLocalExecBlocked"))}
            returned = inv.right_click_return(host, ev, "rightClick", inv.BELT, 1, 0)
        rc = host.cmd({"cmd": "battle_close_inventory"})
        gone, _ = inv.wait_until(lambda: "InventoryState" not in inv.stack(host), 2.0)
        ev["close"] = {"ok": rc.get("ok"), "closed": bool(gone)}
    wait_idle(host, client)
    items = {i["id"]: i for i in host.cmd({"cmd": "battle_items"})["items"]}
    gi = items.get(g) or {}
    ev["grenade"] = {k: gi.get(k) for k in ("owner", "slot", "slotX", "slotY")}
    ad = ev.get("afterDrop") or {}
    ok = (opened and picked and returned and ad.get("cursor") == g and ad.get("invLastWarning") == TEXT
          and (ad["blocked"][1] or 0) > (ad["blocked"][0] or 0)
          and ev["grenade"] == {"owner": uid, "slot": inv.BELT, "slotX": 1, "slotY": 0}
          and (ev.get("close") or {}).get("closed"))
    cell("inventory-look", ok, ev)


def cell_select_allowed(host):
    s0 = battle_state(host).get("selectedId")
    click_nth(host, NEXT_SOLDIER_NTH, NEXT_SOLDIER_CENTRE)
    s1 = battle_state(host).get("selectedId")
    cell("select-allowed", s1 is not None and s1 != s0, {"selected": (s0, s1), "lock": bs_view(host)["coopReadyLock"]})


def cell_partner_free(host, client, cuid):
    u, t = stage_step(host, client, cuid, "ready_lock_partner")
    assert tab_select(client, cuid), f"TAB never selected {cuid} on the client"
    tile_click(client, *t)
    try:
        host.wait_for("the client's walk reaches its tile on both",
                      lambda: (upos(unit(host, cuid)) == t and upos(unit(client, cuid)) == t) or None, timeout=15)
    except Exception:
        pass
    wait_idle(host, client)
    ev = {"from": upos(u), "to": t, "pos": (upos(unit(host, cuid)), upos(unit(client, cuid))),
          "clientLock": bs_view(client)["coopReadyLock"], "hostLock": bs_view(host)["coopReadyLock"]}
    cell("partner-free", ev["pos"] == (t, t) and ev["clientLock"] is False, ev)


def cell_held_order_runs(host, client, huid, cuid):
    """The host walks slowly; the client's turn order meanwhile is answered busy and held; the client then
    presses END TURN; when the walk ends the held order applies on both while the client is still locked.
    The client then presses again so the side end below starts from nobody pressed."""
    ev = {}
    _, cturn = stage_step(host, client, cuid, "ready_lock_held_c")
    _, tile, run_dir = session.stage_open_ground_actor(host, client, [huid], "ready_lock_held_h", run_length=HOLD_RUN)
    wait_idle(host, client)
    dest = (tile[0] + HOLD_RUN * session.DIR_DX[run_dir], tile[1] + HOLD_RUN * session.DIR_DY[run_dir], tile[2])
    cu = unit(client, cuid)
    t = turn_tile(client, cu)
    assert t is not None, f"no tile on the map two steps from {upos(cu)} off facing {cu['direction']}"
    d0 = cu["direction"]
    ev["dir0"], ev["turnTile"], ev["hostWalk"] = d0, t, (tuple(tile), dest)
    speed0 = {e["seat"]: e["xcom"] for e in event_state(host)["speed"]["seats"]}.get(0)
    ev["hostDial"] = speed0
    assert tab_select(host, huid), f"TAB never selected {huid} on the host"
    assert tab_select(client, cuid), f"TAB never selected {cuid} on the client"
    host.ok({"cmd": "set_option", "name": "battleXcomSpeed", "value": SLOW_XCOM_DIAL})
    try:
        tile_click(host, *dest)
        host.wait_for("the host's walk is running", lambda: battle_state(host).get("isBusy") or None, timeout=5)
        tile_click(client, *t, button="right")
        client.wait_for("the client's order is held",
                        lambda: battle_state(client).get("coopPendingIntent") or None, timeout=5)
        ev["held"] = {"pending": battle_state(client).get("coopPendingIntent"),
                      "lastDeny": event_state(client).get("lastDeny"), "hostBusy": battle_state(host).get("isBusy")}
        press_end_turn(client)
        wait_lock(client, True, "client locked after its press")
        ev["lockedWhileHeld"] = {"hostBusy": battle_state(host).get("isBusy"),
                                 "pending": battle_state(client).get("coopPendingIntent") is not None}
        applied = {}

        def turned():
            dh, dc = unit(host, cuid)["direction"], unit(client, cuid)["direction"]
            if dh != d0 and dh == dc:
                applied["dir"] = (dh, dc)
                applied["lock"] = battle_state(client).get("coopReadyLock")
                return True
            return None
        try:
            host.wait_for("the held order applies on both", turned, timeout=20, interval=0.05)
        except Exception as e:
            ev["waitErr"] = f"{type(e).__name__}: {str(e)[:200]}"
        ev["applied"] = applied
    finally:
        host.ok({"cmd": "set_option", "name": "battleXcomSpeed", "value": speed0})
    wait_idle(host, client)
    es = event_state(client)
    ev["after"] = {"pending": battle_state(client).get("coopPendingIntent"), "inFlight": es.get("inFlight"),
                   "lastDeny": es.get("lastDeny"), "hostPos": upos(unit(host, huid)), "lock": bs_view(client)["coopReadyLock"]}
    ok = ((ev["held"].get("lastDeny") or {}).get("reason") == "busy" and ev["held"]["pending"]
          and ev["lockedWhileHeld"]["pending"] and applied.get("lock") is True
          and ev["after"]["pending"] is None and ev["after"]["inFlight"] is None
          and (ev["after"]["lastDeny"] or {}).get("reason") == "busy")
    cell("held-order-runs", ok, ev)
    press_end_turn(client)
    wait_lock(client, False, "client unlocked after its second press")


def cell_side_end(host, client, cuid):
    """The client presses and gives a refused order (the message is up), then the host's press ends the side."""
    turn0 = battle_state(host).get("turn")
    press_end_turn(client)
    wait_lock(client, True, "client locked before the side end")
    assert tab_select(client, cuid), f"TAB never selected {cuid} on the client"
    cu = unit(client, cuid)
    t = turn_tile(client, cu)
    tile_click(client, *t, button="right")
    time.sleep(SETTLE_S)
    banner_before = bs_view(client)["coopWaitText"]
    press_end_turn(host)
    drive_full_cycle(host, client, turn0, timeout=60)
    time.sleep(SETTLE_S)
    ev = {}
    ok = True
    for gc in (host, client):
        v = bs_view(gc)
        r = pixels(gc, ICONS_RECT)
        ev[gc.name] = {"turn": battle_state(gc).get("turn"), "lock": v["coopReadyLock"], "mode": r.get("mode"),
                       "outside": outside_ramp(r), "pressedShown": v["coopEndTurnPressedShown"],
                       "banner": v["coopWaitText"]}
        ok = ok and v["coopReadyLock"] is False and r.get("mode") == "off" and outside_ramp(r) > 0 \
            and v["coopEndTurnPressedShown"] is False and v["coopWaitText"] != TEXT
    ev["clientBannerBefore"] = banner_before
    cell("side-end", ok and banner_before == TEXT, ev)


def run():
    host = GameClient("host", 49592, make_user_dir("test_end_turn_ready_lock_host"))
    client = GameClient("client", 49593, make_user_dir("test_end_turn_ready_lock_client"))
    seated = {}
    try:
        bring_up_lobby(host, client, PORT)
        session.drive_to_battlescape(host, client, seated, mission=MISSION, seat_count=2,
                                     pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": 1}))
        pinned = pin_ai_neutral(host, client, tag="end_turn_ready_lock")
        assert pinned, "pin_ai_neutral pinned no unit"
        hids, cids = own_units(host, 0), own_units(host, 1)
        assert len(hids) >= 2 and cids, f"host units {hids}, client units {cids}"
        huid, cuid = hids[0], cids[0]

        # 1. Nobody pressed.
        base = {}
        ok = True
        ev = {}
        for gc in (host, client):
            v = bs_view(gc)
            r = pixels(gc, ICONS_RECT)
            base[gc.name] = v["coopEndTurnButtonCrc"]
            ev[gc.name] = {"lock": v["coopReadyLock"], "mode": r.get("mode"), "outside": outside_ramp(r)}
            ok = ok and v["coopReadyLock"] is False and r.get("mode") == "off" and outside_ramp(r) > 0
        cell("start", ok, ev)

        def host_extra():
            guarded("inventory-look", lambda: cell_inventory_look(host, client, huid))
            guarded("select-allowed", lambda: cell_select_allowed(host))
            guarded("partner-free", lambda: cell_partner_free(host, client, cuid))

        leg("", host, client, host, client, huid, base["host"], between=host_extra)
        leg("client-", client, host, host, client, cuid, base["client"])
        guarded("held-order-runs", lambda: cell_held_order_runs(host, client, huid, cuid))
        guarded("side-end", lambda: cell_side_end(host, client, cuid))

        try:
            hh, _ = assert_hash_clean(host, client, full=True, what="end of test_end_turn_ready_lock")
            cell("hash", True, f"{len(hh)} buckets equal")
        except AssertionError as e:
            cell("hash", False, e)
    finally:
        host.shutdown()
        client.shutdown()


def main():
    t0 = time.time()
    try:
        run()
    except (AssertionError, TimeoutError) as e:
        print(f"FAIL: fixture: {type(e).__name__}: {e}")
        RESULTS.append(("fixture", False))
    failed = [n for n, ok in RESULTS if not ok]
    print(f"test_end_turn_ready_lock: {len(RESULTS) - len(failed)}/{len(RESULTS)} cells pass "
          f"({time.time() - t0:.1f} s)")
    if failed:
        print(f"test_end_turn_ready_lock: FAIL ({', '.join(failed)})")
        sys.exit(2)
    print("test_end_turn_ready_lock: PASS")


if __name__ == "__main__":
    main()
