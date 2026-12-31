"""Three players in a custom battle: one leaves and comes back in every part of a round. The other two read the name, what
they had open stays open, and the END TURN of the player who stays is not lost.

The player who leaves is always player 3, player 2 stays. Everybody at the same time (parallel turns).

  own_turn     nothing runs. Player 3 comes back to its own soldiers in its old seat, and only its game loads the battle.
  inventory    player 2 has a soldier's inventory open: it is still open afterwards.
  gift_menu    player 2 has the window open that gives a soldier away: it is still open, and the gift works.
  end_turn     players 2 and 3 have pressed END TURN. While player 3 is away and after its return player 2's press stands
               and player 3 presses again. With the host's press the turn ends.
  aliens_turn  player 3 is gone in the moment the aliens move. The aliens end their turn after its return.

Run:  python tools/coop_test/test_party_leave_battle.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

GAMES = 3
SEED = 1
MAP = "BattlescapeState"
PLAYER = 0


def units(gc):
    return session.units_by_id(session.battle_state(gc))


def soldiers(gc, seat):
    return sorted(i for i, u in units(gc).items() if u.get("faction") == PLAYER and not u.get("isOut") and u.get("coop") == seat)


def pressed(gc):
    """the seats whose END TURN the host's count has, as this machine shows it"""
    return sorted((session.event_state(gc).get("coopEndTurnTally") or {}).get("ready") or [])


def press(gc):
    gc.ok({"cmd": "battle_action", "action": "end_turn_button"})


def next_turn(p, turn):
    def there():
        L.close_join_windows(p)
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(L.stack(gc)[-1:] == [MAP] and (lambda s: (s.get("side"), s.get("turn")))(session.battle_state(gc)) == (PLAYER, turn + 1)
                   for gc in p.all)
    return L.wait(there, 120.0, 0.2)


def comes_back(r, row, p, before, had):
    last = p.players - 1
    mine = {n: soldiers(p.host, n) for n in range(p.players)}
    p.rejoin(last, wait=False)
    L.back(r, row, p, {n: s for n, s in before.items() if n != last})
    L.wait(lambda: L.stack(p.seat(last))[-1:] == [MAP], 20.0)
    L.seat_is_kept(r, row, p, last)
    L.only_loads(r, row, p, had, last)
    seen = {p.seat_of(gc): {n: soldiers(gc, n) for n in range(p.players)} for gc in p.all}
    r.cell(row + "-same_soldiers", all(v == mine for v in seen.values()), seen)


def away_and_back(r, row, p):
    last = p.players - 1
    before, had = L.screens(p), L.loaded(p)
    p.drop(last)
    L.missing(r, row, p, before, last)
    comes_back(r, row, p, before, had)


def row_own_turn(r, row, p):
    away_and_back(r, row, p)


def row_inventory(r, row, p):
    two = p.seat(1)
    two.ok({"cmd": "battle_open_inventory", "unit": soldiers(two, 1)[0]})
    r.cell(row + "-is_open", L.wait(lambda: L.stack(two)[-1:] == ["InventoryState"], 10.0), L.stack(two))
    away_and_back(r, row, p)
    p.seat(1).cmd({"cmd": "battle_close_inventory"})


def row_gift_menu(r, row, p):
    two = p.seat(1)
    uid = soldiers(two, 1)[0]
    two.ok({"cmd": "battle_gift_select", "unit_id": uid})
    two.ok({"cmd": "open_battle_gift_dialog"})
    r.cell(row + "-is_open", L.wait(lambda: L.stack(two)[-1:] == ["GiftSoldierMenu"], 10.0), L.stack(two))
    away_and_back(r, row, p)
    two = p.seat(1)
    if L.stack(two)[-1:] == ["GiftSoldierMenu"]:
        two.cmd({"cmd": "click_widget", "match": p.names[0]})
    owner = lambda: [units(gc)[uid].get("coop") for gc in p.all]  # noqa: E731
    r.cell(row + "-the_gift_works", L.wait(lambda: set(owner()) == {0}, 10.0), owner())
    for gc in p.all:
        if L.stack(gc)[-1:] == ["GiftNoticeState"]:
            gc.cmd({"cmd": "dismiss_notice"})
        elif L.stack(gc)[-1:] == ["GiftSoldierMenu"]:
            gc.cmd({"cmd": "pop_state"})


def row_end_turn(r, row, p):
    last, turn = p.players - 1, session.battle_state(p.host).get("turn")
    stay = [n for n in range(1, last)]
    for n in stay + [last]:
        press(p.seat(n))
    r.cell(row + "-pressed", L.wait(lambda: pressed(p.host) == stay + [last], 10.0), pressed(p.host))
    away_and_back(r, row, p)
    kept = L.wait(lambda: all(pressed(gc) == stay for gc in p.all), 10.0)
    r.cell(row + "-the_others_presses_stay", kept, {p.seat_of(gc): pressed(gc) for gc in p.all})
    for n in (last, 0):
        press(p.seat(n))
    r.cell(row + "-the_turn_ends", next_turn(p, turn), L.screens(p))


def row_aliens_turn(r, row, p):
    last, turn = p.players - 1, session.battle_state(p.host).get("turn")
    had = L.loaded(p)
    for gc in p.all:
        press(gc)
    aliens = L.wait(lambda: session.battle_state(p.host).get("side") != PLAYER, 20.0, 0.02)
    p.drop(last)
    shown = L.wait(lambda: all(L.names_in(p, L.window(gc).get("title", "")) == [last] for gc in p.all), 60.0)
    side = session.battle_state(p.host).get("side")
    r.cell(row + "-waits", aliens and shown, {"the aliens moved": aliens, "side": side, "windows": {p.seat_of(gc): L.window(gc) for gc in p.all}})
    p.rejoin(last, wait=False)
    r.cell(row + "-the_next_turn_begins", next_turn(p, turn), {p.seat_of(gc): session.battle_state(gc).get("turn") for gc in p.all})
    L.only_loads(r, row, p, had, last)


ROWS = {"own_turn": row_own_turn, "inventory": row_inventory, "gift_menu": row_gift_menu, "end_turn": row_end_turn,
        "aliens_turn": row_aliens_turn}


def main():
    r = L.Rows("test_party_leave_battle")
    with party.Party("leave_battle", players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
        p.start_battle(seed=SEED)
        L.pin_aliens(p)
        for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
            def one(row=name):
                ROWS[row](r, row, p)
                L.battle_equal(r, row, p)
            r.run(name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
