"""The walk atom end to end: the client's walk intent, the host validator, one
event per EXECUTED step, the completion restate, the client applier and the
client HUD refresh.

WHAT THE WALK CONTRACT REQUIRES, and where each requirement is asserted below:

  OPEN-GROUND PHASE
      A->B on open ground. One `bt_ev walk_step` per EXECUTED step, strictly
      increasing `stepIndex`, every one carrying `h:{unitsStats}`, and
      `assert_hash_clean` after EVERY step - which is the point of the
      per-step hash: a desync is localized to the exact TILE it happened on,
      not to the whole walk. The completion `bt_action_end` carries the FULL
      EXECUTED `path` and its `final` matches the last step's post-state.
      Battle-phase wall clock < 5 s.
  HUD PHASE
      THE CLIENT HUD REFRESH, asserted on the PAINTED NumberText values, not on
      the model: a thin client repaints the map strip only when the apply path
      asks for it, so "the model changed" would pass even with the repaint
      missing.
  HALT PHASE
      `battle_halt_walk` mid-walk: the already-emitted step evs STAND (no
      retraction, no rewind), the restate carries the EXECUTED PREFIX plus
      `halted:true` and a halt `reason`, and the ORDERING SEAT sees the halt
      banner with EXACT text.
  DENY PHASE
      the two deny paths, each observed once: `path_changed` (a plan through an
      OCCUPIED tile, shipped via `battle_intent`'s `path` override) and
      `cost_changed` (`tuBasisOverride`).
  RESERVE PHASE
      THE RESERVE, both halves:
        control     the reserve setting under test really BITES at this
                    actor's TU - proven on the CLIENT, same unit, same TU,
                    same predicate, so the host half below cannot pass
                    vacuously;
        refusal     a first-step violation sends NO intent at all and shows
                    the LOCAL VANILLA refusal, asserted as EXACT TEXT;
        truncation  a violation at step k>1 ships exactly the k-1 prefix and
                    is ADMITTED - twice, under two DIFFERENT HOST reserve
                    settings, with an identical result, which proves the
                    reserve is per machine: the host does not apply ITS
                    reserve to a client-origin walk.
        prefix      a staged walk whose prefix ends on a tile the host would
                    reach by a DIFFERENT route of the same length is still
                    admitted and executed tile for tile: the host checks the
                    prefix against its own route to the CLICKED destination.
  SAFE-LIST PHASE
      with `coopCancelOnAnyPartnerAction` ON, a partner walk does NOT cancel a
      held pending intent. The cancel policy's safe-list names the ev kind as
      it is sent, the singular `walk_step`; without that entry EVERY walk step
      would cancel it.
  BURST PHASE
      walk + turn + kneel interleaved across BOTH origins, strictly increasing
      seq, queueDepth 0 at the end.
  FULL-SWEEP PHASE
      `hash_now full` ALL buckets EQUAL after >= 10 mixed actions including
      walks, plus `reveal_state` per-part parity unchanged (the client never
      authored fog: it runs with checkFOV=false).

FIXTURE (pinned, not searched, never skipped):
every run of this file is the SAME run. bring_up_pinned_battle() boots the two-instance skirmish
fixture, set_seed(SEED) on the host right before newbattle_ok, asserts mapFingerprint == FINGERPRINT
(a failure naming the premise if not), applies the corner placement (hostiles -> the corner
farthest from the squad, neutrals -> the opposite) through place_deterministic's hash gate, then
teleports the seven player soldiers onto a baked FORMATION of seven parallel open-ground lanes at
one z, one direction D, spaced 2 tiles apart, each LANE_LEN tiles long with the tile behind each
start open too. Every walk in every phase is ordered to a destination computed by arithmetic from
the baked constants (lane_dest), never found by scanning tiles, never retried over candidates, never
re-rolled. A premise that no longer holds is a failure naming it (exit 2), never exit 3.

The SEED / FINGERPRINT / Z / D / LANE_LEN / FORMATION constants below come from
tools/coop_test/precalc_walk_fixture.py (the one-time seed+formation hunt); re-run it to regenerate
them if the ruleset or map generator changes. The RESERVE PHASE still needs the client soldiers to
carry a weapon (BattlescapeGame::checkReservedTU reserves against getMainHandWeapon), which the
default skirmish squad does.

TWO TEST-ONLY HOOKS serve this file (minimal, deterministic, and neither changes the wire):
  * walk parameters on `battle_intent` (one function, two callers: the
    signature is extended, never forked), including the optional explicit
    `path` override the DENY PHASE needs to ship a deliberately-blocked plan;
    and
  * `battle_halt_walk {}`, a host one-shot consumed at the next step boundary.
`battle_reserve {mode,kneel}` rides along for the RESERVE PHASE, which cannot be
driven at all without setting each machine's own (machine-local, saveBlob-EXCLUDED)
reserve.

WHY THE ASSERTIONS HERE ARE NOT VACUOUS - the checks that would fail:
  * the OPEN-GROUND PHASE's per-step hash compare is EXACT on nine buckets
    after every single step. The applier reproduces the host's step through
    vanilla's own startWalking/keepWalking precisely because a hand-written
    one would miss `motionPoints` (inside the HASHED unitsStats bucket) and
    fail on step one.
  * the HUD PHASE reads the PAINTED NumberText values. Deleting the apply
    path's HUD refresh call makes them stale and the assert fails; asserting
    the model instead would not.
  * the HALT PHASE asserts the step evs emitted BEFORE the halt still stand
    AND that the restate's path is exactly that prefix - a "rewind"
    implementation fails both halves.
  * the RESERVE PHASE's control proves the reserve really bites on this unit
    at this TU before the host half is asserted, so "the host did not
    truncate" cannot pass because nothing would have truncated anyway.
  * the SAFE-LIST PHASE asserts the pending intent SURVIVES; with a
    `walk_steps` safe-list entry in place of `walk_step` the first step ev
    cancels it, which is the regression this phase guards against.

Run:  python tools/coop_test/repro_atom_walk.py
      (in its OWN shell invocation - one harness run at a time, machine-wide.)
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
from session import assert_hash_clean, assert_reveal_parity
from session import (battle_state, event_state, units_by_id, unit_of, last_walk,
                      pos_of, jpos, send_walk, walk_action_id, wait_walk_settled,
                      settle_reveal, walk_candidates, richest, pick_and_walk,
                      has_door_within, tile_is_open_ground, straight_runs,
                      living_non_players, min_dist_to, region_is_contact_free,
                      WALK_RUN)

COOP_SEAT_0 = 0
COOP_SEAT_1 = 1
FACTION_PLAYER = 0

# TU HEADROOM. A soldier has ~55 TU and a tile costs 4-8, so ONE actor cannot
# carry every phase - and an actor that runs dry produces a FIXTURE failure that
# looks exactly like a broken atom ("no walk could be ordered"). Each phase that
# spends TU therefore gets its own actor. Five leaves the host two soldiers of
# the default skirmish squad, which is what HOST-ORIGIN PHASE's host-origin walk needs.
SEAT1_SOLDIERS = 5

# Door-free radius around every lane tile (precalc_walk_fixture.py): a walk of
# up to WALK_RUN tiles plus vanilla's own one-tile door lookahead.
WALK_RUN = 3
FULL_TU = 255  # a battle_set_unit_state TU write is clamped to the unit's own maximum
WALK_DOOR_RADIUS = WALK_RUN + 2

# The contact margin precalc_walk_fixture.py applies when it bakes the
# FORMATION: every lane tile is at least session.MAX_VIEW_DISTANCE +
# WALK_CONTACT_MARGIN + 1 from every living non-player unit. MAX_VIEW_DISTANCE
# alone is the right cap for a ROTATION, which cannot move the actor; a walk
# can, so this asks for elbow room on top of it. A LARGE static margin rejects
# EVERY generation this map produces (observed nearest-alien distances
# 10.0 .. 32.6 over 15 boots), which would give a fixture that never runs, so
# the margin stays small and only guarantees room to manoeuvre.
WALK_CONTACT_MARGIN = 4

# Pinned seed + baked FORMATION (no runtime search). Regenerate with
#   python tools/coop_test/precalc_walk_fixture.py --seeds 40 --lane-len 11 --spacing 2
SEED = 1
FINGERPRINT = -4.48310638993e+18
Z = 0
D = (1, 0)            # lane direction (east)
LANE_LEN = 11
FORMATION = {  # slot -> (x, y) start tile; slots 0-4 = client soldiers (seat order), 5-6 = host
    0: (1, 0), 1: (1, 2), 2: (1, 4), 3: (1, 6), 4: (1, 8), 5: (1, 10), 6: (1, 12),
}

# The SAFE-LIST PHASE's busy window is the holder's REAL straight walk down its
# own lane, BLOCKER_WALK_STEPS tiles, at the client's walk dial
# BLOCKER_XCOM_DIAL with the host camera on the lane (on-screen pacing is 8
# frames x the dial per straight step). Measured over 3 boots: (2,4,0) ->
# (9,4,0), 28 TU, admitted -> complete 5.75-5.76 s; the phase's sequence is
# done 1.16 s after the send.
BLOCKER_WALK_STEPS = 7
BLOCKER_XCOM_DIAL = 100

# The RESERVE PREFIX PHASE's staged walk. Its walker starts on its FORMATION tile S and is ordered to
# S + PREFIX_LEN * D + PREFIX_SIDE. Pathfinding's straight-line route there (Pathfinding::bresenhamPath,
# tried before A*) steps sideways once, at step PREFIX_LEN // 2 + 1; with only the kneel reserve set, the
# client's own reserve lets PREFIX_STEPS steps through, so the prefix ends on
# S + PREFIX_STEPS * D + PREFIX_SIDE, and the straight-line route to that tile steps sideways at step
# PREFIX_STEPS // 2 + 1: the same length, different tiles. Each value with the precondition it must meet
# and how to pick the next one:
# PREFIX_SLOT: a client soldier that every earlier phase leaves on its FORMATION tile with its turn-start TU
#   (slot 4 is only the DENY PHASE walker, and both its walks are denied), with no unit on its lane or on
#   the row beside it. Next pick: another client slot that the phases before this one leave unmoved.
PREFIX_SLOT = 4
# PREFIX_SIDE: the sideways step, one tile toward the next lane. Precondition: every tile of the two rows
#   from S + D to the destination is open floor with no door part and no unit, and the route to every one of
#   them is a straight line at a uniform cost (path_probe: k steps, 4 TU each, 6 for the side step). Next
#   pick: the other side, (0, -1).
PREFIX_SIDE = (0, 1)
# PREFIX_LEN, PREFIX_STEPS: PREFIX_LEN // 2 + 1 <= PREFIX_STEPS < PREFIX_LEN and
#   PREFIX_STEPS // 2 != PREFIX_LEN // 2 (the side step lies inside the prefix, and the prefix's own route
#   puts it at another step), with the PREFIX_SIDE precondition holding out to PREFIX_LEN (on this seed's map
#   a wall west of x = 10 ends the straight line on these rows: the route to x = 10 and beyond detours, so
#   PREFIX_LEN <= 8). Next pick: the next PREFIX_STEPS that meets it, then the next shorter PREFIX_LEN.
PREFIX_LEN = 8
PREFIX_STEPS = 6
# PREFIX_TU: the walker's TU for the walk. The kneel reserve costs the kneel-down cost (4 TU) whatever the
#   weapon. Precondition: 4 + the cost of the first PREFIX_STEPS steps <= PREFIX_TU < 4 + the cost of the
#   first PREFIX_STEPS + 1 steps (open ground: 4 TU a straight step, 6 the side step, so 30 <= TU < 34),
#   and PREFIX_TU <= the walker's maximum TU. Next pick: the middle of that window.
PREFIX_TU = 32
KNEEL_DOWN_TU = 4
STEP_TU = 4
SIDE_STEP_TU = 6

SDLK_HOME = 278  # Options::keyBattleCenterUnit default
SDLK_TAB = 9     # Options::keyBattleNextUnit default

DIR_DX = [0, 1, 1, 1, 0, -1, -1, -1]
DIR_DY = [-1, -1, 0, 1, 1, 1, 0, -1]

# EXACT text, from bin/common/Language/en-US.yml and bin/standard/xcom1/
# Language/en-US.yml. Asserted as TEXT and never as an STR_ key: Language::
# getString() returns the KEY when the key is missing, so a key-shaped assert
# passes silently against a stale deploy copy.
STR_HALT_BLOCKED = "Move stopped - path blocked"
STR_DENY_PATH_CHANGED = "Order cancelled - path blocked"
STR_DENY_COST_CHANGED = "Order cancelled - cost changed"
STR_RESERVE_SNAP = "Time Units reserved for Snap Shot"
STR_RESERVE_AIMED = "Time Units reserved for Aimed Shot"

HOST_PLAYER = "HostPlayer"
CLIENT_PLAYER = "ClientPlayer"


# ----- small probes -------------------------------------------------------

def states(gc):
    return [s.replace("class OpenXcom::", "") for s in session.states(gc)]


def top_state(gc):
    st = states(gc)
    return st[-1] if st else None


def lobby(gc):
    return gc.cmd({"cmd": "lobby_state"})


def banner(gc):
    return battle_state(gc).get("coopWaitText", "")


def warning_text(gc):
    return battle_state(gc).get("warningText", "")


def tpos(j):
    return (j["x"], j["y"], j["z"])


def set_reserve(gc, mode=None, kneel=None):
    req = {"cmd": "battle_reserve"}
    if mode is not None:
        req["mode"] = mode
    if kneel is not None:
        req["kneel"] = kneel
    return gc.ok(req)


# ----- fixture bring-up (inline copy, test_feedback.py precedent) -------

def skirmish_host(host, port, player=HOST_PLAYER):
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
    host.ok({"cmd": "server_list_host"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv",
             "port": port, "player": player})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"))


def skirmish_client_at_browser(client):
    client.ok({"cmd": "open_new_battle"})
    client.wait_for("client new battle", lambda: session.has_state(client, "NewBattleState"))
    client.ok({"cmd": "newbattle_coop"})
    client.wait_for("client browser", lambda: session.has_state(client, "ServerList"))


def bring_up_lobby(host, client, port):
    host.spawn(); host.connect()
    client.spawn(); client.connect()

    skirmish_host(host, port)
    skirmish_client_at_browser(client)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": CLIENT_PLAYER})

    host.wait_for("host popup", lambda: session.has_state(host, "Profile"))
    client.wait_for("client popup", lambda: session.has_state(client, "Profile"))
    host.ok({"cmd": "profile_ok"})
    client.ok({"cmd": "profile_ok"})
    host.wait_for("start offered", lambda: lobby(host).get("buttonVisible") or None)


def bring_up_pinned_battle():
    """Boot the two-instance skirmish fixture on the PINNED seed,
    assert the map fingerprint, apply the corner placement, then
    teleport the seven player soldiers onto the baked FORMATION."""
    port = str(48436 + 1)
    host_dir = make_user_dir(f"repro_atom_walk_host_1")
    client_dir = make_user_dir(f"repro_atom_walk_client_1")
    host = GameClient("host", 49380 + 1 * 2, host_dir)
    client = GameClient("client", 49381 + 1 * 2, client_dir)
    seated = {}
    try:
        bring_up_lobby(host, client, port)
        session.drive_to_battlescape(host, client, seated, seat_count=SEAT1_SOLDIERS,
                                     pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": SEED}))

        st = battle_state(host)
        assert st["mapFingerprint"] == FINGERPRINT, (
            f"FIXTURE PREMISE BROKE: mapFingerprint {st['mapFingerprint']!r} != "
            f"{FINGERPRINT!r}")

        # Corner placement (byte-for-byte the test-command call
        # session.stage_open_ground_actor's own first step uses).
        players = [u for u in st["units"] if u.get("faction") == FACTION_PLAYER
                   and not u.get("isOut")]
        cx = sum(u["x"] for u in players) / len(players)
        cy = sum(u["y"] for u in players) / len(players)
        dr = host.cmd({"cmd": "find_doors", "limit": 1})
        mx, my = dr["mapSizeX"], dr["mapSizeY"]
        corner = ("S" if cy < my / 2.0 else "N") + ("E" if cx < mx / 2.0 else "W")
        opp = session._OPPOSITE_CORNER[corner]
        moves = []
        if any(u.get("faction") == session.FACTION_HOSTILE and not u.get("isOut")
               for u in st["units"]):
            moves.append({"cmd": "battle_teleport_all", "faction": "hostile",
                          "corner": corner, "facing": session._CORNER_FACING[corner]})
        if any(u.get("faction") == 2 and not u.get("isOut") for u in st["units"]):
            moves.append({"cmd": "battle_teleport_all", "faction": "neutral",
                          "corner": opp, "facing": session._CORNER_FACING[opp]})
        if moves:
            session.place_deterministic(host, client, moves, what="corner placement")

        # SLOT -> UNIT MAPPING. slots 0-4 = the client soldiers in seat order;
        # slots 5-6 = the first two live host seat-0 player soldiers by id.
        st = battle_state(host)
        units = units_by_id(st)
        soldier_to_unit = {u["soldierId"]: u["id"] for u in units.values()
                           if u.get("soldierId") is not None}
        client_ids = [u["id"] for u in units.values()
                      if u.get("coop") == COOP_SEAT_1 and not u.get("isOut")]
        assert len(client_ids) >= 5, (
            f"FIXTURE PREMISE BROKE: only {len(client_ids)} live seat-1 unit(s); "
            "this fixture needs 5")
        host_ids = sorted(u["id"] for u in units.values()
                          if u.get("coop") == COOP_SEAT_0 and u.get("isPlayerSoldier")
                          and not u.get("isOut"))
        slot_unit = {}
        for i in range(5):
            slot_unit[i] = soldier_to_unit[seated["soldierIds"][i]]
        slot_unit[5] = host_ids[0]
        slot_unit[6] = host_ids[1]
        assert len(slot_unit) == 7

        moves = [{"cmd": "battle_teleport_unit", "unit": slot_unit[s],
                  "x": FORMATION[s][0], "y": FORMATION[s][1], "z": Z, "dir": 2}
                 for s in range(7)]
        session.place_deterministic(host, client, moves, what="FORMATION")
        for s in range(7):
            u = unit_of(host, slot_unit[s])
            assert (u["x"], u["y"], u["z"]) == (FORMATION[s][0], FORMATION[s][1], Z), (
                f"FIXTURE PREMISE BROKE: slot {s} unit {slot_unit[s]} sits at "
                f"{(u['x'], u['y'], u['z'])}, expected {(FORMATION[s][0], FORMATION[s][1], Z)}")

        print(f"[repro_atom_walk] fixture qualifies (SEED={SEED}, slot_unit={slot_unit})")
        return host, client, slot_unit, seated["soldierIds"]
    except Exception:
        host.shutdown()
        client.shutdown()
        raise


# ----- walk driving -------------------------------------------------------

def lane_dest(host, unit_id, n):
    """The unit's CURRENT position + n*D (pure arithmetic, no scan). Asserts it
    lies within the unit's lane ."""
    u = unit_of(host, unit_id)
    assert abs(n) <= LANE_LEN, (
        f"lane_dest: n={n} exceeds LANE_LEN={LANE_LEN} for unit {unit_id}")
    return (u["x"] + D[0] * n, u["y"] + D[1] * n, u["z"])


