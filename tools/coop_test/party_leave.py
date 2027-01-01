"""Players who leave a game of three or four and come back, for tests with party.py: what every machine has to show while
somebody is missing, and the way back.

    r = Rows("test_x")                              # PASS / FAIL and an EVIDENCE line per cell
    before = screens(p)
    p.drop(2); missing(r, "drop", p, before, 2)     # every screen names Player3, nothing under the window has closed
    p.rejoin(2, wait=False); back(r, "drop", p, before)

The player who leaves is the last one of the party, so the steps also run with two games (OXC_PARTY_PLAYERS=2).
The line is TCP: a host on a direct UDP port takes nobody in any more after it has lost its player.
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import session  # noqa: E402

WAIT = "CoopState"
NEVER = ("CONTINUE WITHOUT", "KICK")        # nobody can be left behind
SHOWN_S, STANDS_S, BACK_S = 25.0, 2.0, 120.0


class Rows:
    def __init__(self, name):
        self.name, self.failed = name, []

    def cell(self, name, ok, seen):
        print("EVIDENCE %s: %s" % (name, json.dumps(seen, sort_keys=True, default=str)[:1800]), flush=True)
        print("%s %s" % ("PASS" if ok else "FAIL", name), flush=True)
        if not ok:
            self.failed.append(name)
        return ok

    def run(self, name, row, *args):
        """one row; a row that breaks off is a failed row and the next one still runs"""
        try:
            row(*args)
        except Exception as e:  # noqa: BLE001
            self.cell(name + "-reached_its_end", False, "%s: %s" % (type(e).__name__, str(e)[:900]))

    def end(self):
        print("%s %s: %s" % (self.name, "FAIL" if self.failed else "PASS", " ".join(self.failed) or "every cell"), flush=True)
        return 1 if self.failed else 0


def wait(pred, timeout, interval=0.1):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


def stack(gc):
    return session.states_stripped(gc)


def screens(p):
    """{seat: its stack} of everybody who is here"""
    return {p.seat_of(gc): stack(gc) for gc in p.all}


def window(gc):
    """The waiting window of this machine: its text and its buttons, {} when none is on top."""
    if session.top_state(gc) != WAIT:
        return {}
    d = gc.cmd({"cmd": "coop_dialog_info"})
    buttons = [w["text"] for w in gc.cmd({"cmd": "list_widgets"}).get("widgets", []) if w.get("visible") and "TextButton" in w["type"]]
    return {"title": d.get("title") or "", "code": d.get("code"), "buttons": buttons}


def names_in(p, title):
    return sorted(n for n, name in enumerate(p.names) if name in title)


def clocks(p):
    return {p.seat_of(gc): [gc.ok({"cmd": "geo_clock"})[k] for k in ("day", "hour", "minute", "second")] for gc in p.all}


def states(p):
    """{seat: state} as the host has it, {} with a build that has no session_seats"""
    return {s["seat"]: s["state"] for s in p.seats().get("seats", []) if s.get("state") != "free"}


def missing(r, row, p, before, *gone, under=None):
    """Everybody who is here reads the names of `gone` and nobody else's, over the screens that were open before."""
    here = [p.seat_of(gc) for gc in p.all]

    def shown():
        return all(names_in(p, window(p.seat(n)).get("title", "")) == sorted(gone) for n in here)
    up = wait(shown, SHOWN_S)
    seen = {n: window(p.seat(n)) for n in here}
    r.cell(row + "-everybody_reads_who_is_missing", up, seen)
    now = screens(p)
    want = {n: (under or before)[n] + [WAIT] for n in here}
    r.cell(row + "-nothing_has_closed", now == want, {"before": {n: before[n] for n in here}, "now": now})
    texts = {n: [str(b).upper() for b in seen[n].get("buttons", [])] for n in here}
    r.cell(row + "-the_choices", {"SAVE & QUIT", "ABANDON GAME"} <= set(texts[0])
           and all("DISCONNECT" in texts[n] for n in here if n) and not any(x in b for t in texts.values() for b in t for x in NEVER), texts)
    if states(p):
        r.cell(row + "-the_seats", {n for n, s in states(p).items() if s == "gone"} == set(gone), states(p))


