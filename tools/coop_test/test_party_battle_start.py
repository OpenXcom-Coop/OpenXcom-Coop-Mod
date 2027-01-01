"""The start of a custom battle with three players: turn 1 begins when the slowest player is there, and all players
equip on one screen at the same time.

  slow       the last player's game has the battle but does not say so yet. The others equip and press OK: turn 1 does not
             begin, and their line names the players who are still missing. It begins once that player is there and ready
  pointers   four pointers on one pile: every player sees the pointer and the name of every other player at its own place
  one item   players 2 and 3 pick up the same item at the same moment: one has it, the other's cursor is empty
  names      the first who is ready reads all missing names, each OK takes one name off

Run:  python tools/coop_test/test_party_battle_start.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 3
SCALE = 2   # window pixels per game pixel
POINTS = ((40, 30), (90, 50), (140, 70), (200, 90))   # one place on the equip screen for each seat


def equip(gc):
    return event_state(gc).get("equip") or {}


def view(gc):
    return gc.cmd({"cmd": "inventory_view"})


def line(gc):
    v = view(gc)
    return v.get("lineText") if v.get("lineVisible") else ""


def press_ok(gc):
    gc.ok({"cmd": "battle_inventory", "action": "ok"})


def waits_for(p, c, seat, missing):
    text = f"Waiting for {PB.names(p, missing)} to finish equipping"
    try:
        p.seat(seat).wait_for(text, lambda: line(p.seat(seat)) == text or None, timeout=6, interval=0.1)
    except Exception:
        pass
    c.want(f"seat {seat} reads", line(p.seat(seat)), text)


def close_briefings(p, seats):
    for seat in seats:
        gc = p.seat(seat)
        gc.wait_for("the briefing", lambda g=gc: session.has_state(g, "BriefingState") or None, timeout=90)
        gc.ok({"cmd": "close_briefing"} if seat else {"cmd": "click_widget", "match": "ok"})


def on_equip_screen(p, seats):
    p.wait_all("the equip screen", lambda gc: session.top_state(gc) == "InventoryState", seats=tuple(seats), timeout=60)


def setup(p):
    """The lobby, the battle settings with two soldiers for every client, OK. The last client holds its answer back."""
    last = len(p.all) - 1
    p.lobby("battle")
    p.ready()
    p.host.wait_for("START is possible", lambda: p.host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    p.host.ok({"cmd": "lobby_action"})   # a custom battle: no question, the battle settings are next
    p.host.wait_for("the battle settings", lambda: session.top_state(p.host) == "NewBattleState" or None)
    p.host.ok({"cmd": "newbattle_mission", "type": PB.MISSION})
    index = 0
    for seat in PB.seats_of(p)[1:]:
        for _ in range(2):
            p.host.ok({"cmd": "newbattle_seat_soldier", "seat": seat, "index": index})
            index += 1
    p.host.ok({"cmd": "set_seed", "seed": PB.SEED_MAP})
    p.seat(last).ok({"cmd": "hold_battle_ready", "on": True})
    p.host.ok({"cmd": "newbattle_ok"})
    close_briefings(p, PB.seats_of(p))
    p.seat(last).wait_for("the held answer", lambda: p.seat(last).ok({"cmd": "hold_battle_ready"}).get("held") or None, timeout=90)


def slow(p, c):
    last = len(p.all) - 1
    early = PB.seats_of(p)[:-1]
    on_equip_screen(p, early)
    for seat in early:
        press_ok(p.seat(seat))
    time.sleep(3)
    c.want("the turn while one player still loads", [battle_state(p.seat(s)).get("turn") for s in early], [0] * len(early))
    for seat in early:
        waits_for(p, c, seat, [last])
    for seat in early:
        p.seat(seat).ok({"cmd": "inventory_click", "widget": "ok"})   # a real click on OK takes it back
    p.wait_all("nobody is ready", lambda gc: not any(equip(gc).get("ready") or []), seats=tuple(early), timeout=10)
    p.seat(last).ok({"cmd": "hold_battle_ready", "on": False})
    on_equip_screen(p, PB.seats_of(p))


def move(gc, point):
    r = view(gc)["rect"]
    gc.ok({"cmd": "inject_input", "kind": "motion", "x": (r["x"] + point[0]) * SCALE, "y": (r["y"] + point[1]) * SCALE})


def pointers(p, c):
    for seat in PB.seats_of(p):
        move(p.seat(seat), POINTS[seat])
    time.sleep(1.5)
    for seat in PB.seats_of(p):
        seen = equip(p.seat(seat)).get("presence") or {}
        # one entry per player. A build with one pointer for "the other player" has that one only
        drawn = {int(k): d for k, d in (seen.get("seats") or {}).items()} or \
            {(seen.get("peer") or {}).get("seat"): seen.get("drawn") or {}}
        r = view(p.seat(seat))["rect"]
        c.want(f"seat {seat} sees the pointers of the others",
               sorted((k, d.get("name"), d.get("x") - r["x"], d.get("y") - r["y"]) for k, d in drawn.items() if d.get("ptr")),
               [(s, p.names[s]) + POINTS[s] for s in PB.seats_of(p) if s != seat])


def one_item(p, c):
    a, b = PB.seats_of(p)[-2:]
    item = next(g for g in view(p.seat(a))["ground"] if g["x"] < 12)
    ids = [g["id"] for g in view(p.seat(b))["ground"] if (g["x"], g["y"]) == (item["x"], item["y"])]
    for seat in (a, b):
        p.seat(seat).ok({"cmd": "inventory_click", "slot": "STR_GROUND", "x": item["x"], "y": item["y"]})
    time.sleep(1.5)
    held = [view(p.seat(s)).get("selectedItem") for s in (a, b)]
    print(f"     cell {item['x']},{item['y']} held {ids}, the cursors of seats {a} and {b} hold {held}", flush=True)
    c.want("the two cursors hold the same item", held[0] == held[1] and held[0] not in (None, -1), False)
    for gc in p.all:
        table = ((equip(gc).get("presence") or {}).get("holds") or {}).get("table") or []
        c.want(f"{gc.name}: held items of seats {a} and {b}", [table[s] for s in (a, b)] if table else None,
               [h if h is not None else -1 for h in held])
    for seat in (a, b):
        p.seat(seat).ok({"cmd": "inventory_click", "slot": "STR_GROUND", "x": item["x"], "y": item["y"], "button": "right"})


def names(p, c):
    order = PB.seats_of(p)[1:] + [0]
    for n, seat in enumerate(order[:-1]):
        press_ok(p.seat(seat))
        for reader in order[:n + 1]:
            waits_for(p, c, reader, sorted(order[n + 1:]))
    press_ok(p.seat(order[-1]))
    p.wait_all("turn 1", lambda gc: battle_state(gc).get("turn") == 1, timeout=60)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    p.assert_battles_equal("turn 1 begins")


def main(games=GAMES):
    c = PB.Checks(f"test_party_battle_start with {games} players")
    with party.Party(f"p{games}start", players=games) as p:
        setup(p)
        c.step("slow", slow, p, c)
        c.step("pointers", pointers, p, c)
        c.step("one item", one_item, p, c)
        c.step("names", names, p, c)
        c.step("end", p.finish)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
