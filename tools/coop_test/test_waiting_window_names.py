"""A co-op window that waits for players names all of them, and the list fits the window at 320x200.

ONE game at the main menu, no partner. names_window opens a window as it waits for one to four players, with short names
and with names of 22 letters. Windows: the wait for the players' bases on the host (60) and on a client (65), the
host's wait for players who load, left the battle or lost their connection (62), the wait for a battle to start (3), the
vote window, and the base screens' error window about a craft that has other players' soldiers aboard.
  names   the window shows the whole list: "Anna", "Anna and Ben", "Anna, Ben and Carl", "Anna, Ben, Carl and Dora". The
          vote window shows one line per player.
  table   the window looks into the table of players itself, on the machine of the player with seat 3: it names those who
          are gone or load, and all others when everybody plays, never the player who reads it.
  away    the same table, one sentence for each kind: who left the battle, who has to reconnect, who loads and with whom the
          battle is repaired. In the host's wait (62), and where nobody but other players is waited for, in the two windows
          of a client: the one it waits in after its own return (68) and the one of a client that plays (573).
  verb    one player "has left the battle", several "have left the battle".
  fits    no text of the window is wider or higher than its own field, every field lies inside the window, no text lies
          over a button, and the window lies on the screen.
  size    the error window has its big letters for a text that fits with them.
Without the change the windows name one player only.

Exit 0 only when every cell passes, else 1.
Run:  python tools/coop_test/test_waiting_window_names.py [--shots <folder>]
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import screen_clicks as sc  # noqa: E402
import session  # noqa: E402

SHORT = ["Anna", "Ben", "Carl", "Dora"]
LONG = ["Commander Maximilian W", "Wolfgang Wermuth-Wagne", "Mademoiselle Marguerit", "Bartholomew Wintermann"]
WAITS = {   # window -> what names_window needs besides the names
    "bases": {"code": 60},
    "hold": {"code": 65},
    "reconnect": {"code": 62},
    "left": {"code": 62, "left": True},
    "load": {"code": 62, "loading": True},
    "battle": {"code": 3},
}
TABLES = [   # the states of Anna, Ben, Carl and Dora, who reads the window; whom it names
    (("playing", "gone", "playing", "playing"), ["Ben"]),
    (("playing", "gone", "loading", "playing"), ["Ben", "Carl"]),
    (("loading", "gone", "gone", "loading"), ["Anna", "Ben", "Carl"]),
    (("playing", "playing", "playing", "loading"), ["Anna", "Ben", "Carl"]),
]
AWAY = [     # what Anna, Ben and Carl do, Dora reads; the text with {1}, {2} and {3} for their names
    (("playing", "gone", "playing"), "Waiting for {2} to reconnect..."),
    (("playing", "gone", "loading"), "Waiting for {2} to reconnect... Waiting for {3} to load..."),
    (("playing", "left", "gone"), "{2} has left the battle. Waiting for them to reconnect... Waiting for {3} to reconnect..."),
    (("playing", "left", "left"), "{2} and {3} have left the battle. Waiting for them to reconnect..."),
    (("playing", "repair", "gone"), "Repairing the battle with {2}... Waiting for {3} to reconnect..."),
    (("loading", "left", "gone"), "{2} has left the battle. Waiting for them to reconnect... Waiting for {3} to reconnect... Waiting for {1} to load..."),
]
ABOARD = {"error": "STR_COOP_CRAFT_OTHERS_ABOARD"}
STATE = {"vote": "VoteMenu", "aboard": "ErrorMessageState"}     # the others are a CoopState
VOTE = {"title": "ABORT MISSION", "question": "Abort this mission for all players?"}


def as_list(names):
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def misfits(game):
    """What of the top window does not fit, as texts."""
    w = [e for e in sc.widgets(game) if e["visible"] and not e["hidden"]]
    window = next(e for e in w if e["type"] == "Window")
    left, top, right, low = window["x"], window["y"], window["x"] + window["w"], window["y"] + window["h"]
    out = [] if left >= 0 and top >= 0 and right <= 320 and low <= 200 else [f"window {left},{top} to {right},{low}"]
    buttons = [e for e in w if e["type"] == "TextButton"]
    for t in game.ok({"cmd": "top_texts"})["texts"]:
        if not t["visible"] or not t["text"]:
            continue
        if t["textW"] > t["w"] or t["textH"] > t["h"]:
            out.append(f"{t['text']!r} is {t['textW']}x{t['textH']} in a field of {t['w']}x{t['h']}")
        if t["x"] < left or t["y"] < top or t["x"] + t["w"] > right or t["y"] + t["h"] > low:
            out.append(f"{t['text']!r} leaves the window")
        out += [f"{t['text']!r} lies over {b['text']}" for b in buttons
                if t["x"] < b["x"] + b["w"] and b["x"] < t["x"] + t["w"] and t["y"] < b["y"] + b["h"] and b["y"] < t["y"] + t["h"]]
    out += [f"{b['text']} leaves the window" for b in buttons
            if b["x"] < left or b["y"] < top or b["x"] + b["w"] > right or b["y"] + b["h"] > low]
    return out


def main():
    shots = sys.argv[sys.argv.index("--shots") + 1] if "--shots" in sys.argv else None
    game = GameClient("host", None, make_user_dir("waiting_window_names"))
    cells = ("names", "table", "away", "verb", "fits", "size")
    wrong, count = {cell: {} for cell in cells}, {cell: 0 for cell in cells}

    def check(cell, where, bad):
        count[cell] += 1
        if bad:
            wrong[cell][where] = bad

    try:
        game.spawn()
        game.connect()
        game.wait_for("the main menu", lambda: session.has_state(game, "MainMenuState"))
        for kind, pool in (("short", SHORT), ("long", LONG)):
            for n in (1, 2, 3, 4):
                names = pool[:n]
                for window, more in list(WAITS.items()) + ([("vote", VOTE)] if n > 1 else []) + [("aboard", ABOARD)]:
                    where = f"{window}, {n} {kind}"
                    game.ok({"cmd": "names_window", "names": names, **more})
                    sc.wait_top(game, STATE.get(window, "CoopState"))
                    said = "\n".join(t["text"] for t in game.ok({"cmd": "top_texts"})["texts"] if t["visible"])
                    one_line = re.sub(r"\s+", " ", said)
                    if window == "vote":
                        check("names", where, [x for x in names if not re.search(f"^{re.escape(x)}( \\(YOU\\))?: ", said, re.M)])
                    else:
                        check("names", where, "" if as_list(names) in one_line else one_line)
                    if window == "left":
                        verb = " has left the battle" if n == 1 else " have left the battle"
                        check("verb", where, "" if as_list(names) + verb in one_line else one_line)
                    check("fits", where, misfits(game))
                    if window == "aboard" and kind == "short":
                        text = next(t for t in game.ok({"cmd": "top_texts"})["texts"] if t["visible"] and t["text"])
                        check("size", where, "" if text["textH"] == 16 * text["lines"] else text)
                    if shots:
                        os.makedirs(shots, exist_ok=True)
                        time.sleep(1.0)   # the window opens with an animation
                        game.ok({"cmd": "screenshot", "path": os.path.join(shots, f"{window}_{n}_{kind}.png")})
                    game.ok({"cmd": "names_window", "close": True})
                    sc.wait_top(game, "MainMenuState")
        for states, names in TABLES:
            rows = [{"seat": i, "name": SHORT[i], "state": state} for i, state in enumerate(states)]
            for window, more in WAITS.items():
                if window == "hold":
                    continue   # its names come from the host
                game.ok({"cmd": "names_window", "seat": 3, "session": 1, "players": rows, **more})
                sc.wait_top(game, "CoopState")
                one_line = re.sub(r"\s+", " ", " ".join(t["text"] for t in game.ok({"cmd": "top_texts"})["texts"] if t["visible"]))
                said = [x for x in SHORT if x in one_line]
                # the host's wait (62) has one sentence for those who are gone and one for those who load
                parts = [[x for x in names if states[SHORT.index(x)] == kind] for kind in ("gone", "loading")] if more["code"] == 62 else [names]
                good = said == names and all(as_list(part) in one_line for part in parts if part)
                check("table", f"{window}, {'/'.join(states)}", "" if good else one_line)
                game.ok({"cmd": "names_window", "close": True})
                sc.wait_top(game, "MainMenuState")
        kinds = {"left": {"state": "gone", "byChoice": True}, "repair": {"state": "loading", "repair": True}}
        for states, want in AWAY:
            for kind, pool in (("short", SHORT), ("long", LONG)):
                rows = [{"seat": i, "name": pool[i], **kinds.get(state, {"state": state})} for i, state in enumerate(states + ("playing",))]
                text = want.format("", *pool)
                for code in (62, 68, 573) if states[0] == "playing" else (62, 68):     # 573: the host plays, else it is a start
                    game.ok({"cmd": "names_window", "seat": 3, "session": 1, "players": rows, "code": code})
                    sc.wait_top(game, "CoopState")
                    said = [t["text"] for t in game.ok({"cmd": "top_texts"})["texts"] if t["visible"]]
                    where = f"{code}, {'/'.join(states)}, {kind}"
                    check("away", where, "" if [re.sub(r"\s+", " ", x) for x in said] == [text] else said)
                    check("fits", where, misfits(game))
                    if shots:
                        time.sleep(1.0)
                        game.ok({"cmd": "screenshot", "path": os.path.join(shots, f"away_{code}_{'_'.join(states)}_{kind}.png")})
                    game.ok({"cmd": "names_window", "close": True})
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
