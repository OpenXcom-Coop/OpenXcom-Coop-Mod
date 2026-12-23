"""test_level_change_gate.py: the two
caption-less unit up/down buttons (`BattlescapeState::btnUnitUpClick` /
`btnUnitDownClick`) move a flying unit one level on BOTH machines, from either
seat, without bypassing the coop gates. Each button first passes
`coopRefuseIfNotMayCommand()` (the kneel button's gate), then reaches
`BattlescapeGame::moveUpDown()`:
CLIENT = a `walk` order to the tile above or below, sent through
`coopInterceptWalkConfirm` before anything local runs - the order a map click
on that tile sends. The client leg kneels its unit first, so the host's walk
must stand it up before it flies, and the client must not stand it up locally.
HOST = the same walk-emit path via `coopInterceptWalkConfirm`, immediately
before `moveUpDown`'s own `statePushBack(new UnitWalkBState(...))` - so a
HOST-origin level change streams to the client exactly like any other walk.

A second HOST leg kneels the host's unit in view of an alien that fires at it
the moment it stands up, then presses UP: when all of it is over, nothing is
left open on the host (`busyOwnerSeat` -1, every reaction context closed) and
the client's next order runs. The kneel button in the same place is the control.

FIXTURE: each leg needs its own flying suit, because a seat cannot command
the other seat's unit (`coopRefuseIfNotMayCommand` refuses it). TWO flying suits
(`STR_FLYING_SUIT_UC` - the armors.rul `type:` key, not the store item)
are seeded in ONE `pre_ok` window on the Lightning roof fixture
(`repro_ghost_stepper.bring_up_roof_battle`'s `pre_ok=None` keyword):
  (i)  the FIRST seat-1 soldier - the CLIENT leg's unit;
  (ii) the band `max(seatIds)+1 .. max(seatIds)+11` - only soldiers ABOARD
       the craft become battle units, so this band is seeded BLIND
       and the HOST leg's unit is picked from the battle roster afterward:
       the FIRST live unit with `armor == "STR_FLYING_SUIT_UC" and coop ==
       0` (a roster with none is a failure naming the step - never a skip).
`bring_up_roof_battle` does not expose its own internal `seated` dict to the
`pre_ok` window it forwards - the seat-1 id list is read back independently
via `get_soldiers`, the SAME live SavedGame state `session.py`'s own
`seated["soldierIds"]` is itself just a cached copy of
(`NewBattleState::harnessSeatOneSoldier` stamps `Soldier::setCoop()` on the
real base roster before `pre_ok` fires).

Both units are staged on the SAME lane row, two tiles apart (never onto
each other's tile) - door-relative tiles where a z+1 level change was
measured to succeed (the lane start and lane start + 2).

`click_widget`'s `match` only matches TextButton captions; the up/down
buttons are caption-less `BattlescapeButton`s (`BattlescapeState.cpp:155-156`)
and are pressed by `nth` among the VISIBLE INTERACTIVE surfaces in
`list_widgets` order - resolved at RUN TIME per machine (never hard-coded)
and then ASSERTED to equal the pinned values (2 UP / 3 DOWN, measured on
this build) - a different resolution is a failure that prints the whole
filtered list, never a silent adaptation.

Run:  python tools/coop_test/test_level_change_gate.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: F401 (parity w/ sibling repros)
import session
from session import battle_state, event_state, assert_hash_clean, pin_ai_neutral, action_events
import repro_ghost_stepper as gs
from test_delta_core import both
from test_seat_pacing import tab_select

ARMOR = "STR_FLYING_SUIT_UC"
SEAT_COUNT = 2
SEED_MAP = 1                 # the same map, aliens and items on every boot
REACT_SEED = 1               # host set_seed right before the press: the alien's reaction shot flies (asserted)
REACT_DX = 4                 # the alien stands this many roof tiles east of the host's unit, facing it
HEALTH_RAISED = 500          # the reaction shot does not put the unit out
COOP_SEAT_0 = 0
COOP_SEAT_1 = 1
SDLK_K = 107                 # the kneel key


def resolve_up_down_nth(gc):
    """The RULE: keep `interactive and visible` entries, IN
    list_widgets ORDER (never `idx`, which counts non-visible/non-interactive
    surfaces too); among those keep the 32x16 entries; the smallest `x`
    column's two entries are the pair, smaller `y` = UP, larger `y` = DOWN.
    Returns (up_nth, down_nth) and ASSERTS the resolution matches the pinned
    values (2, 3) - a mismatch prints the whole filtered list and fails,
    never a silent adaptation."""
    lw = gc.cmd({"cmd": "list_widgets"})
    assert lw.get("ok"), f"{gc.name}: list_widgets failed: {lw}"
    widgets = lw.get("widgets", [])
    filtered = [w for w in widgets if w.get("interactive") and w.get("visible")]
    sized = [(i, w) for i, w in enumerate(filtered) if w.get("w") == 32 and w.get("h") == 16]
    assert len(sized) >= 2, (
        f"{gc.name}: fewer than two 32x16 interactive+visible surfaces found - "
        f"cannot resolve the up/down pair. filtered list: {filtered}")
    min_x = min(w["x"] for _, w in sized)
    column = sorted([(i, w) for i, w in sized if w["x"] == min_x], key=lambda iw: iw[1]["y"])
    assert len(column) >= 2, (
        f"{gc.name}: fewer than two 32x16 surfaces in the smallest-x column - "
        f"cannot resolve UP/DOWN. column: {column}, filtered list: {filtered}")
    up_nth, down_nth = column[0][0], column[1][0]
    assert up_nth == 2 and down_nth == 3, (
        f"{gc.name}: click_widget nth resolution did NOT match the pinned "
        f"values (UP=2, DOWN=3) - got UP={up_nth} DOWN={down_nth}. "
        f"filtered interactive+visible list: {filtered}")
    return up_nth, down_nth


def unit_snapshot(gc, uid):
    u = next((uu for uu in battle_state(gc)["units"] if uu["id"] == uid), None)
    assert u is not None, f"{gc.name}: unit {uid} not found in battle_state"
    return (u["x"], u["y"], u["z"], u["tu"])


def unit_kneeled(gc, uid):
    u = next((uu for uu in battle_state(gc)["units"] if uu["id"] == uid), None)
    assert u is not None, f"{gc.name}: unit {uid} not found in battle_state"
    return u["kneeled"]


def assert_walk_streamed(host, client, prev_action_id, what):
    """The newest walk is a NEW one on the host, the client recorded the same
    actionId, and every walk_step ev the client applied for it carries `h`."""
    lw_h = event_state(host).get("lastWalk")
    lw_c = event_state(client).get("lastWalk")
    assert lw_h and lw_h.get("actionId") != prev_action_id, (
        f"{what}: the host started no new walk - lastWalk={lw_h}, "
        f"previous actionId={prev_action_id}")
    assert lw_c and lw_c.get("actionId") == lw_h.get("actionId"), (
        f"{what}: lastWalk actionId differs - host={lw_h} client={lw_c}")
    step_evs = action_events(client, lw_h.get("actionId"))
    walk_step_evs = [e for e in step_evs if e.get("kind") == "walk_step"]
    assert walk_step_evs, (
        f"{what}: no walk_step ev in the client's event_log for actionId "
        f"{lw_h.get('actionId')}: {[e.get('kind') for e in step_evs]}")
    without_h = [e for e in walk_step_evs if not e.get("h")]
    assert not without_h, f"{what}: walk_step ev(s) without h: {without_h}"
    print(f"[{what}] lastWalk host={lw_h} client={lw_c}; {len(walk_step_evs)} "
          f"walk_step ev(s), ALL carry h")
    return lw_h.get("actionId")


def client_press_and_settle(host, client, nth, prev_action_id):
    """Presses the client's up or down button and waits until the host has
    run the resulting walk and the client has applied all of it."""
    press = client.cmd({"cmd": "click_widget", "nth": nth})
    assert press.get("ok"), f"CLIENT leg: click_widget nth={nth} failed: {press}"
    session.wait_walk_settled(host, client, prev_action_id)
    session.wait_host_idle(host, client, timeout=30)
    session.settle_reveal(host, client)


def reaction_leg(host, client, unit, client_unit, alien, tile, up_nth):
    """The host's kneeling `unit` stands up in view of `alien`, which fires. `up_nth` None: with the kneel key (the
    control). Else with the UP button, and the unit rises one level as well."""
    what = "REACTION leg UP" if up_nth is not None else "REACTION leg kneel key (control)"
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": alien, "stat": "reactions", "value": 0},
         ("tu",))
    both(host, client, {"cmd": "battle_give", "unit": alien, "item": "STR_PLASMA_PISTOL",
                        "ammo": "STR_PLASMA_PISTOL_CLIP", "clear_hands": True}, ("weaponId", "ammoId"))
    here = unit_snapshot(host, unit)[:3]
    if here != tuple(tile):
        both(host, client, {"cmd": "battle_teleport_unit", "unit": unit, "x": tile[0], "y": tile[1], "z": tile[2],
                            "dir": 2}, ("to", "dir"))
    a_tile = (tile[0] + REACT_DX, tile[1], tile[2])
    if unit_snapshot(host, alien)[:3] != a_tile:
        both(host, client, {"cmd": "battle_teleport_unit", "unit": alien, "x": a_tile[0], "y": a_tile[1],
                            "z": a_tile[2], "dir": 6}, ("to", "dir"))
    both(host, client, {"cmd": "battle_set_unit_state", "unit": unit, "health": HEALTH_RAISED, "stun": 0, "tu": 255},
         ("health", "stun", "tu"))
    assert tab_select(host, unit), f"{what}: TAB never selected {unit} on the host"
    if not unit_kneeled(host, unit):
        host.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_K})
        client.wait_for(f"{what}: unit {unit} kneels on both",
                        lambda: (unit_kneeled(host, unit) and unit_kneeled(client, unit)) or None, timeout=10)
        session.wait_host_idle(host, client, timeout=20)
    both(host, client, {"cmd": "battle_set_unit_state", "unit": unit, "health": HEALTH_RAISED, "stun": 0, "tu": 255},
         ("health", "stun", "tu"))
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": alien, "stat": "reactions",
                        "value": 100}, ("tu",))
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": alien, "stat": "tu", "value": 54,
                        "refill": True}, ("tu",))
    before = unit_snapshot(host, unit)
    prev_walk, seq0 = session.walk_action_id(host), event_state(host).get("lastSeqEmitted") or 0
    opened0 = (event_state(host).get("contextsOpened") or {}).get("reaction") or 0
    host.ok({"cmd": "set_seed", "seed": REACT_SEED})
    if up_nth is None:
        host.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_K})
    else:
        r = host.cmd({"cmd": "click_widget", "nth": up_nth})
        assert r.get("ok"), f"{what}: click_widget UP failed: {r}"
    host.wait_for(f"{what}: the unit stands and the battle is quiet",
                  lambda: (not unit_kneeled(host, unit) and not battle_state(host).get("isBusy")
                           and battle_state(host).get("pendingStates") == 0) or None, timeout=30)
    client.wait_for(f"{what}: the client applied all of it",
                    lambda: event_state(client).get("lastSeqApplied") == event_state(host).get("lastSeqEmitted")
                    or None, timeout=15)
    es = event_state(host)
    evs = [(e.get("kind"), e.get("actionId")) for e in session.event_log(host) if (e.get("seq") or 0) > seq0]
    opened = ((es.get("contextsOpened") or {}).get("reaction") or 0) - opened0
    owner = es.get("busyOwnerSeat")
    print(f"[{what}] before={before} after={unit_snapshot(host, unit)} reaction contexts opened +{opened} "
          f"busyOwnerSeat={owner} evs={evs} lastWalk={es.get('lastWalk')}")
    assert opened >= 1 and "shot" in [k for k, _ in evs], (
        f"{what}: precondition - the alien must fire at the stand-up (reaction contexts +{opened}, evs {evs})")
    d0 = next(u for u in battle_state(host)["units"] if u["id"] == client_unit)["direction"]
    want = (d0 + 1) % 8
    session.send_turn(client, client_unit, want)

    def turned():
        return [next(u for u in battle_state(gc)["units"] if u["id"] == client_unit)["direction"]
                for gc in (host, client)]
    ran = True
    try:
        client.wait_for(f"{what}: the client's turn order ran on both", lambda: turned() == [want, want] or None,
                        timeout=10)
    except Exception:
        ran = False
    pending = battle_state(client).get("coopPendingIntent")
    assert owner == -1 and ran, (
        f"{what}: with the battle quiet the host's busyOwnerSeat is {owner} (want -1) and the client's turn order "
        f"{'ran' if ran else 'did not run'} (facing host/client {turned()}, want {want}; pending {pending})")
    if up_nth is not None:
        after = [unit_snapshot(gc, unit)[:3] for gc in (host, client)]
        assert after == [(before[0], before[1], before[2] + 1)] * 2, (
            f"{what}: the unit is on {after} (want one level up from {before[:3]} on both)")
        assert_walk_streamed(host, client, prev_walk, what)
    session.wait_host_idle(host, client, timeout=20)
    session.settle_reveal(host, client)
    assert_hash_clean(host, client, full=True, what=what)
    print(f"[{what}] PASS: the reaction is over, the client's order ran, all buckets EQUAL")


def run():
    seed_state = {}

    def seed_two_suits(h):
        """Seeds STR_FLYING_SUIT_UC on (i) the first seat-1
        soldier (the CLIENT leg's unit) and (ii) the band
        max(seatIds)+1..max(seatIds)+11 (only soldiers ABOARD the craft
        become battle units, so this band is seeded blind). Runs in the
        `pre_ok` window - AFTER `newbattle_seat_soldier` has stamped
        `Soldier::setCoop()` on the real base roster, BEFORE `newbattle_ok`
        snapshots it into the battle - so `get_soldiers` already reports the
        live seat tags (read this way since `bring_up_roof_battle` does not
        expose its own `seated` dict)."""
        gs_resp = h.cmd({"cmd": "get_soldiers"})
        assert gs_resp.get("ok"), f"get_soldiers failed: {gs_resp}"
        h.ok({"cmd": "set_seed", "seed": SEED_MAP})
        seat1_ids = sorted(
            s["id"] for b in gs_resp.get("bases", []) for s in b.get("soldiers", [])
            if s.get("coop") == COOP_SEAT_1)
        assert seat1_ids, (
            f"FIXTURE PREMISE BROKE: no seat-1 soldier stamped before the "
            f"pre_ok window: {gs_resp}")
        seed_state["client_soldier_id"] = seat1_ids[0]

        r = h.cmd({"cmd": "seed_soldier_armor", "soldier_id": seat1_ids[0], "armor": ARMOR})
        assert r.get("ok") and r.get("armor") == ARMOR, (
            f"seed_soldier_armor failed for the seat-1 soldier {seat1_ids[0]}: {r}")

        band_lo = max(seat1_ids) + 1
        band_hi = max(seat1_ids) + 11
        for sid in range(band_lo, band_hi + 1):
            rr = h.cmd({"cmd": "seed_soldier_armor", "soldier_id": sid, "armor": ARMOR})
            # a miss is a NAMED error, not silent - printed, never
            # asserted (not every id in the band need exist).
            if not rr.get("ok"):
                print(f"[seed_two_suits] band id {sid}: {rr.get('error')}")
        print(f"[seed_two_suits] seeded seat-1 soldier {seat1_ids[0]} and band "
              f"{band_lo}..{band_hi} with {ARMOR}")

    host, client, client_ids, host_ids, door = gs.bring_up_roof_battle(
        SEAT_COUNT, "levelgate", pre_ok=seed_two_suits)
    try:
        pinned = pin_ai_neutral(host, client, tag="level_change_gate")
        assert len(pinned) > 0, (
            f"pin_ai_neutral pinned ZERO NONE-seat non-player units on a "
            f"CLASSIC roof boot - the premise is unexercised")

        assert "client_soldier_id" in seed_state, "seed_two_suits never ran"
        client_soldier_id = seed_state["client_soldier_id"]

        hs0 = battle_state(host)
        client_leg_unit = next(
            (u for u in hs0["units"] if u.get("soldierId") == client_soldier_id), None)
        assert client_leg_unit is not None, (
            f"FIXTURE PREMISE BROKE: no battle unit with soldierId "
            f"{client_soldier_id} (the seeded seat-1 soldier) - roster: "
            f"{[(u['id'], u.get('soldierId'), u.get('coop')) for u in hs0['units']]}")
        client_leg_id = client_leg_unit["id"]
        assert client_leg_unit.get("coop") == COOP_SEAT_1, (
            f"CLIENT leg unit {client_leg_id} is not coop==1: {client_leg_unit}")
        assert client_leg_unit.get("armor") == ARMOR, (
            f"CLIENT leg unit {client_leg_id} armor is not {ARMOR!r}: "
            f"{client_leg_unit.get('armor')!r}")

        host_leg_unit = next(
            (u for u in hs0["units"]
             if u.get("armor") == ARMOR and u.get("coop") == COOP_SEAT_0
             and not u.get("isOut")), None)
        assert host_leg_unit is not None, (
            f"HOST leg: no live unit in the battle roster has armor=={ARMOR!r} "
            f"and coop==0 - roster: "
            f"{[(u['id'], u.get('soldierId'), u.get('coop'), u.get('armor')) for u in hs0['units']]}")
        host_leg_id = host_leg_unit["id"]

        for gc in (host, client):
            us = {u["id"]: u for u in battle_state(gc)["units"]}
            assert us[client_leg_id]["armor"] == ARMOR, (
                f"{gc.name}: CLIENT leg unit {client_leg_id} armor is not "
                f"{ARMOR!r}: {us[client_leg_id].get('armor')!r}")
            assert us[host_leg_id]["armor"] == ARMOR, (
                f"{gc.name}: HOST leg unit {host_leg_id} armor is not {ARMOR!r}: "
                f"{us[host_leg_id].get('armor')!r}")

        # ---- staging: the two measured roof tiles, two apart on the SAME
        # lane row (never teleport a unit onto its own tile or the
        # other's) ----
        client_tile = gs.teleport_to_lane(host, client, client_leg_id, door)
        host_tile = (door["x"] + gs.LANE_DX_START + 2, door["y"] + gs.LANE_DY, door["z"] + gs.ROOF_DZ)
        session.place_deterministic(
            host, client,
            [{"cmd": "battle_teleport_unit", "unit": host_leg_id,
              "x": host_tile[0], "y": host_tile[1], "z": host_tile[2], "dir": 2}],
            what="level_change_gate HOST leg unit lane start + 2")

        hu = {u["id"]: u for u in battle_state(host)["units"]}
        print(f"[staging] CLIENT leg unit {client_leg_id} "
              f"(soldierId={hu[client_leg_id].get('soldierId')} coop="
              f"{hu[client_leg_id].get('coop')} armor={hu[client_leg_id].get('armor')}) "
              f"tile={client_tile} pos="
              f"{(hu[client_leg_id]['x'], hu[client_leg_id]['y'], hu[client_leg_id]['z'])} "
              f"tu={hu[client_leg_id]['tu']}")
        print(f"[staging] HOST leg unit {host_leg_id} "
              f"(soldierId={hu[host_leg_id].get('soldierId')} coop="
              f"{hu[host_leg_id].get('coop')} armor={hu[host_leg_id].get('armor')}) "
              f"tile={host_tile} pos="
              f"{(hu[host_leg_id]['x'], hu[host_leg_id]['y'], hu[host_leg_id]['z'])} "
              f"tu={hu[host_leg_id]['tu']}")

        # ================= CLIENT LEG =================
        r = client.cmd({"cmd": "battle_action", "action": "select", "unit": client_leg_id})
        assert r.get("ok"), f"CLIENT leg: select failed: {r}"
        assert battle_state(client).get("selectedId") == client_leg_id, (
            f"CLIENT leg: selectedId is not {client_leg_id}: "
            f"{battle_state(client).get('selectedId')}")

        # Kneel first: the host's walk must stand the unit up before it flies,
        # and the client must not stand it up on its own copy.
        client.ok({"cmd": "battle_intent", "kind": "kneel", "actor": client_leg_id,
                   "kneel": True})
        client.wait_for(
            f"CLIENT leg unit {client_leg_id} kneeled on both machines",
            lambda: (unit_kneeled(host, client_leg_id) is True
                     and unit_kneeled(client, client_leg_id) is True) or None,
            timeout=30)
        session.wait_host_idle(host, client, timeout=30)

        before_client = unit_snapshot(client, client_leg_id)
        before_host_view = unit_snapshot(host, client_leg_id)
        assert before_client == before_host_view, (
            f"CLIENT leg: the machines disagree before the press - "
            f"client={before_client} host={before_host_view}")
        prev_walk = session.walk_action_id(host)
        print(f"[CLIENT leg] BEFORE: {before_client} kneeled, lastWalk actionId={prev_walk}")

        # ---- CLIENT UP ----
        up_nth_c, down_nth_c = resolve_up_down_nth(client)
        client_press_and_settle(host, client, up_nth_c, prev_walk)

        after_up_host = unit_snapshot(host, client_leg_id)
        after_up_client = unit_snapshot(client, client_leg_id)
        assert after_up_host[:3] == (before_host_view[0], before_host_view[1],
                                     before_host_view[2] + 1), (
            f"CLIENT leg UP: host did not move the unit straight up one level - "
            f"before={before_host_view} after={after_up_host}")
        assert after_up_client == after_up_host, (
            f"CLIENT leg UP: the client's copy does not agree on (x,y,z,tu) - "
            f"host={after_up_host} client={after_up_client}")
        assert after_up_host[3] < before_host_view[3], (
            f"CLIENT leg UP: TU did not drop - before={before_host_view} "
            f"after={after_up_host}")
        for gc in (host, client):
            assert unit_kneeled(gc, client_leg_id) is False, (
                f"CLIENT leg UP: {gc.name} still shows unit {client_leg_id} kneeled")
        up_walk = assert_walk_streamed(host, client, prev_walk, "CLIENT leg UP")
        desync_h = event_state(host).get("desyncSeen")
        desync_c = event_state(client).get("desyncSeen")
        assert desync_h is False and desync_c is False, (
            f"CLIENT leg UP: desyncSeen is not False on both machines: "
            f"host={desync_h} client={desync_c}")
        assert_hash_clean(host, client, full=True, what="CLIENT leg after the up press")
        print(f"[CLIENT leg UP] PASS: stood up, z {before_host_view[2]} -> "
              f"{after_up_host[2]}, client agrees, all buckets EQUAL")

        # ---- CLIENT DOWN ----
        client_press_and_settle(host, client, down_nth_c, up_walk)

        after_down_host = unit_snapshot(host, client_leg_id)
        after_down_client = unit_snapshot(client, client_leg_id)
        assert after_down_host[:3] == before_host_view[:3], (
            f"CLIENT leg DOWN: host did not return the unit to "
            f"{before_host_view[:3]}: {after_down_host}")
        assert after_down_client == after_down_host, (
            f"CLIENT leg DOWN: the client's copy does not agree on (x,y,z,tu) - "
            f"host={after_down_host} client={after_down_client}")
        assert_walk_streamed(host, client, up_walk, "CLIENT leg DOWN")
        assert_hash_clean(host, client, full=True, what="CLIENT leg after the down press")
        print(f"[CLIENT leg DOWN] PASS: z {after_up_host[2]} -> {after_down_host[2]} "
              f"(back to {before_host_view[2]}), all buckets EQUAL")

        # ================= HOST LEG =================
        r = host.cmd({"cmd": "battle_action", "action": "select", "unit": host_leg_id})
        assert r.get("ok"), f"HOST leg: select failed: {r}"
        assert battle_state(host).get("selectedId") == host_leg_id, (
            f"HOST leg: selectedId is not {host_leg_id}: "
            f"{battle_state(host).get('selectedId')}")

        before_host = unit_snapshot(host, host_leg_id)
        before_client_view = unit_snapshot(client, host_leg_id)
        print(f"[HOST leg] BEFORE: host={before_host} client_view={before_client_view}")

        up_nth_h, down_nth_h = resolve_up_down_nth(host)
        press_up = host.cmd({"cmd": "click_widget", "nth": up_nth_h})
        assert press_up.get("ok"), f"HOST leg: click_widget UP (nth={up_nth_h}) failed: {press_up}"

        session.wait_host_idle(host, client, timeout=30)
        session.settle_reveal(host, client)

        after_up_host = unit_snapshot(host, host_leg_id)
        after_up_client = unit_snapshot(client, host_leg_id)
        assert after_up_host[2] == before_host[2] + 1, (
            f"HOST leg UP: host z did not go +1 - before={before_host} "
            f"after={after_up_host}")
        assert after_up_client[:3] == after_up_host[:3], (
            f"HOST leg UP: the client's copy does not agree on (x,y,z) - "
            f"host={after_up_host[:3]} client={after_up_client[:3]}")

        lw_h = event_state(host).get("lastWalk")
        lw_c = event_state(client).get("lastWalk")
        assert lw_h, f"HOST leg UP: host lastWalk is null: {lw_h}"
        assert lw_c, f"HOST leg UP: client lastWalk is null: {lw_c}"
        assert lw_h.get("actionId") == lw_c.get("actionId"), (
            f"HOST leg UP: lastWalk actionId differs - host={lw_h.get('actionId')} "
            f"client={lw_c.get('actionId')}")
        up_action_id = lw_h.get("actionId")
        step_evs = action_events(client, up_action_id)
        walk_step_evs = [e for e in step_evs if e.get("kind") == "walk_step"]
        assert walk_step_evs, (
            f"HOST leg UP: no walk_step ev in the client's event_log for "
            f"actionId {up_action_id}: {[e.get('kind') for e in step_evs]}")
        without_h = [e for e in walk_step_evs if not e.get("h")]
        assert not without_h, f"HOST leg UP: walk_step ev(s) without h: {without_h}"
        print(f"[HOST leg UP] lastWalk host={lw_h} client={lw_c}")
        print(f"[HOST leg UP] {len(walk_step_evs)} walk_step ev(s) for actionId "
              f"{up_action_id}, ALL carry h")

        assert_hash_clean(host, client, full=True, what="HOST leg after the up press")
        print(f"[HOST leg UP] PASS: z {before_host[2]} -> {after_up_host[2]}, "
              "client agrees, all buckets EQUAL")

        # ---- HOST DOWN ----
        press_down = host.cmd({"cmd": "click_widget", "nth": down_nth_h})
        assert press_down.get("ok"), (
            f"HOST leg: click_widget DOWN (nth={down_nth_h}) failed: {press_down}")

        session.wait_host_idle(host, client, timeout=30)
        session.settle_reveal(host, client)

        after_down_host = unit_snapshot(host, host_leg_id)
        after_down_client = unit_snapshot(client, host_leg_id)
        assert after_down_host[2] == before_host[2], (
            f"HOST leg DOWN: host z did not return to {before_host[2]}: "
            f"{after_down_host}")
        assert after_down_client[2] == before_host[2], (
            f"HOST leg DOWN: client z did not return to {before_host[2]}: "
            f"{after_down_client}")
        assert_hash_clean(host, client, full=True, what="HOST leg after the down press")
        print(f"[HOST leg DOWN] PASS: z {after_up_host[2]} -> {after_down_host[2]} "
              f"(back to {before_host[2]}), all buckets EQUAL")

        # ================= HOST LEG, KNEELING, UNDER REACTION FIRE =================
        aliens = sorted(u["id"] for u in battle_state(host)["units"]
                        if u.get("faction") == session.FACTION_HOSTILE and not u.get("isOut"))
        assert aliens, "no live alien for the reaction leg"
        reaction_leg(host, client, host_leg_id, client_leg_id, aliens[0], host_tile, None)
        reaction_leg(host, client, host_leg_id, client_leg_id, aliens[0], host_tile, up_nth_h)

        print("PASS: test_level_change_gate")
    finally:
        host.shutdown()
        client.shutdown()


def main():
    run()
    print("ALL test_level_change_gate TESTS PASSED")


if __name__ == "__main__":
    try:
        main()
    except session.KnownFlake as e:
        session.print_known_flake_banner("test_level_change_gate", e.tracking, str(e))
        print(f"\ntest_level_change_gate: FAIL (KNOWN FLAKE, evidence recorded)\n{e}")
        sys.exit(2)
    except AssertionError as e:
        print(f"\ntest_level_change_gate: FAIL\nAssertionError: {e}")
        sys.exit(2)
    except TimeoutError as e:
        print(f"\ntest_level_change_gate: FAIL\nTimeoutError: {e}")
        sys.exit(2)
