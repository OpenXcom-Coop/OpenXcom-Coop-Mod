"""Three players in the lobby of a save: one leaves while another one is still joining.

The host opens the save of a campaign, and player 3 joins. Then player 2 joins over a slow line, and player 3 presses
DISCONNECT before player 2's game has confirmed its join. Player 2's lobby shows player 3 as missing, as the host's does.

Run:  python tools/coop_test/test_leave_while_another_joins.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402

GAMES = 3
SAVE = "crossing.sav"
SLOW_MS = 1200      # in each direction
STANDS_S = 4.0      # longer than the two seconds after which a host of three sends its table again


def states(gc):
    return {s["seat"]: s["state"] for s in gc.ok({"cmd": "session_seats"}).get("seats", []) if s.get("state") != "free"}


def rows(gc, name):
    return [r for r in gc.ok({"cmd": "lobby_state"}).get("rows") or [] if name in r[0]]


def row_lobby(r, row, p):
    p.start_campaign("shared")
    p.slow_clock()
    p.host.ok({"cmd": "save_game", "file": SAVE})
    games = p.clients + [p.host]
    for gc in games:
        gc.ok({"cmd": "disconnect_to_menu"})
    for gc in games:
        gc.wait_for("the main menu", lambda gc=gc: L.stack(gc) == ["MainMenuState"] or None)
    p.open_save(SAVE)
    p.join_start(2)
    p.host.wait_for("player 3 is in the lobby", lambda: states(p.host).get(2) == "lobby" or None, timeout=60)
    p._close_join_windows()
    p.slow(1, delay_ms=SLOW_MS)
    p.join_start(1)
    p.host.wait_for("player 2 is joining", lambda: states(p.host).get(1) == "joining" or None, timeout=60, interval=0.02)
    second = p.seat(1)
    p.leave(2)
    p.host.wait_for("player 3 is gone", lambda: states(p.host).get(2) == "gone" or None, timeout=30, interval=0.02)
    at_once = states(p.host)
    if at_once.get(1) != "joining":
        raise RuntimeError("player 3 left too late for this test: %s" % at_once)
    p.host.wait_for("player 2 is in the lobby", lambda: states(p.host).get(1) == "lobby" or None, timeout=60)
    p.slow(1)
    time.sleep(STANDS_S)
    p._close_join_windows()
    r.cell(row + "-the_host_knows", states(p.host).get(2) == "gone", states(p.host))
    r.cell(row + "-player_2_knows", states(second).get(2) == "gone", states(second))
    shown = rows(second, p.names[2])
    r.cell(row + "-player_2_reads_it", len(shown) == 1 and "MISSING" in " ".join(shown[0]).upper(), shown)


def main():
    r = L.Rows("test_leave_while_another_joins")

    def one():
        with party.Party("leave_join", players=GAMES, transport="udp", relay=(1,)) as p:
            row_lobby(r, "lobby", p)
    r.run("lobby", one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
