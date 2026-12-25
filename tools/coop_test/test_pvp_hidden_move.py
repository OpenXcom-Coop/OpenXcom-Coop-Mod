"""PvP off the player's turn, gm2 (the client plays the aliens, seat 1; the host the seven X-COM soldiers, seat 0): the
player keeps the map while the other side plays. No HIDDEN MOVEMENT screen covers it, the map scrolls and changes its
level, the bottom bar is gray, and the END TURN text's line names the side that plays. The camera jumps to an opponent
unit its side sees and does not move for one its side does not see.

Probe polarity: battle_state.hiddenMovementShown TRUE = the map is drawn; FALSE = the HIDDEN MOVEMENT screen is shown.
The sampler: from right after the press, every POLL_S s, the watching machine's hiddenMovementShown, until
the order's host context has closed (host free) AND the watching client applied that context's bt_action_end (or, for
the host, the chain is idle), then TAIL_S s more. A window that never closes (bounded) fails the row's sample cells.
Camera cells read event_state.camera after the order: offset x / y and viewLevel. Before the order the watcher's camera
is staged on UPPER_LEVEL, so a camera write for the order's unit (level 0) shows even without a scroll.

Boot (key 48956, dirs pvp_hidden_move_host / _client): BER.boot_pvp (STR_SMALL_SCOUT, map seed 1, gamemode 2), every
live unit's reactions 0, RM.TILES (SEEN_WALK_DEST, UNSEEN_WALK_DEST, ALIEN_WALK_DEST, UNSEEN_TILE checked open ground),
the host's END TURN -> side 1 turn 1, the client's END TURN -> side 0 turn 2. Host orders are REAL-UI orders
(tab_select, the walk click; the snap through the right-hand box, key, HOME, set_seed, one map_tile_click); the
client's order is an intent (session.send_walk).
  alien_offturn_screen  the alien player during X-COM's turn (side 0 turn 2, the client idle).
      alien_offturn_screen-screen (the client's hiddenMovementShown True), alien_offturn_screen-label (the client's
      line TEXT_XCOM in red, the host's line empty), alien_offturn_screen-gray (coopOffBatonGray
      client True, host False).
  alien_looks_around  it moves its own view meanwhile, by real input on the client.
      alien_looks_around-level (the level-up button 0 -> 1, the level-down button back), alien_looks_around-scroll (the
      right arrow key held moves the offset's x, let go it stops), alien_looks_around-inert (a left click on its own
      alien, the minimap button and the END TURN button open nothing, order nothing and press nothing).
  seen_walk  it sees an X-COM soldier its side sees walk: the client's camera at FAR, the host's real-UI walk of 9 to
      SEEN_WALK_DEST (two tiles, in A's sight). seen_walk-shown (every client sample True), seen_walk-follow (a client
      camera.moves record {walker_centre, unit 9}; the offset moved; viewLevel 0).
  unseen_walk  it does not see an unseen X-COM soldier walk: the host's real-UI walk of 13 to UNSEEN_WALK_DEST.
      unseen_walk-shown (every client sample True), unseen_walk-still (the client's offset and viewLevel as staged).
  unseen_shot  an X-COM shot no alien sees does not move its view: 13's rifle + TU (give_both); the distance
      precondition (every tile of the segment 13 -> UNSEEN_TILE farther than the max view distance from every live
      hostile unit, else the row fails "staging"); host set_seed SHOT_SEED; the host's real-UI SNAP of 13 at
      UNSEEN_TILE. unseen_shot-shot (one new host context {host, shoot, 13}), unseen_shot-shown, unseen_shot-still.
  xcom_sees_alien_walk  the X-COM host during the aliens' turn: the host's END TURN -> side 1 turn 2; A in the host's
      spotted (else "staging"); the host's camera at FAR; the client's send_walk(A, ALIEN_WALK_DEST).
      xcom_sees_alien_walk-label (the host's line TEXT_ALIEN in red, the client's empty), xcom_sees_alien_walk-gray (host
      True, client False), xcom_sees_alien_walk-shown (every host sample True), xcom_sees_alien_walk-follow (the host's
      offset moved; viewLevel 0). xcom_sees_alien_walk is the last row.
Common cell (<row>-common): every hash bucket EQUAL, desyncSeen false on both, no new file in this harness slot's crash
folder.
Without the fix, every -screen, -label, -gray, -level, -scroll and -shown cell FAILs. One EVIDENCE line per row, one
PASS/FAIL line per cell, then the row verdict; every row runs after a failure. A boot step past its bound prints ONE
CAPTURE line and fails every row "boot"; a staging step past its bound fails the rows that need it "staging".
Test-command pairs go to the client first; ids come from test-command replies. ONE run is the result, no skip path;
exit 0 only when every cell passes, else 2.

Run:  python tools/coop_test/test_pvp_hidden_move.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import test_battle_end_rules as BER  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_pvp_react_mc as RM  # noqa: E402
import test_pvp_camera as CAM  # noqa: E402
import test_host_combat as HC  # noqa: E402
from test_turn_baton import click_nth  # noqa: E402
from test_seat_pacing import tab_select, real_click_walk  # noqa: E402
from test_client_shoot import new_contexts, set_tu_both  # noqa: E402
from test_host_combat import evs_since  # noqa: E402

KEY = "48956"
A_ID = RM.A_ID                    # 1000000: the only alien (STR_SECTOID_SOLDIER), the client's seat 1
S9, U13 = 9, 13
RED = 32                          # the palette index of the red END TURN line
# 9 (18,6,0) two tiles SW, inside A's view sector (a one-tile walk leaves no window)
SEEN_WALK_DEST = (16, 8, 0)
UNSEEN_WALK_DEST = (31, 33, 0)    # 13 (33,33,0) two tiles W, out of A's sight
ALIEN_WALK_DEST = (15, 4, 0)      # A (15,2,0) two tiles S, inside 8's view sector
UNSEEN_TILE = CAM.UNSEEN_TILE     # (33,30,0): 13 and the tile out of A's sight
SHOT_SEED = 1
FAR = CAM.FAR                     # (36,36,0): camera staging far from every order's unit but 13
A_TILE = CAM.A_TILE               # (15,2,0): camera staging far from 13
UPPER_LEVEL = 1                   # the staged view level: every order's unit stands on level 0
POLL_S, TAIL_S = 0.1, 2.0
STEP_S = 30
INPUT_S, QUIET_S = 3, 1.0         # an input's bound; how long nothing may answer an inert one
FACTION_PLAYER, FACTION_HOSTILE = 0, 1
TEXT_XCOM, TEXT_ALIEN = "X-COM movement", "Alien movement"   # STR_COOP_XCOM_MOVEMENT / STR_COOP_ALIEN_MOVEMENT, en-US
KEY_RIGHT = 275                   # keyBattleRight in options.cfg
# click_widget nth of the level buttons, the minimap button and END TURN, with their centres on the 320x200 base screen
MAP_UP, MAP_DOWN, MINIMAP, END_TURN = (4, (96, 152)), (5, (96, 168)), (6, (128, 152)), (14, (256, 152))
ROWS = (("alien_offturn_screen", ("alien_offturn_screen-screen", "alien_offturn_screen-label",
                                  "alien_offturn_screen-gray", "alien_offturn_screen-common")),
        ("alien_looks_around", ("alien_looks_around-level", "alien_looks_around-scroll", "alien_looks_around-inert",
                                "alien_looks_around-common")),
        ("seen_walk", ("seen_walk-shown", "seen_walk-follow", "seen_walk-common")),
        ("unseen_walk", ("unseen_walk-shown", "unseen_walk-still", "unseen_walk-common")),
        ("unseen_shot", ("unseen_shot-shot", "unseen_shot-shown", "unseen_shot-still", "unseen_shot-common")),
        ("xcom_sees_alien_walk", ("xcom_sees_alien_walk-label", "xcom_sees_alien_walk-gray",
                                  "xcom_sees_alien_walk-shown", "xcom_sees_alien_walk-follow",
                                  "xcom_sees_alien_walk-common")))

units, pos, es, ctxs, cv = G3F.units, G3F.pos, RM.es, RM.ctxs, RM.cv


# ===================== shared helpers (test_pvp_hidden_move_gm3 imports them) =====================


def sample_order(watch, host, ctx0, seq0, origin, kind, actor):
    """Poll `watch`'s hiddenMovementShown every POLL_S s from now (right after the press) until the host
    context {origin, kind, actor} closed with the host free AND, for a client watcher, the client applied that context's
    bt_action_end; then TAIL_S s more. Returns {samples [(t, hm, sel)], tEnd, endSeq, ghostAtEnd, ctx}; tEnd None = the
    window never closed within STEP_S."""
    t0, samples = time.time(), []
    t_end = end_seq = ctx = gq = None
    while True:
        a = time.time()
        b, e = battle_state(watch), event_state(watch)
        t = round(a - t0, 2)
        samples.append((t, b.get("hiddenMovementShown"), b.get("selectedId")))
        if t_end is None:
            he = e if watch is host else event_state(host)
            hit = [c for c in new_contexts(ctx0, he.get("closedContexts"))
                   if (c.get("origin"), c.get("kind"), c.get("actorId")) == (origin, kind, actor)]
            if hit and he.get("busyOwnerSeat") == -1:
                ctx = cv(hit[0])
                if watch is host:
                    t_end = t
                else:
                    if end_seq is None:
                        end_seq = next((x["seq"] for x in evs_since(host, seq0)
                                        if x["kind"] == "bt_action_end" and x["actionId"] == ctx["actionId"]), None)
                    if end_seq is not None and (e.get("lastSeqApplied") or 0) >= end_seq:
                        t_end, gq = t, e.get("ghostQueueDepth")
        elif t >= t_end + TAIL_S:
            break
        if t > STEP_S:
            break
        time.sleep(max(0.0, POLL_S - (time.time() - a)))
    return {"samples": samples, "tEnd": t_end, "endSeq": end_seq, "ghostAtEnd": gq, "ctx": ctx}


def fmt(res):
    return " ".join(f"{t:.2f}{'T' if v is True else 'F' if v is False else '?'}" for t, v, _s in res["samples"]) or "none"


def shown_cell(res, who):
    if res["tEnd"] is None:
        return (False, f"the order's window never closed within {STEP_S} s (context {res['ctx']}, end seq "
                       f"{res['endSeq']})")
    return (all(v is True for _t, v, _s in res["samples"]),
            f"{who} hiddenMovementShown from the press to {TAIL_S} s after the order: {fmt(res)} (want every one True)")


def res_ev(res):
    return {"ctx": res["ctx"], "tEnd": res["tEnd"], "endSeq": res["endSeq"], "ghostAtEnd": res["ghostAtEnd"],
            "n": len(res["samples"]), "sel": sorted({str(s) for _t, _v, s in res["samples"]}),
            "samples": fmt(res)}


def idle(host, client, ev):
    try:
        session.wait_host_idle(host, client, timeout=STEP_S)
    except Exception as e:
        ev["idleError"] = str(e)[:200]


def turn_cells(row, watcher, player, label, ev):
    """The off-turn screen of `watcher` while `player`'s side plays: {<row>-label, <row>-gray} and the watcher's map."""
    w, p = battle_state(watcher), battle_state(player)
    keys = ("side", "turn", "selectedId", "cursorType", "cursorVisible", "hiddenMovementShown", "coopEndTurnText",
            "coopEndTurnTextColor", "coopEndTurnNotReady", "coopOffBatonGray")
    ev[watcher.name], ev[player.name] = {k: w.get(k) for k in keys}, {k: p.get(k) for k in keys}
    ev["tops"] = {gc.name: G3F.top(gc) for gc in (watcher, player)}
    text, other = w.get("coopEndTurnText"), p.get("coopEndTurnText")
    grays = (w.get("coopOffBatonGray"), p.get("coopOffBatonGray"))
    return {f"{row}-label": (text == label and w.get("coopEndTurnTextColor") == RED and other == "",
                             f"{watcher.name} line {text!r} (want {label!r}), its colour "
                             f"{w.get('coopEndTurnTextColor')} (want {RED}, red); {player.name} line {other!r} (want '')"),
            f"{row}-gray": (grays == (True, False),
                            f"coopOffBatonGray {watcher.name} {grays[0]} (want True), {player.name} {grays[1]} "
                            f"(want False)")}


def map_cell(gc):
    hm = battle_state(gc).get("hiddenMovementShown")
    return hm is True, f"{gc.name} hiddenMovementShown {hm} (want True: the map is drawn)"


def cam(gc):
    """(offset x, offset y, viewLevel) of this machine's camera now."""
    c = HC.camera_of(gc)
    return HC.cam_offset(c)[:2] + (c.get("viewLevel"),)


