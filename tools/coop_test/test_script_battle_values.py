"""Battle values that mod scripts change stay equal on both machines.

Mod scripts run on the host only. Some of the battle values they can write change through nothing else during a battle: the
12 maximum stats, the movement type, the 8 move costs, the maximum armor and the "no indicators" flag of a unit, the move cost
of an item, and the item levels of the aliens and of their reinforcements. The host has to send each change to the second
player. If it does not, the second player's game holds other values, its check of the whole battle fails, and the battle is
loaded again on its machine.

Two test-only mods (tools/coop_test/mods, both on both machines):
  Coop_ScriptTurnValues_Test  writes every one of these values at the start of the battle and at every change of side
  Coop_ScriptHitValues_Test   writes one stat, the movement type and one move cost of a unit that is hit

Rows (all by default, or name them on the command line):
  shared_turns  Shared battle, one soldier per player, the turn mod, two full turns. Checked after the start of the battle,
                on the aliens' side and on the players' next side: no desync on either machine, every bucket of
                hash_now {full: true} equal, every unit's, every item's and the battle's values equal on both machines, and
                for one alien, both soldiers, one item and the battle every value differs from the one before the script ran.
                The civilians' side passes without a screen, so its change of side is checked by the count of side changes
                that carried a hash (three per full turn) with no desync.
                client_view   (right after the start) the second player's soldier: the bars of the battle screen and of the
                              unit info screen show the host's numbers.
                client_order  (after client_view) the second player orders a walk of one step for that soldier, whose movement
                              type and move costs the script changed: the walk runs, and its time units are equal on both.
  shared_hit    Shared battle, the hit mod: one alien is hit, then a soldier of the host kneels. The same checks after each.
                Then the second player's soldier is hit while its planned route is on the second player's screen: the time
                units shown along the route are those of its new move cost.
  separate_turn Separate battle from the host's craft (the second player has no unit in it), the turn mod, one full turn. The
                same checks as shared_turns.

Run: python tools/coop_test/test_script_battle_values.py [row ...]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import separate_campaign_fixture as separate  # noqa: E402
import shared_fixture as shared  # noqa: E402
import test_hash_coverage as hcv  # noqa: E402
import test_separate_battle_owner as sbo  # noqa: E402
from session import battle_state, event_state  # noqa: E402

MODS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods")
TURN_MOD = os.path.join(MODS, "Coop_ScriptTurnValues_Test")
HIT_MOD = os.path.join(MODS, "Coop_ScriptHitValues_Test")
PORTS = (49788, 49789, 48884)
PLAYERS, ALIENS = 0, 1
PREVIEW = {"battleNewPreviewPath": 3}      # the planned route is drawn as arrows with the time units left
STATS_BUTTON = (107, 177, 164, 23)         # the battle screen's unit info button (x, y, width, height)
SDLK_HOME, SDLK_ESCAPE = 278, 27           # centre on the selected soldier, close a screen
CLICK_SETTLE_S = 0.6
STATS = ("tu", "stamina", "health", "bravery", "reactions", "firing", "throwing", "strength", "psiStrength", "psiSkill",
         "melee", "mana")
COSTS = ("base time", "base energy", "fly time", "fly energy", "climb time", "climb energy", "normal time", "normal energy")
SIDES = ("front", "left", "right", "rear", "under")
# the unit info screen's bars, in the order it adds them, up to strength
INFO_BARS = ("tu", "stamina", "health", None, "bravery", None, "reactions", "firing", "throwing", "melee", "strength")

FAILED = []


def check(ok, label, detail=""):
    print("%s %s%s" % ("PASS" if ok else "FAIL", label, "" if ok and not detail else ": %s" % (detail,)), flush=True)
    if not ok:
        FAILED.append(label)
    return ok


def top(gc):
    return session.states(gc)[-1].split("::")[-1]


def values(gc):
    return gc.ok({"cmd": "battle_script_values"})


def named(v, uids, item):
    """One flat {name: value} over the units @a uids, the item @a item and the battle."""
    out = {"battle " + k: x for k, x in v["battle"].items()}
    out["item %s move cost" % item] = v["items"][item]["invCost"]
    for uid in uids:
        u, who = v["units"][str(uid)], "unit %d " % uid
        out.update({who + n: x for n, x in zip(STATS, u["stats"])})
        out.update({who + n + " cost": x for n, x in zip(COSTS, u["moveCost"])})
        out.update({who + "max armor " + n: x for n, x in zip(SIDES, u["armorMax"])})
        out[who + "movement type"] = u["moveType"]
        out[who + "no indicators"] = u["noIndicators"]
    return out


def desyncs(gc):
    """The desyncs this machine has written to its log since it started."""
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return [ln.split("\t")[-1].strip() for ln in f if "[coop-hash] DESYNC" in ln]


def at_rest(host, client, reached, what, timeout=60):
    """Wait until reached() holds and nothing is in flight: the client has applied every message of the host, no repair of the
    battle is running and no report window is up (a report window is closed as a player would). False when that never came."""
    end, calm = time.time() + timeout, 0
    while time.time() < end:
        for gc in (host, client):
            if top(gc) == "CoopReportState":
                gc.cmd({"cmd": "dismiss_popup"})
        h, c = event_state(host), event_state(client)
        frozen = [(gc.cmd({"cmd": "resync_state"}).get("resync") or {}).get("frozen") for gc in (host, client)]
        ok = (h.get("busyOwnerSeat") == -1 and c.get("lastSeqApplied") == h.get("lastSeqEmitted")
              and c.get("queueDepth") == 0 and h.get("queueDepth") == 0 and not any(frozen)
              and not {top(host), top(client)} & {"CoopReportState", "CoopState"} and reached())
        calm = calm + 1 if ok else 0
        if calm >= 3:
            return True
        time.sleep(0.05)
    print("    not at rest (%s): host %s %s, client %s %s" % (what, session.states(host)[-3:], event_state(host),
                                                            session.states(client)[-3:], event_state(client)))
    return False


def check_same(row, when, host, client, before, uids, item, changed=None):
    """The checks after a script has run: no desync, every bucket equal, every scripted value equal on both machines, and the
    values of @a uids, @a item and the battle (or only the names in @a changed) are not the ones before the script ran."""
    lines = {gc.name: desyncs(gc) for gc in (host, client)}
    count = {n: len(v) for n, v in lines.items()}
    check(not any(count.values()), "%s, %s: no desync" % (row, when),
          "%s so far, last: %s" % (count, (lines["client"] or lines["host"])[-1]) if any(count.values()) else "")
    try:
        hh, _ = session.assert_hash_clean(host, client, full=True, what=when)
        check("saveBlob" in hh, "%s, %s: every hash bucket is equal" % (row, when), "%d buckets" % len(hh))
    except AssertionError as e:
        check(False, "%s, %s: every hash bucket is equal" % (row, when), str(e).splitlines()[0][:300])
    h, c = values(host), values(client)
    differ = ["%s %s" % (kind, k) for kind in ("units", "items") for k in sorted(set(h[kind]) | set(c[kind]), key=int)
              if h[kind].get(k) != c[kind].get(k)]
    differ += ["battle " + k for k in h["battle"] if h["battle"][k] != c["battle"].get(k)]
    check(not differ, "%s, %s: the scripted values of all %d units, %d items and the battle are equal"
          % (row, when, len(h["units"]), len(h["items"])), "%d differ: %s" % (len(differ), differ[:12]) if differ else "")
    now, was = named(h, uids, item), named(before, uids, item)
    # the "no indicators" flag can only be set once, so after the first run it stays set
    same = [n for n in (changed or now) if now[n] == was[n] and not (n.endswith("no indicators") and now[n] is True)]
    check(not same, "%s, %s: the script changed each of the %d values looked at" % (row, when, len(changed or now)),
          "unchanged: %s" % same if same else "")
    return h


def pick(host):
    """One alien with psi skill (the turn mod raises only the psi skill an alien has), the soldiers (one of the host first) and
    one item of the battle."""
    units = [u for u in battle_state(host)["units"] if not u.get("isOut")]
    psi = {int(k): u["stats"][STATS.index("psiSkill")] for k, u in values(host)["units"].items()}
    alien = min(u["id"] for u in units if u["faction"] == ALIENS and psi[u["id"]] > 0)
    soldiers = [min((u["id"] for u in units if u["faction"] == PLAYERS and u["coop"] == seat), default=None) for seat in (0, 1)]
    return alien, soldiers, min(values(host)["items"], key=int)


def close_turn_screens(host, client):
    for gc in (client, host):
        if top(gc) == "NextTurnState":
            gc.cmd({"cmd": "close_nextturn"})


def full_turn(row, host, client, uids, item, both):
    """END TURN, the aliens' and the civilians' side, back to the players: the checks on the aliens' side and at the return."""
    turn = battle_state(host)["turn"]
    before = values(host)
    seq = event_state(host)["lastSeqEmitted"]
    if both:
        client.ok({"cmd": "battle_action", "action": "end_turn_button"})
        host.wait_for("END TURN 1/2", lambda: battle_state(host).get("coopEndTurnText") == "END TURN 1/2" or None, timeout=15)
    host.ok({"cmd": "battle_action", "action": "end_turn_button"})
    when = "turn %d, the aliens' side" % turn
    check(at_rest(host, client, lambda: battle_state(host).get("side") == ALIENS and top(host) == "NextTurnState", when),
          "%s, %s: reached" % (row, when))
    before = check_same(row, when, host, client, before, uids, item)
    end = time.time() + 60
    while time.time() < end and battle_state(host).get("turn") == turn:
        close_turn_screens(host, client)
        for gc in (host, client):
            if top(gc) == "CoopReportState":
                gc.cmd({"cmd": "dismiss_popup"})
        time.sleep(0.05)
    when = "turn %d, the players' side" % (turn + 1)
    check(at_rest(host, client, lambda: battle_state(host).get("side") == PLAYERS and battle_state(host).get("turn") == turn + 1,
                  when), "%s, %s: reached" % (row, when))
    check_same(row, when, host, client, before, uids, item)
    sides = [e for e in session.event_log(host) if e["kind"] == "side_transition" and e["seq"] > seq]
    check(len(sides) == 3 and all(e["h"] for e in sides), "%s, turn %d: three changes of side, each with a hash" % (row, turn),
          sides)
    close_turn_screens(host, client)
    check(at_rest(host, client, lambda: top(host) == top(client) == "BattlescapeState", "the battle screen"),
          "%s, turn %d: the battle screen is up on both" % (row, turn + 1))


