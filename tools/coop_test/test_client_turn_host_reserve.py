"""test_client_turn_host_reserve.py: each player's TU reserve setting counts for that player's own orders, and only
for them.

Each player's TU reserve (the reserve buttons) is that player's own setting: SavedBattleGame's tuReserved and
kneelReserved are kept per machine and left out of every hash. The host therefore does not apply its own reserve to
an order the second player (the client) gave: a client walk already skips it (coopWalkReserveRefuses). A client turn
must skip it too; otherwise the host's reserve cuts the client's turn short (vanilla UnitTurnBState checks the reserve
before every octant) and the host's screen shows the reserve warning for a soldier it does not command.

ONE boot: test_client_walk_draw's terror skirmish (STR_TERROR_MISSION, map seed 1, parallel turns, AI pinned
neutral), lobby key 48798. C (unit 8, the client's) and H (unit 10, the host's) each get a rifle and a clip and a
base TU of 40, so a rifle snap shot (25 %) costs 10 TU. Each row starts the turning unit on 11 TU: vanilla's reserve
leaves exactly one one-TU octant before it would dip into the snap shot (a unit that cannot afford the reserved shot
at all reserves nothing, so the TU must cover it). Rows, in this order:
  control_no_reserve      (control) reserve none on both. C on (12,26,0) facing 2 with 11 TU; the client orders a
                          turn to facing 5 (three octants). C ends facing 5 with 8 TU on both machines.
  client_turn_host_snap   the host sets reserve snap; the client keeps none. C back on facing 2 with 11 TU; the same
                          turn order. C ends facing 5 with 8 TU on both machines and the host shows no reserve
                          warning.
  host_turn_host_snap     (guard: vanilla holds for the host's own unit) H on (14,24,0) facing 2 with 11 TU; the
                          host right-clicks (11,24,0) (a turn to facing 6, four octants). The host's reserve stops
                          it after one octant: H holds 10 TU, is not facing 6, and the host shows the reserve
                          warning.
  host_snap_*             (kneel, stand_up, kneeling_walk) the same rule for the kneel order, the stand-up order and the
                          stand-up at the start of a walk: with the host on reserve snap and the client on none, the
                          client's order runs exactly as with the host on none (the control leg of the same row).
  own_snap_*              the client's own reserve snap, the host on none, through the client's real UI. A right-click
                          turn of three octants on 11 TU stops after one octant; the kneel key on 12 TU does nothing;
                          both show the reserve warning on the client and none on the host. With "reserve kneel" on as
                          well, the kneel is what the TU are reserved for, so it runs.
  own_snap_below_*        a soldier that cannot afford the reserved shot at all (9 TU of the 10) reserves nothing: the
                          turn (three octants) and the walk (two tiles) both run in full, as in vanilla.
  own_snap_door           a right click on a door the soldier faces, on 11 TU: opening it would dip into the reserved
                          shot, so the door stays shut. On fewer TU than the door costs, reserve none, it stays shut as
                          well. Both say so on the client. The control leg (reserve none, 11 TU) opens it.
Every row also asserts hash_now full (every bucket EQUAL) and desyncSeen false on both.

One EVIDENCE line per row, one PASS / FAIL line per row. Every row runs after a failure. One run is the result, no
skip path. Exit 0 only when every row passes, else 2. Run it in the foreground to completion.

Run:  python tools/coop_test/test_client_turn_host_reserve.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state, assert_hash_clean  # noqa: E402
import test_host_combat as HC  # noqa: E402
import test_client_shoot as CSH  # noqa: E402
import test_seat_pacing as SPC  # noqa: E402
from repro_atom_walk import set_reserve  # noqa: E402

KEY = "48798"
C_ID, H_ID = 8, 10
SEATED = [8, 9]
C_TILE, H_TILE = (12, 26, 0), (14, 24, 0)
DIR0 = 2
C_TO_DIR = 5                      # three octants from DIR0
H_CLICK = (11, 24, 0)             # due west of H: facing 6
BASE_TU = 40                      # base TU stat: a rifle snap shot (tuSnap 25 %) costs 10
START_TU = 11                     # the snap shot's 10 plus one one-TU octant
WAIT_S = 15
KNEEL_TU, STAND_TU = 12, 15       # the snap shot's 10 plus less than the order's cost (kneel 4, stand up 8)
KNEEL_COST, STAND_COST, STEP_COST = 4, 8, 4
BELOW_TU = 9                      # one short of the snap shot: nothing is reserved
STEP_1, STEP_2 = (13, 26, 0), (14, 26, 0)   # due east of C_TILE, the way C faces: no turn before the first step
OWN_CLICK = (11, 27, 0)           # south-west of C_TILE: facing 5, three octants from DIR0
DOOR_TILE, DOOR_DIR, DOOR_CLICK = (11, 6, 0), 6, (10, 6, 0)   # a normal door in this tile's west wall (map seed 1)
DOOR_COST = 8                     # measured: the right click takes C from 11 to 3 TU
KEY_KNEEL = 107                   # SDLK_k, the kneel key


def unit(gc, uid):
    return session.units_by_id(battle_state(gc)).get(uid) or {}


def dirs(host, client, uid):
    return [unit(gc, uid).get("direction") for gc in (host, client)]


def tus(host, client, uid):
    return [unit(gc, uid).get("tu") for gc in (host, client)]


def warnings(host, client):
    return [battle_state(gc).get("warningText", "") for gc in (host, client)]


def common(host, client):
    fails = []
    try:
        assert_hash_clean(host, client, full=True, what="client_turn_host_reserve")
    except AssertionError as e:
        fails.append(f"hash_now full not clean: {CSH.short(e, 400)}")
    ds = [event_state(gc).get("desyncSeen") for gc in (host, client)]
    if ds != [False, False]:
        fails.append(f"desyncSeen host/client {ds} (want False/False)")
    return fails


def settle(host, client, seq0, notes):
    try:
        client.wait_for("client applied a new seq, both queues empty",
                        lambda: (event_state(client).get("lastSeqApplied", 0) > seq0
                                 and event_state(client).get("queueDepth") == 0
                                 and event_state(host).get("queueDepth") == 0) or None, timeout=WAIT_S)
    except Exception as e:
        notes.append(f"settle: {CSH.short(e, 200)}")
    try:
        session.wait_host_idle(host, client, timeout=WAIT_S)
    except Exception as e:
        notes.append(f"wait_host_idle: {CSH.short(e, 200)}")


def bring_up(host, client):
    HC.bring_up_lobby_roster_pinned(host, client, KEY)
    seated = {}
    session.drive_to_battlescape(host, client, seated, mission=HC.MISSION, seat_count=2,
                                 pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": HC.SEED_MAP}))
    pinned = session.pin_ai_neutral(host, client, tag="client_turn_host_reserve")
    session.wait_host_idle(host, client, timeout=30)
    assert seated.get("soldierIds") == SEATED and pinned, f"seated {seated.get('soldierIds')} pinned {pinned}"
    for uid in (C_ID, H_ID):
        CSH.give_both(host, client, uid, "STR_RIFLE", "STR_RIFLE_CLIP")
        CSH.both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "tu",
                                "value": BASE_TU}, ("tu",))
    for gc in (host, client):
        set_reserve(gc, mode="none", kneel=False)
    assert_hash_clean(host, client, full=True, what="client_turn_host_reserve bring-up")


def client_turn_row(host, client, host_mode):
    notes, ev = [], {}
    set_reserve(host, mode=host_mode)
    ev["reserve"] = {gc.name: {k: battle_state(gc).get(k) for k in ("tuReserved", "kneelReserved")}
                     for gc in (host, client)}
    CSH.both(host, client, {"cmd": "battle_teleport_unit", "unit": C_ID, "x": C_TILE[0], "y": C_TILE[1],
                            "z": C_TILE[2], "dir": DIR0}, ("to", "dir"))
    CSH.set_tu_both(host, client, C_ID, START_TU)
    ev["start"] = {"dir": dirs(host, client, C_ID), "tu": tus(host, client, C_ID)}
    seq0 = event_state(client).get("lastSeqApplied", 0)
    ev["intent"] = session.send_turn(client, C_ID, C_TO_DIR)
    settle(host, client, seq0, notes)
    ev["end"] = {"dir": dirs(host, client, C_ID), "tu": tus(host, client, C_ID)}
    ev["warning"] = warnings(host, client)
    ev["notes"] = notes
    fails = list(notes)
    if ev["end"]["dir"] != [C_TO_DIR, C_TO_DIR] or ev["end"]["tu"] != [START_TU - 3, START_TU - 3]:
        fails.append(f"C facing host/client {ev['end']['dir']} TU {ev['end']['tu']} (want facing {C_TO_DIR} and "
                     f"{START_TU - 3} TU on both: the client's own order, host reserve {host_mode})")
    if "reserved" in (ev["warning"][0] or "").lower():
        fails.append(f"host warning {ev['warning'][0]!r} (want no reserve warning for the client's order)")
    return fails + common(host, client), ev


def host_turn_row(host, client):
    notes, ev = [], {}
    set_reserve(host, mode="snap")
    CSH.both(host, client, {"cmd": "battle_teleport_unit", "unit": H_ID, "x": H_TILE[0], "y": H_TILE[1],
                            "z": H_TILE[2], "dir": DIR0}, ("to", "dir"))
    CSH.set_tu_both(host, client, H_ID, START_TU)
    ev["tab"] = SPC.tab_select(host, H_ID)
    ev["start"] = {"dir": dirs(host, client, H_ID), "tu": tus(host, client, H_ID)}
    clk = host.cmd({"cmd": "map_tile_click", "x": H_CLICK[0], "y": H_CLICK[1], "z": H_CLICK[2], "button": "right"})
    ev["click"] = {k: clk.get(k) for k in ("verified", "clicked")}
    time.sleep(1.0)
    try:
        session.wait_host_idle(host, client, timeout=WAIT_S)
    except Exception as e:
        notes.append(f"wait_host_idle: {CSH.short(e, 200)}")
    ev["end"] = {"dir": dirs(host, client, H_ID), "tu": tus(host, client, H_ID)}
    ev["warning"] = warnings(host, client)
    ev["notes"] = notes
    fails = list(notes)
    if not (ev["tab"] and clk.get("clicked")):
        fails.append(f"precondition: H selected {ev['tab']} click {ev['click']}")
    if ev["end"]["tu"] != [START_TU - 1, START_TU - 1] or 6 in ev["end"]["dir"]:
        fails.append(f"H facing host/client {ev['end']['dir']} TU {ev['end']['tu']} (want one octant: "
                     f"{START_TU - 1} TU and not facing 6 on both, the host's reserve stops its own unit's turn as "
                     f"in vanilla)")
    if "reserved" not in (ev["warning"][0] or "").lower():
        fails.append(f"host warning {ev['warning'][0]!r} (want the reserve warning)")
    return fails + common(host, client), ev


def view(host, client, uid):
    """[host, client] of the unit's stance, facing, tile and TU."""
    return [{k: unit(gc, uid).get(k) for k in ("kneeled", "direction", "x", "y", "z", "tu")} for gc in (host, client)]


