"""Every player of a Shared campaign has the same Sell list open and changes it.

  1. Each player raises the rifles by one, the last player also marks two pistols. Every screen shows the same amounts and
     value, a plus sign for each player who changed a row, in seat order, and the names of all the others, each in that
     player's colour.
  2. The second player closes the list. The others keep every change and lose that one name.
  3. The last player (with two players the host) presses the OK: every machine sells the same and has the same money, and
     the lists that are still open show 0.
  4. The same signs on the Purchase, Transfer and Alien Containment lists. A craft with soldiers of all aboard is not
     transferred, and the message names all the others.
  5. All open the list again and the last player leaves the game: nobody else's list counts that player any more, and
     what was marked is still there.

  * PASS (exit 0) or FAIL (exit 1) with what each machine shows.

Run:  python tools/coop_test/test_list_of_all_players.py      (OXC_PARTY_PLAYERS=2 or 3 for fewer players)
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
import test_shared_list_marks as marks  # noqa: E402
import test_shared_page3 as p3  # noqa: E402
import test_shared_selection as selection  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402

GAMES = 4

BASE, RIFLE, PISTOL = "HostBase", "STR_RIFLE", "STR_PISTOL"
ALIEN, SECOND = "STR_SECTOID_SOLDIER", "Second Base"
LABEL = "Also on this screen"
fails = []


def check(what, problems):
    print(("PASS " if not problems else "FAIL ") + what + ("" if not problems else ": " + " | ".join(problems)), flush=True)
    fails.extend([what] if problems else [])


def until(p, view, want, seats, timeout=10):
    """Every seat's view(gc, seat) equals want(seat). Returns what differs."""
    end = time.monotonic() + timeout
    while True:
        got = {n: view(p.seat(n), n) for n in seats}
        wrong = {n: v for n, v in got.items() if v != want(n)}
        if not wrong:
            return []
        if time.monotonic() > end:
            return [f"seat {n} has {v}, want {want(n)}" for n, v in wrong.items()]
        time.sleep(0.1)


def open_list(p):
    for gc in p.all:
        gc.ok({"cmd": "open_screen", "screen": "sell", "base": BASE})
    p.wait_all("the Sell list is open", lambda gc: session.top_state(gc) == "SellState" and p3.rows(gc).get("rows"))


def amounts(gc, _seat=None):
    r = marks.rows(gc)
    return [p3.as_int((marks.item_row(r, item).get("cells") or [None] * 4)[2]) for item in (RIFLE, PISTOL)]


def viewers(gc, _seat=None):
    return sorted((selection.sel(gc, selection.SEL_KEY) or {}).get("viewers") or [])


def names(p, there):
    """The others in `there` are named on each of these screens, in their colours, and nobody else is."""
    def shown(gc, _seat):
        items = [t for t in marks.rows(gc).get("textItems") or [] if t.get("visible")]
        named = {t["text"].rstrip(", "): t.get("seats") for t in items if t["text"].rstrip(", ") in p.names}
        return any(t["text"].startswith(LABEL) for t in items), named
    return until(p, shown, lambda seat: (len(there) > 1, {p.names[n]: [n] for n in there if n != seat}), there)


def state(gc, _seat=None):
    report = gc.ok({"cmd": "base_report", "base": BASE})["storage"]
    return [report.get(RIFLE, 0), report.get(PISTOL, 0), gc.ok({"cmd": "geo_state"})["funds"]]


def signs_of_all(p, what, item, column):
    """Each player raises the item's row by one on the open list, whose amount stands in `column`."""
    seats = list(range(p.players))
    shown = lambda gc, _: p3.as_int((marks.item_row(marks.rows(gc), item).get("cells") or [None] * (column + 1))[column])
    bad = []
    marks.show(p.all, item)
    for n in seats:
        p3.set_amount(p.seat(n), n + 1, item=item)
        bad += until(p, shown, lambda _: n + 1, seats)
    bad += until(p, lambda gc, _: marks.marks(marks.rows(gc), item), lambda _: seats, seats)
    check(f"{what}: every screen has the same amount and a sign for every player", bad)