def walk_lane(host, client, unit_id, what, n, min_steps=1, require_unhalted=True):
    """ONE send_walk to lane_dest(n); no iseq -> a failure naming the premise.
    Returns (hw, cw), the same shape every phase body's assertions expect."""
    dest = lane_dest(host, unit_id, n)
    prev = walk_action_id(host)
    resp = send_walk(client, unit_id, dest)
    pos = pos_of(unit_of(host, unit_id))
    assert resp.get("iseq"), (f"FIXTURE PREMISE BROKE: {what}: no route from {pos} to {dest}; "
                              f"reply={resp}")
    wait_walk_settled(host, client, prev)
    settle_reveal(host, client)
    hw, cw = last_walk(host), last_walk(client)
    halted = bool((hw.get("restate") or {}).get("halted"))
    if require_unhalted and halted:
        raise AssertionError(f"FIXTURE PREMISE BROKE: {what}: walk halted "
                             f"({(hw.get('restate') or {}).get('reason')!r}) unexpectedly")
    return hw, cw


def send_walk_outcome(host, client, actor_id, dest, timeout=20, **kw):
    """Send ONE walk intent and report what actually happened to it:

      ("nosend", resp)   nothing left this machine (no route, or the client's
                         own first-step reserve refusal);
      ("deny", lastDeny) the host answered bt_deny - which a drained actor
                         legitimately gets (`cost_changed`: the first step is no
                         longer affordable);
      ("walk", hostWalk) the walk ran to its completion restate.

    The distinction matters for the RESERVE PHASE, whose loops walk an actor
    DOWN to find the narrow TU window in which a reserve refuses. A denied
    intent opens no walk chain at all, so waiting for one would hang until the
    timeout (a `cost_changed` deny on a drained actor)."""
    prev = walk_action_id(host)
    resp = send_walk(client, actor_id, dest, **kw)
    if not resp.get("iseq"):
        return ("nosend", resp)
    iseq = resp["iseq"]
    deadline = time.time() + timeout
    while time.time() < deadline:
        hw = last_walk(host)
        if (hw.get("actionId", 0) != prev and hw.get("active") is False
                and hw.get("restate")):
            settle_reveal(host, client)
            return ("walk", last_walk(host))
        ld = event_state(client).get("lastDeny")
        if ld and ld.get("iseq") == iseq:
            return ("deny", ld)
        time.sleep(0.05)
    raise TimeoutError(f"walk intent iseq {iseq} for actor {actor_id} was neither "
                       f"executed nor denied within {timeout}s")