def clear_warnings(host, client):
    for gc in (host, client):
        gc.ok({"cmd": "clear_warning"})   # the text stays set after its fade, so an earlier row's would still be read


def stage_c(host, client, tu, kneeled, host_mode, client_mode, client_kneel=False):
    """C on C_TILE facing DIR0 with `tu`, standing or kneeling, then the two players' reserve settings. The stance is
    changed with no reserve anywhere, by the client's own kneel order."""
    for gc in (host, client):
        set_reserve(gc, mode="none", kneel=False)
    CSH.set_tu_both(host, client, C_ID, BASE_TU)
    CSH.both(host, client, {"cmd": "battle_teleport_unit", "unit": C_ID, "x": C_TILE[0] - 1, "y": C_TILE[1],
                            "z": C_TILE[2], "dir": DIR0}, ("to", "dir"))
    CSH.both(host, client, {"cmd": "battle_teleport_unit", "unit": C_ID, "x": C_TILE[0], "y": C_TILE[1],
                            "z": C_TILE[2], "dir": DIR0}, ("to", "dir"))
    if bool(unit(host, C_ID).get("kneeled")) != kneeled:
        client.ok({"cmd": "battle_intent", "kind": "kneel", "actor": C_ID, "kneel": kneeled})
        client.wait_for(f"C kneeled={kneeled} on both", lambda: [v["kneeled"] for v in view(host, client, C_ID)]
                        == [kneeled, kneeled] or None, timeout=WAIT_S)
        session.wait_host_idle(host, client, timeout=WAIT_S)
    CSH.set_tu_both(host, client, C_ID, tu)
    clear_warnings(host, client)
    set_reserve(host, mode=host_mode)
    set_reserve(client, mode=client_mode, kneel=client_kneel)
    return {"start": view(host, client, C_ID), "tu": tu, "reserve": (host_mode, client_mode, client_kneel)}


