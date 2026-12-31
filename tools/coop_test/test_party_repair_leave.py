"""Three players in a custom battle: one player's copy is wrong and is repaired. The others wait behind a window and load
nothing. A player who leaves in the middle of it does not break the repair, and the game goes on when everybody is right.

  repair         player 3's copy is wrong. Everybody reads "Repairing the battle with Player3", only player 3 loads it
                 again, and the battle goes on by itself. Player 2 can give an order afterwards.
  another_leaves player 3 is being repaired when player 2's game is gone. Everybody reads both names. Player 2 comes back
                 and the battle goes on, all copies equal.

Run:  python tools/coop_test/test_party_repair_leave.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
import test_hash_coverage as HC  # noqa: E402

GAMES = 3


def wrong_copy(p, last):
    """the last player's copy gets a wrong number of time units, and a kneel of the host's soldier shows it"""
    uid = sorted(u["id"] for u in session.battle_state(p.host)["units"] if u.get("coop") == 0 and u.get("faction") == 0 and not u.get("isOut"))[1]
    for gc in p.all:
        gc.ok({"cmd": "battle_set_unit_state", "unit": uid, "tu": 60})
    p.seat(last).ok({"cmd": "corrupt_bucket", "name": "unitsStats"})
    assert HC.tab_select(p.host, uid), "the host could not select its soldier"
    p.host.ok({"cmd": "inject_input", "kind": "key", "key": HC.SDLK_K})


def repairing(p, last):
    return all("epair" in L.window(gc).get("title", "") and L.names_in(p, L.window(gc)["title"]) == [last]
               for gc in p.all if p.seat_of(gc) != last)


def goes_on(r, row, p, before, had, *loaded):
    def there():
        L.close_join_windows(p)
        for gc in p.all:
            if session.top_state(gc) == "CoopReportState":
                gc.cmd({"cmd": "click_widget", "match": "DON'T SEND"})
        return all(L.stack(gc)[-1:] == ["BattlescapeState"] for gc in p.all)
    r.cell(row + "-goes_on_by_itself", L.wait(there, 90.0, 0.2), L.screens(p))
    L.only_loads(r, row, p, had, *loaded)
    L.battle_equal(r, row, p)


def row_repair(r, row, p):
    last, before, had = p.players - 1, L.screens(p), L.loaded(p)
    p.seat(last).ok({"cmd": "hold_blob_ack", "on": True})
    wrong_copy(p, last)
    r.cell(row + "-everybody_reads_it", L.wait(lambda: repairing(p, last), 30.0), {p.seat_of(gc): L.window(gc) for gc in p.all})
    p.seat(last).ok({"cmd": "hold_blob_ack", "on": False})
    goes_on(r, row, p, before, had, last)


def row_another_leaves(r, row, p):
    last, before, had = p.players - 1, L.screens(p), L.loaded(p)
    p.seat(last).ok({"cmd": "hold_blob_ack", "on": True})
    wrong_copy(p, last)
    r.cell(row + "-everybody_reads_it", L.wait(lambda: repairing(p, last), 30.0), {p.seat_of(gc): L.window(gc) for gc in p.all})
    p.drop(1)
    both = L.wait(lambda: L.names_in(p, L.window(p.host).get("title", "")) == [1, last], 30.0)
    r.cell(row + "-both_names", both, L.window(p.host))
    p.seat(last).ok({"cmd": "hold_blob_ack", "on": False})
    p.rejoin(1, wait=False)
    goes_on(r, row, p, before, had, 1, last)


ROWS = {"repair": row_repair, "another_leaves": row_another_leaves}


def main():
    r = L.Rows("test_party_repair_leave")
    with party.Party("repair_leave", players=GAMES, transport="tcp") as p:
        p.start_battle(seed=1)
        L.pin_aliens(p)
        for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
            r.run(name, ROWS[name], r, name, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
