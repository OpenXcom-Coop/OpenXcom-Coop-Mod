"""test_crew_locked_in.py: with traditional turns the soldier lists say who cannot leave the craft in the first turn.

The players' turns follow each other, the host's first. A soldier is locked in when every way out of the craft leads past
a soldier of a player whose turn comes later. One base, one Skyranger with soldiers of both players aboard: its deck is two
places wide and seven deep, the ramp is at its near end and the only way out, and the crew fills the deck from the ramp on.
So the first soldiers of the order leave first. Rows, for a Shared and for a Separate campaign, with traditional turns
chosen by the host and parallel turns in the client's options:

  free         SEQUENCE puts the host's soldiers at the ramp: no window, no text
  half         one of the second player's soldiers moves to the front: the other place at the ramp is still a way out
  created      a second one moves to the front: a window names the host's soldiers on both machines, and after OK a text on
               the list names them
  once         another change while they are locked in brings no second window
  opening      the window comes again each time one of the two lists is opened
  hyphen       Separate, which locks four soldiers in: the window names everybody also when a hyphen ends one of its lines
  random       both lists and the check leave the random numbers of each machine as they were
  orders       for a number of orders the text names exactly the soldiers that a drawing of the deck finds locked in
  gone         ALTERNATE takes the text away, and the lists open without a window
  layout       with a saved layout for the craft type that begins at the far end, the same order locks nobody in
  own layout   a layout of this craft alone counts before the one for its type
  landing      the landing question shows the text
  battle       the soldiers stand in the battle where the check has put them, on both machines
  parallel     with parallel turns chosen by the host, and traditional ones in the client's options, nobody is locked in

Run:  python tools/coop_test/test_crew_locked_in.py [shared] [separate] [parallel]
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import random
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_everyones_soldiers as lists  # noqa: E402
import test_order_checks as orders  # noqa: E402
from screen_clicks import click, texts  # noqa: E402
from test_everyones_soldiers import ALTERNATE, BASE, BASE_LIST, CRAFT_LIST, SEQUENCE, SKY, crew_first  # noqa: E402

SILENT_SKIP = "ALTERNATE is there for two players only, test_crew_many_players.py has the rows for more"
PORTS = {"shared": (48810, 48811, 48103), "separate": (48812, 48813, 48104), "parallel": (48814, 48815, 48105)}
WINDOW, LANDING = "CrewLockState", "ConfirmLandingState"
SENTENCE, TEXT = " cannot leave the craft in the first turn.", "LOCKED IN: "
DECK = [(x, y, 1) for y in range(9, 16) for x in (4, 5)]    # in the order in which the crew fills it
RAMP_ROW = 9
HYPHEN = ("Kamea Matenga", "Nathan Maes", "Jale Okuyan", "Joon-ho Gang")    # "Joon-" ends the window's first line
TRADITIONAL, PARALLEL = {"CoopTurnMode": "traditional"}, {"CoopTurnMode": "parallel"}
check = lists.check


def locked_in(crew, owner, deck):
    """The drawing: soldier n of the crew stands on deck[n]. Who has no way to the ramp past the later players?"""
    at = dict(zip(crew, deck))
    out = []
    for sid in crew:
        blocked = {at[i] for i in crew if owner[i] > owner[sid]}
        seen, todo = {at[sid]}, [at[sid]]
        while todo:
            x, y, z = todo.pop()
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    n = (x + dx, y + dy, z)
                    if n in DECK and n not in blocked and n not in seen:
                        seen.add(n)
                        todo.append(n)
        if not any(y == RAMP_ROW for _, y, _ in seen):
            out.append(sid)
    return out


def named(text):
    """The names in "Anna", "Anna and Ben", "Anna, Ben and Carl"."""
    return re.split(r", | and ", text)


def line_names(line, want):
    """Does the one line on the list name exactly these soldiers? Without room for all it names the first ones and says how
    many more there are. The window always names everybody."""
    if not line or not want:
        return not line and not want
    more = re.fullmatch(r"(\d+) more", line[-1])
    if not more:
        return line == want
    return len(line) > 1 and line[:-1] == want[:len(line) - 1] and len(line) - 1 + int(more.group(1)) == len(want)


class Locks(lists.Lists):
    def top(self, gc):
        return session.states_stripped(gc)[-1]

    def roster_names(self, gc):
        return {s["id"]: s["name"] for s in self.roster(gc)}

    def names(self, ids):
        by_id = self.roster_names(self.host)
        return [by_id[i] for i in ids]

    def text(self, gc):
        """The names in the list's text, None without a text."""
        found = [t for t in texts(gc) if t.startswith(TEXT)]
        return named(found[0][len(TEXT):]) if found else None

    def window(self, gc, wait=3.0):
        """The names in the window on top, None without a window."""
        if not orders.poll(lambda: self.top(gc) == WINDOW, wait):
            return None
        said = next((t for t in texts(gc) if SENTENCE in t), "")
        return named(said.split(SENTENCE)[0])

    def close_window(self, gc):
        if self.top(gc) == WINDOW:
            click(gc, lambda w: w.get("text") == "OK")     # waits until the window has opened
            assert orders.poll(lambda: self.top(gc) != WINDOW, 3), ("premise: OK closes the window", session.states_stripped(gc))

    def reopen(self, which):
        for gc in self.w.both:
            self.open(gc, which)
            self.window(gc, 0.6)
            self.close_window(gc)

    def open(self, gc, which):
        gc.ok({"cmd": "close_screens"})
        top = "SoldiersState" if which == BASE_LIST else "CraftSoldiersState"
        if which == BASE_LIST:
            gc.ok({"cmd": "open_soldiers", "base": BASE})
        else:
            gc.ok({"cmd": "open_screen", "screen": "craft_soldiers", "base": BASE, "craft_id": self.craft, "craft_type": SKY})
        gc.wait_for(top, lambda: top in session.states_stripped(gc) or None, timeout=10, interval=0.05)

    def crew_order(self, gc=None):
        """The crew in the order in which it leaves the craft, also while a window covers the list."""
        gc = gc or self.host
        return crew_first(gc.ok({"cmd": "crew_order", "base": BASE})["order"], self.crew(gc))

    def put(self, crew):
        """The crew in this order, by a message of the client."""
        ok, why = self.w.order(self.client, "soldier_order", BASE, {"order": crew})
        assert ok and orders.poll(lambda: all(self.crew_order(gc) == crew for gc in self.w.both)), ("premise: the order", why)

    def client_first(self):
        """The client's soldiers at the ramp, the host's behind them. Returns the crew and the host's part of it."""
        owner = self.owner()
        crew = sorted(self.crew_order(), key=lambda i: -owner[i])
        self.put(crew)
        return crew, [i for i in crew if owner[i] == 0]

    def places(self, gc):
        r = gc.ok({"cmd": "crew_places", "base": BASE, "craft_id": self.craft, "craft_type": SKY})
        return {p["id"]: (p["x"], p["y"], p["z"]) for p in r["places"]}, r["locked"]

    def lay_out(self, places):
        """Saves a layout for the craft type, or deletes it."""
        ok, why = self.w.order(self.host, "craft_deployment", "", {"craftType": SKY, "saved": bool(places),
                                                                 "positions": [list(p) + [0] for p in places]})
        assert ok, ("premise: the layout", why)


