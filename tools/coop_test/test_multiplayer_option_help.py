"""Every row of the MULTIPLAYER options says what it does, in words that are right for two, three and four players.

ONE game, no partner: main menu, Options, MULTIPLAYER. The pointer moves over every row of the list, as a player's does,
and the help text under the list is read.
  help      every option and key has a help text. An option without one shows its own name with "_DESC" at the end.
  fits      the help text needs no more lines than its field has at 320x200.
  wording   no row name and no help text speaks of one other player: "other player", "partner".

Exit 0 only when every cell passes, else 1.
Run:  python tools/coop_test/test_multiplayer_option_help.py
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import screen_clicks as sc  # noqa: E402
import session  # noqa: E402

HELP_X = 94   # the help text's place on this page
ONE_OTHER = re.compile(r"\b(partner|partners|other player|the client)\b(?!s)", re.I)


def help_text(game):
    """The help text under the list, with its field."""
    return next(t for t in game.ok({"cmd": "top_texts"})["texts"] if t["x"] == HELP_X)


def read_rows(game):
    """{row number: (row text, help text, its field)} of every row with a help text or without one."""
    rows, box = {}, sc.shown(game, sc.kind("TextList"))
    inside = range(box["y"] * sc.SCALE, (box["y"] + box["h"]) * sc.SCALE)   # top_list counts one line for every row
    before = None
    while True:
        listed = game.ok({"cmd": "top_list"})["rows"]
        fresh = [r for r in listed if r.get("wy") in inside and r["row"] not in rows]
        if listed == before:   # the end of the list
            return rows
        before = listed
        for r in fresh:
            game.ok({"cmd": "inject_input", "kind": "motion", "x": 4, "y": 4})
            game.wait_for("the help text to go", lambda: not help_text(game)["text"], timeout=5, interval=0.02)
            game.ok({"cmd": "inject_input", "kind": "motion", "x": r["wx"], "y": r["wy"]})
            for _ in range(25):   # an option without a help text stays empty
                field = help_text(game)
                if field["text"]:
                    break
                time.sleep(0.02)
            rows[r["row"]] = (r["text"].strip(), field["text"], field)
        sc.click_at(game, box["x"] + box["w"] / 3, box["y"] + box["h"] / 2, "wheeldown")


def main():
    # "Only while idle" has a row only while the option above it is on
    game = GameClient("host", None, make_user_dir("multiplayer_option_help", options={"coopFollowPeerActions": True}))
    failed = []
    try:
        game.spawn()
        game.connect()
        game.wait_for("the main menu", lambda: session.has_state(game, "MainMenuState"))
        for caption, state in (("Options", "OptionsVideoState"), ("MULTIPLAYER", "OptionsMultiplayerState")):
            sc.click(game, sc.button(caption))
            sc.wait_top(game, state)
        rows = read_rows(game)
        titles = {"Controls", "GENERAL", "GEOSCAPE", "BASESCAPE", "BATTLESCAPE"}
        options = {text: (said, field) for text, said, field in rows.values() if text and text.upper() not in {t.upper() for t in titles}}
        cells = {
            "help": {text: said for text, (said, _f) in options.items() if not said or said.endswith("_DESC")},
            "fits": {text: (f["textW"], f["textH"], f["w"], f["h"]) for text, (_s, f) in options.items() if f["textH"] > f["h"]},
            "wording": {text: said for text, (said, _f) in options.items() if ONE_OTHER.search(text) or ONE_OTHER.search(said)},
        }
        if "--print" in sys.argv:
            for text, (said, f) in options.items():
                print(f"  {text}: {said!r} {f['textH']} of {f['h']}")
        assert len(options) >= 20, f"only {len(options)} options read: {sorted(options)}"
        assert "Only while idle" in options, f"the camera's sub-option has no row: {sorted(options)}"
        for cell, wrong in cells.items():
            print(f"{'PASS' if not wrong else 'FAIL'} {cell}: {len(options) - len(wrong)} of {len(options)}"
                  + (f", wrong: {wrong}" if wrong else ""))
            failed += [cell] * bool(wrong)
    finally:
        game.kill()
    print("ALL PASS" if not failed else f"FAILED: {failed}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
