"""Three players are asked whether the battle ends although soldiers are fatally wounded, and one of them leaves before the
question is decided. The answers of the players who stay are kept, and only the player who comes back is asked again.

Every player has a wounded soldier and the last alien is dead. Player 3 leaves, the host and player 2 stay.

  not_answered  the host and player 2 have said YES. Player 3 is gone before its answer. Nothing ends while it is away. It
                comes back and has the question, the other two have not. Its YES ends the battle.
  has_answered  players 2 and 3 have said YES, the host still has the question open when player 3 is gone. The question stays
                open at the host. Player 3 comes back and is asked again, player 2 is not. Player 3 says NO: the battle goes on
                for all three.

Run:  python tools/coop_test/test_party_leave_votes.py [row ...]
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

GAMES = 3
LAST = GAMES - 1
SEED = 1
MAP, QUESTION = "BattlescapeState", "ConfirmEndMissionState"
WOUND = [0, 1, 0, 0, 0, 0]      # one in the torso
QUIET_S = 2.0


def vote(p):
    """the open question as the host has it: its state and who has answered what"""
    v = session.event_state(p.host).get("fatalVote") or {}
    return {"state": v.get("state"), "voters": sorted(v.get("voters") or []),
            "answers": {int(seat): yes for seat, yes in (v.get("answers") or {}).items()}}


def asks(r, row, p):
    """every player has a wounded soldier, the last alien falls, and everybody has the question"""
    for n in range(GAMES):
        PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": PB.soldiers(p.host, n)[0], "fatalWounds": WOUND})
    p.wait_battle_idle()
    p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "faction": 1})
    asked = L.wait(lambda: all(L.stack(gc)[-1:] == [QUESTION] for gc in p.all), 60.0)
    r.cell(row + "-everybody_is_asked", asked and vote(p)["voters"] == list(range(GAMES)), {"vote": vote(p), "screens": L.screens(p)})


def answers(r, row, p, *seats):
    for n in seats:
        session.click_widget_ready(p.seat(n), "OK")
    want = {n: True for n in seats}
    r.cell(row + "-the_answers_are_there", L.wait(lambda: vote(p)["answers"] == want, 10.0), vote(p))


def away_and_back(r, row, p, kept):
    """player 3 leaves and comes back: `kept` are the answers the host has then, and only player 3 has a new question"""
    before, had = L.screens(p), L.loaded(p)
    p.drop(LAST)
    L.missing(r, row, p, before, LAST)
    L.stands_still(r, row, p, lambda: {"vote": vote(p), "turn": session.battle_state(p.host).get("turn"),
                                       "side": session.battle_state(p.host).get("side")})
    p.rejoin(LAST, wait=False)
    L.back(r, row, p, {n: s for n, s in before.items() if n != LAST})
    asked = L.wait(lambda: L.stack(p.seat(LAST))[-1:] == [QUESTION], 30.0)
    r.cell(row + "-who_comes_back_is_asked", asked, L.screens(p))
    time.sleep(QUIET_S)
    r.cell(row + "-the_others_answers_stay", vote(p)["state"] == "Open" and vote(p)["answers"] == kept, vote(p))
    now = L.screens(p)
    r.cell(row + "-nobody_else_is_asked", all(now[n] == before[n] for n in before if n != LAST), {"before": before, "now": now})
    L.seat_is_kept(r, row, p, LAST)
    L.only_loads(r, row, p, had, LAST)


def row_not_answered(r, row, p):
    asks(r, row, p)
    answers(r, row, p, 0, 1)
    away_and_back(r, row, p, {0: True, 1: True})
    session.click_widget_ready(p.seat(LAST), "OK")

    def page():
        if session.top_state(p.host) == "NextTurnState":
            p.host.cmd({"cmd": "close_nextturn"})
        return all(PB.page_open(gc) for gc in p.all)
    r.cell(row + "-the_battle_ends", L.wait(page, 60.0, 0.2), L.screens(p))


def row_has_answered(r, row, p):
    asks(r, row, p)
    answers(r, row, p, 1, LAST)
    away_and_back(r, row, p, {1: True})
    session.click_widget_ready(p.seat(LAST), "CANCEL")
    goes_on = L.wait(lambda: all(L.stack(gc)[-1:] == [MAP] for gc in p.all), 20.0)
    r.cell(row + "-the_battle_goes_on", goes_on and vote(p)["state"] != "Open", {"vote": vote(p), "screens": L.screens(p)})
    for n in range(GAMES):
        r.cell(row + "-seat_%d_walks" % n, bool(PB.step(p, n)), PB.soldiers(p.host, n))
    L.battle_equal(r, row, p)


ROWS = {"not_answered": row_not_answered, "has_answered": row_has_answered}


def main():
    r = L.Rows("test_party_leave_votes")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        def one(row=name):
            with party.Party("leave_votes", players=GAMES, transport="tcp", options={"battleAutoEnd": True}) as p:
                p.start_battle(mission=PB.MISSION, seed=SEED)
                L.pin_aliens(p)
                ROWS[row](r, row, p)
        r.run(name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
