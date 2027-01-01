"""PvP campaign with two X-COM players and two alien players: a UFO attacks the base of one X-COM player.

Seats 0 and 1 play X-COM, seats 2 and 3 play the aliens. A battleship attacks seat 1's base, which has missile defences.

Red before the change: the campaign holds one X-COM player and one alien player, and the start of the battle waits for
one other player's OK.

Cells:
  windows        every machine shows the base defence window. Only seat 1, the owner of the base, has "Fire!" and "Let
                 them in..."
  others_refused a choice that seat 2 or seat 3 sends by itself changes nothing on the host
  same_rows      seat 1 fires: the same list of shots on every machine, the first one a hit
  waits          seats 1, 2 and 0 press OK: no briefing on any machine, and the waiting box names seat 3
  briefing       seat 3 presses OK: the briefing of the base defence on every machine
  sides          every machine: the base's soldiers belong to seat 1, seat 0 has nobody, the aliens are dealt in turn to
                 seats 2 and 3
  kept           X-COM wins: every world is equal to the host's, both X-COM players still have their base, and seat 0's
                 wallet is unchanged
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_base_defense.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as BES  # noqa: E402
import pvp_party as PP  # noqa: E402
import session  # noqa: E402
import test_shared_page3 as P3  # noqa: E402
from pvp_party import RESULTS, cell, evidence  # noqa: E402
from test_pvp_base_defense_screen import DEFENCE, FIRE, FIRST_ROW, LET_IN, OK, press, shown, view  # noqa: E402
from test_pvp_host_aliens_battle_saves import kill_aliens  # noqa: E402

GAMES = 4
ALIENS = (2, 3)
OWNER = 1                   # the seat whose base is attacked
ROW = "defence"
UFO = "STR_BATTLESHIP"
SEED = 7                    # the one shot hits and the battleship survives
MISSION = "STR_BASE_DEFENSE"
CELLS = ("windows", "others_refused", "same_rows", "waits", "briefing", "sides", "kept")
ARRIVE_S, SHOTS_S, QUIET_S, PAGE_S = 60, 20, 3, 60


def by_seat(p, read):
    return {s: read(p.seat(s)) for s in PP.seats(p)}


def attack(p, owner):
    """Missile defences at the owner's base, and a battleship that reaches it. Returns the UFO's co-op id."""
    base = p.bases[owner]

    def index(gc):
        for i, b in enumerate(PP.bases(gc)):
            if b["name"] == base:
                return i, next((k for k, f in enumerate(b["facilities"]) if [f["type"], f["x"], f["y"]] == [DEFENCE, 0, 3]),
                               None)
    p.seat(owner).ok({"cmd": "fac_build", "facility": DEFENCE, "x": 0, "y": 3, "base": base})
    p.wait_all("the defences on every machine", lambda gc: index(gc)[1] is not None, timeout=30)
    for gc in p.all:
        i, k = index(gc)
        gc.ok({"cmd": "set_facility_build_time", "baseId": i, "index": k, "time": 0})
    ufo = p.host.ok({"cmd": "spawn_base_assault", "base": base, "type": UFO})["ufo_id"]
    coop_id = next(u["coopId"] for u in p.host.ok({"cmd": "geo_state"})["ufos"] if u["id"] == ufo)
    end = time.time() + ARRIVE_S
    while time.time() < end and not view(p.host).get("found"):
        for gc in p.all:
            PP.close_windows(gc, keep=("BaseDefenseState",))
            if PP.top(gc) == "GeoscapeState":
                gc.ok({"cmd": "geo_set_speed", "idx": 1})
        time.sleep(0.1)
    return coop_id


def windows(p, row, owner, coop_id):
    PP.wait(lambda: all(view(gc).get("top") for gc in p.all), SHOTS_S)
    seen = {s: [bool(view(p.seat(s)).get("top")), sorted(shown(view(p.seat(s))) & {FIRE, LET_IN, OK})] for s in PP.seats(p)}
    want = {s: [True, sorted([FIRE, LET_IN]) if s == owner else []] for s in PP.seats(p)}
    cell(row, "windows", [] if seen == want else [f"window and buttons by seat {seen}, want {want}"],
         f"on every machine, buttons only for seat {owner}")
    senders = [s for s in PP.seats(p) if s not in (0, owner)]
    for s in senders:
        for start in (True, False):
            p.seat(s).ok({"cmd": "send_peer_message", "message": {"state": "base_defense_choice", "start": start,
                                                                  "attack": coop_id}})
    time.sleep(QUIET_S)
    after = {s: sorted(shown(view(p.seat(s))) & {FIRE, LET_IN, OK}) for s in PP.seats(p)}
    rows = view(p.host).get("rows")
    cell(row, "others_refused", [] if after == {s: w[1] for s, w in want.items()} and not rows
         else [f"buttons {after}, the host's list {rows}"], f"messages of seats {senders} changed nothing")


def shots(p, row, owner):
    p.host.ok({"cmd": "set_seed", "seed": SEED})
    pressed = press(p.seat(owner), FIRE)
    PP.wait(lambda: all(OK in shown(view(gc)) for gc in p.all), SHOTS_S)
    rows = by_seat(p, lambda gc: view(gc).get("rows"))
    evidence(f"{row}.shots", pressed=pressed, rows=rows)
    bad = [f"seat {s}: {r}" for s, r in rows.items() if not r or r != rows[0] or r[0] != FIRST_ROW]
    cell(row, "same_rows", bad, f"{rows[0]} on every machine")


def oks(p, row, owner):
    last, *rest = [s for s in reversed(PP.seats(p)) if s != owner]
    order = [owner] + rest
    for s in order:
        press(p.seat(s), OK)
        time.sleep(1)
    time.sleep(QUIET_S)
    stacks = by_seat(p, session.states_stripped)
    boxes = {s: p.seat(s).ok({"cmd": "coop_dialog_info"}).get("title") or "" for s in order}
    evidence(f"{row}.oks", order=order, last=last, stacks=stacks, boxes=boxes)
    bad = [f"seat {s} is in the briefing" for s, st in stacks.items() if "BriefingState" in st]
    bad += [f"seat {s} reads {t!r}, want the name {p.names[last]}" for s, t in boxes.items() if p.names[last] not in t]
    cell(row, "waits", bad, f"nobody starts, everybody waits for {p.names[last]}")
    press(p.seat(last), OK)
    PP.wait(lambda: all("BriefingState" in session.states_stripped(gc) for gc in p.all), PAGE_S)
    got = by_seat(p, lambda gc: ["BriefingState" in session.states_stripped(gc), session.battle_state(gc).get("missionType")])
    cell(row, "briefing", [] if all(g == [True, MISSION] for g in got.values()) else [f"briefing and mission by seat {got}"],
         "on every machine")


def win(p, owner):
    """X-COM kills the aliens, and everybody closes the page after the battle."""
    kill_aliens(p.host, p.seat(1))
    p.seat(owner).ok({"cmd": "battle_action", "action": "end_turn_button"})
    BES.close_host_nextturn(p.host)
    assert PP.wait(lambda: all(P3.deb(gc).get("shown") for gc in p.all), PAGE_S), \
        f"no debriefing ({by_seat(p, session.states_stripped)})"
    for s in reversed(PP.seats(p)):
        BES.press_ok(p.seat(s))


def battle(p, row, owner, end=win):
    """The battle from its briefing back to the globe. end(p, owner) leads from the first turn to everybody's way out."""
    p.enter_battle()
    aliens = list(p.aliens)
    bad, counts = [], {}
    for s in PP.seats(p):
        units = [u for u in session.battle_state(p.seat(s))["units"] if not u.get("isOut")]
        soldiers = {u["coop"] for u in units if u.get("faction") == 0}
        dealt = [sum(1 for u in units if u.get("faction") == 1 and u["coop"] == a) for a in aliens]
        counts[s] = dealt
        bad += [] if soldiers == {owner} else [f"seat {s}: the soldiers belong to seats {sorted(soldiers)}"]
        others = {u["coop"] for u in units if u.get("faction") == 1} - set(aliens)
        bad += [f"seat {s}: aliens belong to {sorted(others)}"] if others else []
        bad += [f"seat {s}: aliens dealt {dealt}"] if max(dealt) - min(dealt) > 1 or not min(dealt) else []
    cell(row, "sides", bad, f"soldiers of seat {owner}, aliens of seats {aliens}: {counts}")
    before = PP.wallets(p.host)
    end(p, owner)
    p.wait_globe()
    p.assert_worlds_equal("after the base defence")
    owners = sorted(b["ownerPlayerName"] for b in PP.bases(p.host))
    after = PP.wallets(p.host)
    xcom = [s for s in PP.seats(p) if s not in p.aliens]
    bad = [] if owners == sorted(p.names[s] for s in xcom) else [f"the bases belong to {owners}"]
    bad += [f"{p.names[s]}: {before.get(p.names[s])} -> {after.get(p.names[s])}" for s in xcom
            if s != owner and before.get(p.names[s]) != after.get(p.names[s])]
    cell(row, "kept", bad, "every world equal, every base kept, the wallets of the other X-COM players unchanged")


def main():
    import party
    t0, error = time.time(), None
    with party.Party("pvp_basedef", players=GAMES) as p:
        try:
            PP.start(p, ALIENS)
            windows(p, ROW, OWNER, attack(p, OWNER))
            shots(p, ROW, OWNER)
            oks(p, ROW, OWNER)
            battle(p, ROW, OWNER)
        except Exception as e:  # noqa: BLE001 - every cell that was not reached is reported below
            error = f"{type(e).__name__}: {str(e)[:500]}"
            print(f"CAPTURE {error}; {[(s, session.states_stripped(p.seat(s))) for s in PP.seats(p)]}", flush=True)
    for name in CELLS:
        if f"{ROW}.{name}" not in RESULTS:
            cell(ROW, name, [f"blocked: {error or 'not reached'}"], "")
    passed = sum(RESULTS.values())
    print(f"\n==== base defence with two players on each side: {passed}/{len(CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====")
    sys.exit(0 if passed == len(CELLS) else 1)


if __name__ == "__main__":
    main()
