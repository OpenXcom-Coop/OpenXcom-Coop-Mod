"""A custom battle with four players in a public room, all on bad lines (bad_line.py). Player 3 is on the relay.

  start    while the battle is sent, one player's line is cut until it is lost. The others wait. It comes back through the
           host's new room, the host presses RESUME, and everybody begins the same battle
  turns    steps and a whole turn while every few seconds somebody is cut off for 5 seconds: nobody is lost
  again    the player on the relay is lost, comes back, and is lost again in the middle of the battle's way. The second
           return works
  host     the host's own line is down for 20 seconds: every guest reads it, the battle stays, all come back at once

After each row all battles are equal, and in the whole game nobody is reported as out of step.

Run:  python tools/coop_test/test_party_rooms_bad_line.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bad_line  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402

GAMES = 4
LOST = "Server connection lost"


def begin(p):
    """START with two soldiers for each guest."""
    p.lobby("battle")
    p.ready()
    p.press_start()
    h = p.host
    for n in range(1, p.players):
        for i in (2 * n - 2, 2 * n - 1):
            h.ok({"cmd": "newbattle_seat_soldier", "seat": n, "index": i})
    h.cmd({"cmd": "newbattle_mission", "type": PB.MISSION})
    h.ok({"cmd": "set_seed", "seed": 1})
    h.ok({"cmd": "newbattle_ok"})


def to_the_map(p):
    """Everybody presses what the own screen shows. The one who came back has no briefing."""
    def there():
        for n in range(p.players):
            gc = p.seat(n)
            top = session.top_state(gc)
            if top == "BriefingState":
                gc.cmd({"cmd": "close_briefing"} if n else {"cmd": "click_widget", "match": "ok"})
            elif top == "InventoryState":
                gc.cmd({"cmd": "battle_inventory", "action": "ok"})
            elif top == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(session.top_state(gc) == "BattlescapeState" and PB.battle_state(gc).get("turn") == 1 for gc in p.all) or None
    p.host.wait_for("everybody is on the map", there, timeout=60, interval=0.3)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    p.wait_battle_idle()


def row_start(p, c):
    begin(p)
    p.wait_on_its_way(1, 30000)
    c.want("the lost player reads", p.lose(1), LOST)
    p.back_before_start(1, ("BriefingState", "InventoryState", "BattlescapeState"))
    to_the_map(p)
    PB.pin_aliens(p)


def row_turns(p, c):
    with p.dropouts(5) as cut:
        PB.everybody_steps(p)
        turn = PB.battle_state(p.host)["turn"]
        for gc in p.all:
            PB.press_end_turn(gc)
        PB.next_turn(p, turn)
    c.want("somebody was cut off", bool(cut), True)
    c.want("everybody is connected", p.all_connected(), True)


def row_again(p, c):
    c.want("the lost player reads", p.lose(2), LOST)
    p.new_room(timeout=60)
    p.rejoin(2, wait=False)
    p.wait_on_its_way(2, 100000)
    c.want("lost again, the player reads", p.lose(2), LOST)
    p.back(2)


def row_host(p, c):
    c.want("the guests read", p.host_out(), [LOST] * (p.players - 1))
    p.back(*range(1, p.players))


def main():
    c = PB.Checks("test_party_rooms_bad_line")
    with bad_line.party_on("badline", players=party.players_of(GAMES), relay=(2,)) as p:
        for row in (row_start, row_turns, row_again, row_host):
            t0, wrong = time.time(), len(c.wrong)

            def run():
                row(p, c)
                p.assert_battles_equal(row.__name__[4:])
                p.assert_no_desync(row.__name__[4:])
            c.step(row.__name__[4:], run)
            print("%s %s (%.1f s)" % ("PASS" if len(c.wrong) == wrong else "FAIL", row.__name__[4:], time.time() - t0), flush=True)
            if len(c.wrong) != wrong:       # the later rows build on this one
                print(p.describe(), flush=True)
                break
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