def stands_still(r, row, p, watch):
    first = watch()
    time.sleep(STANDS_S)
    second = watch()
    r.cell(row + "-stands_still", first == second, {"first": first, "second": second})


def close_join_windows(p):
    """the "has joined" windows, and with two players the host's RESUME"""
    for gc in p.all:
        if session.top_state(gc) == "Profile":
            gc.cmd({"cmd": "profile_ok", "top": True})
    if p.players == 2 and "RESUME" in window(p.host).get("buttons", []):
        p.host.cmd({"cmd": "coop_dialog_back"})


def back(r, row, p, before, *still_gone, timeout=BACK_S):
    """The players who were asked to come back are in the game. With nobody missing any more every window closes by itself
    and the others are where they were. With two players the host presses RESUME."""
    def settled():
        close_join_windows(p)
        now = screens(p)
        if still_gone:
            return all(names_in(p, window(p.seat(n)).get("title", "")) == sorted(still_gone) for n in now)
        return all(now[n] == before[n] if n in before else now[n][-1:] != [WAIT] for n in now)
    ok = wait(settled, timeout, 0.2)
    r.cell(row + ("-only_the_others_are_missing" if still_gone else "-goes_on_by_itself"), ok,
           {"now": screens(p), "before": before, "windows": {n: window(p.seat(n)) for n in screens(p)}})
    return ok


def seat_is_kept(r, row, p, n):
    seats = p.seat(n).cmd({"cmd": "get_coop"}).get("localSeat")
    r.cell(row + "-same_seat", seats == n, {"seat": seats, "wanted": n})


def loads(gc):
    """How often this machine has loaded a whole world or a battle from the host."""
    with open(os.path.join(gc.user_dir, "openxcom.log"), errors="replace") as f:
        return sum(("[coop-ui] push" in line and "LoadGameState" in line) or "CLIENT phase Active" in line for line in f)


def loaded(p):
    """{seat: loads()} of the clients"""
    return {p.seat_of(gc): loads(gc) for gc in p.clients}


def only_loads(r, row, p, before, *returned):
    """only the players who came back have loaded anything"""
    now = loaded(p)
    r.cell(row + "-only_they_load", all(now[n] == before[n] for n in now if n not in returned) and all(now[n] >= 1 for n in returned),
           {"before": before, "now": now, "came back": returned})


def pin_aliens(p):
    """no alien can act: the same stats on every machine"""
    for u in session.battle_state(p.host).get("units") or []:
        if u.get("coop") == -1 and u.get("faction") != 0 and not u.get("isOut"):
            for stat in ("psiSkill", "reactions", "tu"):
                for gc in p.all:
                    gc.ok({"cmd": "battle_action", "action": "set_stat", "unit": u["id"], "stat": stat, "value": 0, "refill": stat == "tu"})
    p.assert_battles_equal("the aliens stand still")


def world_equal(r, row, p):
    try:
        p.assert_worlds_equal(row)
        r.cell(row + "-one_world", True, "equal")
    except AssertionError as e:
        r.cell(row + "-one_world", False, str(e)[:900])


def battle_equal(r, row, p):
    try:
        p.assert_battles_equal(row)
        r.cell(row + "-one_battle", True, "equal")
    except (AssertionError, TimeoutError) as e:
        r.cell(row + "-one_battle", False, str(e)[:900])


def clock_runs(r, row, p):
    first = clocks(p)
    for gc in p.all:
        gc.cmd({"cmd": "geo_set_speed", "idx": 1})
    runs = wait(lambda: all(now != first[n] for n, now in clocks(p).items()), 20.0)
    for gc in p.all:
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    r.cell(row + "-clock_runs", runs, {"before": first, "after": clocks(p)})


def month_end(p):
    """the clock runs into the next month, the report is open on every screen"""
    p.host.ok({"cmd": "set_geo_day", "day": 31, "hour": 20})

    def reports():
        for gc in p.all:
            if session.top_state(gc) != "MonthlyReportState":
                geo.drain_popups(gc, interest=geo.popup("MonthlyReportState"))
                gc.cmd({"cmd": "geo_set_speed", "idx": 3})
        return all(session.top_state(gc) == "MonthlyReportState" for gc in p.all)
    up = wait(reports, 90.0, 0.3)
    for gc in p.all:
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    return up


def drain(p):
    for gc in p.all:
        geo.drain_popups(gc)
