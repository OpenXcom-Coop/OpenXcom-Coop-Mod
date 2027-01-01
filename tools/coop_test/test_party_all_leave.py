"""Four players, and all three who joined leave. The host stays alone, reads the three names, and the game goes on when the
last one is back, whatever the order.

On the globe of a SHARED campaign, on the globe of a SEPARATE campaign and in a custom battle:

  one_by_one   players 2, 3 and 4 leave one after the other. They come back in the order 4, 2, 3: until the last one is
               there, the host and everybody who is back read who is still missing, and nothing goes on.
  at_once      the three games die in the same moment and the three players join again in the same moment.

Every row ends with equal copies, everybody in the old seat with the own soldiers, and the game runs.

Run:  python tools/coop_test/test_party_all_leave.py [shared|separate|battle] [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402

GAMES = 4
ALL = list(range(1, GAMES))
TOP = {"shared": "GeoscapeState", "separate": "GeoscapeState", "battle": "BattlescapeState"}


def owners(p, gc):
    """who owns which soldier, as this machine has it"""
    if p.kind == "battle":
        return {n: PB.soldiers(gc, n) for n in range(GAMES)}
    return {s["id"]: s.get("owner") for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def still(r, row, p, back, gone):
    """everybody who is here reads the names of `gone` and nobody else's"""
    def named():
        L.close_join_windows(p)
        return all(L.names_in(p, L.window(p.seat(n)).get("title", "")) == sorted(gone) for n in [0] + back)
    r.cell(row, L.wait(named, 60.0, 0.1), {n: [L.stack(p.seat(n)), L.window(p.seat(n))] for n in [0] + back})


def everybody(r, row, p, kind, mine):
    def on():
        L.close_join_windows(p)
        return all(L.stack(gc)[-1:] == [TOP[kind]] for gc in p.all)
    r.cell(row + "-goes_on_by_itself", L.wait(on, 90.0, 0.1), {n: [s, L.window(p.seat(n))] for n, s in L.screens(p).items()})
    for n in ALL:
        L.seat_is_kept(r, "%s-player_%d" % (row, n + 1), p, n)
    seen = {p.seat_of(gc): owners(p, gc) for gc in p.all}
    r.cell(row + "-same_soldiers", all(v == mine for v in seen.values()), seen)
    if kind == "battle":
        r.cell(row + "-everybody_walks", all([bool(PB.step(p, n)) for n in range(GAMES)]), L.screens(p))
        L.battle_equal(r, row, p)
    else:
        L.world_equal(r, row, p)
        L.clock_runs(r, row, p)


def row_one_by_one(r, row, p, kind):
    mine = owners(p, p.host)
    for n in ALL:
        p.drop(n)
        still(r, "%s-player_%d_leaves" % (row, n + 1), p, [m for m in ALL if m > n], [m for m in ALL if m <= n])
    order, back = [GAMES - 1] + ALL[:-1], []
    for n in order:
        p.rejoin(n, wait=False)
        back.append(n)
        gone = [m for m in ALL if m not in back]
        if gone:
            still(r, "%s-player_%d_is_back" % (row, n + 1), p, back, gone)
    everybody(r, row, p, kind, mine)


def row_at_once(r, row, p, kind):
    mine = owners(p, p.host)
    for n in ALL:
        p.drop(n)
    still(r, row + "-the_host_is_alone", p, [], ALL)
    for n in ALL:
        p.rejoin(n, wait=False)
    everybody(r, row, p, kind, mine)


ROWS = {"one_by_one": row_one_by_one, "at_once": row_at_once}


def main():
    words, r = sys.argv[1:], L.Rows("test_party_all_leave")
    for kind in [k for k in TOP if k in words] or list(TOP):
        def boot(kind=kind):
            with party.Party("all_leave_" + kind, players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
                if kind == "battle":
                    p.start_battle(mission=PB.MISSION, seed=1)
                    L.pin_aliens(p)
                else:
                    p.start_campaign(kind)
                    p.slow_clock()
                for name in [n for n in ROWS if n in words] or list(ROWS):
                    r.run(kind + "-" + name, ROWS[name], r, kind + "-" + name, p, kind)
        r.run(kind, boot)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