def client_view(row, host, client, uid):
    """The bars of the battle screen and of the unit info screen on the second player's machine show the host's numbers."""
    assert hcv.tab_select(client, uid), "TAB did not reach the second player's soldier %s" % uid
    stats = dict(zip(STATS, values(host)["units"][str(uid)]["stats"]))
    unit = session.unit_of(host, uid)
    want = [[stats["tu"], unit["tu"]], [stats["stamina"], unit["energy"]], [stats["health"], unit["health"]]]
    bars = values(client)["bars"][:3]
    check(bars == want, "%s client_view: the soldier's time unit, energy and health bars" % row, "bars %s, host %s" % (bars, want))
    shown = [w for w in client.ok({"cmd": "list_widgets"})["widgets"] if w.get("interactive") and w.get("visible")]
    nth = [i for i, w in enumerate(shown) if (w["x"], w["y"], w["w"], w["h"]) == STATS_BUTTON]
    assert len(nth) == 1, "the unit info button is not on the battle screen: %s" % nth
    client.ok({"cmd": "click_widget", "nth": nth[0]})
    client.wait_for("the unit info screen", lambda: top(client) == "UnitInfoState" or None, timeout=5, interval=0.05)
    bars = values(client)["bars"][:len(INFO_BARS)]
    got = {n: b[0] for n, b in zip(INFO_BARS, bars) if n}
    check(got == {n: stats[n] for n in got} and [b[1] for b in bars[:3]] == [w[1] for w in want],
          "%s client_view: the unit info screen" % row, "bars %s, host %s %s" % (bars, stats, want))
    client.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_ESCAPE})
    client.wait_for("the battle screen again", lambda: top(client) == "BattlescapeState" or None, timeout=5, interval=0.05)


