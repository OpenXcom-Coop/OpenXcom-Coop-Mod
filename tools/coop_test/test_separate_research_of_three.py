"""Separate campaign with three players: research belongs to the player whose base did it, or to everybody.

  private   (Shared Research off) player 3 finishes a project. In every world only player 3's list has the topic, and only
            player 3's game shows the report. Player 3's screens offer what it opens, the others' do not.
  shared    (Shared Research on) the second player finishes a project. Every player's screens have the topic, in every
            world.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_research_of_three.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import separate_party as sep  # noqa: E402

GAMES = 3
PRIVATE, SHARED = "STR_MEDI_KIT", "STR_MOTION_SCANNER"
REPORTS = ("ResearchCompleteState", "NewPossibleResearchState", "NewPossibleManufactureState", "NewPossiblePurchaseState")
DONE_S = 90
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def lists(gc):
    """{player: the topics on that player's own list}."""
    return {q["name"]: set(q.get("completedResearch", [])) for q in gc.ok({"cmd": "separate_profile_state"})["players"]}


def knows(p, topic):
    """{seat: that player's screens have the topic}."""
    return {n: p.seat(n).ok({"cmd": "research_gates", "topic": topic})["researched"] for n in range(p.players)}


def finish(p, seat, topic):
    """The player starts the project and it is finished in the next days. Returns the reports each game showed."""
    where = p.bases[seat]
    p.seat(seat).ok({"cmd": "research_start", "base": where, "topic": topic, "scientists": 5})
    p.wait_all("the project runs", lambda gc: any(r["name"] == topic and r["assigned"] == 5
                                                  for r in sep.base(gc, where)["research"]), timeout=sep.NET_S)
    for gc in p.clients + [p.host]:
        gc.ok({"cmd": "set_research_cost", "topic": topic, "cost": 1, "base": where})
    seen = {n: [] for n in range(p.players)}
    end = time.monotonic() + DONE_S
    while any(r["name"] == topic for r in sep.base(p.host, where)["research"]) or any(
            sep.top(gc) != "GeoscapeState" for gc in p.all):
        if time.monotonic() > end:
            raise TimeoutError("the project %s was not finished: %s" % (topic, p.describe()))
        for n, gc in enumerate(p.all):
            top = sep.top(gc)
            if top in REPORTS and (not seen[n] or seen[n][-1] != top):
                seen[n].append(top)
            if top == "GeoscapeState":
                gc.cmd({"cmd": "geo_set_speed", "idx": 4})
            else:
                geo.drain_popups(gc, limit=1)
        time.sleep(0.1)
    p.slow_clock()
    p.wait_globe()
    return seen


def private():
    with party.Party("sep3private", players=GAMES, seat_options={0: {"EnableResearchSync": False}}) as p:
        p.start_campaign("separate")
        p.slow_clock()
        me = p.players - 1
        shown = finish(p, me, PRIVATE)
        got = {n: [name for name, topics in lists(p.seat(n)).items() if PRIVATE in topics] for n in range(p.players)}
        check("private: the topic is on the list of the player whose base did it", all(
            g == [p.names[me]] for g in got.values()), got)
        has = knows(p, PRIVATE)
        check("private: only that player's screens have it", has == {n: n == me for n in range(p.players)}, has)
        check("private: only that player's game shows the report", all(bool(r) == (n == me) for n, r in shown.items()), shown)
        p.finish()


def shared():
    with party.Party("sep3shared", players=GAMES, seat_options={0: {"EnableResearchSync": True}}) as p:
        p.start_campaign("separate")
        p.slow_clock()
        finish(p, p.players - 2, SHARED)
        has = knows(p, SHARED)
        check("shared: every player's screens have the topic", all(has.values()), has)
        p.finish()


def main():
    private()
    shared()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_research_of_three")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
