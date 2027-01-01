"""Helpers of the test_shared_players_* tests: a SHARED campaign with three or four players (party.py).

Seats: 0 is the host, 1 to 3 are the clients. Every check asks every machine that is there.
"""

import json
import time

import geo
import session

SKYRANGER = "STR_SKYRANGER"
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


def back_again(p, seat, press=False):
    """One look at the way back of a player who joins again: closes the "has joined" windows and, in a game of two, presses
    the host's RESUME. In a bigger game nobody presses anything: the window has to close by itself. press: the host presses
    RESUME there too if its window has that button, for a test that is about something else.
    True when no waiting window is left on any machine."""
    joining = [gc for gc in p.all if session.has_state(gc, "Profile")]
    for gc in joining:
        gc.cmd({"cmd": "profile_ok", "top": True})
    if (press or len(seats(p)) == 2) and p.host.ok({"cmd": "coop_dialog_info"}).get("backVisible"):
        p.host.cmd({"cmd": "coop_dialog_back"})
    return p.has_seat(seat) and not joining and not any(boxes(gc) for gc in p.all)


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
    """The common money on every machine. The host first: a message that it sent a moment before can still bring the old
    amount to a client, so this looks until all have the new one."""
    def same():
        for gc in p.all:
            if gc.ok({"cmd": "geo_state"})["funds"] != value:
                gc.ok({"cmd": "set_funds", "value": value})
        time.sleep(0.2)
        return all(gc.ok({"cmd": "geo_state"})["funds"] == value for gc in p.all)
    assert until(same), [gc.ok({"cmd": "geo_state"})["funds"] for gc in p.all]


def hire(p, each):
    """Every player hires so many soldiers. Returns when they are at the base on every machine."""
    want = len(soldiers(p.host)) + each * len(seats(p))
    for n in seats(p):
        p.seat(n).ok({"cmd": "buy", "kind": "soldier", "item": "STR_SOLDIER", "count": each})
    assert until(lambda: all(len(in_transit(gc)) == each * len(seats(p)) for gc in p.all)), [in_transit(gc) for gc in p.all]
    p.skip_minutes(4 * 24 * 60)
    assert until(lambda: all(len(soldiers(gc)) == want for gc in p.all)), [len(soldiers(gc)) for gc in p.all]


def skyranger(gc):
    return next(c["id"] for c in gc.ok({"cmd": "geo_state"})["bases"][0]["crafts"] if c["type"] == SKYRANGER)


def aboard(gc, craft):
    """The soldiers on that Skyranger."""
    return sorted(s["id"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]
                  if s["craftId"] == craft)


def load(p, craft, crew):
    """Every player takes the own soldiers off the Skyranger, then puts the own ones of `crew` ({seat: ids}) on it."""
    for on in (False, True):
        for n in seats(p):
            for i in (crew.get(n, []) if on else soldiers_of(p.seat(n), n)):
                p.seat(n).ok({"cmd": "craft_assign", "craft_id": craft, "craft_type": SKYRANGER, "soldier_id": i, "on": on})
        want = sorted(i for ids in crew.values() for i in ids) if on else []
        assert until(lambda: all(aboard(gc, craft) == want for gc in p.all)), [aboard(gc, craft) for gc in p.all]


def fly_to_site(p, craft):
    """A terror site next to the first base, the Skyranger right above it. Returns when every player is asked."""
    base = p.host.ok({"cmd": "geo_state"})["bases"][0]
    site = p.host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                      "lon": base["lon"] + 0.35, "lat": base["lat"] + 0.10, "race": "STR_SECTOID", "hours": 240})["site_id"]
    p.wait_all("the site is on the globe", lambda gc: any(m["id"] == site for m in gc.ok({"cmd": "geo_state"})["missionSites"]))
    p.host.ok({"cmd": "craft_force", "craft_id": craft, "status": "STR_OUT", "lon": base["lon"] + 0.34,
               "lat": base["lat"] + 0.10, "dest": f"site:{site}", "fuel": 999999, "lowFuel": False})

    def everybody_is_asked():
        for gc in p.all:
            geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
        if all(asked(gc) for gc in p.all):
            return True
        for gc in p.all:
            if not asked(gc):
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None
    p.host.wait_for("every player is asked whether the craft lands", everybody_is_asked, timeout=120, interval=0.3)


def asked(gc):
    return "ConfirmLandingState" in stack(gc)


def in_battle(gc):
    return bool(gc.cmd({"cmd": "battle_state"}).get("inBattle"))


def fighters(gc):
    """{soldier id: the seat that commands it} of the player's soldiers in the battle on this machine."""
    return {u["soldierId"]: u["coop"] for u in gc.ok({"cmd": "battle_state"})["units"]
            if u["soldierId"] != -1 and u["faction"] == 0}


def end_turn(p, timeout=90):
    """Everybody presses END TURN. True once every machine is on the players' side of the next turn, the map on top."""
    turn = p.host.ok({"cmd": "battle_state"})["turn"]
    for gc in reversed(p.all):
        gc.ok({"cmd": "battle_action", "action": "end_turn_button"})

    def there():
        for gc in p.all:
            if stack(gc)[-1:] == ["NextTurnState"]:
                gc.cmd({"cmd": "close_nextturn"})
            elif stack(gc)[-1:] == ["InfoboxOKState"]:      # somebody panics
                gc.cmd({"cmd": "click_widget", "match": "ok"})
        now = [gc.ok({"cmd": "battle_state"}) for gc in p.all]
        return all((b["side"], b["turn"]) == (0, turn + 1) for b in now) and all(
            stack(gc)[-1:] == ["BattlescapeState"] for gc in p.all)
    return until(there, timeout, 0.1)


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
