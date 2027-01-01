"""Two players in a custom battle: whoever gets the battle a second time has one of the own soldiers selected, and the next
order is for that soldier.

  died      the second player's game dies and a new one joins.
  menu      the second player leaves by the menu and comes back with the same game.
  repaired  the second player's copy was wrong, and the same game loads the battle again.

In every row the second player had its second soldier selected before. The row reads the selected soldier, the soldier that an
action would be for, and the gift window's soldier, and the host's own selection has not changed.

Run:  python tools/coop_test/test_battle_return_selection.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import test_party_battle_repair as R  # noqa: E402

GAMES = 2


def selection(gc):
    b = PB.battle_state(gc)
    return {"selected": b.get("selectedId"), "actor": b.get("currentActionActorId"), "gift": b.get("giftSelectedId")}


def died(p):
    p.drop(1)
    p.rejoin(1)


def menu(p):
    p.leave(1)
    p.rejoin(1)


def repaired(p):
    R.repair(p, PB.Checks("the repair"))


ROWS = {"died": died, "menu": menu, "repaired": repaired}


def row(r, name, p):
    mine = PB.soldiers(p.host, 1)
    PB.select(p.seat(1), mine[1])
    before = selection(p.host)
    ROWS[name](p)
    p.wait_battle_idle()
    L.close_join_windows(p)
    own = L.wait(lambda: selection(p.seat(1))["selected"] in mine, 5.0)
    now = selection(p.seat(1))
    r.cell(name + "-an_own_soldier_is_selected", own, {"own": mine, "now": now})
    r.cell(name + "-an_action_is_for_that_soldier", now["actor"] == now["selected"], now)
    r.cell(name + "-the_gift_window_has_an_own_soldier", now["gift"] in mine, now)
    r.cell(name + "-the_host_keeps_its_soldier", selection(p.host)["selected"] in PB.soldiers(p.host, 0), {"before": before, "now": selection(p.host)})
    L.battle_equal(r, name, p)


def main():
    r = L.Rows("test_battle_return_selection")
    with party.Party("return_selection", players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
        p.start_battle(mission=PB.MISSION, seed=1)
        L.pin_aliens(p)
        for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
            r.run(name, row, r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
