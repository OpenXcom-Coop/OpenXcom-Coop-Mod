"""Three players on the globe: one leaves and comes back. The other two read the name, the clock stands, everything they had
open stays open, and the game goes on by itself when the player is back.

One SHARED and one SEPARATE campaign over TCP, the same rows in both, and the first two rows over UDP, where a dead game is
noticed after a silence. The player who leaves is always player 3, player 2 stays.

  drop          player 3's game is gone. Everybody reads the name, the host may save and quit or abandon, player 2 may
                disconnect, nobody can go on without player 3 or throw a player out. Only player 3 loads the world again,
                and it is in its old seat, with its own soldiers.
  leave         the same when player 3 leaves by the menu and comes back with the same game.
  buying        player 2 has the Purchase screen open and has typed an amount: both are still there afterwards.
  reading       player 2 reads a message of the game: it is still open afterwards.
  month_end     the monthly report is open on every screen. The two who stay keep theirs, player 3 has the month's numbers.

Run:  python tools/coop_test/test_party_leave_globe.py [shared|separate|udp] [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import test_shared_selection as SEL  # noqa: E402

GAMES = 3
MONTH = ("monthsPassed", "score", "countryFunding")


def owners(gc):
    return {s["id"]: s.get("owner") for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def away_and_back(r, row, p, go):
    """player 3 goes by `go`, everybody waits, player 3 comes back"""
    last = p.players - 1
    before, had, mine = L.screens(p), L.loaded(p), owners(p.host)
    go(last)
    L.missing(r, row, p, before, last)
    L.stands_still(r, row, p, lambda: L.clocks(p))
    p.rejoin(last, wait=False)
    L.back(r, row, p, {n: s for n, s in before.items() if n != last})
    L.seat_is_kept(r, row, p, last)
    L.only_loads(r, row, p, had, last)
    r.cell(row + "-same_soldiers", all(owners(gc) == mine for gc in p.all), {p.seat_of(gc): owners(gc) for gc in p.all})


def ends(r, row, p):
    L.drain(p)
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def row_drop(r, row, p):
    away_and_back(r, row, p, p.drop)


def row_leave(r, row, p):
    away_and_back(r, row, p, p.leave)


def typed(gc):
    """The amount of pistols that the player wants to buy, the last column of the list."""
    row = next((x for x in gc.cmd({"cmd": "screen_rows"}).get("rows") or [] if x.get("item") == "STR_PISTOL"), None)
    return row and str(row.get("amount", row["cells"][-1]))


def row_buying(r, row, p):
    two = p.seat(1)
    two.ok({"cmd": "open_screen", "screen": "purchase", "base": p.bases[0 if p.kind == "shared" else 1]})
    r.cell(row + "-is_open", L.wait(lambda: L.stack(two)[-1:] == ["PurchaseState"], 10.0), L.stack(two))
    SEL.set_amount(two, 3, item="STR_PISTOL")
    away_and_back(r, row, p, p.drop)
    if p.has_seat(1) and L.stack(p.seat(1))[-1:] == ["PurchaseState"]:
        r.cell(row + "-the_amount_stays", typed(p.seat(1)) == "3", {"amount": typed(p.seat(1))})
        p.seat(1).cmd({"cmd": "close_screens"})


def row_reading(r, row, p):
    p.seat(1).ok({"cmd": "show_notice", "message": "A message of the game"})
    away_and_back(r, row, p, p.drop)


def row_month_end(r, row, p):
    r.cell(row + "-everybody_reads_it", L.month_end(p), L.screens(p))
    away_and_back(r, row, p, p.drop)
    seen = {p.seat_of(gc): [gc.ok({"cmd": "month_report"}).get(k) for k in MONTH] for gc in p.all}
    r.cell(row + "-one_month", all(v == seen[0] for v in seen.values()), seen)


ROWS = {"drop": row_drop, "leave": row_leave, "buying": row_buying, "reading": row_reading, "month_end": row_month_end}
KINDS = {"shared": ("shared", "tcp", ROWS), "separate": ("separate", "tcp", ROWS), "udp": ("separate", "udp", ("drop", "leave"))}


def main():
    words = sys.argv[1:]
    kinds = [k for k in KINDS if k in words] or list(KINDS)
    rows = [n for n in ROWS if n in words] or list(ROWS)
    r = L.Rows("test_party_leave_globe")
    for kind in kinds:
        campaign, line, only = KINDS[kind]
        with party.Party("leave_globe_" + kind, players=GAMES, transport=line) as p:
            p.start_campaign(campaign)
            p.slow_clock()
            for name in [n for n in rows if n in only]:
                def one(row=kind + ":" + name, do=ROWS[name]):
                    do(r, row, p)
                    ends(r, row, p)
                r.run(kind + ":" + name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
