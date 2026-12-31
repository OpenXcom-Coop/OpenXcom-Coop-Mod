"""How far the geoscape clock moves in one step, as a table: the host's speed button and what the host knows about every
other player go in, the number of 5 second steps comes out. One game at the main menu, no session: the rule
(CoopClockRule::step) reads nothing but its arguments.

A player in a row: speed 0 (5 Secs) to 5 (1 Day), -1 not known; screen -1 on the geoscape, 0 a dogfight window or
INTERCEPT, 1 to 5 the screen of another button; away = a screen covers the geoscape; hold = a window is open or queued;
stops = this player's reported screens stop the clock at once (a Separate campaign, a player on X-COM's side); age =
milliseconds since the last message. What a row leaves out: on the geoscape, heard from just now.

  * PASS (exit 0): every row gives its number.
  * FAIL (exit 2): a row gives another one.

Run:  py -3 tools/coop_test/test_clock_rule.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402

S5, M1, M5, M30, H1, D1 = range(6)          # the speed buttons
TICKS = [1, 12, 60, 360, 720, 17280]        # 5 second steps of each


def p(speed, **kw):
    """one other player"""
    out = {"speed": speed}
    for k, v in kw.items():
        out[{"stops": "screenStops", "age": "ageMs"}.get(k, k)] = v
    return out


# (what, the host's button, the other players, 5 second steps)
TWO = [
    ("both 5 Secs", S5, [p(S5)], 1),
    ("both 1 Min", M1, [p(M1)], 12),
    ("both 5 Mins", M5, [p(M5)], 60),
    ("both 30 Mins", M30, [p(M30)], 360),
    ("both 1 Hour", H1, [p(H1)], 720),
    ("both 1 Day", D1, [p(D1)], 17280),
    ("host 1 Min, client 5 Mins", M1, [p(M5)], 1),
    ("host 5 Mins, client 1 Min", M5, [p(M1)], 1),
    ("host 1 Day, client 1 Hour", D1, [p(H1)], 1),
    ("host 5 Secs, client 1 Day", S5, [p(D1)], 1),
    ("host 1 Day, client 5 Secs", D1, [p(S5)], 1),
    ("the client's button is not known", D1, [p(-1)], 1),
    ("heard from 300 ms ago", D1, [p(D1, age=300)], 17280),
    ("heard from 301 ms ago", D1, [p(D1, age=301)], 1),
    ("heard from 1000 ms ago", D1, [p(D1, age=1000)], 1),
    ("heard from 1001 ms ago", D1, [p(D1, age=1001)], 0),
    ("a window on the client", D1, [p(D1, hold=True)], 0),
    ("a window on the client, away", D1, [p(D1, hold=True, away=True)], 0),
    ("Separate: a window on the client", D1, [p(D1, hold=True, stops=True)], 0),
    ("away, the screen not known yet", D1, [p(D1, away=True)], 1),
    ("Separate: away, the screen not known yet", D1, [p(D1, away=True, stops=True)], 1),
    ("away for 1001 ms", D1, [p(D1, away=True, age=1001)], 0),
    ("Shared: the client's dogfight window", D1, [p(D1, screen=0)], 17280),
    ("Separate: the client's dogfight window", D1, [p(D1, screen=0, stops=True)], 0),
    ("Shared: the client is in a base", D1, [p(D1, screen=1, away=True)], 1),
    ("Separate: the client is in a base", D1, [p(D1, screen=1, away=True, stops=True)], 0),
    ("Shared: the client is in the graphs", M1, [p(M1, screen=2, away=True)], 1),
    ("Shared: the client is in the options", M1, [p(M1, screen=4, away=True)], 1),
    ("Separate: the client is in the funding", M1, [p(M1, screen=5, away=True, stops=True)], 0),
    ("Shared: the client is in a base for 1001 ms", D1, [p(D1, screen=1, away=True, age=1001)], 0),
]


def main():
    gc = GameClient("clock", None, make_user_dir("clock_rule"))
    failed = []
    try:
        gc.spawn()
        gc.connect()
        steps = gc.ok({"cmd": "clock_rule", "rows": [{"host": host, "players": players} for _, host, players, _ in ROWS]})["steps"]
        assert len(steps) == len(ROWS), steps
        for (what, host, players, want), got in zip(ROWS, steps):
            print("%s %s: %d steps (want %d)" % ("PASS" if got == want else "FAIL", what, got, want), flush=True)
            if got != want:
                failed.append(what)
    finally:
        shutdown_clients(gc)
    print("%d rows, %d wrong" % (len(ROWS), len(failed)), flush=True)
    return 2 if failed else 0


ROWS = TWO

if __name__ == "__main__":
    sys.exit(main())
