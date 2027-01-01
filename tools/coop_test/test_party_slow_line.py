"""Shared campaign with four players: the line of the last one is slow (300 ms in each direction, 60 kB per second).

  orders   an order of the slow player and one of a quick player: both are in every world
  battle   while the slow player still loads the battle, the others read whom they wait for: that name and no other
  steps    everybody walks a soldier, the turn ends, all battles are equal
  no_repair  in the whole game nobody is reported as out of step, and nobody is taken for gone

Run:  python tools/coop_test/test_party_slow_line.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402

GAMES = 4
DELAY_MS, BYTES_PER_S = 300, 60000


def to_equip(gc, seat):
    """Through the briefing, and ready on the equip screen."""
    gc.wait_for("the briefing", lambda: session.has_state(gc, "BriefingState") or None, timeout=120)
    gc.ok({"cmd": "close_briefing"} if seat else {"cmd": "click_widget", "match": "ok"})
    gc.wait_for("the equip screen", lambda: session.top_state(gc) == "InventoryState" or None)
    gc.ok({"cmd": "battle_inventory", "action": "ok"})


def main():
    c = PB.Checks("test_party_slow_line")
    with party.Party("pslow", players=GAMES, relay=(party.players_of(GAMES) - 1,), options={"battleAutoEnd": False}) as p:
        last = p.players - 1
        p.start_campaign("shared")
        p.slow_clock()
        p.slow(last, delay_ms=DELAY_MS, bytes_per_s=BYTES_PER_S)
        for n, seat in enumerate((last, last - 1)):
            p.seat(seat).ok({"cmd": "buy", "item": "STR_RIFLE", "count": n + 1})
        p.wait_all("both orders", lambda gc: party.transfers(gc, "STR_RIFLE") == 3)
        p.skip_minutes(24 * 60)
        p.assert_worlds_equal("a day later")
        p.land({s: 1 for s in PB.seats_of(p)}, seed=1, enter=False)
        quick = [s for s in PB.seats_of(p) if s != last]
        for seat in quick:
            to_equip(p.seat(seat), seat)
        text = "Waiting for %s to finish equipping" % p.names[last]
        for seat in quick:
            gc = p.seat(seat)
            gc.wait_for(text, lambda g=gc: g.cmd({"cmd": "inventory_view"}).get("lineText") == text or None, timeout=5, interval=0.05)
            c.want("seat %d reads the name while the slow player loads" % seat, bool(p.seat(last).cmd({"cmd": "battle_state"}).get("inBattle")), False)
        to_equip(p.seat(last), last)
        p.wait_all("turn 1", lambda gc: gc.cmd({"cmd": "battle_state"}).get("turn") == 1, timeout=60)
        for gc in p.all:
            session.dismiss_battle_start_overlays(gc)
        p.wait_battle_idle()
        PB.pin_aliens(p)
        c.step("everybody walks", PB.everybody_steps, p)
        c.step("no desync", p.assert_no_desync, "the end")
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