def assert_every_step_hashed(gc, expected, what):
    """EVERY `walk_step` ev carries h:{unitsStats}.

    Read off the event ring's own `h` flag, and load-bearing in a way an
    end-of-walk hash compare is not: the client VERIFIES each carried hash the
    moment it applies the ev (CoopHashCheck::verify, immediately after
    CoopDisplayQueue::onApplied), so an ev that carries no hash is verified
    against nothing and a per-tile divergence would survive to the end of the
    walk. The freeze check beside it is the other half - a verify that FAILED
    would have set desyncFrozen."""
    ring = gc.cmd({"cmd": "event_log", "tail": 80}).get("events", [])
    steps = [e for e in ring if e["kind"] == "walk_step"]
    assert len(steps) >= expected, (
        f"{what}: the event ring holds {len(steps)} walk_step entries, expected at "
        f"least {expected}")
    unhashed = [e for e in steps[-expected:] if not e.get("h")]
    assert not unhashed, (
        f"{what}: {len(unhashed)} walk_step ev(s) carried NO h:{{unitsStats}} - "
        f"{unhashed}. A hash on every step is the point of the per-step shape.")
    assert gc.cmd({"cmd": "battle_state"})["authority"]["desyncFrozen"] is False, (
        f"{what}: this machine is DESYNC-FROZEN - a per-step hash compare FAILED")


def walk_and_settle(host, client, actor_id, dest, what, **kw):
    """One admitted client walk, settled and fully flushed. Returns the HOST's
    and the CLIENT's own lastWalk records."""
    prev = walk_action_id(host)
    resp = send_walk(client, actor_id, dest, **kw)
    assert resp.get("iseq"), f"{what}: battle_intent walk did not ship: {resp}"
    wait_walk_settled(host, client, prev)
    settle_reveal(host, client)
    return last_walk(host), last_walk(client)


def assert_step_stream(hw, cw, what, expect_len=None, expect_halted=False):
    """The per-step walk contract, checked on BOTH machines' records."""
    for tag, w in (("host", hw), ("client", cw)):
        steps = w.get("steps") or []
        assert steps, f"{what}: the {tag} recorded NO walk_step events at all"
        for i, s in enumerate(steps):
            assert s["stepIndex"] == i, (
                f"{what}: {tag} step {i} carries stepIndex {s['stepIndex']} - the "
                "contract requires 0-based, +1 per emitted step ev")
        seqs = [s["seq"] for s in steps]
        assert all(b > a for a, b in zip(seqs, seqs[1:])), \
            f"{what}: {tag} step seqs are not strictly increasing: {seqs}"
        # every step's `to` must be one tile from the previous `from`
        for s in steps:
            assert tpos(s["to"]) != tpos(s["from"]), \
                f"{what}: {tag} step {s['stepIndex']} did not move ({s['from']})"

    hsteps = hw["steps"]
    csteps = cw["steps"]
    assert len(hsteps) == len(csteps), (
        f"{what}: host emitted {len(hsteps)} step ev(s) but the client applied "
        f"{len(csteps)} - one ev per EXECUTED step is the contract")
    for a, b in zip(hsteps, csteps):
        assert (a["stepIndex"], tpos(a["from"]), a["dir"], tpos(a["to"]),
                a["tuAfter"], a["enAfter"]) == \
               (b["stepIndex"], tpos(b["from"]), b["dir"], tpos(b["to"]),
                b["tuAfter"], b["enAfter"]), \
            f"{what}: host step {a} != client step {b}"

    if expect_len is not None:
        assert len(hsteps) == expect_len, (
            f"{what}: expected {expect_len} executed step(s), got {len(hsteps)}")

    for tag, w in (("host", hw), ("client", cw)):
        r = w.get("restate") or {}
        assert r, f"{what}: the {tag} has no completion restate"
        rpath = [tpos(p) for p in r["path"]]
        steps = [tpos(s["to"]) for s in w["steps"]]
        assert rpath == steps, (
            f"{what}: {tag}'s bt_action_end path {rpath} is not the FULL EXECUTED "
            f"path {steps} (the executed prefix verbatim, no retraction and no "
            "rewind)")
        fin = r["final"]
        assert tpos(fin["pos"]) == steps[-1], (
            f"{what}: {tag}'s final.pos {tpos(fin['pos'])} != the last step's "
            f"post-state {steps[-1]}")
        assert fin["tu"] == w["steps"][-1]["tuAfter"], (
            f"{what}: {tag}'s final.tu {fin['tu']} != the last step's tuAfter "
            f"{w['steps'][-1]['tuAfter']}")
        assert fin["energy"] == w["steps"][-1]["enAfter"], (
            f"{what}: {tag}'s final.energy {fin['energy']} != the last step's "
            f"enAfter {w['steps'][-1]['enAfter']}")
        if expect_halted is not None:
            assert bool(r["halted"]) is bool(expect_halted), (
                f"{what}: {tag}'s restate halted={r['halted']}, expected "
                f"{expect_halted}")
    assert cw["restate"]["agreesWithSteps"] is True, (
        f"{what}: the CLIENT reported that the completion restate does NOT agree "
        "with the step evs it applied (the client's re-verification failed)")


def assert_unit_parity(host, client, actor_id, what):
    hu = unit_of(host, actor_id)
    cu = unit_of(client, actor_id)
    for field in ("x", "y", "z", "tu", "energy", "direction", "kneeled",
                  "motionPoints", "status"):
        assert hu[field] == cu[field], (
            f"{what}: unit {actor_id} field '{field}' differs - host={hu[field]} "
            f"client={cu[field]}")
    return hu, cu


def event_kinds_since(gc, tail=60):
    return [e["kind"] for e in gc.cmd({"cmd": "event_log", "tail": tail}).get("events", [])]


# ----- PHASES -------------------------------------------------------------

def phase_open_ground(host, client, actor_id):
    """OPEN-GROUND PHASE + the per-step hash. Runs one step at a time so
    assert_hash_clean() lands AFTER EVERY STEP, which is the whole point of
    the per-step h:{unitsStats}."""
    actor = unit_of(host, actor_id)
    before_tu = actor["tu"]
    before_en = actor["energy"]
    t0 = time.time()

    executed = []
    for k in range(1, 3):
        # Leg 1 may have to leave the Skyranger; after that the actor is on
        # open ground and the legs stay SHORT, so the actor keeps TU for
        # MULTI-STEP PHASE's multi-step walk.
        got = walk_lane(host, client, actor_id, f"OPEN-GROUND PHASE leg {k}",
                        3 if k == 1 else 2)
        assert got is not None, f"OPEN-GROUND PHASE: no walk could be ordered for leg {k}"
        hw, cw = got
        assert_step_stream(hw, cw, f"OPEN-GROUND PHASE leg {k}")
        n = len(hw["steps"])
        executed.extend(tpos(s["to"]) for s in hw["steps"])
        # The per-step hash is what localises a desync to a TILE.
        # Two assertions, because they cover different failures - see
        # assert_every_step_hashed()'s own docstring.
        assert_every_step_hashed(client, n, f"OPEN-GROUND PHASE leg {k}")
        assert_hash_clean(host, client, full=True,
                          what=f"after OPEN-GROUND PHASE walk leg {k} ({n} step(s))")
        assert_unit_parity(host, client, actor_id, f"after OPEN-GROUND PHASE leg {k}")

    elapsed = time.time() - t0
    hu = unit_of(host, actor_id)
    assert pos_of(hu) == executed[-1], (
        f"OPEN-GROUND PHASE: the actor ended at {pos_of(hu)}, but the last emitted step said "
        f"{executed[-1]}")
    assert hu["tu"] < before_tu, "OPEN-GROUND PHASE: the walk spent no TU"
    assert hu["motionPoints"] > 0, (
        "OPEN-GROUND PHASE: motionPoints never moved - BattleUnit::keepWalking() bumps them at "
        "every completed step and they are INSIDE the hashed unitsStats bucket, so a "
        "zero here means the steps were not real")
    print(f"PASS OPEN-GROUND PHASE: unit {actor_id} walked {len(executed)} tile(s) "
          f"{pos_of(actor)} -> {pos_of(hu)}, TU {before_tu} -> {hu['tu']}, "
          f"energy {before_en} -> {hu['energy']}, motionPoints {hu['motionPoints']}, "
          f"per-step hash clean on ALL buckets after every step "
          f"({elapsed:.2f}s of battle-phase wall clock)")
    return elapsed