def stage_view(gc, tile, ev):
    """This machine's camera centred on `tile`'s column at UPPER_LEVEL."""
    HC.stage_camera(gc, (tile[0], tile[1], UPPER_LEVEL))
    ev["staged"] = cam(gc)


def still_cell(gc, ev):
    ev["camAfter"] = cam(gc)
    ev["suppressed"] = HC.camera_of(gc).get("suppressed")
    return ev["camAfter"] == ev["staged"], f"{gc.name} camera (x, y, level) {ev['camAfter']} after the order (want the " \
                                           f"staged {ev['staged']})"


def follow_cell(gc, ev, uid, seq0=None):
    """The camera left its staged place for the walker on level 0; with `seq0` (a client) one walker_centre record of
    `uid` after that seq too."""
    ev["camAfter"] = cam(gc)
    ok = ev["camAfter"][:2] != ev["staged"][:2] and ev["camAfter"][2] == 0
    txt = f"{gc.name} camera (x, y, level) {ev['staged']} -> {ev['camAfter']} (want x / y moved, level 0)"
    if seq0 is not None:
        ev["moves"] = [(m.get("seq"), m.get("reason"), m.get("unit")) for m in HC.cam_moves(HC.camera_of(gc), seq0)]
        ok = ok and any(m[1:] == ("walker_centre", uid) for m in ev["moves"])
        txt += f"; camera.moves {ev['moves']} (want a walker_centre of {uid})"
    return ok, txt


