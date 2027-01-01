"""test_room_list_players.py: rooms of two to four players in the server list, and a room that does not let a player in.

One game, New Battle > CO-OP. The room service is room_service_stub.py on 127.0.0.1, and this file plays the hosts.

  list_players   the list shows "1/2", "2/4", "3/4" and "4/4"
  full           a click on the row of a game with all four players gives "The game is full."
  just_full      the same when the last place was taken after the list came
  refused_*      the host refuses the player before any connection, and the player reads why

ONE run; exit 0 only all PASS, else 2."""

import base64
import json
import os
import sys
import threading
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_server_list_screens import ListeningStub, Rows

HOST_KEY = base64.b64encode(b"\x09" + bytes(31)).decode()  # any that the game takes
REFUSALS = {"name_in_use": "That player name is already in use.",
            "not_in_campaign": "You are not a player in this campaign.",
            "started": "The battle has already started."}


class Host:
    """Another player's room: only the calls to the service, without a game behind them."""

    def __init__(self, rows, name, players, places=4):
        self.stub, version = rows.stub, rows.gc.wait_for("a list call", lambda: rows.stub.list_version, timeout=30)
        room = self.call("rooms/create", name=name, hostName="Other", region="EUROPE", campaign=False, listed=True,
                         maxPlayers=places, players=players, version=version, hostKey=HOST_KEY,
                         modHash=rows.gc.ok({"cmd": "server_list_rows"})["ownMods"])
        self.id, self.token = room["roomId"], room["hostToken"]

    def call(self, path, **fields):
        request = urllib.request.Request(self.stub.url + "/v1/" + path, json.dumps(fields).encode(),
                                         {"Content-Type": "application/json"})
        return json.load(urllib.request.urlopen(request, timeout=30))

    def close(self):
        self.call("rooms/close", hostToken=self.token)

    def refuse_next(self, reason):
        joins = self.call("rooms/poll", hostToken=self.token, wait=True)["joins"]
        self.call("rooms/refuse", hostToken=self.token, joinId=joins[0]["joinId"], reason=reason)


def shown(rows):
    """The rows of the list from the top: name -> the Players column."""
    return {r["name"]: r.get("players") for r in rows.gc.ok({"cmd": "server_list_rows"})["rows"]}


def list_players(rows):
    rows.to_list()
    hosts = [Host(rows, "two", 1, 2), Host(rows, "half", 2), Host(rows, "last place", 3), Host(rows, "all here", 4)]
    want = {"two": "1/2", "half": "2/4", "last place": "3/4", "all here": "4/4"}
    try:
        rows.wait_refreshed(lambda: len(shown(rows)) >= len(want), "the rooms")
        return [] if shown(rows) == want else ["the list shows %s" % shown(rows)]
    finally:
        for host in hosts:
            host.close()


def click(rows, name, host, message):
    """A click on the room's row, and the message that has to come."""
    rows.wait_refreshed(lambda: name in shown(rows), "the room")
    host()
    rows.click_row(list(shown(rows)).index(name))
    try:
        rows.gc.wait_for("the message", lambda: rows.dialog().strip(".") not in ("", "Connecting") or None, timeout=15)
    except TimeoutError:
        return ["no message, %s on top, %r" % (rows.top(), rows.dialog())]
    text = rows.dialog()
    rows.gc.ok({"cmd": "disconnect_to_menu"})
    return [] if text.endswith("  " + message) else ["the player reads %r" % text]


def full(rows, players):
    rows.to_list()
    rows.press("REFRESH")  # notes where the window's points are, for the click
    room = Host(rows, "full", players)
    try:
        return click(rows, "full", lambda: room.call("rooms/poll", hostToken=room.token, players=4), "The game is full.")
    finally:
        room.close()


def refused(rows, reason):
    rows.to_list()
    rows.press("REFRESH")
    room = Host(rows, reason, 2)
    waiting = threading.Thread(target=room.refuse_next, args=(reason,), daemon=True)
    asked = len(rows.stub.events("rooms/answer"))
    try:
        found = click(rows, reason, waiting.start, REFUSALS[reason])
        return found + (["the host's addresses were passed on"] if len(rows.stub.events("rooms/answer")) != asked else [])
    finally:
        room.close()


def main():
    stub = ListeningStub()
    stub.start()
    rows = Rows(stub)
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(rows.dir, "rooms.json"))
    try:
        rows.run("list_players", list_players, rows)
        rows.run("full", full, rows, 4)
        rows.run("just_full", full, rows, 3)
        for reason in REFUSALS:
            rows.run("refused_" + reason, refused, rows, reason)
    finally:
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        if rows.alive():
            rows.gc.shutdown()
        stub.stop()
    print("RESULT: %s" % ("PASS" if not rows.fails else "FAIL (%d)" % len(rows.fails)))
    return 2 if rows.fails else 0


if __name__ == "__main__":
    sys.exit(main())
