"""Helpers of the test_shared_players_* tests: a SHARED campaign with three or four players (party.py).

Seats: 0 is the host, 1 to 3 are the clients. Every check asks every machine that is there.
"""

import json
import time

import session

W = 15          # an order and its answer take well under a second on a small world
STAY_S = 2.0    # a window or screen that must not open or close gets this long to do it


def until(pred, timeout=W, interval=0.05):
    """True as soon as pred() is true, False after `timeout` seconds."""
    t0 = time.time()
    while not pred():
        if time.time() - t0 >= timeout:
            return False
        time.sleep(interval)
    return True


def stack(gc):
    return session.states_stripped(gc)


def seats(p):
    """The seats of the players that this run has."""
    return [n for n in range(4) if p.has_seat(n)]


def soldiers(gc):
    """{id: (owner, name)} of every soldier at a base."""
    return {s["id"]: (s["owner"], s["name"]) for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def soldiers_of(gc, seat):
    return sorted(i for i, (owner, _name) in soldiers(gc).items() if owner == seat)


def in_transit(gc):
    """The owners of the soldiers on their way to the first base, sorted."""
    return sorted(gc.ok({"cmd": "incoming_transfers"})["soldierOwners"])


def on_the_way(gc, item):
    return gc.ok({"cmd": "incoming_transfers"})["items"].get(item, 0)


def stock(gc, item):
    return gc.ok({"cmd": "geo_state"})["bases"][0]["items"].get(item, 0)


def order_stats(gc):
    return gc.ok({"cmd": "shared_stats"})


def boxes(gc):
    """How many co-op windows are open."""
    return sum(1 for s in stack(gc) if s == "CoopState")


def box_text(gc):
    r = gc.ok({"cmd": "coop_dialog_info"})
    return r.get("title") if r.get("present") else None


def close_boxes(p):
    for gc in p.all:
        for _ in range(5):
            if not boxes(gc):
                break
            gc.cmd({"cmd": "coop_dialog_back"})
            time.sleep(0.2)


def answer_reports(p):
    """Every machine answers its report windows with DON'T SEND, late ones too. Then everybody is on the globe."""
    quiet = time.time()
    while time.time() - quiet < STAY_S:
        for gc in p.all:
            if stack(gc)[-1:] == ["CoopReportState"]:
                session.click_widget_ready(gc, "DON'T SEND")
                quiet = time.time()
        time.sleep(0.1)
    p.wait_globe()


def open_list(gc, screen, state, item=None, amount=0):
    """Opens the Sell or Purchase screen of the first base and sets one amount."""
    gc.ok({"cmd": "open_screen", "screen": screen})
    assert until(lambda: stack(gc)[-1:] == [state]), f"{gc.name}: {state} is not on top: {stack(gc)}"
    if item:
        gc.ok({"cmd": "screen_set_amount", "item": item, "amount": amount})


def pick_site(host):
    """The host picks a site for the first base and gets the name window."""
    pick = {"cmd": "place_first_base", "confirm": False}
    if not host.cmd(dict(pick, lon=session.HOST_LON, lat=session.HOST_LAT)).get("ok"):
        host.ok(dict(pick, lon=session.LAND_LON, lat=session.LAND_LAT))


def type_text(gc, text):
    """Types into the open window's text field, once it shows (a hidden field drops the keys)."""
    assert until(lambda: any(str(w.get("type", "")).endswith("::TextEdit") and w.get("hidden") is False
                             for w in gc.ok({"cmd": "list_widgets"})["widgets"])), f"{gc.name}: no text field"
    for ch in text:
        gc.ok({"cmd": "inject_input", "kind": "key", "key": ord(ch), "unicode": ord(ch)})


def set_funds(p, value):
    for gc in reversed(p.all):  # the host last, so that no client sees a difference for long
        gc.ok({"cmd": "set_funds", "value": value})


class Rows:
    """Prints an EVIDENCE line and a PASS or FAIL line per row. `result()` is the exit code."""

    def __init__(self):
        self.bad, self.done = [], 0

    def check(self, row, ok, evidence):
        self.done += 1
        print(f"EVIDENCE {row}: {json.dumps(evidence, sort_keys=True, default=str)}", flush=True)
        print(f"{'PASS' if ok else 'FAIL'} {row}", flush=True)
        if not ok:
            self.bad.append(row)
        return ok

    def run(self, name, fn, *args):
        """A row that stops with an error is red with that error, and the next row runs."""
        try:
            fn(self, *args)
        except (AssertionError, RuntimeError, TimeoutError, KeyError) as e:
            self.check(name, False, {"stopped": f"{type(e).__name__}: {str(e)[:600]}"})

    def result(self):
        print(f"{self.done - len(self.bad)} of {self.done} rows pass" + (f", red: {self.bad}" if self.bad else ""))
        return 1 if self.bad or not self.done else 0