def phase_multi_step(host, client, actor_id):
    """The multi-step half of OPEN-GROUND PHASE: ONE intent, several executed steps, so
    "one ev per step, strictly increasing stepIndex" is asserted on a real
    multi-step stream rather than inferred from single-step legs."""
    t0 = time.time()
    got = walk_lane(host, client, actor_id, "MULTI-STEP PHASE", 3, min_steps=2)
    elapsed = time.time() - t0
    hw, cw = got if got else (None, None)
    assert hw is not None and len(hw["steps"]) >= 2, (
        "MULTI-STEP PHASE: no candidate destination produced a MULTI-STEP walk - "
        "'one ev per step, strictly increasing stepIndex' needs more than one step "
        "to be a real statement. FIXTURE failure.")

    n = len(hw["steps"])
    assert_step_stream(hw, cw, "MULTI-STEP PHASE", expect_len=n)
    assert n == hw["plannedLen"], (
        f"MULTI-STEP PHASE: the host executed {n} of {hw['plannedLen']} planned step(s) "
        "without halting")
    assert_every_step_hashed(client, n, "MULTI-STEP PHASE")
    assert_hash_clean(host, client, full=True, what="after the MULTI-STEP PHASE multi-step walk")
    assert_unit_parity(host, client, actor_id, "after MULTI-STEP PHASE")
    print(f"PASS MULTI-STEP PHASE: ONE intent -> {n} walk_step ev(s) with stepIndex "
          f"0..{n - 1}, each carrying h:{{unitsStats}}, completion restate carrying "
          f"the full executed path {[tpos(s['to']) for s in hw['steps']]}, all buckets "
          f"EQUAL ({elapsed:.2f}s battle-phase)")
    return elapsed


def phase_hud(host, client, actor_id):
    """Asserted on the PAINTED NumberText values."""
    # Select the actor on the CLIENT so its numbers are the ones on the strip.
    for _ in range(12):
        if battle_state(client).get("selectedId") == actor_id:
            break
        client.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_TAB})
        time.sleep(0.15)
    assert battle_state(client).get("selectedId") == actor_id, (
        "HUD PHASE: could not TAB the client's selection onto the actor - the HUD "
        "proof needs the walking unit to be the one the strip is showing")

    cs0 = battle_state(client)
    hud0 = cs0["hud"]
    u0 = units_by_id(cs0)[actor_id]
    assert hud0["tu"] == u0["tu"], (
        f"HUD PHASE PRECONDITION: the client's painted TU {hud0['tu']} already "
        f"disagrees with the model {u0['tu']} before the walk")

    got = walk_lane(host, client, actor_id, "HUD PHASE HUD walk", 1)
    assert got is not None, "HUD PHASE: no walk could be ordered for the HUD proof"
    hw, cw = got
    assert_step_stream(hw, cw, "HUD PHASE")

    cs1 = battle_state(client)
    hud1 = cs1["hud"]
    u1 = units_by_id(cs1)[actor_id]
    assert u1["tu"] < u0["tu"], "HUD PHASE: the walk spent no TU, so the HUD has " \
                                "nothing to have refreshed"
    assert hud1["tu"] == u1["tu"], (
        f"HUD PHASE: the client's PAINTED TU number is {hud1['tu']} but the "
        f"unit now holds {u1['tu']} - the apply path did not call "
        "updateSoldierInfo(false), which is the whole of the HUD refresh")
    assert hud1["energy"] == u1["energy"], (
        f"HUD PHASE: painted energy {hud1['energy']} != model "
        f"{u1['energy']}")
    assert hud1["tu"] != hud0["tu"], (
        f"HUD PHASE: the painted TU did not change at all ({hud0['tu']}) - the "
        "assertion above would then hold for the wrong reason")
    # The client runs with checkFOV=false, so it authored no fog.
    assert_reveal_parity(host, client, "after the HUD PHASE walk")
    print(f"PASS HUD PHASE: the client's PAINTED HUD numbers followed the "
          f"applied walk within one pump tick - TU {hud0['tu']} -> {hud1['tu']}, "
          f"energy {hud0['energy']} -> {hud1['energy']}, fog parity unchanged")


def phase_halt(host, client, actor_id):
    """A halt keeps the executed steps (no rewind) + the halt presenter."""
    dest = lane_dest(host, actor_id, 3)

    prev = walk_action_id(host)
    # ARMED BEFORE THE SEND, deliberately. The intent travels over the game's
    # own TCP lane while battle_halt_walk goes straight to the host's
    # TestServer, so arming afterwards is a race the walk usually wins. The
    # latch is one-shot and idempotent.
    host.ok({"cmd": "battle_halt_walk"})
    resp = send_walk(client, actor_id, dest)
    if not resp.get("iseq"):
        raise AssertionError(
            f"FIXTURE PREMISE BROKE: HALT PHASE: no route from "
            f"{pos_of(unit_of(host, actor_id))} to {dest}; reply={resp}")
    wait_walk_settled(host, client, prev)
    settle_reveal(host, client)
    hw, cw = last_walk(host), last_walk(client)
    assert hw is not None and hw["plannedLen"] >= 2, (
        "HALT PHASE: no candidate destination produced a MULTI-STEP plan - a halt can "
        "only be observed on a walk with something left to halt. FIXTURE failure.")

    hsteps = hw["steps"]
    assert 0 < len(hsteps) < hw["plannedLen"], (
        f"HALT PHASE: the walk executed {len(hsteps)} of {hw['plannedLen']} planned "
        "step(s) - the halt hook must stop it AFTER at least one step and BEFORE "
        "the last")
    assert_step_stream(hw, cw, "HALT PHASE", expect_len=len(hsteps), expect_halted=True)

    r = hw["restate"]
    assert r["reason"] in ("blocked", "no_tu", "no_energy", "spot", "reaction",
                           "prox", "fall", "unit_down"), (
        f"HALT PHASE: restate reason {r['reason']!r} is not one of the frozen "
        "halt enum values")
    assert r["reason"] == "blocked", (
        f"HALT PHASE: expected the halt hook to report 'blocked', got {r['reason']!r}")
    executed = [tpos(s["to"]) for s in hsteps]
    hu = unit_of(host, actor_id)
    assert pos_of(hu) == executed[-1], (
        f"HALT PHASE: the unit is at {pos_of(hu)} but the last emitted step said "
        f"{executed[-1]} - a halt must not rewind")
    assert banner(client) == STR_HALT_BLOCKED, (
        f"HALT PHASE: the ORDERING seat's banner is {banner(client)!r}, expected "
        f"{STR_HALT_BLOCKED!r}. A raw STR_ key here means the deployed "
        "bin/x64/Release/common/Language copy is stale; the wrong wording "
        "means the halt was presented through the CANCEL table, which must "
        "never happen - a halted walk is not a cancelled order.")
    assert banner(host) != STR_HALT_BLOCKED, (
        "HALT PHASE: the OBSERVING machine printed the ordering seat's halt message - "
        "it shows only on the ordering seat")
    assert_hash_clean(host, client, full=True, what="after the HALT PHASE halted walk")
    assert_unit_parity(host, client, actor_id, "after HALT PHASE")
    print(f"PASS HALT PHASE: battle_halt_walk stopped the walk after {len(hsteps)} of "
          f"{hw['plannedLen']} step(s); the emitted step evs STAND, the restate carries the "
          f"executed prefix {executed} with halted=True reason={r['reason']!r}, the "
          f"ordering seat shows {STR_HALT_BLOCKED!r}, all buckets EQUAL")


def phase_denies(host, client, slot4_id, slot0_id):
    """The two deny paths the host's walk validator owns, each observed once."""
    # slot 0 becomes the path_changed blocker; record its lane tile so the SECOND
    # teleport can move it back off slot 4's lane before the cost_changed half -
    # otherwise slot 4's next tile stays occupied and no intent can ship.
    slot0_home = pos_of(unit_of(host, slot0_id))
    # --- path_changed: a plan through an OCCUPIED tile -------------------
    block_dest = lane_dest(host, slot4_id, 1)
    session.place_deterministic(
        host, client,
        [{"cmd": "battle_teleport_unit", "unit": slot0_id,
          "x": block_dest[0], "y": block_dest[1], "z": block_dest[2], "dir": 2}],
        what="DENY PHASE path_changed blocker placement")
    walker = unit_of(host, slot4_id)
    blocker = unit_of(host, slot0_id)

    walks_before = walk_action_id(host)
    resp = send_walk(client, walker["id"], pos_of(blocker), path=[pos_of(blocker)])
    assert resp.get("iseq"), f"DENY PHASE: the blocked-plan intent did not ship: {resp}"
    iseq = resp["iseq"]

    def denied():
        ld = event_state(client).get("lastDeny")
        return ld if ld and ld.get("iseq") == iseq else None
    ld = client.wait_for("deny(path_changed)", denied, timeout=15)
    assert ld["reason"] == "path_changed", (
        f"DENY PHASE: expected reason 'path_changed' for a plan through the tile unit "
        f"{blocker['id']} is standing on, got {ld}")
    assert banner(client) == STR_DENY_PATH_CHANGED, (
        f"DENY PHASE: banner {banner(client)!r}, expected {STR_DENY_PATH_CHANGED!r}")
    assert walk_action_id(host) == walks_before, (
        "DENY PHASE: the host OPENED a walk chain for a denied intent - a deny must "
        "mint no actionId and stream nothing (an intent is executed at admission or denied)")
    assert pos_of(unit_of(host, walker["id"])) == pos_of(walker), (
        "DENY PHASE: the denied walk moved the unit anyway")
    print(f"PASS DENY PHASE path_changed: a plan through the tile of unit {blocker['id']} was denied "
          f"path_changed, nothing was emitted, the unit did not move")

    # SECOND teleport: move the blocker back to its own lane tile so
    # slot 4's next tile is free for the cost_changed walk to ship.
    session.place_deterministic(
        host, client,
        [{"cmd": "battle_teleport_unit", "unit": slot0_id,
          "x": slot0_home[0], "y": slot0_home[1], "z": slot0_home[2], "dir": 2}],
        what="DENY PHASE restore blocker to its lane")

    # --- cost_changed: a stale basis ------------------------------------
    actor = unit_of(host, slot4_id)
    dest = lane_dest(host, slot4_id, 1)
    resp = send_walk(client, slot4_id, dest, tu_basis=999)
    assert resp and resp.get("iseq"), \
        f"DENY PHASE: the stale-basis intent did not ship: {resp}"
    iseq = resp["iseq"]

    def denied2():
        ld = event_state(client).get("lastDeny")
        return ld if ld and ld.get("iseq") == iseq else None
    ld = client.wait_for("deny(cost_changed)", denied2, timeout=15)
    assert ld["reason"] == "cost_changed", (
        f"DENY PHASE: expected reason 'cost_changed' for tuBasisOverride=999, got {ld}")
    assert banner(client) == STR_DENY_COST_CHANGED, (
        f"DENY PHASE: banner {banner(client)!r}, expected {STR_DENY_COST_CHANGED!r}")
    assert pos_of(unit_of(host, slot4_id)) == pos_of(actor), (
        "DENY PHASE: the cost_changed-denied walk moved the unit anyway")
    assert_hash_clean(host, client, full=True, what="after the DENY PHASE denies")
    print("PASS DENY PHASE cost_changed: tuBasisOverride=999 denied cost_changed, unit unmoved, "
          "all buckets EQUAL after both denies")


