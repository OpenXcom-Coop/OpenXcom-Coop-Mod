"""Every player's place on the globe's buttons, with four games: a "+" stands on the speed button that another player has
pressed, or on the toolbar button of the screen that this player has open. Each of the others has one, in the own colour.

  speeds   four players with four wishes: everybody sees the three others on their buttons and nobody on the own one.
  together two players on one button: two marks side by side, from left to right in the order of joining.
  screen   player 2 has the bases open: everybody else sees that mark on BASES only, and the others' marks stay.
  back     player 2 closes the bases: the mark is on the speed button again.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_globe_marks_of_four.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402
from test_partner_mark_in_base import MARKS  # noqa: E402

GAMES = 4
COLOURS = [[7, 8], list(range(245, 250))]   # the host's green and player 2's blue on the globe, as test_player_colours has them
WAIT_S, STEADY_S = 5.0, 1.0
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def shown(gc):
    """{button: (its text, the players whose marks it has, from left to right, the colours of each mark)}"""
    return {MARKS[m["index"]]: (m["text"], m.get("shownSeats"), m.get("seatColours")) for m in gc.ok({"cmd": "peer_marks"})["marks"]
            if m["text"]}


def everybody_sees(p, row, places):
    """places: each player's button. It is right when it gets there within WAIT_S and then stays so for STEADY_S."""
    for n in range(p.players):
        want = {}
        for seat, button in enumerate(places):
            if seat != n:
                want.setdefault(button, []).append(seat)
        gc, since, end, now = p.seat(n), None, time.time() + WAIT_S, None
        while since is None or time.time() - since < STEADY_S:
            now = shown(gc)
            right = {b: text for b, (text, _, _) in now.items()} == {b: "+" * len(seats) for b, seats in want.items()} \
                and {b: seats for b, (_, seats, _) in now.items()} == want
            since = (since or time.time()) if right else None
            if not right and time.time() > end:
                break
            time.sleep(0.03)
        check(f"{row}: {p.names[n]} sees the others where they are", since is not None, f"want {want}, got {now}")
        seen = {seat: set(colours) for _, seats, marks in now.values() for seat, colours in zip(seats or [], marks or [])}
        check(f"{row}: each mark has its player's colour", len(seen) == p.players - 1 and all(
            seen[s] and seen[s] <= set(COLOURS[s]) for s in seen if s < len(COLOURS)) and all(
            not (seen[a] & seen[b]) for a in seen for b in seen if a < b), seen)


def speeds(p, *buttons):
    for n, button in enumerate(buttons):
        p.seat(n).ok({"cmd": "geo_set_speed", "idx": MARKS.index(button)})


def main():
    with party.Party("marks4", players=GAMES) as p:
        p.start_campaign("separate")
        sep.close_windows(p)
        places = ["5 Secs", "1 Min", "5 Mins", "30 Mins"]
        speeds(p, *places)
        everybody_sees(p, "speeds", places)
        places = ["5 Secs", "5 Secs", "1 Min", "1 Min"]
        speeds(p, *places)
        everybody_sees(p, "together", places)
        session.click_widget_ready(p.seat(1), "BASES")
        p.seat(1).wait_for("the bases", lambda: sep.top(p.seat(1)) == "BasescapeState" or None, timeout=WAIT_S)
        everybody_sees(p, "screen", ["5 Secs", "BASES", "1 Min", "1 Min"])
        p.seat(1).ok({"cmd": "close_screens"})
        everybody_sees(p, "back", places)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_globe_marks_of_four")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