def run_order(host, client, give, notes):
    """`give()` sends the order; waits until it ran or was refused, then until both machines are quiet."""
    sent0, seq0 = event_state(client).get("coopIntentsSent"), event_state(client).get("lastSeqApplied", 0)
    out = {"give": give()}
    try:
        client.wait_for("the order ran, or this machine said why not",
                        lambda: (event_state(client).get("lastSeqApplied", 0) > seq0
                                 or battle_state(client).get("warningText", "") != "") or None, timeout=5)
    except Exception as e:
        notes.append(f"no answer to the order: {CSH.short(e, 200)}")
    out["warning"] = warnings(host, client)
    try:
        session.wait_host_idle(host, client, timeout=WAIT_S)
    except Exception as e:
        notes.append(f"wait_host_idle: {CSH.short(e, 200)}")
    out["sent"] = {k: v for k, v in (event_state(client).get("coopIntentsSent") or {}).items()
                   if v != (sent0 or {}).get(k)}
    out["end"] = view(host, client, C_ID)
    return out


def want_end(what, out, **want):
    return [f"{what}: C on the {n} {v} (want {want})" for n, v in zip(("host", "client"), out["end"])
            if any(v.get(k) != w for k, w in want.items())]


def host_reserve_row(host, client, tu, kneeled, give, want):
    """The order with the host on reserve none (control), then with the host on snap: the same result both times."""
    notes, ev, fails = [], {}, []
    for mode in ("none", "snap"):
        st = stage_c(host, client, tu, kneeled, mode, "none")
        out = run_order(host, client, give, notes)
        ev[f"host_{mode}"] = {"staged": st, "out": out}
        fails += want_end(f"host reserve {mode}", out, **want)
        if any("reserved" in (w or "").lower() for w in out["warning"]):
            fails.append(f"host reserve {mode}: warnings host/client {out['warning']} (want no reserve warning)")
        fails += common(host, client)
    return notes + fails, ev


