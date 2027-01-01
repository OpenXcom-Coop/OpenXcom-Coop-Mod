"""The game goes on by itself when the player who was gone is back. Nobody presses a button on any machine.

Two games. The second player's game is killed while the game runs. The host reads whom it waits for and can only save and
quit or abandon. A new game joins under the same name.
  shared, separate   on the globe, the host has the Purchase screen of its base open
  battle             a custom battle in the host's turn
  quick_shared, quick_battle    the same over UDP, where the new game joins before the host has noticed that the old one is
                     gone: the host has no waiting window yet at that moment
  quick_walk         a soldier of the host walks slowly when the second player leaves by the menu, and that player is back
                     before the walk ends. The host's waiting window opens only when nothing moves any more
For each:
  waits        the host's window names the player. It has no RESUME button, then or later (not in the quick rows)
  goes_on      every window is gone on both machines, and the host is where it was
  no_button... RESUME was never there, and no "has joined" window, which somebody would have to close first
  runs         the clock runs on both machines (clock_runs), or a soldier of the returned player can walk
  equal        one world, one battle

Without the change the host's window ends with a RESUME button, and the "has joined" window lies over it. In the quick rows
the "has joined" window stays on the host's screen until somebody closes it.

One EVIDENCE line and one PASS / FAIL line per cell. Exit 0 only when every cell passes, else 1.
Run:  python tools/coop_test/test_return_goes_on.py [shared] [separate] [battle] [quick_shared] [quick_battle] [quick_walk]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

BACK_S, QUIET_S = 60.0, 3.0
SLOW = 200      # ms for each of the eight steps of a tile


def buttons(gc):
    return [str(b).upper() for b in L.window(gc).get("buttons", [])]


def returns(r, row, p, goes=None):
    before, seen, offered = L.stack(p.host), [], []
    (goes or p.drop)(1)
    if not row.startswith("quick"):
        up = L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [1], 30.0)
        r.cell(row + "-waits", up and buttons(p.host) == ["SAVE & QUIT", "ABANDON GAME"], L.window(p.host))
    p.rejoin(1, wait=False)
    end, t0, done = time.time() + BACK_S, time.time(), None
    while time.time() < end and (done is None or time.time() - t0 < done + QUIET_S):
        now = {n: L.stack(p.seat(n)) for n in (0, 1)}
        if not seen or seen[-1][1] != now:
            seen.append((round(time.time() - t0, 2), now))
        if "RESUME" in buttons(p.host):
            offered.append(round(time.time() - t0, 2))
        if now[0] == before and now[1][-1:] in (["GeoscapeState"], ["BattlescapeState"]):
            done = done or round(time.time() - t0, 2)
        time.sleep(0.05)
    r.cell(row + "-goes_on", done is not None, {"s": done, "before": before, "stacks": seen[-6:]})
    r.cell(row + "-no_button_and_no_window_about_it", not offered and not any("Profile" in s for _, now in seen for s in now.values()),
           {"RESUME seen": offered[:3], "stacks": seen[-6:]})
    return done is not None


def globe(r, row, p):
    p.start_campaign(row.replace("quick_", ""))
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


def walk(r, row, p):
    p.start_battle(mission=PB.MISSION, seed=1)
    L.pin_aliens(p)
    uid = PB.soldiers(p.host, 0)[0]
    end = PB.stage(p, uid, 0)
    p.host.ok({"cmd": "set_option", "name": "battleXcomSpeed", "value": SLOW})
    PB.order_walk(p, 0, uid, end)
    L.wait(lambda: PB.battle_state(p.host).get("isBusy"), 5.0, 0.02)
    returns(r, row, p, p.leave)
    r.cell(row + "-the_walk_has_ended", L.wait(lambda: PB.arrived(p, uid, end), 20.0), {n: PB.pos(p.seat(n), uid) for n in (0, 1)})
    L.battle_equal(r, row, p)


ROWS = {"shared": globe, "separate": globe, "battle": battle, "quick_shared": globe, "quick_battle": battle, "quick_walk": walk}


def main():
    r = L.Rows("test_return_goes_on")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        with party.Party("return_goes_on_" + name, players=2, transport="udp" if name in ("quick_shared", "quick_battle") else "tcp",
                         options={"battleAutoEnd": False}) as p:
            r.run(name, ROWS[name], r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