def press(gc, button):
    r = click_nth(gc, button[0])
    assert (r.get("baseX"), r.get("baseY")) == button[1], f"{gc.name} widget {button[0]} at {r} (want {button[1]})"


def look_cells(row, gc, mine):
    """The off-turn player on `gc` moves its view by real input and gives no order. `mine` = one of its own units."""
    ev, cells = {}, {}
    HC.stage_camera(gc, pos(gc, mine))
    levels = [cam(gc)[2]]
    for button, want in ((MAP_UP, levels[0] + 1), (MAP_DOWN, levels[0])):
        press(gc, button)
        RM.wait_until(lambda w=want: cam(gc)[2] == w, INPUT_S, 0.05)
        levels.append(cam(gc)[2])
    ev["levels"] = levels
    cells[f"{row}-level"] = (levels == [0, 1, 0], f"{gc.name} viewLevel at the start, after the level-up button, after "
                                                  f"the level-down button {levels} (want [0, 1, 0])")
    x0 = cam(gc)[0]
    gc.ok({"cmd": "inject_input", "kind": "keydown", "key": KEY_RIGHT})
    moved, _s = RM.wait_until(lambda: abs(cam(gc)[0] - x0) >= 20, INPUT_S, 0.05)
    gc.ok({"cmd": "inject_input", "kind": "keyup", "key": KEY_RIGHT})
    time.sleep(0.5)
    a = cam(gc)
    time.sleep(0.5)
    b = cam(gc)
    ev["scroll"] = [x0, a[0], b[0]]
    cells[f"{row}-scroll"] = (bool(moved) and a == b, f"{gc.name} offset x {x0} -> {a[0]} with the right arrow key held "
                                                      f"(want >= 20 pixels), {b[0]} 0.5 s later (want {a[0]})")
    HC.stage_camera(gc, pos(gc, mine))

    def seen():
        b, e = battle_state(gc), event_state(gc)
        u = units(gc)[mine]
        return {"top": G3F.top(gc), "stack": G3F.stack(gc), "selected": b.get("selectedId"),
                "pending": b.get("coopPendingIntent"), "sent": e.get("coopIntentsSent"), "armed":
                b.get("coopEndTurnArmed"), "at": pos(gc, mine), "tu": u.get("tu"), "seq": e.get("lastSeqEmitted")}
    s0 = seen()
    r = gc.cmd({"cmd": "map_tile_click", **dict(zip("xyz", pos(gc, mine)))})
    ev["click"] = (r.get("verified"), r.get("clicked"), r.get("error"))
    press(gc, MINIMAP)
    press(gc, END_TURN)
    time.sleep(QUIET_S)
    s1 = seen()
    ev["inert"] = [s0, s1]
    cells[f"{row}-inert"] = (s0 == s1, f"{gc.name} after a left click on {mine}, the minimap button and END TURN: changed "
                                       f"{ {k: (s0[k], s1[k]) for k in s0 if s0[k] != s1[k]} } (want nothing)")
    return cells, ev