def client_order(row, host, client, uid):
    """The second player's walk order of one step: it runs, and the soldier and its time units are the same on both."""
    start = session.unit_of(host, uid)
    walked = session.pick_and_walk(host, client, uid, "one step", lengths=(1,), rounds=1, require_unhalted=False,
                                   min_alien_dist=0)
    session.wait_host_idle(host, client)
    h, c = session.unit_of(host, uid), session.unit_of(client, uid)
    check(walked is not None and session.pos_of(h) == session.pos_of(c) != session.pos_of(start),
          "%s client_order: the soldier walks one step" % row,
          "from %s to %s on the host, %s on the second machine, last refusal %s"
          % (session.pos_of(start), session.pos_of(h), session.pos_of(c), event_state(client).get("lastDeny")))
    check(h["tu"] == c["tu"] < start["tu"] and h["energy"] == c["energy"], "%s client_order: its time units are equal" % row,
          "%s before, %s on the host, %s on the second machine" % (start["tu"], h["tu"], c["tu"]))


def start_checks(row, host, client, before):
    check(at_rest(host, client, lambda: top(host) == top(client) == "BattlescapeState", "the start"),
          "%s, the start of the battle: reached" % row)
    alien, soldiers, item = pick(host)
    uids = [alien] + [s for s in soldiers if s is not None]
    print("    looking at alien %d, soldiers %s, item %s (%s)" % (alien, soldiers, item, before["items"][item]["type"]))
    check_same(row, "the start of the battle", host, client, before, uids, item)
    return uids, item


