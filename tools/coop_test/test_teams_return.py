"""Players who leave a game with teams and come back: each one is on its old side, with its own units and its own sight.

Three players, AXA: the host and seat 2 play the aliens, seat 1 is the only X-COM player.

Rows in a custom battle and on the globe of a campaign:
  side_gone   the only player of X-COM drops out. Nothing goes on without a side. Then it is back.
  crossed     seats 1 and 2 leave, and seat 2 comes back first. Nobody gets the place or the side of the other.
Row in the campaign only:
  window      a base defence waits for everybody's OK, and the second alien player drops out before its OK. It is back, has
              the window, and the battle starts after its OK, not before.

After every return: the same list of sides on every machine and equal copies of the game. In the battle every unit has its
old side and player and nobody sees more than its side. In the campaign every alien player is shown $1,000, the host refuses
its orders and takes those of the X-COM player.

Run:  python tools/coop_test/test_teams_return.py [battle campaign]
Exit 0 = every row passes, 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
import team_battle as TB  # noqa: E402
import team_campaign as TC  # noqa: E402

GAMES = 3
SPLIT = "AXA"
XCOM, SECOND_ALIEN = 1, 2
MAP = ("GeoscapeState", "BattlescapeState")


def gone(p, *seats, how="drop"):
    for n in seats:
        getattr(p, how)(n)
    for n in seats:     # the name is free again when the host has noticed it, over UDP after 15 silent seconds
        p.host.wait_for(f"the host misses seat {n}", lambda: not p.seats()["seats"][n]["connected"] or None, timeout=40)


def side_gone(p):
    gone(p, XCOM)
    p.rejoin(XCOM)


def crossed(p):
    gone(p, XCOM, SECOND_ALIEN, how="leave")
    p.rejoin(SECOND_ALIEN, wait=False)
    p.rejoin(XCOM)
    p.wait_all("everybody is back", lambda gc: session.top_state(gc) in MAP, timeout=90)


def window_on_top(gc):
    """The base defence window, once the windows of the return are closed."""
    if session.has_state(gc, "Profile"):
        gc.cmd({"cmd": "profile_ok", "top": True})
    elif session.has_state(gc, "CoopState"):
        info = gc.cmd({"cmd": "coop_dialog_info"})
        if info.get("code") in (party.WAIT_START, party.WAIT_RESUME) and info.get("backVisible") is True:
            gc.cmd({"cmd": "coop_dialog_back"})
    return session.top_state(gc) == "BaseDefenseState"


def battle(step):
    with party.Party("teamreturn_battle", players=3) as p:
        TB.start(p, SPLIT)

        def returns(how):
            before = {i: (u["faction"], u["coop"]) for i, u in TB.units(p.host).items()}
            p.wait_all("no window open", lambda gc: (TB.close_turn_window(gc), session.top_state(gc) in MAP)[1], timeout=20)
            turn = TB.side_turn(p.host)
            how(p)
            TB.want(TB.side_turn(p.host) == turn, "the battle went on without a player")
            TB.check_sides(p, SPLIT)
            TB.check_sight(p, SPLIT)
            for n in range(3):
                now = {i: (u["faction"], u["coop"]) for i, u in TB.units(p.seat(n)).items()}
                TB.want(now == before, f"units at seat {n} {now}, before {before}")
            p.assert_battles_equal(how.__name__, full=True)
        step("battle-side_gone", lambda: returns(side_gone))
        step("battle-crossed", lambda: returns(crossed))


def campaign(step):
    with party.Party("teamreturn_campaign", players=3) as p:
        TC.bring_up(p, SPLIT)

        def returns(how):
            how(p)
            p.wait_globe()
            TC.check_start(p, SPLIT)
            for n in TB.seats_of(SPLIT, "A"):
                shown = p.seat(n).cmd({"cmd": "pvp_funds_shown"}).get("fundsShown")
                TB.want(shown == TC.SHOWN_FUNDS, f"seat {n} is shown {shown}")

        def window():
            def drop_out():
                gone(p, SECOND_ALIEN)
                p.rejoin(SECOND_ALIEN, wait=False)
                p.wait_all("the window on top again", window_on_top, timeout=60)
            TC.check_defence(p, SPLIT, before_choice=drop_out)
        step("campaign-side_gone", lambda: returns(side_gone))
        step("campaign-crossed", lambda: returns(crossed))
        step("campaign-orders", lambda: TC.check_orders(p, SPLIT))
        step("campaign-window", window)


def main():
    bad = []

    def step(name, run):
        try:
            run()
            print(f"PASS {name}", flush=True)
        except Exception as e:
            bad.append(name)
            print(f"FAIL {name}: {type(e).__name__}: {str(e)[:900]}", flush=True)

    for part in (battle, campaign):
        if part.__name__ in (sys.argv[1:] or ("battle", "campaign")):
            part(step)
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