def expect(ls, row, ids, window):
    """Both machines: the window (True: it names ids, False: none), then the text."""
    want = ls.names(ids)
    for gc in ls.w.both:
        said = ls.window(gc, 4.0 if window else 1.0)
        check(f"{row}, {gc.name}: " + ("a window names them" if window else "no window"), said == (want if window else None),
              f"the window names {said}, wanted {want if window else None}, screens {session.states_stripped(gc)}")
        ls.close_window(gc)
        orders.poll(lambda: line_names(ls.text(gc), want), 3)
        text = ls.text(gc)
        check(f"{row}, {gc.name}: " + ("a text names them" if ids else "no text"), line_names(text, want),
              f"the text names {text}, wanted {want or None}, texts {[t for t in texts(gc) if t]}")


def rows_lists(ls):
    """False when nothing at all is said about a soldier who is locked in."""
    owner, mode = ls.owner(), ls.mode
    ls.reopen(CRAFT_LIST)
    ls.press(ls.client, SEQUENCE)
    assert orders.poll(lambda: [owner[i] for i in ls.crew_order()] == sorted(owner[i] for i in ls.crew(ls.host))), \
        ("premise: the host's soldiers first", ls.crew_order(), owner)
    expect(ls, f"{mode}, free", [], False)
    for step in ("half", "created"):
        crew = ls.crew_order()
        last = crew[-1]
        ls.move(ls.client, CRAFT_LIST, ls.shown(ls.client).index(last), up=True, whole=True)
        assert orders.poll(lambda: ls.crew_order(ls.host) == ls.crew_order(ls.client) == [last] + crew[:-1]), \
            ("premise: the last one is the first now", crew, ls.crew_order())
        crew = ls.crew_order()
        want = locked_in(crew, owner, DECK)
        assert want == ([i for i in crew if owner[i] == 0] if step == "created" else []), ("premise: the drawing", step, crew, want)
        if step == "half":
            expect(ls, f"{mode}, half", [], False)
    before = len(lists.failures)
    expect(ls, f"{mode}, created", want, True)
    if len(lists.failures) == before + 4:
        return False
    order = ls.shown(ls.host)
    out = next(n for n in range(1, len(order)) if order[n] not in crew)
    ls.move(ls.client, CRAFT_LIST, out, up=True)
    ls.both_show(lists.moved(order, out, out - 1))
    expect(ls, f"{mode}, once", want, False)
    for which in (BASE_LIST, CRAFT_LIST):
        seeds = {gc.name: gc.ok({"cmd": "set_seed", "seed": 12345 + seat})["seed"] for seat, gc in enumerate(ls.w.both)}
        for gc in ls.w.both:
            ls.open(gc, which)
        expect(ls, f"{mode}, opening the {which}", want, True)
        now = {gc.name: gc.ok({"cmd": "crew_places", "base": BASE, "craft_id": ls.craft, "craft_type": SKY})["seeds"]
               for gc in ls.w.both}
        check(f"{mode}, random, the {which}", now == {name: [seed, seed] for name, seed in seeds.items()}, (seeds, now))
    if mode != "separate":
        return True
    assert len(want) == len(HYPHEN), ("premise: four of them", want)
    for sid, name in zip(want, HYPHEN):
        ok, why = ls.w.order(ls.host, "soldier_rename", BASE, {"soldierId": sid, "name": name})
        assert ok, ("premise: the name", why)
    assert orders.poll(lambda: all(ls.roster_names(gc)[want[0]] == HYPHEN[0] for gc in ls.w.both)), "premise: the names arrive"
    for gc in ls.w.both:
        ls.open(gc, CRAFT_LIST)
    expect(ls, f"{mode}, hyphen", want, True)
    return True