def close_list(p):
    for gc in p.all:
        for _ in range(3):
            if session.top_state(gc) != "GeoscapeState":
                p3.click(gc, "Cancel")
                time.sleep(0.2)
    p.wait_globe()


def build(p, base, facility, x, y):
    """A finished facility in this base on every machine."""
    there = lambda gc: gc.ok({"cmd": "geo_state"})["bases"][base]
    count = len(there(p.host)["facilities"])
    p.host.ok({"cmd": "fac_build", "base": there(p.host)["name"], "facility": facility, "x": x, "y": y})
    p.wait_all(facility, lambda gc: len(there(gc)["facilities"]) == count + 1)
    for gc in p.all:
        gc.ok({"cmd": "set_facility_build_time", "baseId": base, "index": count, "time": 0})


def other_lists(p):
    last = p.players - 1
    build(p, 0, "STR_ALIEN_CONTAINMENT", 0, 3)
    for gc in p.clients + [p.host]:
        gc.ok({"cmd": "give_items", "item": ALIEN, "count": 6, "base": BASE})
    for gc in p.all:
        gc.ok({"cmd": "open_screen", "screen": "purchase", "base": BASE})
    p.wait_all("the Purchase list", lambda gc: session.top_state(gc) == "PurchaseState" and p3.rows(gc).get("rows"))
    signs_of_all(p, "purchase", PISTOL, 3)
    close_list(p)
    for gc in p.all:
        gc.ok({"cmd": "screen_push", "screen": "containment", "base": 0, "prisonType": 0})
    p.wait_all("the containment list", lambda gc: session.top_state(gc) == "ManageAlienContainmentState"
               and p3.rows(gc).get("rows"))
    signs_of_all(p, "containment", ALIEN, 3)
    close_list(p)

    p.host.ok({"cmd": "build_new_base", "lon": LAND_LON + 0.1, "lat": LAND_LAT, "name": SECOND, "liftX": 2, "liftY": 2})
    p.wait_all("the second base", lambda gc: len(gc.ok({"cmd": "geo_state"})["bases"]) == 2)
    build(p, 1, "STR_GENERAL_STORES", 3, 2)
    craft = next(c["id"] for c in p.host.ok({"cmd": "geo_state"})["bases"][0]["crafts"] if c["type"] == "STR_SKYRANGER")
    crew = [s["id"] for s in selection.roster(p.host) if s.get("craftId") == craft]
    assert len(crew) >= p.players, f"setup: the crew is {crew}"
    for gc in p.all:
        for i, soldier in enumerate(crew):
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": soldier, "owner": i % p.players})
        gc.ok({"cmd": "screen_push", "screen": "transfer_base", "base": 0})
    p.wait_all("the base to send to", lambda gc: session.top_state(gc) == "TransferBaseState")
    time.sleep(0.2)
    for gc in p.all:
        gc.ok({"cmd": "screen_pick_base", "from": 0, "to": 1})
    p.wait_all("the Transfer list", lambda gc: session.top_state(gc) == "TransferItemsState" and p3.rows(gc).get("rows"))
    signs_of_all(p, "transfer", PISTOL, 2)
    gc = p.seat(last)
    row = next(i for i, r in enumerate(p3.rows(gc)["rows"]) if r["cells"][0].upper().startswith("SKYRANGER"))
    gc.cmd({"cmd": "screen_set_amount", "row": row, "amount": 1})
    others = list(p.names[:last])
    want = "Soldiers of " + (", ".join(others[:-1]) + " and " if others[1:] else "") + others[-1] + " are aboard this craft."
    said = " ".join(" ".join(str(w["text"]) for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []
                             if w.get("text") and w.get("visible")).split())
    check("the craft's message names all the others", [] if session.top_state(gc) == "ErrorMessageState" and want in said
          else [f"{session.top_state(gc)} says {said!r}, want {want!r}"])
    if session.top_state(gc) == "ErrorMessageState":
        gc.cmd({"cmd": "dismiss_popup"})
    close_list(p)
    p.assert_worlds_equal("after the other lists")