def reserve_probe(host, client, actor_id, mode, radius):
    """ONE reserve probe on @a actor_id: set THIS machine's reserve to @a mode
    and try a walk to a destination @a radius tiles away. Reports which branch
    of the reserve rule (if any) the client's own check took:

      ("refused",   out)  the FIRST step violates, nothing shipped;
      ("truncated", out)  a step k>1 violates, a k-1 prefix shipped;
      ("walk",      out)  the reserve allowed the whole plan (TU still too high);
      ("deny",      out)  the host denied it - on a drained actor that is
                          `cost_changed`, the deny for a first step that is no
                          longer affordable;
      ("nocand",   None)  nowhere left to walk.

    WHY THE SEARCH EXISTS AT ALL, and why it is not a fixture smell: vanilla's
    reserve refuses inside a NARROW TU WINDOW and not below it.
    BattlescapeGame::checkReservedTU's own early-out - "current TU is less than
    required for reserved shoot, we can't reserve anything" - returns TRUE
    (allow) once the reserve cost alone exceeds the unit's TU, and that early-out
    is live exactly when justChecking is FALSE, which is how vanilla calls it for
    a first step and how the client's walk check calls it too. So the window is
    [reserveCost, reserveCost + stepCost), one step wide, and a walk-down in
    whole-tile increments can step straight over it. The probe therefore sweeps
    actors and reserve MODES rather than assuming a TU number - asserting a
    hard-coded TU level would be asserting arithmetic, not the rule."""
    set_reserve(client, mode=mode)
    ev0 = event_state(client)
    if radius == 1:
        cands = [lane_dest(host, actor_id, 1), lane_dest(host, actor_id, -1)]
    else:
        cands = [lane_dest(host, actor_id, radius)]
    for dest in cands:
        out = send_walk_outcome(host, client, actor_id, dest)
        ev1 = event_state(client)
        if ev1["coopWalkReserveRefusals"] > ev0["coopWalkReserveRefusals"]:
            return ("refused", out)
        if ev1["coopWalkReserveTruncations"] > ev0["coopWalkReserveTruncations"]:
            return ("truncated", out,
                    ev0["coopWalkReserveTruncations"],
                    ev1["coopWalkReserveTruncations"])
        if out[0] == "walk":
            return ("walk", out)
        if out[0] == "deny":
            return ("deny", out)
    return ("nocand", None)


def phase_reserve_refusal(host, client, client_ids):
    """The reserve refusal: a FIRST-step reserve violation sends NO intent at
    all and shows the LOCAL VANILLA refusal.

    It is also this phase's own CONTROL: a refusal that really happens proves the
    reserve BITES on this unit at this TU, which is what stops the RESERVE
    TRUNCATION PHASE's "the host did not truncate" from passing because nothing
    would have truncated anyway."""
    set_reserve(host, mode="none", kneel=False)
    set_reserve(client, mode="none", kneel=False)

    found = None
    # Every probe of the search, for the failure message: (unit, weapon, reserve
    # mode, [(TU before the probe, outcome), ...]).
    trail = []
    # highest-TU actor first; each walk-down below starts from the actor's full TU.
    for actor_id in sorted(client_ids, key=lambda u: -unit_of(host, u)["tu"]):
        for mode in ("aimed", "snap"):
            # The window is reached by walking an actor DOWN, so the walk-down starts
            # from the actor's own full TU, set on both machines (hash-gated). The TU
            # the earlier phases leave varies per boot, and an actor already below its
            # reserve cost can never be walked into the window: the first step's
            # early-out allows it and walking only lowers TU. From full TU (the reserve
            # cost is a share of it) every walk the client's own reserve allows keeps
            # the TU at or above the cost, so the walk-down ends in the refusal unless
            # the weapon reserves nothing for this mode.
            session.place_deterministic(
                host, client,
                [{"cmd": "battle_set_unit_state", "unit": actor_id, "tu": FULL_TU}],
                what=f"RESERVE REFUSAL PHASE unit {actor_id} full TU before the {mode} walk-down")
            probes = []
            trail.append((actor_id, unit_of(host, actor_id).get("weapon"), mode, probes))
            for _ in range(14):
                ev_before = event_state(client)
                host_seq_before = event_state(host)["lastSeqEmitted"]
                warn_before = warning_text(client)
                tu_before = unit_of(host, actor_id)["tu"]
                # reserve_probe() returns a 4-tuple on its "truncated" branch and
                # a 2-tuple on every other branch, so read it by index: unpacking
                # straight into `kind, out` raises "ValueError: too many values to
                # unpack" whenever "truncated" fires here (rare - this call uses
                # radius=1, and truncation needs a violation at step k>1, so only
                # a one-tile destination requiring a multi-step detour hits it).
                # phase_reserve_truncation reads the 4-tuple the same way.
                probe = reserve_probe(host, client, actor_id, mode, radius=1)
                kind, out = probe[0], probe[1]
                probes.append((tu_before, kind))
                if kind == "refused":
                    found = (actor_id, mode, out[1], ev_before, host_seq_before,
                             warn_before)
                    break
                if kind in ("deny", "nocand"):
                    break   # this actor is spent (or boxed in) - try the next
            if found:
                break
        if found:
            break

    assert found is not None, (
        "RESERVE REFUSAL PHASE: no client actor could be walked into the TU window where its "
        "OWN reserve refuses the FIRST step - see reserve_probe()'s docstring for "
        "why that window is one step wide. FIXTURE failure, and with it the CONTROL "
        "that keeps RESERVE TRUNCATION PHASE honest. Probes (unit, weapon, reserve, "
        f"[(TU before the probe, outcome)]): {trail}")
    actor_id, mode, resp, ev_before, host_seq_before, warn_before = found
    ev_after = event_state(client)

    assert not resp.get("iseq"), (
        f"RESERVE REFUSAL PHASE: an intent WAS shipped (iseq {resp.get('iseq')}) even though "
        "the client's own reserve refuses the first step - NOTHING may go on the "
        "wire")
    assert ev_after["lastSeqEmitted"] == ev_before["lastSeqEmitted"], (
        "RESERVE REFUSAL PHASE: the client's own emit counter moved")
    assert event_state(host)["lastSeqEmitted"] == host_seq_before, (
        "RESERVE REFUSAL PHASE: the HOST emitted something, so an intent did reach it")
    assert ev_after["inFlight"] in (None, {}), (
        f"RESERVE REFUSAL PHASE: the client is holding an in-flight intent: {ev_after['inFlight']}")

    want = STR_RESERVE_AIMED if mode == "aimed" else STR_RESERVE_SNAP
    wt = warning_text(client)
    assert wt == want, (
        f"RESERVE REFUSAL PHASE: the LOCAL VANILLA refusal reads {wt!r}, expected {want!r} (it "
        f"was {warn_before!r} before). The client must show vanilla's "
        "OWN reserve refusal here, and it is raised by the very "
        "checkReservedTU(justChecking=false) call that returns false - so a wrong "
        "or absent string means the client did not run vanilla's predicate.")
    print(f"PASS RESERVE REFUSAL PHASE (and the CONTROL for the RESERVE TRUNCATION PHASE): with THIS machine's reserve "
          f"set to {mode!r}, unit {actor_id} at TU {unit_of(host, actor_id)['tu']} "
          f"refused its own first step - refusals "
          f"{ev_before['coopWalkReserveRefusals']} -> "
          f"{ev_after['coopWalkReserveRefusals']}, NOTHING shipped, the host's emit "
          f"counter unmoved, and the LOCAL vanilla refusal {wt!r} on screen")
    set_reserve(client, mode="none")


