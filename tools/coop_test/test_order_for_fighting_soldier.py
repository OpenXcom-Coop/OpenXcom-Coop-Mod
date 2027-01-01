"""An order to dismiss, sell or transfer a soldier can reach the host when that soldier's battle has just begun: it was on
its way when the host started the battle. The host refuses it, and the soldier fights on.

Before, the host carried the order out in the middle of the battle. It deleted a soldier who was fighting, and the game read
the deleted soldier until the end of the battle.

Two players, a Separate campaign, an attack on the host's base, where soldiers of player 2 are guests. Each order comes
without a screen's checks before it. Rows:
  sack      player 2 dismisses an own soldier who defends the base: refused
  transfer  player 2 sends an own soldier who defends the base to the own base: refused
  sell      the host sells an own soldier who defends the base: refused
  battle    every soldier is in both battles, and the battles are equal

Run: python tools/coop_test/test_order_for_fighting_soldier.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 2


def main():
    good, bad = [], []

    def check(row, ok, told=""):
        print("%s %s%s" % ("PASS" if ok else "FAIL", row, "" if ok else ": %s" % (told,)), flush=True)
        (good if ok else bad).append(row)

    with party.Party("fighting_soldier", players=GAMES) as p:
        p.start_campaign("separate")
        home = p.bases[0]       # the two first bases are almost in one place, and a ship lands at the first one it meets
        guests = sep.seat_guests(p, 0, {1: 3})[1]
        for sid in guests:
            p.seat(1).ok({"cmd": "craft_assign", "base": home, "craft_type": sep.SKYRANGER, "soldier_id": sid, "on": False,
                          "craft_id": next(s["craftId"] for s in sep.soldiers(p.host, home) if s["id"] == sid)})
        p.wait_all("the guests are in the base and in no craft", lambda gc: not any(
            s["craft"] for s in sep.soldiers(gc, home) if s["id"] in guests), timeout=20)
        mine = sorted(s["id"] for s in sep.soldiers(p.host, home))
        p.host.ok({"cmd": "spawn_base_assault", "base": home, "type": "STR_TERROR_SHIP", "mission": "STR_ALIEN_RESEARCH"})
        for gc in p.all:
            gc.ok({"cmd": "geo_set_speed", "idx": 1})
        p.enter_battle()
        fighting = sorted(sep.battle_seats(p.host))
        assert fighting == mine and set(guests) < set(mine), ("setup: the guests defend the base too", fighting, mine, guests)

        def order(row, seat, payload):
            before, count = sorted(s["id"] for s in sep.soldiers(p.host, home)), sep.refusals(p.host)[0]
            sep.order(p.seat(seat), row, home, payload)
            end = time.monotonic() + 5
            while time.monotonic() < end and sep.refusals(p.host)[0] == count:
                time.sleep(0.05)
            now, left = sep.refusals(p.host), sorted(s["id"] for s in sep.soldiers(p.host, home))
            check(row, (now[0] - count, left) == (1, before) and "soldier not" in now[1],
                  "refusals %d, last reason %r, soldiers of the base before %s, after %s" % (now[0] - count, now[1], before, left))
            for gc in p.all:        # the window of the refusal
                if session.top_state(gc) == "CoopState":
                    gc.ok({"cmd": "coop_dialog_back"})

        nothing = {"items": [], "crafts": [], "scientists": 0, "engineers": 0}
        host_own = next(s["id"] for s in sep.soldiers(p.host, home) if s["id"] not in guests and not s["craft"])
        order("sack", 1, {"soldierId": guests[0]})
        order("transfer", 1, dict(nothing, toBaseId=sep.base_index(p.seat(1), p.bases[1]), soldiers=[guests[1]]))
        order("sell", 0, dict(nothing, soldiers=[host_own]))
        if bad:
            print("the battle's units point to soldiers who are gone: nothing more is read from it")
        else:
            check("battle", all(sorted(sep.battle_seats(gc)) == mine for gc in p.all),
                  [sorted(sep.battle_seats(gc)) for gc in p.all])
            p.assert_battles_equal("after the orders")
    print("%d of %d rows" % (len(good), len(good) + len(bad)))
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