def rows_orders(ls):
    owner, rng = ls.owner(), random.Random(4)
    crew, sizes = ls.crew_order(), set()
    for _ in range(12):
        rng.shuffle(crew)
        ls.put(crew)
        want = locked_in(crew, owner, DECK)
        sizes.add(len(want))
        for gc in ls.w.both:
            ls.window(gc, 0.4)
            ls.close_window(gc)
            orders.poll(lambda: line_names(ls.text(gc), ls.names(want)), 2)
            check(f"{ls.mode}, orders, {gc.name}: {''.join(str(owner[i]) for i in crew)} locks {len(want)} in",
                  line_names(ls.text(gc), ls.names(want)), f"the text names {ls.text(gc)}, the drawing {ls.names(want)}")
    assert len(sizes) > 2, ("premise: orders with and without a lock-in", sizes)
    ls.press(ls.client, ALTERNATE)
    time.sleep(0.5)
    expect(ls, f"{ls.mode}, gone", [], False)
    for which in (BASE_LIST, CRAFT_LIST):
        for gc in ls.w.both:
            ls.open(gc, which)
        expect(ls, f"{ls.mode}, gone, opening the {which}", [], False)


def rows_layout(ls):
    crew, first = ls.client_first()
    for gc in ls.w.both:
        ls.window(gc)
        ls.close_window(gc)
        places, locked = ls.places(gc)
        check(f"{ls.mode}, {gc.name}: without a layout the crew fills the deck from the ramp on",
              places == dict(zip(crew, DECK)) and locked == first, (places, locked))
    ls.lay_out(DECK[::-1])
    orders.poll(lambda: all(ls.places(gc)[1] == [] for gc in ls.w.both), 4)
    for gc in ls.w.both:
        places, locked = ls.places(gc)
        check(f"{ls.mode}, layout, {gc.name}: the crew stands on the places of the layout, and nobody is locked in",
              places == dict(zip(crew, DECK[::-1])) and locked == [], (places, locked))
    for gc in ls.w.both:
        ls.open(gc, CRAFT_LIST)
    expect(ls, f"{ls.mode}, layout", [], False)
    own = dict(zip(crew, DECK))
    for gc in ls.w.both:
        gc.ok({"cmd": "crew_own_layout", "base": BASE, "craft_id": ls.craft, "craft_type": SKY,
               "places": [[i] + list(p) for i, p in own.items()]})
        places, locked = ls.places(gc)
        check(f"{ls.mode}, own layout, {gc.name}: the craft's own places count before the ones of its type",
              places == own and locked == first, (places, locked))
        gc.ok({"cmd": "crew_own_layout", "base": BASE, "craft_id": ls.craft, "craft_type": SKY, "places": []})
    if ls.mode == "separate":
        ls.lay_out([])      # this mode's battle has the places without a layout, the other one's has a layout
    else:
        ls.lay_out(DECK[1::-1] + DECK[2:])     # two places changed: the host's soldiers stay locked in
    orders.poll(lambda: all(ls.places(gc)[1] == first for gc in ls.w.both), 4)


