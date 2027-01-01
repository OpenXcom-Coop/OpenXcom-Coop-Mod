"""In a SHARED campaign with three players a wrong copy of the world is repaired for the player who has it, and for nobody
else.

One SHARED campaign. A copy is made wrong with a wrong owner for one soldier on that machine.
  two_at_once   players 2 and 3 both have a wrong copy at the same moment: both are repaired within REPAIR_S, without a
                second round of asking. Each of the two has one report file, the host has one for each of them, and the
                files that belong together carry the same number.
  others_play   player 3's repair is held on its way. The host and player 2 keep their Sell screens and their amounts.
                Player 2 orders something meanwhile: the order is not lost, it is on every machine after the repair.
  seat_stays    after its repair player 3 is still player 3: it renames a soldier of its own, and no soldier of player 2
                counts as its own.

EVIDENCE line per row, then PASS / FAIL. Exit 0 iff every row passes, else 1.
"""

import glob
import json
import os
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
from shared_players import (Rows, STAY_S, answer_reports, on_the_way, open_list, seats, soldiers, soldiers_of,  # noqa: E402
                            stack, until)

GAMES = 3

ITEM, OTHER_ITEM = "STR_RIFLE", "STR_PISTOL"
TRANSFER_ITEM = 0
REPAIR_S = 25   # below the 30 s after which a client asks again: a lost request is a red row
HELD_S = 3.0    # longer than the check's own 3 s would need for a second difference


def reports(p, seat):
    """{report number: file name} of the campaign reports in that player's folder."""
    out = {}
    for path in glob.glob(os.path.join(p.dir(seat), "desync-reports", "campaign-desync-*.zip")):
        with zipfile.ZipFile(path) as z:
            d = json.loads(z.read("desync-info.json"))["desync"]
        out[d.get("reportId")] = os.path.basename(path)
    return out


def requests(p):
    return {n: p.seat(n).ok({"cmd": "shared_resync_stats"})["requests"] for n in seats(p)}


def reset(p):
    for gc in p.all:
        gc.ok({"cmd": "shared_reset_resync_stats"})


def spoil(p, seat):
    """A wrong owner on that machine: a soldier of the host belongs to the machine's own player there."""
    sid = soldiers_of(p.host, 0)[seat]
    p.seat(seat).ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": seat})
    return sid


def right_again(p, seat, sid):
    return soldiers(p.seat(seat)).get(sid, (None,))[0] == 0


def row_two_at_once(r, p):
    wrong = seats(p)[1:]
    reset(p)
    old = {n: set(reports(p, n)) for n in seats(p)}
    sids = {n: spoil(p, n) for n in wrong}
    t0 = time.time()
    def repaired():
        # The host's check may come between the two: then one is repaired first, and the host's window about it stops the
        # next check until somebody answers.
        if stack(p.host)[-1:] == ["CoopReportState"]:
            p.host.cmd({"cmd": "click_widget", "match": "DON'T SEND"})
        return all(right_again(p, n, sids[n]) for n in wrong)
    ok = until(repaired, REPAIR_S)
    took = round(time.time() - t0, 1)
    time.sleep(STAY_S)
    asked = requests(p)
    new = {n: sorted(set(reports(p, n)) - old[n], key=str) for n in seats(p)}
    r.check("two_at_once", ok and asked == {n: 1 if n else len(wrong) for n in seats(p)}
            and all(len(new[n]) == 1 for n in wrong) and new[0] == sorted((new[n][0] for n in wrong), key=str),
            {"seconds": took, "asked (host: served)": asked, "report numbers by seat": new})
    answer_reports(p)
    p.repair_was_wanted()
    p.assert_worlds_equal("both repaired")


def row_others_play(r, p):
    wrong = seats(p)[-1]
    # The host's check goes out while the host is on the globe, so its own list opens once the repair has begun.
    others = [n for n in seats(p) if n != wrong]
    active = others[-1]
    for n in others[1:]:
        open_list(p.seat(n), "sell", "SellState", ITEM, 2 if n == active else 0)
    had = on_the_way(p.host, OTHER_ITEM)
    reset(p)
    p.host.ok({"cmd": "hold_world_stream", "on": True, "seat": wrong})
    try:
        sid = spoil(p, wrong)
        asked = until(lambda: requests(p)[wrong] == 1, REPAIR_S)
        open_list(p.host, "sell", "SellState", ITEM if active == 0 else None, 2)
        # the plain purchase order, without a screen of its own over the Sell screen
        p.seat(active).ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": 0, "payload": {
            "items": [{"type": TRANSFER_ITEM, "rule": OTHER_ITEM, "qty": 1}]}})
        time.sleep(HELD_S)
        held = {n: stack(p.seat(n)) for n in others}
    finally:
        p.host.ok({"cmd": "hold_world_stream", "on": False, "seat": wrong})
    ok = until(lambda: right_again(p, wrong, sid), REPAIR_S)
    ran = until(lambda: all(on_the_way(gc, OTHER_ITEM) == had + 1 for gc in p.all))
    after, counts = {n: stack(p.seat(n)) for n in others}, requests(p)
    amounts = {n: [row["cells"] for row in p.seat(n).ok({"cmd": "screen_rows"})["rows"] if row.get("item") == ITEM]
               for n in others}
    r.check("others_play", asked and ok and ran and all("SellState" in s for s in list(held.values()) + list(after.values()))
            and all("2" in a[0] for a in amounts.values()) and counts == {n: 1 if n in (0, wrong) else 0 for n in seats(p)},
            {"repaired": ok, "the order of the other player ran": ran, "stacks while held": held, "after": after,
             "rows": amounts, "asked (host: served)": counts, "on the way": [on_the_way(gc, OTHER_ITEM) for gc in p.all]})
    p.each({"cmd": "close_screens"}, seats=others)
    answer_reports(p)
    p.repair_was_wanted()


def row_seat_stays(r, p):
    seat = seats(p)[-1]
    gc = p.seat(seat)
    local, mine = p.seats(seat)["localSeat"], soldiers_of(gc, seat)
    gc.ok({"cmd": "soldier_rename", "soldierId": mine[0], "name": "Still Mine"})
    ok = until(lambda: all(soldiers(x)[mine[0]] == (seat, "Still Mine") for x in p.all))
    r.check("seat_stays", local == seat and ok and mine == soldiers_of(p.host, seat),
            {"its own seat": local, "own soldiers": mine, "renamed": [soldiers(x)[mine[0]] for x in p.all]})


def main():
    with party.Party("sprepair", players=GAMES) as p:
        p.start_campaign("shared")
        p.slow_clock()
        r = Rows()
        for row in (row_two_at_once, row_others_play, row_seat_stays):
            r.run(row.__name__, row, p)
        p.finish()
    return r.result()


if __name__ == "__main__":
    sys.exit(main())
