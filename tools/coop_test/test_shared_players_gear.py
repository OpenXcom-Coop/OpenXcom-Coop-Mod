"""In a SHARED campaign with three players two of them equip soldiers from the same pile while the host is somewhere else,
then the host joins them and leaves again.

One SHARED campaign without auto-equip. Players 2 and 3 open the Soldiers inventory of the first base. The host stays on
the globe until `host_joins`. "Shows" always means the open screen of that machine.
  live_gear   player 2 puts an item from the pile on its soldier: player 3's screen shows it there, and both piles count
              the same. Then the other way round.
  last_item   there is one motion scanner. Both players click it in the same moment: one soldier has it, the same one on
              both screens, and no pile has another one.
  host_joins  the host opens the same screen, and so does player 4 in a game of four: it shows what both soldiers carry,
              and its pile counts the same.
  pointers    all three move their mouse: every screen draws the pointers of the two others, each with its name, where
              that player's mouse is.
  host_leaves the host closes its screen. Player 2 puts one more item on its soldier: player 3's screen shows it.
  saved       both players press OK: on every machine both soldiers have what the screens showed last.

EVIDENCE line per row, then PASS / FAIL. Exit 0 iff every row passes, else 1.
"""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import test_base_live_gear as live  # noqa: E402  (main-guarded: pile, saved)
import test_base_partner_held as held  # noqa: E402  (main-guarded: kinds)
import test_base_partner_pointer as pointer  # noqa: E402  (main-guarded: move, at, PT1, PT2)
import test_base_partner_view as screen  # noqa: E402  (main-guarded: carried, click, goto, view)
from harness import NO_AUTO_EQUIP  # noqa: E402
from shared_players import Rows, seats, soldiers_of, stack, until  # noqa: E402

GAMES = 3

BASE, LAST, PLENTY = "HostBase", "STR_MOTION_SCANNER", "STR_GRENADE"
SHOW_S = 6      # a change shows on the other screen within some tenths of a second
PLACES = (pointer.PT1, pointer.PT2, (100, 135), (60, 110))


def open_screen(gc, soldier):
    """HostBase, Soldiers, Inventory, and on to the soldier."""
    gc.ok({"cmd": "open_soldiers", "base": BASE})
    assert until(lambda: "SoldiersState" in stack(gc)), stack(gc)
    gc.ok({"cmd": "soldiers_inventory"})
    assert until(lambda: "InventoryState" in stack(gc)), stack(gc)
    assert screen.goto(gc, soldier, []), f"{gc.name} does not show soldier {soldier}"


def close_screen(gc):
    gc.ok({"cmd": "battle_inventory", "action": "ok"})
    assert until(lambda: stack(gc)[-1:] == ["SoldiersState"]), stack(gc)
    gc.ok({"cmd": "soldiers_ok"})
    assert until(lambda: stack(gc)[-1:] == ["GeoscapeState"]), stack(gc)


def cell_of(gc, item):
    """The pile's cell with that item on gc's screen, None when the page shows none."""
    return next(iter(held.kinds(gc).get(item) or {}), None)


def take(gc, item, cell=None):
    """Ctrl + click on the item in the pile: it goes onto the soldier that gc shows."""
    cell = cell or cell_of(gc, item)
    assert cell, f"{gc.name}: no {item} on the pile's page: {held.kinds(gc)}"
    try:
        return screen.click(gc, mod="ctrl", slot="STR_GROUND", x=cell[0], y=cell[1])
    finally:
        gc.cmd({"cmd": "inject_input", "kind": "modstate", "mod": "none"})


def count(gc, soldier, item):
    return sum(1 for e in screen.carried(gc, soldier) if e[1] == item)


def pointers(gc):
    """{seat: [x, y, name]} of the other players' pointers that gc's screen draws."""
    p = gc.ok({"cmd": "event_state"})["equip"]["presence"]
    drawn = p.get("seats")
    if drawn is None:  # a screen that knows one other player
        drawn = {str(p["peer"]["seat"]): p["drawn"]}
    return {int(n): [d["x"], d["y"], d["name"]] for n, d in drawn.items() if d.get("ptr")}


