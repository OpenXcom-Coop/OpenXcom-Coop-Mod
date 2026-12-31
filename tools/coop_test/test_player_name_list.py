"""A list of players reads as a sentence needs it, for one to four names: "Anna", "Anna and Ben", "Anna, Ben and Carl".

ONE game at the main menu, no partner. name_list returns the text that windows and messages show for a list of players.
  names     one to four names, in the order given; no name gives an empty text.
  as_typed  names that hold {0}, {1}, a comma or "and" stay as the player typed them.
  no_name   a seat without a known name reads "Player 3" (the host is Player 1), alone and in a list.
Without the change the names are only strung together: "Anna, Ben".

Exit 0 only when every cell passes, else 1.
Run:  python tools/coop_test/test_player_name_list.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402

NAMES = {
    (): "",
    ("Anna",): "Anna",
    ("Anna", "Ben"): "Anna and Ben",
    ("Anna", "Ben", "Carl"): "Anna, Ben and Carl",
    ("Anna", "Ben", "Carl", "Dora"): "Anna, Ben, Carl and Dora",
    ("Carl", "Anna"): "Carl and Anna",
}
AS_TYPED = {
    ("{1}", "Ben"): "{1} and Ben",
    ("Anna", "{0}", "{1}"): "Anna, {0} and {1}",
    ("Tom and Jerry", "a, b"): "Tom and Jerry and a, b",
}
NO_NAME = {(): "", (2,): "Player 3", (0, 1, 3): "Player 1, Player 2 and Player 4"}


def main():
    game = GameClient("host", None, make_user_dir("player_name_list"))
    failed = []
    try:
        game.spawn()
        game.connect()
        game.wait_for("the main menu", lambda: session.has_state(game, "MainMenuState"))
        for cell, field, rows in (("names", "names", NAMES), ("as_typed", "names", AS_TYPED), ("no_name", "seats", NO_NAME)):
            got = {given: game.ok({"cmd": "name_list", field: list(given)})["text"] for given in rows}
            wrong = {str(given): text for given, text in got.items() if text != rows[given]}
            print(f"{'PASS' if not wrong else 'FAIL'} {cell}: {len(rows) - len(wrong)} of {len(rows)}"
                  + (f", wrong: {wrong}" if wrong else ""))
            failed += [cell] * bool(wrong)
    finally:
        game.kill()
    print("ALL PASS" if not failed else f"FAILED: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
