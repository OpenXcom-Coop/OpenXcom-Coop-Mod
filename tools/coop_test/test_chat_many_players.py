"""test_chat_many_players.py: chat between four players.

Four games in the lobby of a custom battle. One line per row.

  once      every player says one line: each machine has each line exactly once, under the name of the player who said it
            and with that player's number, and in the same order for the lines of one player
  long      a line of 30 letters under a long name takes two rows of the window: the next line does not start inside it
  words     a line that is too long for a row goes on in the next one with a whole word. Only a word that is longer than a row
            is broken
  teams     players 3 and 4 on the alien side: a line of player 3 reaches player 4 and nobody else, a line of the host
            reaches player 2 and nobody else. The same with the switch "to all" reaches everybody
  gone      player 3 leaves: the others still hear each other. The two other joined players have one line that says so, the
            host has a window instead
  typed     player 2 writes to its ally on the alien side, and the ally leaves before the line is sent. The line stays with
            player 2, the host's side does not get it. The next line goes to everybody

Exit 0 only when every row passes, else 1."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402

GAMES = 4
ENTER = 13


class Bad(Exception):
    """The game did something else than the row wants."""


def lines(gc):
    return gc.ok({"cmd": "chat_lines"})["lines"]


def say(p, n, text, **more):
    p.seat(n).ok(dict({"cmd": "chat_say", "text": text}, **more))


def holds(p, text, seats, author, seat=None):
    """The line is on these machines once and on no other one, a second after it reached the last of them."""
    p.wait_all("%r on seats %s" % (text, seats), lambda gc: any(m["text"] == text for m in lines(gc)), seats=seats, timeout=10)
    time.sleep(1)
    for n in range(p.players):
        if not p.has_seat(n):
            continue
        got = [m for m in lines(p.seat(n)) if m["text"] == text]
        if len(got) != (1 if n in seats else 0):
            raise Bad("%r is %d times on seat %d, wanted on seats %s" % (text, len(got), n, list(seats)))
        right = author if seat is None else seat
        if got and (got[0]["player"] != p.names[author] or got[0].get("seat") != right):
            raise Bad("seat %d shows %r as said by %s, right is seat %d, %s" % (n, text, got[0], right, p.names[author]))


def once(p):
    for n in range(p.players):
        say(p, n, "line of %d" % n)
    for n in range(p.players):
        holds(p, "line of %d" % n, range(p.players), n)
    last = p.players - 1
    for i in range(3):
        say(p, last, "count %d" % i)
    p.wait_all("the last of three lines", lambda gc: any(m["text"] == "count 2" for m in lines(gc)))
    for gc in p.all:
        got = [m["text"] for m in lines(gc) if m["text"].startswith("count")]
        if got != ["count 0", "count 1", "count 2"]:
            raise Bad("%s has the lines in the order %s" % (gc.name, got))


def long(p):
    text = "W" * 30
    for word in (text, "after it"):
        say(p, p.players - 1, word)
    holds(p, "after it", range(p.players), p.players - 1)
    for gc in p.all:
        gc.ok({"cmd": "chat_open", "on": True})
        drawn = gc.wait_for("the chat is drawn", lambda gc=gc: gc.ok({"cmd": "chat_lines"}).get("drawn") or None)
        gc.ok({"cmd": "chat_open", "on": False})
        for one, two in zip(drawn, drawn[1:]):
            if one["y"] + one["h"] > two["y"]:
                raise Bad("%s: %s runs into %s" % (gc.name, one, two))


def words(p):
    text, endless = "bring every rocket we have left", "X" * 30
    for line in (text, endless, text):
        say(p, 1, line)
    p.wait_all("three lines", lambda gc: [m["text"] for m in lines(gc)][-3:] == [text, endless, text])
    for gc in p.all:
        gc.ok({"cmd": "chat_open", "on": True})
        rows = gc.wait_for("the three lines are drawn", lambda gc=gc: (lambda drawn: drawn if len(drawn) == 3 and all(
            "".join(d).replace(" ", "").endswith(line.replace(" ", "")) for d, line in zip(drawn, (text, endless, text))) else None)(
            [d["rows"] for d in gc.ok({"cmd": "chat_lines"}).get("drawn") or []][-3:]), timeout=10)
        gc.ok({"cmd": "chat_open", "on": False})
        if len(rows[0]) < 2 or len(rows[1]) < 2:
            raise Bad("%s: the lines are too short for this row: %s" % (gc.name, rows))
        for line in (rows[0], rows[2]):
            if " ".join(r.strip() for r in line).split(": ", 1)[-1] != text:
                raise Bad("%s breaks a word: %s" % (gc.name, line))
        if "".join(rows[1]).split(": ", 1)[-1].replace(" ", "") != endless:
            raise Bad("%s loses letters of a long word: %s" % (gc.name, rows[1]))


def teams(p):
    aliens = [n for n in (2, 3) if n < p.players]
    p.set_teams({n: "Alien" for n in aliens})
    xcom = [n for n in range(p.players) if n not in aliens]
    say(p, aliens[0], "for the aliens")
    holds(p, "for the aliens", aliens, aliens[0])
    say(p, 0, "for the squad")
    holds(p, "for the squad", xcom, 0)
    say(p, aliens[-1], "for everybody", to="all")
    holds(p, "for everybody", range(p.players), aliens[-1])
    p.set_teams({n: "XCOM" for n in aliens})


def gone(p):
    p.leave(2)
    rest = [n for n in range(p.players) if n != 2]
    for n in rest[1:]:
        told = lambda gc: [m for m in lines(gc) if m["text"] == p.names[2] + " has left the server" and m["seat"] == -1]
        p.seat(n).wait_for("a line that says who left", lambda n=n: told(p.seat(n)) or None, timeout=10)
        if len(told(p.seat(n))) != 1:
            raise Bad("seat %d reads it %d times" % (n, len(told(p.seat(n)))))
    title = str(p.host.cmd({"cmd": "coop_dialog_info"}).get("title"))
    if title != p.names[2] + " has left the server" or any(p.names[2] + " has left" in m["text"] for m in lines(p.host)):
        raise Bad("the host's window says %r, its chat %s" % (title, lines(p.host)))
    # the last player has the place of the one who left now, and the older lines follow
    for n in rest:
        seats = {m["text"]: m["seat"] for m in lines(p.seat(n)) if m["text"] in ("line of 2", "for everybody", "after it")}
        if any(seat != (-1 if text == "line of 2" else 2) for text, seat in seats.items()) or not seats:
            raise Bad("seat %d shows older lines from the seats %s" % (n, seats))
    p.host.ok({"cmd": "coop_dialog_back"})
    for n in rest:
        say(p, n, "still here %d" % n)
    for place, n in enumerate(rest):
        holds(p, "still here %d" % n, rest, n, seat=place)


def typed(p):
    writer, ally = 1, 3
    p.set_teams({n: "Alien" for n in (writer, ally)})
    gc = p.seat(writer)

    def press(*keys):
        for key in keys:
            gc.ok({"cmd": "inject_input", "kind": "key", "key": key, "unicode": key})
    gc.ok({"cmd": "chat_open", "on": True})
    press(*map(ord, "ambush"))
    time.sleep(0.5)
    p.leave(ally)
    gc.wait_for("the line that says who left", lambda: any(m["text"] == p.names[ally] + " has left the server" for m in lines(gc)) or None,
                timeout=10)
    press(ENTER)
    holds(p, "ambush", [writer], writer)
    press(*map(ord, "hello"), ENTER)
    holds(p, "hello", [0, writer], writer)
    gc.ok({"cmd": "chat_open", "on": False})


def main():
    wrong = []
    with party.Party("chatmany", players=GAMES) as p:
        p.lobby("battle")
        for row in (once, long, words, teams, gone, typed):
            if p.players < 3 and row in (teams, gone, typed):
                continue
            t0, why = time.time(), ""
            try:
                row(p)
            except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                wrong.append(row.__name__)
            print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", row.__name__, time.time() - t0, why and ": " + why), flush=True)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
