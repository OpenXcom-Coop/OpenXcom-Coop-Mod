"""Four players of a Shared campaign, and the third one leaves while everybody has the Sell list open. A seat in the middle is
empty then: 0, 1 and 3 are there.

  away     the others wait and read that one name. Their lists stay open under the window with every mark, also those of the
           missing player, whose name is no longer on the list. The clock and the money stand still
  save     the host saves and quits under the window. The others read that the game has ended, nothing was sold
  lobby    the host opens the save. The fourth player joins before the second one: no RESUME, and the lobby waits for the third
           player's name alone
  resumed  the third player joins, all go on: everybody has the old seat and the old soldiers, the money and the stores are
           the old ones, and the list begins empty
  sale     everybody marks something, the third player's OK sells it once
  month    the month ends with the same numbers on all machines, and all worlds are equal
  battle   the same in a mission with two soldiers of each player: everybody waits, save and quit, the return in another order.
           Every soldier stands where it stood and obeys its own player, and the turn ends when all four have pressed END TURN

Run:  python tools/coop_test/test_shared_middle_player_missing.py [globe] [battle]
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
import test_list_of_all_players as lists  # noqa: E402
import test_party_save_missing as saving  # noqa: E402
import test_resume_many_players as resuming  # noqa: E402
import test_shared_page3 as p3  # noqa: E402
import test_shared_players_month as months  # noqa: E402
import test_shared_selection as selection  # noqa: E402
from test_list_of_all_players import PISTOL, RIFLE, amounts, state, until  # noqa: E402

GAMES = 4
GONE = 2
EVERYBODY, STAY = [0, 1, 2, 3], [0, 1, 3]
SAVE = "middle_missing"


def listed(gc, _seat=None):
    """The numbers of the list and who changed each row, as this machine holds them."""
    s = selection.sel(gc, selection.SEL_KEY) or {}
    return s.get("rows") or {}, s.get("edits") or {}


def comes_in(p, n, *here):
    """This player joins the lobby of the save, in any order. Everybody who is there shows the name."""
    p.join_start(n)

    def there():
        games = [p.seat(k) for k in (0, n) + here]
        for gc in games:
            if session.top_state(gc) == "Profile":
                gc.cmd({"cmd": "profile_ok", "top": True})
        return all(p.names[n] in str(resuming.lobby(gc).get("players")) and session.top_state(gc) == "LobbyMenu" for gc in games) or None
    p.host.wait_for("%s in every lobby" % p.names[n], there, timeout=60)


def all_come_back(r, row, p):
    """The third player is away. The host saves and quits, opens the save again, and everybody joins, the third one last."""
    session.click_widget_ready(p.host, "SAVE & QUIT")
    p.host.wait_for("the list of saves", lambda: L.stack(p.host)[-1:] == ["ListSaveState"] or None, timeout=15)
    p.host.ok({"cmd": "list_save_confirm", "name": SAVE})
    r.cell(row + "save-the_host_is_out", L.wait(lambda: L.stack(p.host) == ["MainMenuState"], 30.0), L.stack(p.host))
    names = saving.saved_names(os.path.join(p.dir(0), "xcom1", SAVE + ".sav"))
    r.cell(row + "save-all_names_are_in_it", names == list(p.names), names)
    for n in STAY[1:]:
        gc = p.seat(n)
        r.cell(row + "save-seat_%d_is_told" % n, L.wait(lambda: L.window(gc).get("code") == 21, 30.0), L.window(gc) or L.stack(gc))
        gc.cmd({"cmd": "coop_dialog_back"})
        gc.wait_for("the main menu", lambda: L.stack(gc) == ["MainMenuState"] or None, timeout=20)
    p._games[GONE] = p._left.pop(GONE)

    p.open_save(SAVE + ".sav")
    comes_in(p, 3)
    comes_in(p, 1, 3)
    offered, end = False, time.monotonic() + 3      # longer than one refresh of the window
    while time.monotonic() < end:
        offered = offered or resuming.lobby(p.host)["buttonVisible"]
        time.sleep(0.1)
    texts = {n: resuming.wait_text(p.seat(n)) for n in STAY}
    r.cell(row + "lobby-no_resume_without_the_third", not offered, resuming.lobby(p.host))
    r.cell(row + "lobby-waits_for_that_name_alone", all(L.names_in(p, t) == [GONE] for t in texts.values()), texts)

    comes_in(p, GONE, 1, 3)
    p.ready()
    p.press_resume()


def play(r, p):
    p.start_campaign("shared")
    p.slow_clock()
    for gc in p.clients + [p.host]:
        for item in (RIFLE, PISTOL):
            gc.ok({"cmd": "give_items", "item": item, "count": 60, "base": lists.BASE})
    had, mine = state(p.host), saving.owners(p.host)

    lists.open_list(p)
    for n in EVERYBODY:
        p3.set_amount(p.seat(n), n + 1, item=RIFLE)
        until(p, amounts, lambda _: [n + 1, 0], EVERYBODY)
    p3.set_amount(p.seat(GONE), 2, item=PISTOL)
    r.cell("before-one_list", not until(p, amounts, lambda _: [4, 2], EVERYBODY), {n: amounts(p.seat(n)) for n in EVERYBODY})
    marks, before = listed(p.host), L.screens(p)

    p.leave(GONE)
    L.missing(r, "away", p, before, GONE)
    wrong = until(p, lists.viewers, lambda _: STAY, STAY) + until(p, listed, lambda _: marks, STAY)
    r.cell("away-the_lists_keep_every_mark", not wrong and marks[0] == {"i:" + RIFLE: 4, "i:" + PISTOL: 2}, wrong or marks)
    L.stands_still(r, "away", p, lambda: [L.clocks(p), [state(gc) for gc in p.all]])

    all_come_back(r, "", p)
    p.wait_all("everybody on the globe", lambda gc: L.stack(gc) == ["GeoscapeState"])
    for n in EVERYBODY[1:]:
        L.seat_is_kept(r, "resumed-seat_%d" % n, p, n)
    now = {n: saving.owners(p.seat(n)) for n in EVERYBODY}
    r.cell("resumed-same_soldiers", all(v == mine for v in now.values()), {"before": mine, "now": now})
    r.cell("resumed-same_money_and_stores", not until(p, state, lambda _: had, EVERYBODY), {"before": had, "now": [state(gc) for gc in p.all]})
    lists.open_list(p)
    wrong = until(p, amounts, lambda _: [0, 0], EVERYBODY) + until(p, lists.viewers, lambda _: EVERYBODY, EVERYBODY)
    r.cell("resumed-the_list_begins_empty", not wrong, wrong or "0 and 0 for all four")

    for n in EVERYBODY:
        p3.set_amount(p.seat(n), n + 1, item=RIFLE)
        until(p, amounts, lambda _: [n + 1, 0], EVERYBODY)
    p3.click(p.seat(GONE), "Sell/Sack")
    sold = [had[0] - 4, had[1]]
    wrong = until(p, lambda gc, _: state(gc)[:2], lambda _: sold, EVERYBODY)
    time.sleep(1)
    funds = [state(gc)[2] for gc in p.all]
    wrong += until(p, lambda gc, _: state(gc)[:2], lambda _: sold, EVERYBODY, 0)
    r.cell("sale-once_and_for_everybody", not wrong and len(set(funds)) == 1 and funds[0] > had[2], [wrong, had, funds])
    for n in STAY:
        p3.click(p.seat(n), "Cancel")
    p.wait_globe()

    months.near_month_end(p)
    r.cell("month-same_numbers", months.end_month(p), [months.month(gc) for gc in p.all])
    L.drain(p)
    now = {n: saving.owners(p.seat(n)) for n in EVERYBODY}
    r.cell("month-same_soldiers", all(v == mine for v in now.values()), {"before": mine, "now": now})
    L.world_equal(r, "month", p)


def places(gc):
    """{seat: {soldier: where it stands}}"""
    return {n: {uid: PB.pos(gc, uid) for uid in PB.soldiers(gc, n)} for n in EVERYBODY}


def walks(r, name, p):
    r.cell(name + "-everybody_walks", all([bool(PB.step(p, n)) for n in EVERYBODY]), L.screens(p))
    L.battle_equal(r, name, p)


def battle(r, p):
    p.start_campaign("shared")
    p.slow_clock()
    p.land({n: 2 for n in EVERYBODY}, seed=1)
    L.pin_aliens(p)
    walks(r, "battle-before", p)
    stood, before = places(p.host), L.screens(p)
    p.leave(GONE)
    L.missing(r, "battle-away", p, before, GONE)
    L.stands_still(r, "battle-away", p, lambda: [places(gc) for gc in p.all])
    all_come_back(r, "battle-", p)
    p.wait_all("everybody in the battle", lambda gc: L.stack(gc)[-1:] == ["BattlescapeState"])
    for n in EVERYBODY[1:]:
        L.seat_is_kept(r, "battle-resumed-seat_%d" % n, p, n)
    now = {n: places(p.seat(n)) for n in EVERYBODY}
    r.cell("battle-resumed-same_places", all(v == stood for v in now.values()), {"before": stood, "now": now})
    walks(r, "battle-resumed", p)
    turn = session.battle_state(p.host)["turn"]
    for n in STAY:
        PB.press_end_turn(p.seat(n))
    time.sleep(2)
    now = {n: [session.battle_state(p.seat(n))["turn"], PB.end_turn_text(p.seat(n))] for n in EVERYBODY}
    r.cell("battle-the_turn_waits_for_the_third", all(v[0] == turn for v in now.values()), now)
    PB.press_end_turn(p.seat(GONE))
    PB.next_turn(p, turn)
    now = {n: session.battle_state(p.seat(n))["turn"] for n in EVERYBODY}
    r.cell("battle-next_turn", all(v == turn + 1 for v in now.values()), now)
    L.battle_equal(r, "battle-next_turn", p)


ROWS = {"globe": play, "battle": battle}


def main():
    r = L.Rows("test_shared_middle_player_missing")
    for name in sys.argv[1:] or list(ROWS):
        def one(row=ROWS[name]):
            with party.Party("middle_missing_" + name, players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
                row(r, p)
        r.run(name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