def run(p):
    seats, last = list(range(p.players)), p.players - 1
    p.start_campaign("shared")
    p.slow_clock()
    for gc in p.clients + [p.host]:
        for item in (RIFLE, PISTOL):
            gc.ok({"cmd": "give_items", "item": item, "count": 20, "base": BASE})
    had = state(p.host)
    check("setup: one store and one purse", until(p, state, lambda n: had, seats))

    open_list(p)
    for n in seats:
        p3.set_amount(p.seat(n), n + 1, item=RIFLE)
        bad = until(p, amounts, lambda _: [n + 1, 0], seats)
        if bad:
            check(f"seat {n} raises the rifles to {n + 1}", bad)
    p3.set_amount(p.seat(last), 2, item=PISTOL)
    want = [p.players, 2]
    check("every screen has the same amounts", until(p, amounts, lambda _: want, seats))
    value = marks.total_text(marks.rows(p.host))
    check("every screen has the same value", until(p, lambda gc, _: marks.total_text(marks.rows(gc)), lambda _: value, seats))
    signs = {}
    for item in (RIFLE, PISTOL):
        marks.show(p.all, item)
        signs[item] = until(p, lambda gc, _: marks.marks(marks.rows(gc), item), lambda _: seats if item == RIFLE else [last], seats)
    check("a sign for every player who changed a row", signs[RIFLE] + signs[PISTOL])
    check("every screen names the others in their colours", names(p, seats))

    p3.click(p.seat(1), "Cancel")
    there = [n for n in seats if n != 1]
    check("the second player closes the list: the others keep the changes",
          until(p, viewers, lambda _: there, there) + until(p, amounts, lambda _: want, there) + names(p, there))

    seller = there[-1]
    p3.click(p.seat(seller), "Sell/Sack")
    sold = lambda gc, n: state(gc)[:2]
    check(f"seat {seller} presses the OK: every machine sells the same", until(
        p, sold, lambda _: [had[0] - want[0], had[1] - want[1]], seats))
    now = state(p.host)[2]
    check("every machine has the same money, and more than before", until(p, lambda gc, _: state(gc)[2], lambda _: now, seats)
          + ([] if now > had[2] else [f"the money went from {had[2]} to {now}"]))
    left = [n for n in there if n != seller]
    check("the lists that are still open show 0", until(p, amounts, lambda _: [0, 0], left))
    for n in left:
        p3.click(p.seat(n), "Cancel")
    p.wait_globe()
    p.assert_worlds_equal("after the sale")
    other_lists(p)

    open_list(p)
    p3.set_amount(p.host, 3, item=RIFLE)
    check("all have the list open again", until(p, amounts, lambda _: [3, 0], seats) + until(p, viewers, lambda _: seats, seats))
    p.leave(last)
    there = seats[:-1]
    check("the last player leaves the game: no list counts that player, the changes are there",
          until(p, viewers, lambda _: there, there, 30)
          + until(p, lambda gc, _: selection.sel_rows(gc, selection.SEL_KEY), lambda _: {"i:" + RIFLE: 3}, there))


def main():
    t0 = time.time()
    with party.Party("listall", players=GAMES) as p:
        try:
            run(p)
        except (AssertionError, TimeoutError, RuntimeError) as e:
            check("the run", [f"{type(e).__name__}: {e}"])
    print(f"  ({time.time() - t0:.1f} s)")
    if fails:
        print("FAILED: " + ", ".join(fails))
        sys.exit(1)
    print("PASS: all players share one list")


if __name__ == "__main__":
    main()
