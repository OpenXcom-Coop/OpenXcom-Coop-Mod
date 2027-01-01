"""Four players, and anybody but the host leaves and comes back at random: in any number, at any moment, in any order, by the
menu or because the game dies, some of them once more while they come back.

Each round of a boot: some players open a screen (campaign) or a soldier starts to walk (battle), one to three players leave, all
of them come back, one of them may leave again on its way. Then everybody is where the game goes on, nobody reads a waiting
window, everybody has the old seat, all copies are equal, and the game runs (the clock, or a walk of every player).

The rounds come from a number (the seed), so a round that fails can be played again. A seed prints what it does.

Run:  python tools/coop_test/test_party_random_leaves.py [shared|separate|battle] [seed=N] [rounds=N]
Exit 0 = pass, 1 = fail.
"""
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

GAMES = 4
SEED, ROUNDS = 1, 4
TOP = {"shared": "GeoscapeState", "separate": "GeoscapeState", "battle": "BattlescapeState"}
SCREENS = ("purchase", "sell", None, None)
BACK_S = 90.0


def say(text):
    print("  " + text, flush=True)


def settle(p, kind):
    """closes what lies over the globe or the battle, as every player would"""
    for gc in p.all:
        top = session.top_state(gc)
        if top == "Profile":
            gc.cmd({"cmd": "profile_ok", "top": True})
        elif top == "CoopReportState":
            gc.cmd({"cmd": "click_widget", "match": "DON'T SEND"})
        elif kind != "battle" and top in ("PurchaseState", "SellState"):
            gc.cmd({"cmd": "close_screens"})
        elif kind != "battle" and top not in (TOP[kind], L.WAIT, None):
            geo.drain_popups(gc)


def busy(p, kind, dice):
    """somebody does something before the first one leaves"""
    if kind == "battle":
        n = dice.randrange(GAMES)
        uid = dice.choice(PB.soldiers(p.host, n))
        x, y, z = PB.pos(p.host, uid)
        say("player %d: soldier %d walks" % (n + 1, uid))
        p.seat(n).cmd({"cmd": "battle_intent", "kind": "walk", "actor": uid, "dest": [x + dice.choice((-2, 2)), y, z]})
        time.sleep(dice.random() * 0.3)
        return
    for n in range(GAMES):
        screen = dice.choice(SCREENS)
        if screen:
            say("player %d opens %s" % (n + 1, screen))
            p.seat(n).cmd({"cmd": "open_screen", "screen": screen, "base": p.bases[0 if kind == "shared" else n]})


def all_home(p):
    """Every soldier back to the tile of the first round, where it has a tile to step to. One whose tile is taken waits for the
    soldier on it, and when they wait for each other, one of them goes out of the way first."""
    away = {uid: home for uid, home in p.homes.items() if PB.pos(p.host, uid) != home}
    while away:
        taken = {(u["x"], u["y"], u["z"]) for u in PB.units(p.host).values() if not u.get("isOut")}
        free = [uid for uid, home in away.items() if home not in taken]
        if free:
            PB.send_back(p, free[0], away.pop(free[0]))
        else:
            PB.stage(p, next(iter(away)), next(iter(PB.LANES)))


def goes(p, n, dice, menu=True):
    if menu and dice.random() < 0.4:
        say("player %d leaves by the menu" % (n + 1))
        p.leave(n)
    else:
        say("player %d's game dies" % (n + 1))
        p.drop(n)


def round_(r, row, p, kind, dice):
    busy(p, kind, dice)
    away = dice.sample(range(1, GAMES), dice.randint(1, GAMES - 1))
    for n in away:
        goes(p, n, dice)
        time.sleep(dice.random() * 0.4)
    again = dice.choice(away) if dice.random() < 0.5 else None
    dice.shuffle(away)
    while away:
        n = away.pop(0)
        say("player %d comes back" % (n + 1))
        p.rejoin(n, wait=False)
        time.sleep(dice.random() * 0.8)
        if n == again:
            goes(p, n, dice, menu=False)
            away.insert(dice.randint(0, len(away)), n)
            again = None

    def on():
        settle(p, kind)
        return all(L.stack(gc) and L.stack(gc)[-1] == TOP[kind] and L.WAIT not in L.stack(gc) for gc in p.all)
    there = L.wait(on, BACK_S, 0.1)
    r.cell(row + "-everybody_is_back", there, {n: [s, L.window(p.seat(n))] for n, s in L.screens(p).items()})
    if not there:
        raise AssertionError("the players are not back: %s" % p.describe())
    seats = {n: p.seat(n).cmd({"cmd": "get_coop"}).get("localSeat") for n in range(GAMES)}
    r.cell(row + "-old_seats", all(seat == n for n, seat in seats.items()), seats)
    if kind == "battle":
        L.battle_equal(r, row, p)
        chosen = {n: PB.battle_state(p.seat(n)).get("selectedId") for n in range(GAMES)}
        r.cell(row + "-everybody_has_an_own_soldier_selected", all(uid in PB.soldiers(p.host, n) for n, uid in chosen.items()), chosen)
        r.cell(row + "-everybody_walks", all([bool(PB.step(p, n)) for n in range(GAMES)]), L.screens(p))
        all_home(p)
    else:
        L.world_equal(r, row, p)
        L.clock_runs(r, row, p)
        L.drain(p)


def main():
    words = [w for w in sys.argv[1:] if "=" not in w]
    numbers = dict(w.split("=") for w in sys.argv[1:] if "=" in w)
    seed, rounds = int(numbers.get("seed", SEED)), int(numbers.get("rounds", ROUNDS))
    r = L.Rows("test_party_random_leaves")
    for kind in [k for k in TOP if k in words] or list(TOP):
        def boot(kind=kind):
            dice = random.Random("%s %d" % (kind, seed))
            with party.Party("random_" + kind, players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
                if kind == "battle":
                    p.start_battle(mission=PB.MISSION, seed=1)
                    L.pin_aliens(p)
                    p.homes = {uid: PB.pos(p.host, uid) for n in range(GAMES) for uid in PB.soldiers(p.host, n)}
                else:
                    p.start_campaign(kind)
                    p.slow_clock()
                for k in range(rounds):
                    row = "%s-seed_%d-round_%d" % (kind, seed, k + 1)
                    print("----- " + row, flush=True)
                    round_(r, row, p, kind, dice)
        r.run("%s-seed_%d" % (kind, seed), boot)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