def snap_pre(host, client, shooter, tile, ev):
    """The shooter's rifle (ids from the reply) + TU on both, then the distance precondition (a miss raises: the row's
    cells fail "staging")."""
    g = RM.give_both(host, client, shooter, CAM.RIFLE, CAM.CLIP)
    ev["rifle"] = (g.get("weaponId"), g.get("ammoId"))
    ev["tu"] = set_tu_both(host, client, shooter, CAM.TU_MAX)
    ok, txt = CAM.far_pre(host, shooter, tile, ev)
    if not ok:
        raise AssertionError(f"staging: {txt}")


# ===================== rows =====================


def row_alien_offturn_screen(host, client, crash0):
    ev = {}
    cells = turn_cells("alien_offturn_screen", client, host, TEXT_XCOM, ev)
    cells["alien_offturn_screen-screen"] = map_cell(client)
    cells["alien_offturn_screen-common"] = G3F.common(host, client, crash0)
    return cells, ev


def row_alien_looks_around(host, client, crash0):
    cells, ev = look_cells("alien_looks_around", client, A_ID)
    cells["alien_looks_around-common"] = G3F.common(host, client, crash0)
    return cells, ev


def host_walk_rows(host, client, crash0, uid, dest, view, ev):
    """tab_select(host, uid); the client's camera on `view`; the host's real-UI walk of uid to dest; the CLIENT's
    samples."""
    ev["tab"] = tab_select(host, uid)
    assert battle_state(host).get("selectedId") == uid, f"host selectedId {battle_state(host).get('selectedId')} " \
                                                        f"(want {uid})"
    stage_view(client, view, ev)
    ctx0, seq0 = ctxs(host), es(host, "lastSeqEmitted") or 0
    real_click_walk(host, dest)
    res = sample_order(client, host, ctx0, seq0, "host", "walk", uid)
    idle(host, client, ev)
    ev.update(res_ev(res), at=[pos(host, uid), pos(client, uid)], HU=CAM.hu(host))
    return res, seq0