def phase_reserve_truncation(host, client, client_ids):
    """The reserve's k>1 half + the per-machine reserve proof: the client's own
    k-1 prefix must be admitted and executed IN FULL, IDENTICALLY under two
    DIFFERENT host reserve settings.

    Each run gets its own actor, walked down from full TU. A truncation only
    exists just above the narrow TU window the RESERVE REFUSAL PHASE documents,
    and an actor below its reserve cost reserves nothing."""
    results = []
    used = set()
    for run_idx, host_mode in enumerate(("none", "aimed"), start=1):
        set_reserve(host, mode=host_mode)
        set_reserve(client, mode="none")

        found = None
        # Every probe of the search, for the failure message: (unit, weapon, reserve mode,
        # [(TU before the probe, outcome), ...]).
        trail = []
        # highest-TU actor first, re-evaluated per run: a truncation only exists
        # just above the narrow TU window, and every walk-down starts from full TU.
        for actor_id in sorted([i for i in client_ids if i not in used],
                               key=lambda u: -unit_of(host, u)["tu"]):
            for mode in ("aimed", "snap"):
                # From full TU, as in the RESERVE REFUSAL PHASE and for its reason: an actor below its reserve
                # cost reserves nothing, so it walks its whole plan and never reaches the window.
                session.place_deterministic(
                    host, client,
                    [{"cmd": "battle_set_unit_state", "unit": actor_id, "tu": FULL_TU}],
                    what=f"RESERVE TRUNCATION PHASE unit {actor_id} full TU before the {mode} walk-down")
                probes = []
                trail.append((actor_id, unit_of(host, actor_id).get("weapon"), mode, probes))
                for _ in range(14):
                    tu_before = unit_of(host, actor_id)["tu"]
                    probe = reserve_probe(host, client, actor_id, mode,
                                          radius=WALK_RUN)
                    kind, out = probe[0], probe[1]
                    probes.append((tu_before, kind))
                    if kind == "truncated":
                        assert out[0] == "walk", (
                            f"RESERVE TRUNCATION PHASE run {run_idx}: the client truncated the plan "
                            f"but the host answered {out[0]}: {out[1]}")
                        found = (actor_id, mode, out[1], last_walk(client),
                                 probe[2], probe[3])
                        break
                    if kind == "refused":
                        # The walk-down stepped over the window to the first step's refusal: one step's TU
                        # more affords that first step and not the whole plan.
                        session.place_deterministic(
                            host, client,
                            [{"cmd": "battle_set_unit_state", "unit": actor_id, "tu": tu_before + STEP_TU}],
                            what=f"RESERVE TRUNCATION PHASE unit {actor_id} one step above its refusal")
                        continue
                    if kind in ("deny", "nocand"):
                        break
                if found:
                    break
            if found:
                break
        assert found is not None, (
            f"RESERVE TRUNCATION PHASE run {run_idx}: no client actor could be walked into the TU "
            "window where its OWN reserve truncates a multi-step plan - FIXTURE "
            "failure (see reserve_probe()'s docstring on the window). Probes (unit, weapon, "
            f"reserve, [(TU before the probe, outcome)]): {trail}")
        actor_id, mode, hw, cw, trunc_before, trunc_after = found
        used.add(actor_id)

        assert_step_stream(hw, cw, f"RESERVE TRUNCATION PHASE run {run_idx}", expect_halted=False)
        executed = [tpos(s["to"]) for s in hw["steps"]]
        # THE TRUNCATION IS THE CLIENT'S OWN COUNTER, asserted here rather than
        # inferred from the path length. A GEOMETRIC claim would be WRONG: a
        # route to a tile N tiles away (Chebyshev) can be LONGER than N
        # steps, because Pathfinding routes around hulls and down ramps - a
        # 5-step execution toward a 3-tile destination is a perfectly ordinary
        # FULL plan, not a prefix (observed). The counter is the direct reading
        # of the reserve's k>1 branch and admits no such ambiguity.
        assert trunc_after == trunc_before + 1, (
            f"RESERVE TRUNCATION PHASE run {run_idx}: the client's own truncation counter went "
            f"{trunc_before} -> {trunc_after}; the reserve's k>1 branch is what this run "
            "exists to observe")
        assert len(executed) > 0, (
            f"RESERVE TRUNCATION PHASE run {run_idx}: the truncated prefix executed no steps")
        assert len(executed) == hw["plannedLen"], (
            f"RESERVE TRUNCATION PHASE run {run_idx}: the HOST executed {len(executed)} of the "
            f"{hw['plannedLen']} step(s) the CLIENT shipped - the host must execute "
            "the client's prefix IN FULL")
        assert hw["restate"]["halted"] is False, (
            f"RESERVE TRUNCATION PHASE run {run_idx}: the HOST halted a walk whose plan the CLIENT "
            f"had already shortened for its own reserve - with the host's reserve set "
            f"to '{host_mode}' this is exactly the failure where the host applies "
            "ITS reserve to a client-origin walk")
        assert_hash_clean(host, client, full=True,
                          what=f"after RESERVE TRUNCATION PHASE run {run_idx} (host reserve={host_mode})")
        results.append((host_mode, actor_id, mode, executed))
        print(f"PASS RESERVE TRUNCATION PHASE run {run_idx}: with the HOST's reserve set to "
              f"'{host_mode}' and the CLIENT's to {mode!r}, unit {actor_id}'s own "
              f"reserve TRUNCATED the plan (counter {trunc_before} -> {trunc_after}) "
              f"and the {len(executed)}-step prefix it shipped was ADMITTED and "
              f"executed IN FULL ({executed}), unhalted")

    set_reserve(host, mode="none")
    set_reserve(client, mode="none")
    modes = [r[0] for r in results]
    assert modes == ["none", "aimed"], modes
    print(f"PASS RESERVE TRUNCATION PHASE: the admitted result was IDENTICAL under two DIFFERENT "
          f"host reserve settings {modes} - every shipped prefix executed IN FULL and "
          f"unhalted, which is the per-machine reserve contract: "
          f"'the host does not apply ITS reserve to a client-origin walk'")