def shared_turns():
    row = "shared_turns"
    js = shared.bring_up("script_values_turns", PORTS, mods=(TURN_MOD,))
    host, client = js.host, js.client
    try:
        session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1}, to_tactical=False)
        before = values(host)      # the briefing is up: no script of the battle has run yet
        assert session.drive_both_to_tactical(host, client), "the battle screen never came"
        uids, item = start_checks(row, host, client, before)
        client_view(row, host, client, uids[2])
        client_order(row, host, client, uids[2])
        for _ in range(2):
            full_turn(row, host, client, uids, item, both=True)
    finally:
        js.shutdown()


def route(client, uid, dest):
    """One left click of the second player on @a dest with its soldier selected: the time units shown along the route."""
    client.ok({"cmd": "inject_input", "kind": "key", "key": SDLK_HOME})
    time.sleep(0.3)
    clicked = client.cmd({"cmd": "map_tile_click", "x": dest[0], "y": dest[1], "z": dest[2]})
    time.sleep(CLICK_SETTLE_S)
    return (battle_state(client).get("previewTiles") or []) if clicked.get("clicked") else []


def on_both(host, client, command):
    """One test command on the second machine first, then on the host."""
    for gc in (client, host):
        gc.ok(dict(command))


def beside(host, client, uid, other):
    """Stand unit @a uid one plain step away from unit @a other, on the same level, on both machines. Without such a tile (the
    soldiers start packed in their craft) unit @a other first moves to open ground that has one."""
    def open_tiles(length):
        occupied = {session.pos_of(u) for u in battle_state(host)["units"] if not u.get("isOut")}
        return [run[1][-1] for run in session.straight_runs(host, session.unit_of(host, other), occupied, length=length,
                                                            min_alien_dist=0)]

    def one_step():
        level = session.unit_of(host, other)["z"]
        return [t for t in open_tiles(1) if t[2] == level
                and host.ok({"cmd": "path_probe", "unit": other, "x": t[0], "y": t[1], "z": t[2]}).get("steps") == 1]

    def stand(unit, t):
        session.place_deterministic(host, client, [{"cmd": "battle_teleport_unit", "unit": unit, "x": t[0], "y": t[1],
                                                    "z": t[2], "dir": 0}], what="unit %s on %s" % (unit, t))

    spots = one_step()
    for tile in [] if spots else [t for length in (3, 4, 5, 6) for t in open_tiles(length)]:
        stand(other, tile)
        spots = one_step()
        if spots:
            break
    assert spots, "no open tile beside unit %s" % other
    stand(uid, spots[0])


def arm(host, client, uid):
    """Give the soldier a loaded rifle and a sure aim, on both machines."""
    on_both(host, client, {"cmd": "battle_give", "unit": uid, "item": "STR_RIFLE", "ammo": "STR_RIFLE_CLIP", "clear_hands": True})
    on_both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "firing", "value": 120})