def row_seen_walk(host, client, crash0):
    ev, cells = {}, {}
    res, seq0 = host_walk_rows(host, client, crash0, S9, SEEN_WALK_DEST, FAR, ev)
    cells["seen_walk-shown"] = shown_cell(res, "client")
    cells["seen_walk-follow"] = follow_cell(client, ev, S9, seq0)
    cells["seen_walk-common"] = G3F.common(host, client, crash0)
    return cells, ev


def row_unseen_walk(host, client, crash0):
    ev, cells = {}, {}
    res, _seq0 = host_walk_rows(host, client, crash0, U13, UNSEEN_WALK_DEST, A_TILE, ev)
    cells["unseen_walk-shown"] = shown_cell(res, "client")
    cells["unseen_walk-still"] = still_cell(client, ev)
    cells["unseen_walk-common"] = G3F.common(host, client, crash0)
    return cells, ev


def row_unseen_shot(host, client, crash0):
    ev, cells = {}, {}
    snap_pre(host, client, U13, UNSEEN_TILE, ev)
    CAM.hand_key(host, U13, CAM.KEY_SNAP, CAM.RIFLE_ROWS, CAM.CT_AIM, ev)
    stage_view(client, A_TILE, ev)
    ctx0, seq0 = ctxs(host), es(host, "lastSeqEmitted") or 0
    CAM.click_tile(host, UNSEEN_TILE, SHOT_SEED, ev)
    res = sample_order(client, host, ctx0, seq0, "host", "shoot", U13)
    idle(host, client, ev)
    new = new_contexts(ctx0, ctxs(host))
    ev.update(res_ev(res), newCtx=[cv(c) for c in new],
              chain=[(e["seq"], e["kind"]) for e in evs_since(host, seq0)])
    cells["unseen_shot-shot"] = (RM.ctx_ok(new, "host", "shoot", U13),
                        f"new host contexts {ev['newCtx']} (want one {{host, shoot, {U13}}})")
    cells["unseen_shot-shown"] = shown_cell(res, "client")
    cells["unseen_shot-still"] = still_cell(client, ev)
    cells["unseen_shot-common"] = G3F.common(host, client, crash0)
    return cells, ev


