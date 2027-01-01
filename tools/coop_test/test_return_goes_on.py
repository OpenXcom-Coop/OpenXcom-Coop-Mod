"""The game goes on by itself when the player who was gone is back. Nobody presses a button on any machine.

Two games. The second player's game is killed while the game runs. The host reads whom it waits for and can only save and
quit or abandon. A new game joins under the same name.
  shared, separate   on the globe, the host has the Purchase screen of its base open
  battle             a custom battle in the host's turn
For each:
  waits        the host's window names the player. It has no RESUME button, then or later
  goes_on      every window is gone on both machines, and the host is where it was
  no_button... RESUME was never there, and no "has joined" window, which somebody would have to close first
  runs         the clock runs on both machines (clock_runs), or a soldier of the returned player can walk
  equal        one world, one battle

Without the change the host's window ends with a RESUME button, and the "has joined" window lies over it.

One EVIDENCE line and one PASS / FAIL line per cell. Exit 0 only when every cell passes, else 1.
Run:  python tools/coop_test/test_return_goes_on.py [shared] [separate] [battle]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

BACK_S = 60.0


def buttons(gc):
    return [str(b).upper() for b in L.window(gc).get("buttons", [])]


def returns(r, row, p):
    before, seen, offered = L.stack(p.host), [], []
    p.drop(1)
    up = L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [1], 30.0)
    r.cell(row + "-waits", up and buttons(p.host) == ["SAVE & QUIT", "ABANDON GAME"], L.window(p.host))
    p.rejoin(1, wait=False)
    end, t0, done = time.time() + BACK_S, time.time(), None
    while time.time() < end and done is None:
        now = {n: L.stack(p.seat(n)) for n in (0, 1)}
        if not seen or seen[-1][1] != now:
            seen.append((round(time.time() - t0, 2), now))
        if "RESUME" in buttons(p.host):
            offered.append(round(time.time() - t0, 2))
        if now[0] == before and now[1][-1:] in (["GeoscapeState"], ["BattlescapeState"]):
            done = round(time.time() - t0, 2)
        time.sleep(0.05)
    r.cell(row + "-goes_on", done is not None, {"s": done, "before": before, "stacks": seen[-6:]})
    r.cell(row + "-no_button_and_no_window_about_it", not offered and not any("Profile" in s for _, now in seen for s in now.values()),
           {"RESUME seen": offered[:3], "stacks": seen[-6:]})
    return done is not None


def globe(r, row, p):
    p.start_campaign(row)
    p.slow_clock()
    p.host.ok({"cmd": "open_screen", "screen": "purchase", "base": p.bases[0]})
    L.wait(lambda: L.stack(p.host)[-1:] == ["PurchaseState"], 10.0)
    returns(r, row, p)
    p.host.cmd({"cmd": "close_screens"})
    L.clock_runs(r, row, p)
    L.world_equal(r, row, p)


def battle(r, row, p):
    p.start_battle(seed=1)
    L.pin_aliens(p)
    if returns(r, row, p):
        steps = 0
        for soldier in p.soldiers[1]:       # no alien can act, so one that comes into view may end the walk
            walk = session.pick_and_walk(p.host, p.seat(1), soldier, "the returned player's soldier", require_unhalted=False,
                                         min_alien_dist=0)
            steps = steps or len((walk[1] if walk else {}).get("steps") or [])
        r.cell(row + "-runs", steps > 0, {"steps on the returned player's machine": steps})
    L.battle_equal(r, row, p)


ROWS = {"shared": globe, "separate": globe, "battle": battle}


def main():
    r = L.Rows("test_return_goes_on")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        with party.Party("return_goes_on_" + name, players=2, transport="tcp") as p:
            r.run(name, ROWS[name], r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