def phase_reserve_prefix(host, client, actor_id):
    """A walk the client's OWN reserve shortened is admitted and executed tile for tile even
    when the host's own route to the prefix's last tile is a different route of the same length:
    the host checks the prefix against its route to the CLICKED destination (the call the client
    made), never against a fresh route to the prefix's end. The walker is restored afterwards
    (tile, facing, TU), so the phases after this one start from the same state."""
    what = "RESERVE PREFIX PHASE"
    home = unit_of(host, actor_id)
    start = pos_of(home)
    assert start == (FORMATION[PREFIX_SLOT][0], FORMATION[PREFIX_SLOT][1], Z), (
        f"FIXTURE PREMISE BROKE: {what}: unit {actor_id} sits at {start}, not on its FORMATION "
        f"tile {FORMATION[PREFIX_SLOT]}")
    side_at = PREFIX_LEN // 2 + 1

    def route_tile(k, side_step):
        s = 1 if k >= side_step else 0
        return (start[0] + D[0] * k + PREFIX_SIDE[0] * s,
                start[1] + D[1] * k + PREFIX_SIDE[1] * s, start[2])

    dest = route_tile(PREFIX_LEN, side_at)
    want = [route_tile(k, side_at) for k in range(1, PREFIX_STEPS + 1)]
    other = [route_tile(k, PREFIX_STEPS // 2 + 1) for k in range(1, PREFIX_STEPS + 1)]
    assert want[-1] == other[-1] and want != other, (
        f"{what}: PREFIX_LEN / PREFIX_STEPS do not stage a tie: {want} vs {other}")

    # Both rows open, no door, nobody on them.
    st = battle_state(host)
    occupied = {pos_of(u) for u in st["units"] if not u.get("isOut")} - {start}
    box = [route_tile(k, s) for k in range(1, PREFIX_LEN + 1) for s in (0, PREFIX_LEN + 1)]
    xs = [t[0] for t in box]
    ys = [t[1] for t in box]
    rows = session.tile_scan(host, min(xs), max(xs), min(ys), max(ys), Z, Z, doors=True)
    shut = [t for t in box if not session.scan_is_open_ground(rows, t, occupied)]
    assert not shut, (
        f"FIXTURE PREMISE BROKE: {what}: tile(s) {shut} are not open ground (floor, no door, no unit)")
    # Every route the row relies on is a straight line at a uniform cost: k steps, STEP_TU each, plus
    # SIDE_STEP_TU - STEP_TU for the side step.
    for k in range(1, PREFIX_LEN + 1):
        for s, extra in ((PREFIX_LEN + 1, 0), (0, SIDE_STEP_TU - STEP_TU)):
            t = route_tile(k, s)
            r = host.ok({"cmd": "path_probe", "unit": actor_id, "x": t[0], "y": t[1], "z": t[2]})
            assert r["reachable"] and r["steps"] == k and r["tuCost"] == k * STEP_TU + extra, (
                f"FIXTURE PREMISE BROKE: {what}: the route from {start} to {t} is {r['steps']} step(s) for "
                f"{r['tuCost']} TU (reachable {r['reachable']}), not a straight line of {k} step(s) for "
                f"{k * STEP_TU + extra} TU")

    session.place_deterministic(
        host, client, [{"cmd": "battle_set_unit_state", "unit": actor_id, "tu": PREFIX_TU}],
        what=f"{what} unit {actor_id} TU {PREFIX_TU}")
    assert unit_of(host, actor_id)["tu"] == PREFIX_TU, (
        f"FIXTURE PREMISE BROKE: {what}: unit {actor_id}'s maximum TU is below {PREFIX_TU}")
    set_reserve(host, mode="none", kneel=False)
    set_reserve(client, mode="none", kneel=True)
    ev0 = event_state(client)
    out = send_walk_outcome(host, client, actor_id, dest)
    ev1 = event_state(client)
    set_reserve(client, mode="none", kneel=False)

    assert ev1["coopWalkReserveTruncations"] == ev0["coopWalkReserveTruncations"] + 1, (
        f"{what}: the client's own reserve did not shorten the walk to {dest} (truncations "
        f"{ev0['coopWalkReserveTruncations']} -> {ev1['coopWalkReserveTruncations']}, outcome {out[0]})")
    assert out[0] == "walk", (
        f"{what}: the client's own reserve shortened the walk to {dest} to a prefix and the host "
        f"answered {out[0]}: {out[1]} - the prefix ends on {want[-1]}, which the host reaches by "
        f"{other} on its own, and the shipped prefix {want} must be checked against the route to {dest}")
    hw, cw = out[1], last_walk(client)
    assert_step_stream(hw, cw, what, expect_len=PREFIX_STEPS, expect_halted=False)
    executed = [tpos(s["to"]) for s in hw["steps"]]
    assert executed == want, (
        f"{what}: the host walked {executed}; the straight-line route to {dest} begins {want}")
    assert hw["plannedLen"] == PREFIX_STEPS, (
        f"{what}: the host planned {hw['plannedLen']} step(s), the client shipped {PREFIX_STEPS}")
    assert_every_step_hashed(client, PREFIX_STEPS, what)
    hu, cu = assert_unit_parity(host, client, actor_id, f"after the {what} walk")
    assert pos_of(hu) == want[-1], f"{what}: unit {actor_id} ended on {pos_of(hu)}, not {want[-1]}"
    tus = [PREFIX_TU] + [s["tuAfter"] for s in hw["steps"]]
    step_costs = [a - b for a, b in zip(tus, tus[1:])]
    charged = PREFIX_TU - hu["tu"]
    assert charged == sum(step_costs) and hu["tu"] >= KNEEL_DOWN_TU, (
        f"{what}: the walk charged {charged} TU (steps {step_costs}) and left {hu['tu']}; the client's "
        f"kneel reserve ({KNEEL_DOWN_TU} TU) let exactly these steps through")
    assert_hash_clean(host, client, full=True, what=f"after the {what} walk")
    print(f"PASS {what}: the client's kneel reserve shortened unit {actor_id}'s walk to {dest} to "
          f"{PREFIX_STEPS} step(s) ending on {want[-1]} (the host's own route there is {other}); the host "
          f"admitted it and walked {executed}, {charged} TU charged, all buckets EQUAL")

    session.place_deterministic(
        host, client,
        [{"cmd": "battle_teleport_unit", "unit": actor_id,
          "x": start[0], "y": start[1], "z": start[2], "dir": home["direction"]},
         {"cmd": "battle_set_unit_state", "unit": actor_id, "tu": home["tu"]}],
        what=f"{what} restore unit {actor_id}")


def set_client_xcom_dial(host, client, value):
    """The CLIENT's walk dial (the host paces a walk by the WALKER's seat
    dial). Waits until both machines' seat tables hold it."""
    client.ok({"cmd": "set_option", "name": "battleXcomSpeed", "value": value})
    seat = event_state(client).get("localSeat")

    def on_both():
        for gc in (host, client):
            seats = (event_state(gc).get("speed") or {}).get("seats") or []
            if not any(s.get("seat") == seat and s.get("xcom") == value for s in seats):
                return None
        return True
    client.wait_for(f"seat {seat}'s walk dial = {value} on both machines", on_both, timeout=15)


def phase_safe_list(host, client, walker_id, holder_id):
    """With `coopCancelOnAnyPartnerAction` ON, an applied partner WALK STEP must
    NOT cancel a held pending intent. The cancel policy's safe-list must name
    the ev kind exactly as it is sent, the SINGULAR `walk_step`: under any other
    name (such as the batched `walk_steps`) `walk_step` falls through to the
    unclassified arm and EVERY step of every partner walk cancels whatever the
    player is holding.

    HOW THE STATE IS BUILT.
    The cancel policy only runs while a PENDING intent is held, and a pending
    intent is only created by a busy DENY - so the held order and the streaming
    walk must be two DIFFERENT actions overlapping in time. This phase builds
    that overlap from a REAL long action, with a POSITIVE CONTROL that makes the
    negative meaningful:
      * the busy window is the holder's REAL walk: BLOCKER_WALK_STEPS straight
        steps down its own lane at the client's walk dial BLOCKER_XCOM_DIAL,
        with the host camera on the lane so the host paces every step on screen
        (a walk off screen finishes in tens of ms). A second intent sent into
        it is denied `busy` and goes PENDING (the normal busy-deny path), and
        the phase asserts that the case and the control below both land while
        that walk still owns the host's slot;
      * `inject_ev {kind:"walk_step"}` emits a real envelope through the real
        `CoopEmit::sendEv` with the real next seq, which the client applies
        through the real `CoopDisplayQueue::onApplied` and therefore through the
        real `onEvAppliedCancelCheck` - the safe-list is consulted exactly as it
        is for a walk the host is really executing. Deliberately WITHOUT a
        `unit` field: with one, the applier would read the absent `from`/`to` as
        (0,0,0) and teleport a soldier; without one it logs and drops, which
        leaves the cancel policy as the only thing the ev exercises;
      * the POSITIVE CONTROL injects an UNCLASSIFIED kind and requires it to
        CANCEL. Without it "the order survived" would also be satisfied by a
        cancel policy that was off, or by an ev that never arrived.
    """
    # (0) the blocker's premises: a straight, affordable lane walk, paced on the
    #     host's screen at a slow client walk dial.
    holder = unit_of(host, holder_id)
    dest = lane_dest(host, holder_id, BLOCKER_WALK_STEPS)
    pp = host.cmd({"cmd": "path_probe", "unit": holder_id, "x": dest[0], "y": dest[1], "z": dest[2]})
    assert (pp.get("reachable") and pp.get("steps") == BLOCKER_WALK_STEPS
            and (pp.get("tuCost") or 999) <= holder["tu"]), (
        f"PREMISE BROKE: SAFE-LIST PHASE's blocker walk {pos_of(holder)} -> {dest} is not a "
        f"straight, affordable {BLOCKER_WALK_STEPS}-step walk (path_probe {pp}, TU {holder['tu']})")
    prior_dial = event_state(client)["speed"]["local"]["xcom"]
    set_client_xcom_dial(host, client, BLOCKER_XCOM_DIAL)
    host.ok({"cmd": "battle_camera_center", "x": (holder["x"] + dest[0]) // 2, "y": dest[1],
             "z": dest[2]})

    client.ok({"cmd": "set_option", "name": "coopCancelOnAnyPartnerAction", "value": True})
    prev = walk_action_id(host)
    try:
        # (1) the blocker: the holder's real walk.
        resp = send_walk(client, holder_id, dest)
        assert resp.get("iseq"), f"SAFE-LIST PHASE: the blocker walk did not ship: {resp}"
        client.wait_for("the holder's blocker walk is running on the host",
                        lambda: (event_state(host).get("busyOwnerSeat", -1) >= 0) or None,
                        timeout=20)

        # (2) a second order, busy-denied into the PENDING slot.
        b = unit_of(client, walker_id)
        client.ok({"cmd": "battle_intent", "kind": "turn", "actor": walker_id,
                   "toDir": (b["direction"] + 2) % 8})
        held = client.wait_for("a busy-denied order held PENDING",
                               lambda: battle_state(client).get("coopPendingIntent") or None,
                               timeout=20)
        print(f"  SAFE-LIST PHASE: order {held} is HELD PENDING (busy-denied by the blocker walk)")

        # (3) THE CASE: a partner walk step applies while it is held.
        seq0 = event_state(client)["lastSeqApplied"]
        r = host.ok({"cmd": "inject_ev", "kind": "walk_step"})
        client.wait_for("the client applied the injected walk_step",
                        lambda: (event_state(client)["lastSeqApplied"] >= r["seq"]) or None,
                        timeout=20)
        time.sleep(0.3)
        after = battle_state(client)
        assert after.get("coopPendingIntent"), (
            f"SAFE-LIST PHASE: the held order was DROPPED by an applied `walk_step` "
            f"ev (banner={after.get('coopWaitText')!r}). That is exactly what a "
            "safe-list without a `walk_step` entry produces (for example one naming "
            "the batched `walk_steps`): the ev kind is the SINGULAR `walk_step`, so "
            "such a safe-list treats EVERY step of a partner's walk as an "
            "unclassified partner action.")
        assert not after.get("coopWaitText", "").startswith("Order cancelled"), (
            f"SAFE-LIST PHASE: the banner reads {after.get('coopWaitText')!r} after a "
            "partner walk step")
        owner = event_state(host).get("busyOwnerSeat")
        assert owner == COOP_SEAT_1, (
            f"SAFE-LIST PHASE: host busyOwnerSeat is {owner} after the walk_step case, expected "
            f"{COOP_SEAT_1} - the case must land while the holder's blocker walk still "
            "owns the host's slot")
        print(f"  SAFE-LIST PHASE: an applied walk_step ev (seq {r['seq']}) left the held "
              f"order standing: {after['coopPendingIntent']}")

        # (4) POSITIVE CONTROL: an UNCLASSIFIED kind must cancel it.
        r2 = host.ok({"cmd": "inject_ev", "kind": "not_safe_listed"})
        client.wait_for("the client applied the control ev",
                        lambda: (event_state(client)["lastSeqApplied"] >= r2["seq"]) or None,
                        timeout=20)
        cancelled = client.wait_for(
            "the UNCLASSIFIED ev cancels the held order (positive control)",
            lambda: (battle_state(client).get("coopPendingIntent") in (None, {})) or None,
            timeout=20)
        ctl_banner = banner(client)
        assert ctl_banner.startswith("Order cancelled"), (
            f"SAFE-LIST PHASE POSITIVE CONTROL: an UNCLASSIFIED ev kind left the banner at "
            f"{ctl_banner!r} instead of a cancel - the cancel policy is not running "
            "at all, which would make the walk_step case above vacuous")
        owner = event_state(host).get("busyOwnerSeat")
        assert owner == COOP_SEAT_1, (
            f"SAFE-LIST PHASE: host busyOwnerSeat is {owner} after the positive control, expected "
            f"{COOP_SEAT_1} - the control must land while the holder's blocker walk still "
            "owns the host's slot")
        print(f"  SAFE-LIST PHASE POSITIVE CONTROL: an UNCLASSIFIED ev kind DID cancel the "
              f"held order ({ctl_banner!r}) - so the policy really was live for the "
              "walk_step case")
    finally:
        client.ok({"cmd": "set_option", "name": "coopCancelOnAnyPartnerAction",
                   "value": False})

    # Let the blocker walk finish before anything else runs, then give the
    # client back its own walk dial.
    wait_walk_settled(host, client, prev, timeout=60)
    hw = last_walk(host)
    assert (len(hw.get("steps") or []) == BLOCKER_WALK_STEPS
            and (hw.get("restate") or {}).get("halted") is False), (
        f"SAFE-LIST PHASE: the blocker walk did not run its {BLOCKER_WALK_STEPS} planned steps "
        f"unhalted: steps={len(hw.get('steps') or [])} restate={hw.get('restate')}")
    set_client_xcom_dial(host, client, prior_dial)
    settle_reveal(host, client)
    assert_hash_clean(host, client, full=True, what="after SAFE-LIST PHASE")
    print("PASS SAFE-LIST PHASE: a partner `walk_step` did NOT cancel a held order, "
          "while an unclassified kind DID - the safe-list's `walk_step` entry is live")


def phase_host_origin(host, client, host_ids):
    """step evs are ORIGIN-INDEPENDENT - a HOST-origin walk emits them
    too, which is what the observing machine's ghost will animate.

    Driven through the REAL UI (the self-verifying `map_tile_click`
    command), because the host has no `battle_intent`: host-local player input
    never enters the intent path.

    FIXTURE RECIPE. A host unit is already SELECTED at this phase's entry
    (`selectOwnUnitAtEntry`), and
    `battleNewPreviewPath == PATH_NONE` means a single ground click WALKS
    immediately - there is no two-click preview->confirm here. So "select it
    first" must NEVER be a ground click on the eventual target tile: with a
    unit already selected and no preview, that click IS the walk, and the
    measured click below then clicks the tile the unit is already standing on
    (no path, no walk, `wait_walk_settled` times out). So
    this phase selects by TAB-cycling only - the same idiom `phase_hud`
    uses, a pure selection hotkey that cannot itself move anyone - and only
    computes the candidate destination tile AFTER selection is confirmed, from
    the unit's then-current position, so the measured click always targets a
    tile the unit has not already been walked onto."""
    u = unit_of(host, host_ids[0])
    assert not u.get("isOut"), f"HOST-ORIGIN PHASE: the host's slot-5 soldier {u['id']} is OUT"

    # Select the candidate WITHOUT walking it. TAB-cycle only - never a
    # ground click here (see the docstring): with a unit already selected
    # and PATH_NONE preview, a click on the target tile is the walk.
    for _ in range(12):
        if battle_state(host).get("selectedId") == u["id"]:
            break
        host.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_TAB})
        time.sleep(0.15)
    assert battle_state(host).get("selectedId") == u["id"], (
        f"HOST-ORIGIN PHASE: could not select host unit {u['id']} (selectedId="
        f"{battle_state(host).get('selectedId')})")

    tile = lane_dest(host, u["id"], 1)

    prev = walk_action_id(host)
    arm0 = event_state(host)["coopWalkArmEntered"]

    host.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_HOME})
    time.sleep(0.15)
    pr = host.cmd({"cmd": "map_tile_click", "x": tile[0], "y": tile[1], "z": tile[2]})
    assert pr.get("verified") and pr.get("clicked"), (
        f"HOST-ORIGIN PHASE: map_tile_click on {tile} did not click (want verified and clicked): {pr}")
    try:
        wait_walk_settled(host, client, prev, timeout=12)
    except Exception as e:
        raise AssertionError(
            "HOST-ORIGIN PHASE: the host's own ground click never produced a walk - the walk arm "
            f"was entered {event_state(host)['coopWalkArmEntered'] - arm0} time(s) since "
            f"the click, so this is the click recipe or the fixture, not the atom ({e})") from e

    settle_reveal(host, client)
    hw = last_walk(host)
    cw = last_walk(client)
    assert hw.get("origin") == "host", (
        f"HOST-ORIGIN PHASE: the host recorded origin={hw.get('origin')!r} for its OWN walk, "
        "expected 'host'")
    # expect_halted=None: whether the HOST's own walk ran to its plan's end is
    # not what this phase is about, and it is not the harness's to control - the
    # host is driven through a real ground click, so vanilla's own TU guard can
    # legitimately stop it short (the `no_tu` halt). What IS asserted: the step
    # events exist, they are identical on both machines, and the completion
    # restate carries exactly the executed prefix.
    assert_step_stream(hw, cw, "HOST-ORIGIN PHASE host-origin walk", expect_halted=None)
    assert_hash_clean(host, client, full=True, what="after the HOST-ORIGIN PHASE host-origin walk")
    assert_unit_parity(host, client, u["id"], "after HOST-ORIGIN PHASE")
    print(f"PASS HOST-ORIGIN PHASE: a HOST-ORIGIN walk of unit {u['id']} emitted "
          f"{len(hw['steps'])} walk_step ev(s) that the CLIENT applied - step evs are "
          "origin-independent, all buckets EQUAL")


