"""test_message_sender.py: whose message is it, and may that player send it?

One boot: a custom battle lobby, the client's messages go to the host as an unchanged game would never send them.
  seat_and_session   the host's answer to the join gives the client its seat, and both games know the same random number
                     of this session.
  chat_name          a chat line that names the host as its writer shows the name of the player who sent it.
  host_only_kind     a message that only a host sends (a refused join) changes nothing on the host: the lobby and the
                     connection stay. Control: the next chat line of the same player arrives.
ONE run; prints PASS / FAIL per row; exit 0 only if all pass, else 2.
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from test_end_turn_tally import bring_up_lobby  # noqa: E402
from test_order_checks import check, poll, results  # noqa: E402

SILENT_SKIP = {2: "reads the player's number in a message, and the client has another one here"}


def log_of(gc):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return f.read()


def chat(gc):
    return [(m["player"], m["text"]) for m in gc.ok({"cmd": "synced_options_state"})["chat"]]


def say(gc, name, text):
    gc.ok({"cmd": "send_peer_message", "message": {
        "state": "chat_message", "msg_time": "12:00", "msg_player": name, "msg_text": text}})


def main():
    host = GameClient("host", 0, make_user_dir("sender_host"))
    client = GameClient("client", 0, make_user_dir("sender_client"))
    try:
        bring_up_lobby(host, client, "47391")

        session_of_host = re.search(r"this machine is the host, .* session (\d+)", log_of(host))
        seat_of_client = re.search(r"this machine has seat (\d+), session (\d+)", log_of(client))
        check("seat_and_session", session_of_host and seat_of_client and seat_of_client.group(1) == "1"
              and seat_of_client.group(2) == session_of_host.group(1) and session_of_host.group(1) != "0",
              f"host {session_of_host and session_of_host.groups()}, client {seat_of_client and seat_of_client.groups()}")

        say(client, "HostPlayer", "first line")
        first = poll(lambda: [m for m in chat(host) if m[1] == "first line"], 5)
        check("chat_name", first == [("ClientPlayer", "first line")], first)

        client.ok({"cmd": "send_peer_message", "message": {"state": "lobby_join_refused", "reason": "made up"}})
        say(client, "ClientPlayer", "second line")  # behind it on the same connection: both were read when it shows
        second = poll(lambda: [m for m in chat(host) if m[1] == "second line"], 5)
        stack = [s.replace("class OpenXcom::", "") for s in session.states(host)]
        check("host_only_kind control: the next message arrives", second, second)
        check("host_only_kind", stack[-1:] == ["LobbyMenu"] and host.ok({"cmd": "lobby_state"}).get("clientInLobby", True),
              stack)
    finally:
        for gc in (host, client):
            gc.shutdown()
    failed = [name for name, ok in results if not ok]
    print(f"test_message_sender: {len(results) - len(failed)}/{len(results)} rows passed {failed or ''}")
    return 2 if failed or not results else 0


if __name__ == "__main__":
    sys.exit(main())
