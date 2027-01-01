"""One of three players leaves the battle and comes back while the others equip, and in turns one after the other.

  equip_leave   everybody is on the equip screen, player 2 has pressed OK. Player 3 leaves, then loads the battle again. All the
                time the host and player 2 see each other's pointer and name, and not that of player 3. Player 2's OK stands.
                After the return all three see each other, equip, and turn 1 begins
  equip_repair  the same while player 3's copy of the battle is repaired
  own_turn      turns one after the other: it is player 2's turn when player 2 leaves. Nobody else gets the turn. After the
                return it is still player 2's, who walks and ends it. Then player 3
                In both parts everybody has seen the same tiles after the return
  others_turn   it is player 2's turn when player 3 leaves. After the return it is still player 2's, the round goes on with
                player 3

Run:  python tools/coop_test/test_party_battle_leave.py [names of the parts]
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
import test_party_battle_start as start  # noqa: E402
import test_party_battle_turns as turns  # noqa: E402
from session import battle_state  # noqa: E402

GAMES = 3
LAST = 2
POCKETS = ("STR_RIGHT_LEG", "STR_LEFT_LEG", "STR_RIGHT_SHOULDER", "STR_LEFT_SHOULDER", "STR_BACK_PACK", "STR_BELT")


def drawn(p, seat):
    """The names at the pointers that this player's equip screen shows"""
    seats = ((start.equip(p.seat(seat)).get("presence") or {}).get("seats") or {}).values()
    return sorted(d.get("name") for d in seats if d.get("ptr"))


def always(p, c, what, want, seconds):
    """Nothing else than `want` ({seat: names}) is seen in that time."""
    seen = {s: set() for s in want}
    end = time.time() + seconds
    while time.time() < end:
        for s in want:
            seen[s].add(tuple(drawn(p, s)))
        time.sleep(0.1)
    for s in want:
        c.want(f"{what}: names at the pointers that seat {s} sees", sorted(map(list, seen[s])), [sorted(want[s])])


def pointers_of(p, seats):
    """{seat: the names of the others} for these players"""
    return {s: [p.names[o] for o in seats if o != s] for s in seats}


def windows(p):
    """Closes the windows of a return. True when nobody has one any more."""
    for gc in p.all:
        if session.has_state(gc, "Profile"):
            gc.cmd({"cmd": "profile_ok", "top": True})
        elif session.top_state(gc) == "CoopState":
            info = gc.cmd({"cmd": "coop_dialog_info"})
            if info.get("code") == party.WAIT_RESUME and info.get("backVisible") is True:
                gc.cmd({"cmd": "coop_dialog_back"})
    return not any(session.has_state(gc, "CoopState") or session.has_state(gc, "Profile") for gc in p.all)


def equipping(p, c):
    """Everybody on the equip screen with a pointer, player 2 has pressed OK."""
    start.setup(p)
    p.seat(LAST).ok({"cmd": "hold_battle_ready", "on": False})
    start.on_equip_screen(p, PB.seats_of(p))
    for s in PB.seats_of(p):
        start.move(p.seat(s), start.POINTS[s])
    start.press_ok(p.seat(1))
    time.sleep(1.5)
    always(p, c, "everybody equips", pointers_of(p, (0, 1, 2)), 1)


def turn_one(p, c, what):
    c.want(f"{what}: player 2's OK stands", (start.equip(p.host).get("ready") or [])[1:2], [True])
    for s in (0, LAST):
        start.move(p.seat(s), start.POINTS[s])
    start.move(p.seat(1), start.POINTS[1])
    time.sleep(1.5)
    always(p, c, f"{what}, all are back", pointers_of(p, (0, 1, 2)), 1)
    for s in (0, LAST):
        start.press_ok(p.seat(s))
    p.wait_all("turn 1", lambda gc: battle_state(gc).get("turn") == 1, timeout=60)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    p.wait_battle_idle()
    p.assert_battles_equal(f"{what}: turn 1 begins")


def equip_leave(p, c):
    equipping(p, c)
    stay = (0, 1)
    p.leave(LAST)
    time.sleep(1)
    always(p, c, "player 3 is away", pointers_of(p, stay), 3)
    p.rejoin(LAST, wait=False)
    p.host.wait_for("nobody waits any more", lambda: windows(p) or None, timeout=60, interval=0.3)
    start.on_equip_screen(p, PB.seats_of(p))
    turn_one(p, c, "equip_leave")