def phase_burst(host, client, client_ids, host_ids):
    """Walk + turn + kneel interleaved across BOTH origins."""
    seq0 = event_state(host)["lastSeqEmitted"]
    actions = 0

    def do_client_turn(uid):
        u = unit_of(client, uid)
        client.ok({"cmd": "battle_intent", "kind": "turn", "actor": uid,
                   "toDir": (u["direction"] + 2) % 8})

    def do_client_kneel(uid):
        u = unit_of(client, uid)
        client.ok({"cmd": "battle_intent", "kind": "kneel", "actor": uid,
                   "kneel": not u["kneeled"]})

    for uid in client_ids[:2]:
        if walk_lane(host, client, uid, "BURST PHASE walk", 1) is not None:
            actions += 1
        do_client_turn(uid); actions += 1
        time.sleep(0.6)
        do_client_kneel(uid); actions += 1
        time.sleep(0.6)
        do_client_kneel(uid); actions += 1
        time.sleep(0.6)

    settle_reveal(host, client)
    ring = host.cmd({"cmd": "event_log", "tail": 80}).get("events", [])
    seqs = [e["seq"] for e in ring]
    assert all(b > a for a, b in zip(seqs, seqs[1:])), \
        f"BURST PHASE: the host's emitted seqs are not strictly increasing: {seqs}"
    kinds = set(e["kind"] for e in ring)
    for want in ("walk_step", "turn", "kneel"):
        assert want in kinds, f"BURST PHASE: no {want!r} in the burst ring: {sorted(kinds)}"
    for gc, tag in ((host, "host"), (client, "client")):
        assert event_state(gc)["queueDepth"] == 0, f"BURST PHASE: {tag} queueDepth != 0"
    assert event_state(client)["lastSeqApplied"] == event_state(host)["lastSeqEmitted"], \
        "BURST PHASE: the client did not drain everything the host emitted"
    assert_hash_clean(host, client, full=True, what="after the BURST PHASE burst")
    print(f"PASS BURST PHASE: {actions} interleaved walk/turn/kneel actions, "
          f"{event_state(host)['lastSeqEmitted'] - seq0} envelopes emitted with "
          f"strictly increasing seq, queueDepth 0 on both machines, all buckets EQUAL")


def main():
    host, client, slot_unit, soldier_ids = bring_up_pinned_battle()
    try:
        st_h = battle_state(host)
        units = units_by_id(st_h)
        client_ids = [u["id"] for u in units.values()
                      if u.get("coop") == COOP_SEAT_1 and not u.get("isOut")]
        host_ids = [u["id"] for u in units.values()
                    if u.get("coop") == COOP_SEAT_0 and u.get("isPlayerSoldier")]
        assert len(client_ids) >= 5, (
            f"fixture is VACUOUS: the client owns {len(client_ids)} unit(s); this "
            "repro needs at least five - every phase that WALKS spends TU, and an "
            "actor that runs dry fails exactly like a broken atom would")
        print(f"[repro_atom_walk] client-owned units {sorted(client_ids)}, "
              f"host-owned soldiers {sorted(host_ids)}")

        assert_reveal_parity(host, client, "at t=0 (pre-action)")
        assert_hash_clean(host, client, full=True, what="at t=0 (pre-action)")

        battle_t0 = time.time()
        phase_open_ground(host, client, slot_unit[0])
        elapsed = time.time() - battle_t0
        assert elapsed < 5.0 * 6, (
            f"OPEN-GROUND PHASE battle-phase wall clock {elapsed:.2f}s - the <5 s "
            "target is per WALK; this is the six-leg aggregate and is reported so a "
            "regression in the pipeline's latency is visible")

        phase_multi_step(host, client, slot_unit[1])

        phase_hud(host, client, slot_unit[2])
        phase_halt(host, client, slot_unit[3])
        phase_denies(host, client, slot_unit[4], slot_unit[0])
        phase_reserve_prefix(host, client, slot_unit[PREFIX_SLOT])

        # ORDER MATTERS. SAFE-LIST PHASE needs a LONG busy window (the holder's real
        # 7-step walk, 28 TU) and BURST PHASE needs actors that can still walk at all, while
        # RESERVE PHASE's whole method is to walk actors DOWN until their own reserve
        # bites - so RESERVE PHASE goes LAST, after everything that needs fuel.
        phase_safe_list(host, client, slot_unit[1], slot_unit[2])
        phase_host_origin(host, client, [slot_unit[5], slot_unit[6]])
        phase_burst(host, client, [slot_unit[3], slot_unit[4]],
                    [slot_unit[5], slot_unit[6]])

        phase_reserve_refusal(host, client, [slot_unit[i] for i in range(5)])
        phase_reserve_truncation(host, client, [slot_unit[i] for i in range(5)])

        # FULL-SWEEP PHASE: every bucket and the fog parity after every action.
        settle_reveal(host, client)
        hh, ch = assert_hash_clean(host, client, full=True,
                                   what="after every walk-core action")
        assert_reveal_parity(host, client, "after every walk-core action")
        assert set(hh) == set(ch) and hh, f"bucket sets differ: {sorted(hh)} vs {sorted(ch)}"
        print(f"PASS FULL-SWEEP PHASE: ALL {len(hh)} buckets EQUAL after every action "
              f"({sorted(hh)}), and reveal_state per-part parity is unchanged - the "
              "client authored no fog (it runs with checkFOV=false)")
    finally:
        host.shutdown()
        client.shutdown()


if __name__ == "__main__":
    try:
        main()
        print("ALL ATOM WALK-CORE TESTS PASSED")
    except session.KnownFlake as e:
        session.print_known_flake_banner("repro_atom_walk", e.tracking, str(e))
        print(f"\nrepro_atom_walk: FAIL (KNOWN FLAKE, evidence recorded)\n{e}")
        sys.exit(2)
    except AssertionError as e:
        print(f"\nrepro_atom_walk: FAIL\nAssertionError: {e}")
        sys.exit(2)
    except TimeoutError as e:
        print(f"\nrepro_atom_walk: FAIL\nTimeoutError: {e}")
        sys.exit(2)
