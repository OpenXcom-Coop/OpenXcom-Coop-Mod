"""Three players, the host's game is gone or the host leaves: every client reads that the game has ended and gets to the main
menu, whatever it had open. No client waits for the host or for the other client.

  globe    SHARED campaign. The host's game is killed. Player 2 is in the Purchase screen, player 3 on the globe.
  leaves   SHARED campaign. The host leaves by its menu.
  waiting  SHARED campaign. Player 3 is away and player 2 waits for it when the host's game is killed.
  battle   custom battle. The host's game is killed.

Run:  python tools/coop_test/test_party_host_leaves.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

GAMES = 3
LOST = 21           # "Server connection lost"


def told(r, row, p, clients):
    """the message on every client's screen, and its OK leads to a main menu without a session"""
    seen = {n: L.wait(lambda gc=gc: L.window(gc).get("code") == LOST, 30.0) and L.window(gc) for n, gc in clients.items()}
    r.cell(row + "-every_client_is_told", all(seen.values()), {n: seen[n] or L.stack(clients[n]) for n in clients})
    for gc in clients.values():
        gc.cmd({"cmd": "coop_dialog_back"})
    out = {n: L.wait(lambda gc=gc: L.stack(gc) == ["MainMenuState"], 20.0) for n, gc in clients.items()}
    r.cell(row + "-main_menu", all(out.values()), {n: L.stack(gc) for n, gc in clients.items()})


def row_globe(r, row, p):
    p.start_campaign("shared")
    p.seat(1).ok({"cmd": "open_screen", "screen": "purchase", "base": p.bases[0]})
    clients = {n: p.seat(n) for n in range(1, p.players)}
    p.drop(0)
    told(r, row, p, clients)


def row_leaves(r, row, p):
    p.start_campaign("shared")
    clients = {n: p.seat(n) for n in range(1, p.players)}
    p.host.ok({"cmd": "disconnect_to_menu"})
    told(r, row, p, clients)


def row_waiting(r, row, p):
    p.start_campaign("shared")
    before, last = L.screens(p), p.players - 1
    p.drop(last)
    L.missing(r, row, p, before, last)
    clients = {n: p.seat(n) for n in range(1, last)}
    p.drop(0)
    told(r, row, p, clients)


def row_battle(r, row, p):
    p.start_battle(seed=1)
    clients = {n: p.seat(n) for n in range(1, p.players)}
    p.drop(0)
    told(r, row, p, clients)


ROWS = {"globe": row_globe, "leaves": row_leaves, "waiting": row_waiting, "battle": row_battle}


def main():
    r = L.Rows("test_party_host_leaves")
    crash = session._crash_log_snapshot()
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        with party.Party("host_leaves_" + name, players=GAMES, transport="tcp") as p:
            r.run(name, ROWS[name], r, name, p)
    new = sorted(session._crash_log_snapshot() - crash)
    r.cell("no_crash_log", not new, new)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
