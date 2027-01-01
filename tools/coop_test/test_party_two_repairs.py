"""Custom battle, four players. The copies of players 3 and 4 are wrong at the same time.

  both     both are repaired, player 4 answers first. Players 3 and 4 load the battle again, player 2 loads nothing, and the
           battle goes on by itself when both are right.
  leaves   player 4's game is gone while both are being repaired. The repair of player 3 ends, everybody waits for player 4
           alone, and the battle goes on when it is back.

Every row ends with equal copies.

Run:  python tools/coop_test/test_party_two_repairs.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_hash_coverage as HC  # noqa: E402
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
from test_party_repair_leave import goes_on  # noqa: E402

GAMES = 4


def named(p, gc, *seats):
    return L.names_in(p, L.window(gc).get("title", "")) == list(seats)


def two_wrong_copies(r, row, p):
    """the copies of players 3 and 4 get a wrong number of time units, and a kneel of the host's soldier shows it"""
    uid = sorted(u["id"] for u in session.battle_state(p.host)["units"] if u.get("coop") == 0 and u.get("faction") == 0 and not u.get("isOut"))[-1]
    for gc in p.all:
        gc.ok({"cmd": "battle_set_unit_state", "unit": uid, "tu": 60})
    for n in (2, 3):
        p.seat(n).ok({"cmd": "hold_blob_ack", "on": True})
        p.seat(n).ok({"cmd": "corrupt_bucket", "name": "unitsStats"})
    assert HC.tab_select(p.host, uid), "the host could not select its soldier"
    p.host.ok({"cmd": "inject_input", "kind": "key", "key": HC.SDLK_K})
    r.cell(row + "-both_names", L.wait(lambda: named(p, p.host, 2, 3) and named(p, p.seat(1), 2, 3), 30.0),
           {p.seat_of(gc): L.window(gc) for gc in p.all})


def row_both(r, row, p):
    before, had = L.screens(p), L.loaded(p)
    two_wrong_copies(r, row, p)
    p.seat(3).ok({"cmd": "hold_blob_ack", "on": False})
    r.cell(row + "-then_only_player_3", L.wait(lambda: named(p, p.host, 2), 30.0), {p.seat_of(gc): L.window(gc) for gc in p.all})
    p.seat(2).ok({"cmd": "hold_blob_ack", "on": False})
    goes_on(r, row, p, before, had, 2, 3)


def row_leaves(r, row, p):
    before, had = L.screens(p), L.loaded(p)
    two_wrong_copies(r, row, p)
    p.drop(3)
    L.wait(lambda: L.states(p).get(3) == "gone", 20.0)
    p.seat(2).ok({"cmd": "hold_blob_ack", "on": False})
    r.cell(row + "-then_only_player_4", L.wait(lambda: all(named(p, gc, 3) for gc in p.all), 30.0),
           {p.seat_of(gc): L.window(gc) for gc in p.all})
    p.rejoin(3, wait=False)
    goes_on(r, row, p, before, had, 2, 3)


ROWS = {"both": row_both, "leaves": row_leaves}


def main():
    r = L.Rows("test_party_two_repairs")
    with party.Party("two_repairs", players=GAMES, transport="tcp") as p:
        p.start_battle(seed=1)
        L.pin_aliens(p)
        for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
            r.run(name, ROWS[name], r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
