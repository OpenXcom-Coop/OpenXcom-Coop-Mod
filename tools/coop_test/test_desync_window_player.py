"""The window after a desync says whose copy was wrong: the host reads the player's name, that player reads "your copy".

ONE game at the main menu, no partner. report_show opens the window as each of the two computers shows it, for a battle and
for the campaign, repaired and not repaired.
  host    the text names the player and never speaks of "the two games", which fits two players only.
  own     the text of the player whose copy was wrong speaks of "your copy", and of the host as the one with the right one.
  fits    the text needs no more lines than its field has at 320x200, with a name of 22 letters too.

Exit 0 only when every cell passes, else 1.
Run:  python tools/coop_test/test_desync_window_player.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import screen_clicks as sc  # noqa: E402
import session  # noqa: E402

NAMES = ["Anna", "Bartholomew Wintermann"]
FINE = "Your game is fine and you can keep playing."


def main():
    game = GameClient("host", None, make_user_dir("desync_window_player"))
    wrong, count = {"host": {}, "own": {}, "fits": {}}, {"host": 0, "own": 0, "fits": 0}

    def check(cell, where, bad):
        count[cell] += 1
        if bad:
            wrong[cell][where] = bad

    try:
        game.spawn()
        game.connect()
        game.wait_for("the main menu", lambda: session.has_state(game, "MainMenuState"))
        for kind in ("battle", "world"):
            for repaired in (True, False):
                for player in NAMES + [""]:
                    game.ok({"cmd": "report_show", "kind": kind, "repaired": repaired, "player": player})
                    sc.wait_top(game, "CoopReportState")
                    texts = [t for t in game.ok({"cmd": "top_texts"})["texts"] if t["visible"] and t["text"]]
                    status = texts[1]["text"]
                    where = f"{kind}, {'repaired' if repaired else 'not repaired'}, {player or 'own'}"
                    ok = status.startswith(FINE) == repaired and "two games" not in status
                    if player:
                        check("host", where, "" if ok and f"{player}'s copy" in status else status)
                    else:
                        check("own", where, "" if ok and "Your copy" in status and "host" in status else status)
                    check("fits", where, [(t["text"], t["textW"], t["textH"], t["w"], t["h"]) for t in texts
                                          if t["textW"] > t["w"] or t["textH"] > t["h"]])
                    game.ok({"cmd": "pop_state"})
                    sc.wait_top(game, "MainMenuState")
    finally:
        game.kill()
    for cell, bad in wrong.items():
        print(f"{'PASS' if not bad else 'FAIL'} {cell}: {count[cell] - len(bad)} of {count[cell]}" + (f", wrong: {bad}" if bad else ""))
    failed = [cell for cell, bad in wrong.items() if bad]
    print("ALL PASS" if not failed else f"FAILED: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