def shoot(host, client, row, when, shooter, target):
    """The host's soldier gets all its time units and fires one aimed shot at the unit beside it."""
    on_both(host, client, {"cmd": "battle_set_unit_state", "unit": shooter, "tu": 200})
    seq = event_state(host)["lastSeqEmitted"]
    fired = host.ok({"cmd": "battle_fire", "unit": shooter, "mode": "aimed", "target": target})
    check(at_rest(host, client, lambda: any(e["kind"] == "bt_action_end" and e["seq"] > seq for e in session.event_log(host)),
                  when, timeout=30), "%s, %s: over" % (row, when), {k: fired.get(k) for k in ("tuCost", "tuHave")})


def shared_hit():
    row = "shared_hit"
    js = shared.bring_up("script_values_hit", PORTS, mods=(HIT_MOD,), client_options=PREVIEW)
    host, client = js.host, js.client
    try:
        session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
        alien, (mine, theirs), _ = pick(host)
        session.pin_ai_neutral(host, client, tag=row)
        arm(host, client, mine)
        item = min(values(host)["items"], key=int)      # the soldier's own weapon left the battle when it got the rifle
        hit = ["unit %d " + n for n in ("reactions", "movement type", "base time cost")]
        beside(host, client, alien, mine)
        before = values(host)
        shoot(host, client, row, "the hit", mine, alien)
        check_same(row, "the hit", host, client, before, [alien], item, [n % alien for n in hit])
        notes = []
        was, now, _ = hcv.host_kneel(host, client, mine, notes)
        check(was is not None and now is (not was) and not notes, "%s, the kneel: done" % row, notes)
        at_rest(host, client, lambda: True, "the kneel")
        check_same(row, "the kneel", host, client, before, [alien], item, [n % alien for n in hit])

        beside(host, client, mine, theirs)
        assert hcv.tab_select(client, theirs), "TAB did not reach the second player's soldier %s" % theirs
        occupied = {session.pos_of(u) for u in battle_state(host)["units"] if not u.get("isOut")}
        soldier, shown, dest, other = session.unit_of(host, theirs), [], None, None
        for length in (2, 3, 1):
            for _, (tile,) in session.straight_runs(host, soldier, occupied, length=length, min_alien_dist=0):
                tiles = route(client, theirs, tile)
                if tiles and dest is None:
                    dest, shown = tile, tiles
                elif tiles:
                    other = tile
                    break
            if other:
                break
        assert dest and other, "no two routes to show for the soldier at %s" % (session.pos_of(soldier),)
        shown = route(client, theirs, dest)
        before = values(host)
        shoot(host, client, row, "the soldier's hit", mine, theirs)
        check_same(row, "the soldier's hit", host, client, before, [theirs], item, [n % theirs for n in hit])
        after = battle_state(client).get("previewTiles") or []
        route(client, theirs, other)
        fresh = route(client, theirs, dest)
        check(after == fresh and after != shown, "%s, the soldier's hit: the route on the second player's screen" % row,
              "before %s, after the hit %s, drawn again %s" % (shown, after, fresh))
    finally:
        js.shutdown()


def separate_turn():
    row = "separate_turn"
    js = separate.bring_up("script_values_separate", PORTS, mods=(TURN_MOD,))
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        separate.fly_to_new_site(host, client, host)
        sbo._enter_battle(host, client, host)
        before = values(host)      # no script of the battle has run yet
        sbo._to_tactical(host, client, row)
        uids, item = start_checks(row, host, client, before)
        full_turn(row, host, client, uids, item, both=False)
    finally:
        js.shutdown()


ROWS = {"shared_turns": shared_turns, "shared_hit": shared_hit, "separate_turn": separate_turn}


def main():
    for name in sys.argv[1:] or list(ROWS):
        t0, failed = time.time(), len(FAILED)
        try:
            ROWS[name]()
        except Exception as e:  # noqa: BLE001 - a row that stops is a failed row, and the next one still runs
            check(False, "%s: ran to its end" % name, "%s: %s" % (type(e).__name__, str(e)[:600]))
        print("%s %s (%.1f s)" % ("PASS" if len(FAILED) == failed else "FAIL", name, time.time() - t0), flush=True)
    print("ALL PASSED" if not FAILED else "%d CHECKS FAILED: %s" % (len(FAILED), FAILED))
    sys.exit(1 if FAILED else 0)


if __name__ == "__main__":
    main()