def xyz(t):
    return {"x": t[0], "y": t[1], "z": t[2]}


def intent(client, kind, **kw):
    return lambda: client.ok(dict({"cmd": "battle_intent", "kind": kind, "actor": C_ID}, **kw)).get("iseq")


def ui_kneel(client):
    def press():
        assert SPC.tab_select(client, C_ID), "TAB never selected C on the client"
        client.ok({"cmd": "inject_input", "kind": "key", "key": KEY_KNEEL})
        return "kneel key"
    return press


def ui_right_click(client, tile):
    def press():
        assert SPC.tab_select(client, C_ID), "TAB never selected C on the client"
        r = client.cmd({"cmd": "map_tile_click", "x": tile[0], "y": tile[1], "z": tile[2], "button": "right"})
        assert r.get("verified") and r.get("clicked"), f"precondition: right click on {tile}: {r}"
        return "right click"
    return press


def own_reserve_row(host, client, tu, give, want, refused, client_kneel=False):
    """The client's own reserve on snap, the host on none. `refused`: the reserve stops (part of) the order, so the
    client shows the reserve warning; the host never shows one."""
    notes = []
    st = stage_c(host, client, tu, False, "none", "snap", client_kneel)
    out = run_order(host, client, give, notes)
    fails = notes + want_end("own reserve snap", out, **want)
    said = ["reserved" in (w or "").lower() for w in out["warning"]]
    if said != [False, refused]:
        fails.append(f"own reserve snap: warnings host/client {out['warning']} (want the reserve warning on the client "
                     f"{refused}, on the host never)")
    return fails + common(host, client), {"staged": st, "out": out}


