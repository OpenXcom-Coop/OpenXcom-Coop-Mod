"""A custom battle with three players on the X-COM side, everybody at the same time (parallel turns).

  who       every machine knows its own seat, the soldiers of every seat and the names of all players. A click on the soldier of
            another player says whose soldier it is
  round 1-3 every player walks one soldier, the copies are equal after each walk. END TURN counts 1/3 and 2/3 on every
            screen, whoever presses first, and the third press ends the turn
  give      player 2 gives a soldier to player 3: the menu offers the host and player 3, only player 3 gets the window
  watch     player 2 gives away the last soldier too and watches: END TURN counts to 2 and nobody waits for player 2
  end       the page after the battle on every screen. Player 2 closes it, then the host, then player 3: nobody who still
            reads is disturbed

With OXC_BATTLE_PLAYERS_WAIT=1 a last part measures how long each player waits when all order at the same moment.

Run:  python tools/coop_test/test_party_battle_rounds.py
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 3


def who(p, c):
    for seat in PB.seats_of(p):
        gc = p.seat(seat)
        c.want(f"seat {seat}: its own seat", event_state(gc).get("localSeat"), seat)
        c.want(f"seat {seat}: soldiers per seat", [len(PB.soldiers(gc, s)) for s in PB.seats_of(p)],
               [len(PB.soldiers(p.host, s)) for s in PB.seats_of(p)])
        c.want(f"seat {seat}: names", [x.get("name") for x in p.seats(seat)["seats"][:len(p.all)]], [p.names[s] for s in PB.seats_of(p)])
    for seat in PB.seats_of(p)[1:]:
        c.want(f"seat {seat} has soldiers of its own", len(PB.soldiers(p.host, seat)), 2)
    if len(p.all) > 2:
        whose(p, c)


def whose(p, c):
    """Every player clicks on a soldier of the next one."""
    homes = {}
    for seat in PB.seats_of(p):
        uid = PB.soldiers(p.host, seat)[0]
        homes[uid] = PB.pos(p.host, uid)
        PB.stage(p, uid, seat)
    for seat in PB.seats_of(p):
        other = (seat + 1) % len(p.all)
        x, y, z = PB.LANES[other][0]
        text = f"{p.names[other]}'s soldier"
        gc = p.seat(seat)
        gc.ok({"cmd": "battle_camera_center", "x": x, "y": y, "z": z})
        time.sleep(0.2)
        r = gc.cmd({"cmd": "map_tile_click", "x": x, "y": y, "z": z})
        assert r.get("clicked"), f"seat {seat}: the click on {(x, y, z)}: {r}"
        try:
            gc.wait_for(text, lambda: battle_state(gc).get("coopWaitText") == text or None, timeout=4, interval=0.1)
        except Exception:
            pass
        c.want(f"seat {seat} clicks on a soldier of seat {other} and reads", battle_state(gc).get("coopWaitText"), text)
    for uid, home in homes.items():
        PB.send_back(p, uid, home)


def one_round(p, c, first):
    """`first` presses END TURN first, the others follow in the order of their seats."""
    turn = battle_state(p.host).get("turn")
    for n, seat in enumerate(PB.seats_of(p)):
        c.step(f"turn {turn}: seat {seat} walks", PB.walk, p, seat, PB.soldiers(p.host, seat)[0], n)
    order = PB.seats_of(p)[first:] + PB.seats_of(p)[:first]
    for n, seat in enumerate(order[:-1], 1):
        PB.press_end_turn(p.seat(seat))
        text = f"END TURN {n}/{len(order)}"
        c.step(f"turn {turn}: {text} after seat {seat}'s press", p.wait_all, text, lambda gc: PB.end_turn_text(gc) == text)
    PB.press_end_turn(p.seat(order[-1]))
    PB.next_turn(p, turn)
    p.assert_battles_equal(f"turn {turn + 1} begins")
    p.assert_no_desync(f"turn {turn + 1}")


def gift(p, c):
    uid = PB.soldiers(p.host, 1)[0]
    giver = p.seat(1)
    giver.ok({"cmd": "battle_gift_select", "unit_id": uid})
    r = giver.ok({"cmd": "open_battle_gift_dialog"})
    c.want("the menu offers", sorted(r.get("targets") or []), [s for s in PB.seats_of(p) if s != 1])
    giver.ok({"cmd": "cancel_dialog"})
    last = len(p.all) - 1 if len(p.all) > 2 else 0
    PB.give(p, 1, uid, last)
    p.wait_all("the window of the gift", lambda gc: session.top_state(gc) == "GiftNoticeState", seats=(last,))
    time.sleep(1)
    c.want("who has the window", [s for s in PB.seats_of(p) if session.has_state(p.seat(s), "GiftNoticeState")], [last])
    p.seat(last).ok({"cmd": "dismiss_notice"})
    p.assert_battles_equal("after the gift")


def watch(p, c):
    for uid in PB.soldiers(p.host, 1):
        PB.give(p, 1, uid, 0)
        p.wait_all("the window of the gift", lambda gc: session.top_state(gc) == "GiftNoticeState", seats=(0,))
        p.host.ok({"cmd": "dismiss_notice"})
    turn = battle_state(p.host).get("turn")
    players = [s for s in PB.seats_of(p) if s != 1]
    for n, seat in enumerate(players[:-1], 1):
        PB.press_end_turn(p.seat(seat))
        text = f"END TURN {n}/{len(players)}"
        c.step(f"{text} without the player who watches", p.wait_all, text, lambda gc: PB.end_turn_text(gc) == text)
    PB.press_end_turn(p.seat(players[-1]))
    PB.next_turn(p, turn)
    p.assert_battles_equal("a turn with a player who watches")


def end(p, c):
    PB.win(p)
    turn = battle_state(p.host).get("turn")
    for seat in [s for s in PB.seats_of(p) if s != 1]:
        PB.press_end_turn(p.seat(seat))
    p.host.wait_for("the page after the battle", lambda: (p.host.cmd({"cmd": "close_nextturn"}) and PB.page_open(p.host)) or None,
                    timeout=90)
    p.wait_all(f"the page after the battle of turn {turn}", PB.page_open, timeout=40)
    pages = {s: [a.get(k) for k in ("title", "rating", "rows", "total", "recovered")] for s, a in p.each({"cmd": "debrief_state"}).items()}
    c.want("the same numbers on every page", all(v == pages[0] for v in pages.values()) and bool(pages[0][0]), True)
    reading = PB.seats_of(p)
    for seat in [1, 0] + reading[2:]:
        p.seat(seat).ok({"cmd": "dismiss_popup"})
        reading.remove(seat)
        time.sleep(2)
        c.want(f"seat {seat} has closed its page, on top for the others",
               {s: session.top_state(p.seat(s)) for s in reading}, {s: "DebriefingState" for s in reading})


def waiting(p):
    """All players order at the same moment. How long until each one's soldier has arrived?"""
    for n in range(3):
        uids = {s: PB.soldiers(p.host, s)[0] for s in PB.seats_of(p)}
        homes = {s: PB.pos(p.host, u) for s, u in uids.items()}
        dest = {s: PB.stage(p, u, s) for s, u in uids.items()}
        p.wait_battle_idle()
        for s in uids:      # a client shows the end of its last walk until the new place has reached it
            p.wait_all(f"unit {uids[s]} at the start of its lane", lambda gc, s=s: PB.pos(gc, uids[s]) == PB.LANES[s][0], timeout=10)
        t0, done = time.time(), {}
        for s in reversed(sorted(uids)):
            PB.order_walk(p, s, uids[s], dest[s])
        while len(done) < len(uids) and time.time() - t0 < 15:
            for s in uids:
                if s not in done and PB.pos(p.seat(s), uids[s]) == dest[s]:
                    done[s] = round(time.time() - t0, 2)
            time.sleep(0.02)
        print(f"MEASURED orders at the same moment, seconds until the own soldier has arrived: {done}, never: "
              f"{sorted(set(uids) - set(done))}", flush=True)
        p.wait_battle_idle()
        for s in uids:
            PB.send_back(p, uids[s], homes[s])


def main(games=GAMES):
    c = PB.Checks(f"test_party_battle_rounds with {games} players")
    with party.Party(f"p{games}rounds", players=games, options={"battleAutoEnd": False}) as p:
        PB.begin(p, seats={s: 2 for s in range(1, len(p.all))})
        c.step("who", who, p, c)
        if os.environ.get("OXC_BATTLE_PLAYERS_WAIT"):
            c.step("waiting", waiting, p)
        for n in range(3):
            c.step(f"round {n + 1}", one_round, p, c, (n + 1) % len(p.all))
        c.step("give", gift, p, c)
        c.step("watch", watch, p, c)
        c.step("end", end, p, c)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
