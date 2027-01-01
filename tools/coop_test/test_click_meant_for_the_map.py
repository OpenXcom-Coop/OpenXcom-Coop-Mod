"""The host's waiting window opens by itself, also under a click that was meant for the globe or the map.

  too_early  the other player's game ends. The window is there, and within half a second the host clicks where ABANDON GAME is
             now: the campaign goes on, and the window still waits
  later      the host reads the window and presses ABANDON GAME: the main menu
  player_returns  after such an early click the other player comes back, and the game goes on

Exit 0 = pass, 1 = fail."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party
import party_leave as L
import session

SILENT_SKIP = "tests a click of the host while its only partner is gone"


def open_window(p):
    """Player 2's game ends. Returns as soon as the host's window has the button."""
    p.drop(1)
    return L.wait(lambda: p.host.cmd({"cmd": "coop_dialog_info"}).get("abandonVisible") is True, 30.0, 0.01)


def abandon(p):
    return p.host.ok({"cmd": "click_widget", "match": "ABANDON GAME"})


def row_too_early(r, row, p):
    there = open_window(p)
    for _ in range(4):      # the window takes a moment to grow, nothing in it can be pressed before
        time.sleep(0.1)
        if session.top_state(p.host) == "CoopState":
            abandon(p)
    time.sleep(1.0)
    r.cell(row, there and L.window(p.host).get("code") == 62 and "GeoscapeState" in L.stack(p.host), [L.stack(p.host), L.window(p.host)])


def row_player_returns(r, row, p):
    p.rejoin(1, wait=False)
    there = L.wait(lambda: all(session.top_state(gc) == "GeoscapeState" for gc in p.all), 30.0, 0.1)
    r.cell(row, there, {p.seat_of(gc): L.stack(gc) for gc in p.all})
    L.world_equal(r, row, p)


def row_later(r, row, p):
    there = open_window(p)
    time.sleep(1.0)
    abandon(p)
    left = L.wait(lambda: session.top_state(p.host) == "MainMenuState", 10.0, 0.05)
    r.cell(row, there and left, L.stack(p.host))


def main():
    r = L.Rows("test_click_meant_for_the_map")
    with party.Party("meantformap", players=2, transport="tcp") as p:
        p.start_campaign("shared")
        for name, row in (("too_early", row_too_early), ("player_returns", row_player_returns), ("later", row_later)):
            r.run(name, row, r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
