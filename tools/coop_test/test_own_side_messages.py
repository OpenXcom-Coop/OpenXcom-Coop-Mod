"""What one side sends to its own players never shows on an opponent's screen, whatever reaches that machine.

One player plays X-COM, the other one the aliens. Each machine sends the other one a chat line for its own side and a
motion scanner mark, as a game does that has an ally there. The other machine shows neither. A chat line for everybody
arrives, and with nobody else on its side a player writes to everybody. Then the same in a battle that both players
fight for X-COM: there the line and the mark arrive.

Run:  python tools/coop_test/test_own_side_messages.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "sets up the sides of two players"

BATTLES = (("opponents", {1: "Alien"}, False), ("allies", {}, True))
MISSION = "STR_MEDIUM_SCOUT"


def lines(gc):
    return {m["text"]: m["side"] for m in gc.ok({"cmd": "chat_log"})["messages"]}


def mark(gc, unit):
    return session.units_by_id(session.battle_state(gc))[unit]["scannedTurn"]


def check(bad, name, got, want):
    print(f"{'PASS' if got == want else 'FAIL'} {name}: {got}" + ("" if got == want else f", want {want}"), flush=True)
    if got != want:
        bad.append(name)


def main():
    bad = []
    for name, teams, arrives in BATTLES:
        with party.Party("own_side_" + name, players=2) as p:
            p.start_battle(MISSION, teams=teams, seed=1)     # a map on which aliens outlive the crash
            state = session.battle_state(p.host)
            aliens = [u["id"] for u in state["units"] if u["id"] >= 1000000]
            for sender, reader, unit in ((p.host, p.seat(1), aliens[0]), (p.seat(1), p.host, aliens[1])):
                who = f"{name}, from {sender.name}"
                sender.ok({"cmd": "send_peer_message", "message": {
                    "state": "chat_message", "msg_time": "00:00", "msg_player": sender.name, "msg_text": "for us " + who,
                    "to": "side"}})
                sender.ok({"cmd": "send_peer_message", "message": {
                    "state": "bt_scan_mark", "battleId": state["authority"]["battleId"], "unit": unit, "turn": state["turn"]}})
                said = sender.ok({"cmd": "chat_say", "text": "for all " + who})
                check(bad, who + ": the switch of the chat", (said["sides"], said["toSide"]), (False, False))
                reader.wait_for("the line for everybody", lambda: "for all " + who in lines(reader) or None, timeout=10)
                check(bad, who + ": the line for the own side", lines(reader).get("for us " + who), True if arrives else None)
                check(bad, who + ": the scanner mark", mark(reader, unit), state["turn"] if arrives else -1)
    print("PASS test_own_side_messages" if not bad else f"FAIL test_own_side_messages {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
