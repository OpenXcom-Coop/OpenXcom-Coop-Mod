"""test_party_long_names.py: four players whose names have 22 letters, the most a name can have. Every text on top of every
game fits into its field, from the lobby to a vote in a battle.

Each row reads the texts of the screen on top (top_texts) on all four games. A text whose width or height is over that of
its field is cut off on the screen.
  lobby     the host's window names who has left the lobby: one player "has left", two "have left", and a player who leaves
            twice stands there once
  equip     everybody is at the equipment before the battle and moves the mouse. The name beside each pointer is whole
  turn      the battle screen of every player while player 1 has the turn, and after a click of player 4
  vote      ABORT of player 4: the vote window and its four lines on every screen

One PASS / FAIL line per cell. Exit 0 when every cell passes, else 2.
Run:  python tools/coop_test/test_party_long_names.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

GAMES = 4
NAMES = ("Commander Maximilian W", "Wolfgang Wermuth-Wagne", "Mademoiselle Marguerit", "Bartholomew Wintermann")
SCALE = 2           # window 640x400 over the 320x200 screen
SPOTS = ((40, 110), (110, 120), (60, 150), (150, 90))   # one place of the Inventory for each player's mouse
bad = []


def cell(name, ok, seen=""):
    print("%s %s %s" % ("PASS" if ok else "FAIL", name, "" if ok else seen), flush=True)
    if not ok:
        bad.append(name)


def texts(gc):
    return [t for t in gc.ok({"cmd": "top_texts"})["texts"] if t["visible"] and t["text"].strip()]


def too_big(p):
    """{game: [[text, its size, the field's size]]} of the texts that run over their field."""
    out = {}
    for gc in p.all:
        over = [[t["text"], [t["textW"], t["textH"]], [t["w"], t["h"]]] for t in texts(gc)
                if t["textW"] > t["w"] or t["textH"] > t["h"]]
        if over:
            out[gc.name] = over
    return out


def fits(p, name):
    over = too_big(p)
    cell(name, not over, over)


def left_window(p, want):
    """The text of the host's window about the players who have left the lobby."""
    def read():
        seen = [t["text"] for t in texts(p.host)] if session.top_state(p.host) == "CoopState" else []
        return seen if want in seen else None
    try:
        p.host.wait_for(want, read, timeout=10, interval=0.1)
        return want
    except TimeoutError:
        return [session.top_state(p.host)] + [t["text"] for t in texts(p.host)]


def lobby(p):
    fits(p, "lobby: the list and the line below it")
    one, two = p.names[3], p.names[2]
    for who, want, name in ((3, "%s has left the server" % one, "one player has left"),
                            (2, "%s and %s have left the server" % (one, two), "two players have left")):
        p.leave(who)
        seen = left_window(p, want)
        cell("lobby: " + name, seen == want, seen)
    p.rejoin(2, wait=False)
    p.wait_joined(2)
    p.leave(2)
    p.host.wait_for("the host has noticed it", lambda: two not in str(p.host.cmd({"cmd": "lobby_state"}).get("players")))
    seen = left_window(p, want)
    cell("lobby: who leaves twice stands there once", seen == want, seen)
    fits(p, "lobby: the window about the players who left")
    p.host.ok({"cmd": "coop_dialog_back"})
    for n in (2, 3):
        p.rejoin(n, wait=False)
        p.wait_joined(n)


def equip(p):
    p.host.ok({"cmd": "newbattle_ok"})
    p.wait_all("the briefing", lambda gc: session.has_state(gc, "BriefingState"), timeout=90)
    fits(p, "equip: the briefing")
    p.host.ok({"cmd": "click_widget", "match": "ok"})
    for gc in p.clients:
        session.dismiss_client_briefing(gc)
    p.wait_all("the equipment", lambda gc: session.top_state(gc) == "InventoryState")

    def named(gc):
        mine = p.names[p.seat_of(gc)]
        return {t["text"] for t in texts(gc)} >= {n for n in p.names if n != mine}
    for n, (x, y) in enumerate(SPOTS):
        p.seat(n).ok({"cmd": "inject_input", "kind": "motion", "x": x * SCALE, "y": y * SCALE})
    p.wait_all("the names of the three other pointers", named, timeout=10)
    fits(p, "equip: the name beside each pointer")


def turn(p):
    session.equip_both_ready(p.host, p.clients)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    p.wait_battle_idle()
    fits(p, "turn: the battle screen")
    p.seat(3).cmd({"cmd": "battle_end_turn"})
    time.sleep(0.5)
    fits(p, "turn: after END TURN of player 4")


def vote(p):
    gc = p.seat(3)
    gc.ok({"cmd": "battle_ui_press", "control": "abort"})
    gc.wait_for("the abort window", lambda: session.top_state(gc) == "AbortMissionState" or None, timeout=10)
    gc.ok({"cmd": "dismiss_popup"})
    p.wait_all("the vote", lambda g: session.top_state(g) == "VoteMenu", timeout=20)
    seen = {g.name: [t["text"] for t in texts(g)] for g in p.all}
    cell("vote: every window lists the four players", all(all(n in " ".join(s) for n in p.names) for s in seen.values()), seen)
    fits(p, "vote: the window")


def main():
    t0 = time.time()
    with party.Party("longnames", players=GAMES, transport="tcp") as p:
        p.names = NAMES
        p.lobby("battle")
        lobby(p)
        p.ready()
        p.press_start()
        for i in range(6):
            p.host.ok({"cmd": "newbattle_seat_soldier", "seat": 1 + i % 3, "index": i})
        equip(p)
        turn(p)
        vote(p)
    print("test_party_long_names: %s in %.1f s" % ("%d wrong %s" % (len(bad), bad) if bad else "all cells passed", time.time() - t0))
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