class Test:
    def __init__(self, p):
        self.p = p
        self.a, self.b = (1, 2) if p.has_seat(2) else (1, 0)
        self.own = {n: soldiers_of(p.host, n)[0] for n in seats(p)}
        self.on = [self.a, self.b]                     # the seats with an open screen

    def agree(self):
        """Every open screen shows the same gear on both soldiers and the same pile."""
        both = [self.own[self.a], self.own[self.b]]
        shown = [([screen.carried(self.p.seat(n), s) for s in both], live.pile(self.p.seat(n))) for n in self.on]
        return all(s == shown[0] for s in shown) and bool(shown[0][1])

    def evidence(self):
        both = [self.own[self.a], self.own[self.b]]
        return {f"seat {n}": {"gear": [screen.carried(self.p.seat(n), s) for s in both],
                              "pile": live.pile(self.p.seat(n))} for n in self.on}

    def one_more(self, seat, item):
        """That player puts one item on its own soldier. True when every open screen shows it."""
        gc, s = self.p.seat(seat), self.own[seat]
        had = count(gc, s, item)
        take(gc, item)
        return until(lambda: count(gc, s, item) == had + 1 and self.agree(), SHOW_S)

    def row_live_gear(self, r):
        for n in self.on:
            ok = self.one_more(n, PLENTY)
            r.check(f"live_gear seat {n}", ok, self.evidence())

    def row_last_item(self, r):
        gcs = [self.p.seat(n) for n in self.on]
        cells = [cell_of(gc, LAST) for gc in gcs]
        clicks = [threading.Thread(target=take, args=(gc, LAST, cell)) for gc, cell in zip(gcs, cells)]
        for t in clicks:
            t.start()
        for t in clicks:
            t.join()
        mine = [self.own[n] for n in self.on]
        ok = until(lambda: self.agree() and all(sum(count(gc, s, LAST) for s in mine) == 1
                                                and not live.pile(gc).get(LAST) for gc in gcs), SHOW_S)
        r.check("last_item", all(cells) and ok, dict(self.evidence(), cells=cells))

    def row_host_joins(self, r):
        late = [n for n in seats(self.p) if n not in self.on]
        if not late:
            return
        for n in late:
            open_screen(self.p.seat(n), self.own[self.a])
        self.on += late
        r.check("host_joins", until(self.agree, SHOW_S), self.evidence())

    def row_pointers(self, r):
        moved = {n: pointer.move(self.p.seat(n), at, {}) for n, at in zip(self.on, PLACES)}

        def right(n):
            want = {o: pointer.at(self.p.seat(n), at) + [self.p.names[o]] for o, at in zip(self.on, PLACES) if o != n}
            return pointers(self.p.seat(n)) == want
        ok = until(lambda: all(right(n) for n in self.on), SHOW_S)
        r.check("pointers", all(moved.values()) and ok, {"mouse moved": moved, "drawn": {
            n: pointers(self.p.seat(n)) for n in self.on}})

    def row_host_leaves(self, r):
        if self.b == 0:
            return
        close_screen(self.p.host)
        self.on.remove(0)
        r.check("host_leaves", self.one_more(self.a, PLENTY), self.evidence())

    def row_saved(self, r):
        want = {n: len(screen.carried(self.p.seat(n), self.own[n])) for n in self.on}
        for n in list(self.on):
            close_screen(self.p.seat(n))
        self.on = []

        def right():
            all_saved = {n: [len((live.saved(gc, BASE, self.own[n]) or {}).get("layout") or []) for gc in self.p.all]
                         for n in want}
            return all(set(v) == {want[n]} for n, v in all_saved.items())
        r.check("saved", until(right, SHOW_S), {"items on screen": want, "saved": {
            n: [live.saved(gc, BASE, self.own[n]) for gc in self.p.all] for n in want}})


def main():
    with party.Party("spgear", players=GAMES, options=dict(NO_AUTO_EQUIP)) as p:
        p.start_campaign("shared")
        p.slow_clock()
        for gc in reversed(p.all):
            for item, n in ((PLENTY, 8), (LAST, 1)):
                gc.ok({"cmd": "give_items", "item": item, "count": n, "base": BASE})
        t, r = Test(p), Rows()
        for n in t.on:
            open_screen(p.seat(n), t.own[n])
        for name in ("live_gear", "last_item", "host_joins", "pointers", "host_leaves", "saved"):
            r.run(name, lambda rows, name=name: getattr(t, "row_" + name)(rows))
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
