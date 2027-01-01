"""Three players, and one leaves at the end of a campaign, at the question whether a campaign goes on, or while the others pick
a destination.

  picker          (shared, separate) players 1 and 2 have the window open in which they pick a craft's destination. Player 3
                  leaves and comes back: both windows are still open, and nobody has to start again.
  finale_before   (separate) one player's faction has reached its end, and the question whether the campaign goes on waits for
                  player 3, who is in a base. Its game dies. Nobody is asked before it is back, then all three are. Two YES, and the
                  campaign goes on.
  finale_open     (separate) all three have that question and player 1 has said YES when player 3's game dies. The campaign
                  does not go on without player 3: once it is back, all three are asked again. Two YES, and it goes on.
  ending_player   (shared) the campaign is lost and everybody has the last page open. Players 3 and 2 leave one after the
                  other: the page of who stays is not disturbed, nobody is waited for, the host gets to its main menu.
  ending_host     (shared) the same, and the host leaves first: players 2 and 3 keep their page, no window about it.

Run:  python tools/coop_test/test_party_leave_endings.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import test_party_votes as V  # noqa: E402

GAMES = 3
LAST = GAMES - 1
GLOBE, PICKER = "GeoscapeState", "SelectDestinationState"
LOST = 2        # as the game counts its endings
QUIET_S = 3.0
GOES_ON, YES = "continue_faction_campaign|", "CONTINUE CAMPAIGN"


def own_craft(p, n):
    """a transport of this player, as its own machine knows it"""
    base = p.bases[0] if p.kind == "shared" else p.bases[n]
    here = next(b for b in p.seat(n).ok({"cmd": "geo_state"})["bases"] if b["name"] == base)
    return next(c["id"] for c in here["crafts"] if c["type"] == "STR_SKYRANGER")


def row_picker(r, row, p):
    for n in range(LAST):
        p.seat(n).ok({"cmd": "open_select_destination", "craft_id": own_craft(p, n), "craft_type": "STR_SKYRANGER"})
    before, had = L.screens(p), L.loaded(p)
    r.cell(row + "-two_windows", all(before[n] == [GLOBE, PICKER] for n in range(LAST)), before)
    p.drop(LAST)
    L.missing(r, row, p, before, LAST)
    p.rejoin(LAST, wait=False)
    L.back(r, row, p, before)
    L.only_loads(r, row, p, had, LAST)
    for n in range(LAST):
        p.seat(n).ok({"cmd": "click_widget", "match": "CANCEL"})
    r.cell(row + "-closed", L.wait(lambda: all(s == [GLOBE] for s in L.screens(p).values()), 10.0), L.screens(p))
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def question(gc):
    v = V.vote(gc)
    return v if v and v.get("action", "").startswith(GOES_ON) else None


def questions(p):
    return {p.seat_of(gc): (lambda v: v and [v["id"], v["votes"][:GAMES]])(question(gc)) for gc in p.all}


def queue(p, in_base=()):
    for n, name in enumerate(p.names):
        p.host.ok({"cmd": "separate_profile_set", "player": name, "faction": "faction:%d" % n})
    for n in in_base:
        p.seat(n).ok({"cmd": "click_bases"})
        p.seat(n).wait_for("the base", lambda: p.seat(n).cmd({"cmd": "basescape_menu_state"}).get("base") or None, timeout=20)
    p.host.ok({"cmd": "faction_finale_queue", "owner": p.names[0]})


def everybody_says_yes(r, row, p):
    def asked():
        L.close_join_windows(p)
        closes(p)           # the question from before the player was gone is over, its window still lies there
        return all(question(gc) for gc in p.all)
    r.cell(row + "-everybody_is_asked", L.wait(asked, 60.0), {"questions": questions(p), "screens": L.screens(p)})
    fresh = questions(p)
    r.cell(row + "-nobody_has_answered_yet", all(v and v[1] == [-1] * GAMES for v in fresh.values()), fresh)
    for n in (0, 1):        # most of three
        V.answer(p.seat(n), YES)
    r.cell(row + "-the_campaign_goes_on", L.wait(lambda: closes(p) and all(s == [GLOBE] for s in L.screens(p).values()), 30.0), L.screens(p))
    L.seat_is_kept(r, row, p, LAST)
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def closes(p):
    """CLOSE in the window of a vote that is over"""
    for gc in p.all:
        v = gc.cmd({"cmd": "vote_state"})
        if "VoteMenu" in L.stack(gc)[-1:] and not v.get("active"):
            gc.cmd({"cmd": "click_widget", "match": "CLOSE"})
    return True


def reads_who_is_missing(r, row, p):
    def named():
        closes(p)
        return all(L.names_in(p, L.window(gc).get("title", "")) == [LAST] for gc in p.all)
    r.cell(row + "-everybody_reads_who_is_missing", L.wait(named, 30.0), {n: [s, L.window(p.seat(n))] for n, s in L.screens(p).items()})
    time.sleep(QUIET_S)
    r.cell(row + "-nobody_is_asked_without_it", not any(questions(p).values()) and named(), questions(p))


def row_finale_before(r, row, p):
    queue(p, in_base=(LAST,))
    time.sleep(QUIET_S)
    r.cell(row + "-waits_for_the_player_in_the_base", not any(questions(p).values()), questions(p))
    p.drop(LAST)
    reads_who_is_missing(r, row, p)
    p.rejoin(LAST, wait=False)
    everybody_says_yes(r, row, p)


def row_finale_open(r, row, p):
    # the question comes with the next world that everybody has: after the battle that ends the faction, or after a return
    queue(p)
    p.drop(LAST)
    p.rejoin(LAST, wait=False)

    def asked():
        L.close_join_windows(p)
        return all(question(gc) for gc in p.all)
    r.cell(row + "-is_open", L.wait(asked, 60.0), questions(p))
    V.answer(p.host, YES)
    L.wait(lambda: (question(p.seat(1)) or {}).get("votes", [-1])[0] == 1, 5.0)
    p.drop(LAST)
    reads_who_is_missing(r, row, p)
    p.rejoin(LAST, wait=False)
    everybody_says_yes(r, row, p)


def ending(gc):
    return gc.ok({"cmd": "ending_state"})


def lose(r, row, p):
    p.host.ok({"cmd": "set_ending", "ending": LOST})
    for gc in p.all:        # the host looks for the ending when its clock runs
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
    return r.cell(row + "-everybody_has_the_last_page", L.wait(lambda: all(ending(gc).get("statistics") for gc in p.all), 90.0, 0.3),
                  {p.seat_of(gc): [ending(gc), L.stack(gc)] for gc in p.all})


def goes(r, row, p, n, stay):
    """player n leaves the last page. The others see nothing of it."""
    p.seat(n).ok({"cmd": "statistics_ok"})
    r.cell("%s-player_%d_is_out" % (row, n + 1), L.wait(lambda: ending(p.seat(n)).get("mainMenu"), 60.0), L.stack(p.seat(n)))
    time.sleep(QUIET_S)
    seen = {m: [L.stack(p.seat(m)), p.seat(m).ok({"cmd": "coop_dialog_count", "code": -1})["count"]] for m in stay}
    r.cell("%s-player_%d_goes_and_nobody_waits" % (row, n + 1),
           all(ending(p.seat(m)).get("statistics") and seen[m][1] == 0 for m in stay), seen)


def row_ending(r, row, p, order):
    if lose(r, row, p):
        for k, n in enumerate(order):
            goes(r, row, p, n, order[k + 1:])


ROWS = {
    "picker_shared": ("shared", row_picker), "picker_separate": ("separate", row_picker),
    "finale_before": ("separate", row_finale_before), "finale_open": ("separate", row_finale_open),
    "ending_player": ("shared", lambda r, row, p: row_ending(r, row, p, [2, 1, 0])),
    "ending_host": ("shared", lambda r, row, p: row_ending(r, row, p, [0, 1, 2])),
}


def main():
    r = L.Rows("test_party_leave_endings")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        kind, do = ROWS[name]

        def one():
            with party.Party("leave_end_" + name, players=GAMES, transport="tcp") as p:
                p.start_campaign(kind)
                p.slow_clock()
                do(r, name, p)
        r.run(name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