def own_door_row(host, client):
    """A right click on the door C faces: on 11 TU the client's own reserve snap keeps it shut, on DOOR_COST - 1 TU the
    door's own cost does, and on 11 TU with reserve none it opens. A door that stays shut says so on the client."""
    ev, fails = {}, []
    for case, mode, tu, want_tu in (("snap", "snap", START_TU, START_TU), ("short", "none", DOOR_COST - 1, DOOR_COST - 1),
                                    ("none", "none", START_TU, START_TU - DOOR_COST)):
        notes = []
        stage_c(host, client, tu, False, "none", mode)
        CSH.both(host, client, {"cmd": "battle_teleport_unit", "unit": C_ID, "x": DOOR_TILE[0], "y": DOOR_TILE[1],
                                "z": DOOR_TILE[2], "dir": DOOR_DIR}, ("to", "dir"))
        out = run_order(host, client, ui_right_click(client, DOOR_CLICK), notes)
        ev[case] = out
        fails += notes + want_end(f"own reserve {mode}, {tu} TU, door", out, direction=DOOR_DIR, tu=want_tu)
        said = [w or "" for w in out["warning"]]
        if said[0] or bool(said[1]) != (want_tu == tu):
            fails.append(f"own reserve {mode}, {tu} TU, door: warnings host/client {said} (want one on the client only, "
                         f"and only when the door stays shut)")
        fails += common(host, client)
    return fails, ev


def main():
    t0 = time.time()
    host = GameClient("host", 49908, make_user_dir("client_turn_host_reserve_host"))
    client = GameClient("client", 49909, make_user_dir("client_turn_host_reserve_client"))
    rows = (("control_no_reserve", lambda: client_turn_row(host, client, "none")),
            ("client_turn_host_snap", lambda: client_turn_row(host, client, "snap")),
            ("host_turn_host_snap", lambda: host_turn_row(host, client)),
            ("host_snap_kneel", lambda: host_reserve_row(
                host, client, KNEEL_TU, False, intent(client, "kneel", kneel=True),
                {"kneeled": True, "tu": KNEEL_TU - KNEEL_COST})),
            ("host_snap_stand_up", lambda: host_reserve_row(
                host, client, STAND_TU, True, intent(client, "kneel", kneel=False),
                {"kneeled": False, "tu": STAND_TU - STAND_COST})),
            ("host_snap_kneeling_walk", lambda: host_reserve_row(
                host, client, STAND_TU, True, intent(client, "walk", dest=xyz(STEP_1)),
                {"kneeled": False, "x": STEP_1[0], "y": STEP_1[1], "tu": STAND_TU - STAND_COST - STEP_COST})),
            ("own_snap_turn", lambda: own_reserve_row(
                host, client, START_TU, ui_right_click(client, OWN_CLICK),
                {"direction": DIR0 + 1, "tu": START_TU - 1}, True)),
            ("own_snap_kneel", lambda: own_reserve_row(
                host, client, KNEEL_TU, ui_kneel(client), {"kneeled": False, "tu": KNEEL_TU}, True)),
            ("own_snap_and_kneel_reserve", lambda: own_reserve_row(
                host, client, KNEEL_TU, ui_kneel(client), {"kneeled": True, "tu": KNEEL_TU - KNEEL_COST}, False,
                client_kneel=True)),
            ("own_snap_below_turn", lambda: own_reserve_row(
                host, client, BELOW_TU, intent(client, "turn", toDir=C_TO_DIR),
                {"direction": C_TO_DIR, "tu": BELOW_TU - 3}, False)),
            ("own_snap_below_walk", lambda: own_reserve_row(
                host, client, BELOW_TU, intent(client, "walk", dest=xyz(STEP_2)),
                {"x": STEP_2[0], "y": STEP_2[1], "tu": BELOW_TU - 2 * STEP_COST}, False)),
            ("own_snap_door", lambda: own_door_row(host, client)))
    failed = []
    try:
        try:
            bring_up(host, client)
            booted = True
        except Exception as e:
            print(f"CAPTURE boot: {type(e).__name__}: {str(e)[:800]}", flush=True)
            booted = False
        for rid, fn in rows:
            ev = {}
            if not booted:
                fails = ["boot failed"]
            else:
                try:
                    fails, ev = fn()
                except Exception as e:  # every row runs after a failure
                    fails = [f"{type(e).__name__}: {CSH.short(e, 600)}"]
            print(f"EVIDENCE {rid}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
            print(f"{'PASS' if not fails else 'FAIL'} {rid}{': ' + '; '.join(fails) if fails else ''}", flush=True)
            if fails:
                failed.append(rid)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[client_turn_host_reserve] shutdown {gc.name}: {CSH.short(e, 200)}", flush=True)
    print(f"\ntest_client_turn_host_reserve: {len(rows) - len(failed)}/{len(rows)} rows passed (fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