def equip_repair(p, c):
    equipping(p, c)
    gc = p.seat(LAST)
    gc.ok({"cmd": "hold_blob_ack", "on": True})     # the fresh copy is under way until this ends
    gc.ok({"cmd": "battle_set_unit_state", "unit": PB.soldiers(p.host, 0)[0], "tu": 7})   # its copy is wrong now
    clips = [i["id"] for i in p.host.cmd({"cmd": "battle_items"})["items"] if "CLIP" in i["type"]]
    item = next(g for g in start.view(p.host)["ground"] if g["id"] in clips)
    p.host.ok({"cmd": "inventory_click", "slot": "STR_GROUND", "x": item["x"], "y": item["y"]})
    p.host.wait_for("a clip at the pointer", lambda: start.view(p.host).get("selectedItem") in clips or None, timeout=10)
    held = start.view(p.host)["selectedItem"]
    worn = {i["slot"] for i in p.host.cmd({"cmd": "battle_items"})["items"] if i["owner"] == start.view(p.host)["unitId"]}
    pocket = next(slot for slot in POCKETS if slot not in worn)     # every start of the game equips the soldiers differently
    p.host.ok({"cmd": "inventory_click", "slot": pocket, "x": 0, "y": 0})
    p.host.wait_for(f"the clip in {pocket}", lambda: any(
        i["id"] == held and i["slot"] == pocket for i in p.host.cmd({"cmd": "battle_items"})["items"]) or None, timeout=10)
    p.host.wait_for("the repair", lambda: next(s for s in p.seats()["seats"] if s["seat"] == LAST).get("repairing") or None, timeout=20, interval=0.02)
    time.sleep(0.3)
    always(p, c, "player 3's copy is repaired", pointers_of(p, (0, 1)), 3)
    gc.ok({"cmd": "hold_blob_ack", "on": False})
    p.host.wait_for("nobody waits any more", lambda: windows(p) or None, timeout=60, interval=0.3)
    for g in p.all:
        if session.top_state(g) == "CoopReportState":
            session.click_widget_ready(g, "DON'T SEND")
    start.on_equip_screen(p, PB.seats_of(p))
    turn_one(p, c, "equip_repair")


def same_map(p, c):
    """Everybody has the same tiles as seen, those in the air too, which are in no copy of the battle as long as they are
    empty. Smoke in one of them leaves the copies equal."""
    seen = [gc.ok({"cmd": "reveal_state", "bits": True}) for gc in p.all]
    c.want("seen tiles in the air", len({s["discoveredVoid"] for s in seen}), 1)
    c.want("the same tiles are seen on all machines", [s["playerBits"] == seen[0]["playerBits"] for s in seen], [True] * len(seen))
    m, bits = p.host.cmd({"cmd": "find_doors"}), seen[0]["playerBits"][1::2]
    wide, long = m["mapSizeX"], m["mapSizeY"]
    for i in range(wide * long, len(bits)):
        tile = {"x": i % wide, "y": i // wide % long, "z": i // (wide * long)}
        if bits[i] != "0" and all(v["mapDataID"] < 0 for v in p.host.cmd(dict(tile, cmd="tile_info"))["parts"].values()):
            PB.on_all(p, dict(tile, cmd="battle_set_tile", smoke=5))
            p.assert_battles_equal("smoke in the air at %s" % list(tile.values()))
            return
    raise AssertionError("no seen tile in the air")


def in_turn(p, c, gone):
    """It is player 2's turn and `gone` leaves."""
    PB.begin(p, {1: 2, 2: 2})
    PB.press_end_turn(p.host)
    turns.wait_holder(p, c, 1)
    p.leave(gone)
    time.sleep(4)
    c.want("whose turn it is meanwhile", [turns.holder(gc) for gc in p.all], [1, 1])
    p.rejoin(gone)
    p.wait_battle_idle()
    c.want("whose turn it is after the return", [turns.holder(gc) for gc in p.all], [1, 1, 1])
    p.assert_battles_equal("after the return")
    c.step("the same map is seen", same_map, p, c)
    c.step("only player 2 walks", turns.only_one_walks, p, c, 1)
    PB.press_end_turn(p.seat(1))
    turns.wait_holder(p, c, 2)
    c.step("only player 3 walks", turns.only_one_walks, p, c, 2)
    PB.press_end_turn(p.seat(2))
    PB.next_turn(p, 1)
    p.assert_battles_equal("turn 2 begins")


PARTS = {"equip_leave": (equip_leave, {}), "equip_repair": (equip_repair, {}),
         "own_turn": (lambda p, c: in_turn(p, c, 1), {"CoopTurnMode": "traditional"}),
         "others_turn": (lambda p, c: in_turn(p, c, 2), {"CoopTurnMode": "traditional"})}


def main(parts):
    c = PB.Checks("test_party_battle_leave")
    for name in parts:
        print(f"----- {name}", flush=True)
        part, options = PARTS[name]
        with party.Party("pbl" + name[:8], players=GAMES, transport="tcp", options=dict(options, battleAutoEnd=False)) as p:
            c.step(name, part, p, c)
    return c.done()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(PARTS)))