def row_xcom_sees_alien_walk(host, client, crash0):
    ev, cells = {"side": {}}, {}
    RM.side_change(host, client, host, FACTION_HOSTILE, 2, ev["side"])
    sp = ev["spotted"] = battle_state(host).get("spotted")
    if A_ID not in (sp or []):
        raise AssertionError(f"staging: X-COM's spotted {sp} (want {A_ID} in it)")
    cells.update(turn_cells("xcom_sees_alien_walk", host, client, TEXT_ALIEN, ev))
    stage_view(host, FAR, ev)
    ctx0, seq0 = ctxs(host), es(host, "lastSeqEmitted") or 0
    sent0 = dict(es(client, "coopIntentsSent") or {})
    ev["resp"] = session.send_walk(client, A_ID, ALIEN_WALK_DEST)
    res = sample_order(host, host, ctx0, seq0, "intent", "walk", A_ID)
    idle(host, client, ev)
    ev.update(res_ev(res), at=[pos(host, A_ID), pos(client, A_ID)],
              sent=(es(client, "coopIntentsSent") or {}).get("walk", 0) - sent0.get("walk", 0))
    cells["xcom_sees_alien_walk-shown"] = shown_cell(res, "host")
    cells["xcom_sees_alien_walk-follow"] = follow_cell(host, ev, A_ID)
    cells["xcom_sees_alien_walk-common"] = G3F.common(host, client, crash0)
    return cells, ev


# ===================== boot =====================


def stage(host, client):
    m, ev = (host, client), {}
    ev["placed"] = RM.stage_tiles(host, client, RM.TILES,
                                  (SEEN_WALK_DEST, UNSEEN_WALK_DEST, ALIEN_WALK_DEST, UNSEEN_TILE))
    sv = ev["settle"] = {}
    G3F.guarded("staging", lambda: RM.side_change(host, client, host, FACTION_HOSTILE, 1, sv.setdefault("a", {})), m)
    G3F.guarded("staging", lambda: RM.side_change(host, client, client, FACTION_PLAYER, 2, sv.setdefault("b", {})), m)
    ev["HU"] = CAM.hu(host)
    ev["hash"] = G3F.hash_now(host, client)
    return ev


def run_boot():
    host = GameClient("host", None, make_user_dir("pvp_hidden_move_host"))
    client = GameClient("client", None, make_user_dir("pvp_hidden_move_client"))
    m = (host, client)
    try:
        try:
            G3F.guarded("boot", lambda: BER.boot_pvp(host, client, KEY), m)
            crash0 = session._crash_log_snapshot()
            G3F.guarded("boot", lambda: G3F.reactions_zero(host, client), m)
        except G3F.Miss:
            return G3F.fail_all(ROWS, "boot (setup failure, see the CAPTURE boot line)")
        try:
            st = stage(host, client)
        except G3F.Miss:
            return G3F.fail_all(ROWS, "staging (see the CAPTURE staging line)")
        print(f"EVIDENCE staging: {json.dumps(st, sort_keys=True, default=str)}", flush=True)
        rows = dict(ROWS)
        fails = G3F.run_row("alien_offturn_screen", rows["alien_offturn_screen"],
                            lambda: row_alien_offturn_screen(host, client, crash0))
        fails += G3F.run_row("alien_looks_around", rows["alien_looks_around"],
                             lambda: row_alien_looks_around(host, client, crash0))
        fails += G3F.run_row("seen_walk", rows["seen_walk"], lambda: row_seen_walk(host, client, crash0))
        fails += G3F.run_row("unseen_walk", rows["unseen_walk"], lambda: row_unseen_walk(host, client, crash0))
        fails += G3F.run_row("unseen_shot", rows["unseen_shot"], lambda: row_unseen_shot(host, client, crash0))
        fails += G3F.run_row("xcom_sees_alien_walk", rows["xcom_sees_alien_walk"],
                             lambda: row_xcom_sees_alien_walk(host, client, crash0))
        return fails
    finally:
        G3F.shut(host, client)


def main():
    t0 = time.time()
    fails = run_boot()
    print("ALL ROWS PASS" if not fails else f"FAILED: {fails} cell(s)", flush=True)
    print(f"test_pvp_hidden_move: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
