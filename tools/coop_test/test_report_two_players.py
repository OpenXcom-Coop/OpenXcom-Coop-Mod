"""The copies of two players go wrong at the same time: the host has a report about each of them, and shows them one after
the other.

ONE game at the main menu, no partner. report_pending puts a report there as a repair that begins does, and settles it as
the end of the repair does.
  both        reports about seats 1 and 2 wait. The one about seat 2 is settled first: its window comes, the other report
              still waits. Then the other one: its window comes, with the other player's name.
  together    both are settled in the same moment: one window, and the second one when the first is closed.
  same_player a newer report about the same player's copy takes the place of the older one.

Exit 0 only when every row passes, else 1.
Run:  python tools/coop_test/test_report_two_players.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402

PLAYERS = {1: "Anna", 2: "Ben"}


def begins(game, seat, number):
    game.ok({"cmd": "report_pending", "kind": "battle", "seat": seat, "player": PLAYERS[seat], "reportId": number})


def ends(game, seat):
    game.ok({"cmd": "report_pending", "kind": "battle", "seat": seat, "settle": True, "repaired": True})


def state(game):
    """(the report number of the open window or None, does it name the player, the numbers that wait)"""
    s = game.ok({"cmd": "report_state"})
    window = s.get("window") or {}
    named = [name for name in PLAYERS.values() if name in window.get("status", "")]
    return window.get("reportId"), named, sorted(p["reportId"] for p in s.get("pending") or [])


def shows(game, what, want):
    seen = {}

    def there():
        seen["now"] = state(game)
        return seen["now"] == want or None
    try:
        game.wait_for(what, there, timeout=5, interval=0.05)
    except TimeoutError:
        raise AssertionError("%s: %s, want %s" % (what, seen["now"], want)) from None


def close(game):
    game.ok({"cmd": "dismiss_popup"})


def both(game):
    begins(game, 1, "a1")
    begins(game, 2, "b2")
    shows(game, "both wait", (None, [], ["a1", "b2"]))
    ends(game, 2)
    shows(game, "the window about Ben's copy", ("b2", ["Ben"], ["a1"]))
    close(game)
    ends(game, 1)
    shows(game, "the window about Anna's copy", ("a1", ["Anna"], []))
    close(game)


def together(game):
    begins(game, 1, "a3")
    begins(game, 2, "b4")
    for seat in PLAYERS:
        ends(game, seat)
    shows(game, "the first window", ("a3", ["Anna"], ["b4"]))
    time.sleep(0.5)
    shows(game, "the second report waits for it", ("a3", ["Anna"], ["b4"]))
    close(game)
    shows(game, "the second window", ("b4", ["Ben"], []))
    close(game)


def same_player(game):
    begins(game, 1, "a5")
    begins(game, 1, "a6")
    shows(game, "only the newer one waits", (None, [], ["a6"]))
    ends(game, 1)
    shows(game, "its window", ("a6", ["Anna"], []))
    close(game)


def main():
    failed = []
    game = GameClient("host", None, make_user_dir("report_two_players"))
    try:
        game.spawn()
        game.connect()
        game.wait_for("the main menu", lambda: session.has_state(game, "MainMenuState") or None)
        for row in (both, together, same_player):
            try:
                row(game)
                print("PASS %s" % row.__name__, flush=True)
            except AssertionError as e:
                print("FAIL %s: %s" % (row.__name__, e), flush=True)
                failed.append(row.__name__)
                while session.has_state(game, "CoopReportState"):
                    close(game)
                for seat in PLAYERS:
                    ends(game, seat)
                time.sleep(0.5)
                while session.has_state(game, "CoopReportState"):
                    close(game)
                    time.sleep(0.2)
    finally:
        game.shutdown()
    print("ALL PASS" if not failed else "FAILED: %s" % failed)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
