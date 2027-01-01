"""Giving up a battle with three players: every player who still has a living soldier is asked, and all of them must agree.

  asked      the last player presses ABORT: every player reads the same question with the same names
  no_answer  all the others but the host say YES: the battle goes on, the question stays open on every machine
  one_no     the host says NO: the question closes everywhere, the battle goes on, and nobody has to wait to ask again
  watcher    the last player's soldiers have fallen: the host asks, and that player gets no question
  all_yes    everybody who was asked says YES: every player gets the page after the battle, the watcher too

Run:  python tools/coop_test/test_party_abort_vote.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402

GAMES = 3
HOLD_S = 2.0            # this long an open question must stay open
YES, NO, OPEN = 1, 0, -1


def vote(gc):
    return gc.cmd({"cmd": "vote_state"})


def asked(gc):
    v = vote(gc)
    return bool(v.get("active") and v.get("menuOpen") and v.get("action") == "abandon_mission")


def ask(p, seat, voters):
    """That player presses ABORT and OK. Returns when all voters have the question."""
    gc = p.seat(seat)
    gc.ok({"cmd": "battle_ui_press", "control": "abort"} if seat else {"cmd": "battle_action", "action": "abort"})
    gc.wait_for("the window ABORT MISSION", lambda: session.top_state(gc) == "AbortMissionState" or None, timeout=20)
    gc.ok({"cmd": "dismiss_popup"})
    p.wait_all("the question", asked, seats=voters, timeout=20)


def say(p, seat, yes):
    gc = p.seat(seat)
    r = gc.cmd({"cmd": "vote_cast", "id": vote(gc).get("id"), "yes": yes})
    assert r.get("accepted"), "seat %d says %s: %s" % (seat, "YES" if yes else "NO", r)


def answers(p, want):
    """{seat: answer} as every voter's machine shows it."""
    p.wait_all("the answers %s" % want, lambda gc: {s: a for s, a in enumerate(vote(gc).get("votes") or []) if s in want} == want,
               seats=sorted(want), timeout=10)


def closed(gc):
    if vote(gc).get("menuOpen"):
        gc.cmd({"cmd": "vote_close"})
        return False
    return not vote(gc).get("active") and session.top_state(gc) == "BattlescapeState"


def first_question(p, c):
    seats = PB.seats_of(p)
    last = seats[-1]
    ask(p, last, seats)
    for s in seats:
        v = vote(p.seat(s))
        c.want("seat %d reads the names" % s, v.get("menuPlayerNames"), [p.names[n] for n in seats])
        c.want("seat %d: players asked, YES needed" % s, [v.get("totalPlayers"), v.get("requiredYes")], [len(seats)] * 2)
    for s in seats[1:-1]:
        say(p, s, True)
    want = {s: YES if s else OPEN for s in seats}
    answers(p, want)
    time.sleep(HOLD_S)
    c.want("without the host's answer the question is still open", {s: asked(p.seat(s)) for s in seats}, {s: True for s in seats})
    say(p, 0, False)
    p.wait_all("the question is closed", closed, timeout=20)
    p.assert_battles_equal("after the NO")
    PB.walk(p, last, PB.soldiers(p.host, last)[0], last)


def watcher(p, c):
    seats = PB.seats_of(p)
    last = seats[-1]
    for uid in PB.soldiers(p.host, last):
        p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "unit": uid})
        PB.settled(p)
    c.want("soldiers of the last player", len(PB.soldiers(p.host, last)), 0)
    voters = seats[:-1]
    if len(voters) == 1:
        p.host.ok({"cmd": "battle_action", "action": "abort"})      # nobody else to ask
        p.host.wait_for("the window ABORT MISSION", lambda: session.top_state(p.host) == "AbortMissionState" or None, timeout=20)
        p.host.ok({"cmd": "dismiss_popup"})
        return
    ask(p, 0, voters)
    time.sleep(1)
    c.want("who is asked", [s for s in seats if asked(p.seat(s))], voters)
    c.want("the names", vote(p.host).get("menuPlayerNames"), [p.names[s] for s in voters])
    for s in voters[1:]:
        say(p, s, True)


def main():
    c = PB.Checks("test_party_abort_vote")
    with party.Party("pabort", players=GAMES, options={"battleAutoEnd": False}) as p:
        PB.begin(p, seats={s: 2 for s in range(1, len(p.all))})
        c.step("first question", first_question, p, c)
        c.step("a player without soldiers", watcher, p, c)
        c.step("the page after the battle", p.wait_all, "the page after the battle", PB.page_open)
        c.step("no desync", p.assert_no_desync, "the end")
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