def rows_landing_and_battle(ls):
    host, client = ls.host, ls.client
    promised = [ls.places(gc)[0] for gc in ls.w.both]
    want = ls.names(ls.places(host)[1])
    check(f"{ls.mode}: both machines find the same places", promised[0] == promised[1] and want, (promised, want))
    for gc in ls.w.both:
        gc.ok({"cmd": "close_screens"})     # the clock stands while a screen of the base is open
    lists.land(ls)
    asked = (host, client) if ls.mode == "shared" else (host,)
    for gc in asked:
        gc.wait_for("the landing question", lambda: ls.top(gc) == LANDING or None, timeout=20, interval=0.1)
        check(f"{ls.mode}, landing, {gc.name}: the question names the soldiers", line_names(ls.text(gc), want), [t for t in texts(gc) if t])
    lists.enter(ls)
    for gc in ls.w.both:
        at = {u["soldierId"]: (u["x"], u["y"], u["z"]) for u in session.battle_state(gc)["units"]
              if u["faction"] == 0 and u["soldierId"] in promised[0]}
        away = {tuple(a - b for a, b in zip(at[i], promised[0][i])) for i in at}
        check(f"{ls.mode}, battle, {gc.name}: every soldier stands where the check has put them",
              len(at) == len(promised[0]) and len(away) == 1, (at, promised[0]))


def run(name):
    mode = "separate" if name == "parallel" else name
    kind = lists.MODES[mode][0]
    host, client = (PARALLEL, TRADITIONAL) if name == "parallel" else (TRADITIONAL, PARALLEL)
    js = shared_fixture.bring_up(f"locked_{name}", PORTS[name], campaign_mode=kind, host_options=host, client_options=client)
    try:
        w = orders.World(js, kind == "coop")
        orders.slow(w)
        ls = Locks(mode, w)
        lists.set_up(ls)
        if name == "parallel":
            ls.reopen(CRAFT_LIST)
            ls.client_first()
            expect(ls, name, [], False)
            for gc in ls.w.both:
                ls.open(gc, BASE_LIST)
            expect(ls, name, [], False)
        elif rows_lists(ls):
            rows_orders(ls)
            rows_layout(ls)
            rows_landing_and_battle(ls)
    finally:
        js.shutdown()


def main():
    t0 = time.time()
    for name in sys.argv[1:] or PORTS:
        run(name)
    print(f"test_crew_locked_in: {'PASS' if not lists.failures else 'FAIL ' + str(lists.failures)} "
          f"in {time.time() - t0:.1f}s", flush=True)
    return 0 if not lists.failures else 1


if __name__ == "__main__":
    sys.exit(main())
