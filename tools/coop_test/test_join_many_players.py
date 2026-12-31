"""test_join_many_players.py: four players come into one lobby over TCP, one leaves it, and the campaign starts.

One boot of four games and one campaign lobby. A fifth player is a bare connection of this script.
  seats       every game knows its own seat (0, 1, 2, 3 in the order of joining), all have the same table of names and
              the same number of the session.
  full        a fifth player is refused with "The game is full.", the four stay.
  same_name   somebody with the name of a player who is there is refused, somebody without a name too, the four stay.
  moved_up    the player with seat 2 leaves the lobby: the others stay, the one behind gets seat 2 on every machine, and
              a chat line of that player still carries its name. There is a free place again.
  back        the player joins again and gets seat 3, all four agree.
  started     the campaign starts with all four in the same world. A stranger is refused, the four stay.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from test_message_sender import chat, log_of, say  # noqa: E402
from test_order_checks import check, poll, results  # noqa: E402
from test_tcp_host_safety import Stranger  # noqa: E402

GAMES = 4


def table(gc):
    """[(seat, name)] of everybody who is connected, as this machine knows it."""
    return [(s["seat"], s["name"]) for s in gc.ok({"cmd": "session_seats"})["seats"] if s.get("connected")]


def seats_are(p, row, names):
    """Everybody has this table, and each game its own place in it."""
    want = list(enumerate(names))

    def right():
        return all(table(gc) == want and gc.ok({"cmd": "session_seats"})["localSeat"] == n for n, gc in enumerate(p.all))
    poll(right, 10)
    numbers = {gc.ok({"cmd": "session_seats"})["sessionNumber"] for gc in p.all}
    check(row, right() and len(numbers) == 1 and 0 not in numbers,
          {gc.name: (gc.ok({"cmd": "session_seats"})["localSeat"], table(gc)) for gc in p.all})


def refused(p, name):
    """Why the host refuses a bare connection that greets with this name, None when it does not."""
    stranger = Stranger(p.key)
    try:
        stranger.send({"state": "INIT_SERVER", "playername": name})
        stranger.answers(5, until_closed=True)
        return next((m.get("reason") for m in stranger.messages if m.get("state") == "lobby_join_refused"), None)
    finally:
        stranger.close()


def main():
    with party.Party("join4", players=GAMES, transport="tcp") as p:
        names = list(p.names)
        p.lobby("separate")
        seats_are(p, "seats", names)

        why = refused(p, "Fifth")
        check("full", why == "The game is full.", why)
        seats_are(p, "full: the four stay", names)
        why = refused(p, names[2])
        check("same_name", why == "That player name is already in use.", why)
        why = refused(p, "  ")
        check("same_name: no name", why == "Your player name is missing.", why)

        gone, last = p.seat(2), p.seat(3)
        gone.ok({"cmd": "disconnect_to_menu"})
        gone.wait_for("the main menu", lambda: session.top_state(gone) == "MainMenuState" or None)
        p._games = [p.host, p.seat(1), last, None]
        p.names = (names[0], names[1], names[3], names[2])
        seats_are(p, "moved_up", p.names[:3])
        say(last, "somebody", "after the move")
        shown = poll(lambda: [m for m in chat(p.host) if m[1] == "after the move"], 5)
        check("moved_up: the name of the writer", shown == [(names[3], "after the move")], shown)
        lines = {gc.name: [s for s in session.states_stripped(gc) if s == "LobbyMenu"] for gc in p.all}
        check("moved_up: the lobby is still open", all(lines.values()), lines)

        p._games[3] = gone
        p.join(3)
        seats_are(p, "back", p.names)

        p.ready()
        p.press_start()
        p.place_bases("separate")
        p.begin()
        why = refused(p, "Fifth")
        check("started", why == "You are not a player in this campaign.", why)
        seats_are(p, "started: the four stay", p.names)
        p.finish()
        ended = [gc.name for gc in p.all if re.search(r"\[FATAL\]", log_of(gc))]
        check("no game broke down", not ended, ended)
    failed = [name for name, ok in results if not ok]
    print(f"test_join_many_players: {len(results) - len(failed)}/{len(results)} rows passed {failed or ''}")
    return 2 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())
