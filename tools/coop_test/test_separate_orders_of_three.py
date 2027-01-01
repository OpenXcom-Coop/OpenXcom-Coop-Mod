"""Separate campaign with three players: an order belongs to the player who gave it, and only that player gets the answer.

The last player (player 3) acts. The second player's game is read while it does.

  own order     player 3 buys for its own base. The goods are on their way there in every world, player 3 pays, nobody
                else does.
  no money      player 3 orders more than it can pay while the second player buys something at the same moment. The host
                refuses player 3's order. Player 3 reads that, the second player's order stands and nothing opens there.
  other's base  player 3 orders a facility at the second player's base. The host refuses it, only player 3 is told.
  read mark     player 3 marks an article of the Ufopaedia as read. The mark is player 3's on the host.
  gift          the second player gives a soldier to player 3. In every world it is player 3's soldier. Player 3 reads the
                second player's name, and nobody else gets a window.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_orders_of_three.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_party as sep  # noqa: E402
from separate_party import NET_S, REFUSED  # noqa: E402

GAMES = 3
RIFLE, MARKED = "STR_RIFLE", "STR_MEDI_KIT"
MONEY = 1000000
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def changed(before, after):
    return {name: after[name] - before[name] for name in after if after[name] != before[name]}


def own_order(p, me):
    where, before = p.bases[me], sep.wallets(p.host)
    p.seat(me).ok({"cmd": "buy", "base": where, "item": RIFLE, "count": 3})
    try:
        p.wait_all("the rifles are on their way", lambda gc: sep.under_way(gc, where, RIFLE) == 3, timeout=NET_S)
    except TimeoutError:
        pass        # the check below says what each world holds
    got = {n: sep.under_way(p.seat(n), where, RIFLE) for n in range(p.players)}
    check("own order: the goods are on their way in every world", set(got.values()) == {3},
          f"{got}, answer at seat {me}: {sep.refusals(p.seat(me))}")
    paid = {n: changed(before, sep.wallets(p.seat(n))) for n in range(p.players)}
    check("own order: only the player who ordered pays", all(set(d) == {p.names[me]} and d[p.names[me]] < 0
                                                             for d in paid.values()), paid)


def no_money(p, me, other):
    for gc in p.all:
        gc.ok({"cmd": "set_funds", "player": p.names[me], "value": 0})
    before = {n: sep.answers(p.seat(n)) for n in (me, other)}
    rifle = {"items": [{"type": 0, "rule": RIFLE, "qty": 2}]}       # 0 = an item
    # one after the other without a wait: both are on their way to the host at the same moment
    sep.order(p.seat(me), "buy", p.bases[me], rifle)
    sep.order(p.seat(other), "buy", p.bases[other], rifle)
    p.wait_all("the second order is in every world", lambda gc: sep.under_way(gc, p.bases[other], RIFLE) == 2, timeout=NET_S)
    p.seat(me).wait_for("the refusal", lambda: sep.answers(p.seat(me))[1] > before[me][1] or None, timeout=NET_S, interval=0.1)
    sep.quiet()
    now = {n: sep.answers(p.seat(n)) for n in (me, other)}
    check("no money: the refusal is at the player who ordered", now[me] == (before[me][0], before[me][1] + 1),
          f"yes and no before {before[me]}, now {now[me]}")
    if other:       # the host needs no answer over the line, and counts every refusal
        check("no money: the other player's order got a yes and no refusal", now[other] == (before[other][0] + 1, before[other][1]),
              f"yes and no before {before[other]}, now {now[other]}")
    check("no money: no window opens at the other player", sep.top(p.seat(other)) == "GeoscapeState", sep.stack(p.seat(other)))
    sep.close_windows(p)
    for gc in p.all:
        gc.ok({"cmd": "set_funds", "player": p.names[me], "value": MONEY})


def others_base(p, me, other):
    where = p.bases[other]
    before = {n: sep.refusals(p.seat(n))[0] for n in range(p.players)}
    rooms = len(sep.base(p.host, where)["facilities"])
    sep.order(p.seat(me), "fac_build", where, {"facility": "STR_GENERAL_STORES", "x": 0, "y": 3})
    p.seat(me).wait_for("the refusal", lambda: sep.refusals(p.seat(me))[0] > before[me] or None, timeout=NET_S, interval=0.1)
    sep.quiet()
    check("other's base: the player who ordered reads why", sep.refusals(p.seat(me))[1] == REFUSED, sep.refusals(p.seat(me)))
    told = {n: sep.refusals(p.seat(n)) for n in range(1, p.players) if n != me and sep.refusals(p.seat(n))[0] != before[n]}
    check("other's base: no other client is told", not told, told)
    windows = {n: sep.stack(p.seat(n)) for n in range(p.players) if n != me and sep.top(p.seat(n)) != "GeoscapeState"}
    check("other's base: no window opens at another player", not windows, windows)
    built = {n: len(sep.base(p.seat(n), where)["facilities"]) for n in range(p.players)}
    check("other's base: nothing is built", set(built.values()) == {rooms}, f"{built}, before {rooms}")
    sep.close_windows(p)


def read_mark(p, me):
    p.seat(me).ok({"cmd": "separate_ufopedia_status", "rule": MARKED, "status": 1})

    def marks():
        return p.host.ok({"cmd": "separate_ufopedia_status", "rule": MARKED})["players"]
    p.host.wait_for("a mark on the host", lambda: any(v is not None for v in marks().values()) or None, timeout=NET_S,
                    interval=0.1)
    got = {name: v for name, v in marks().items() if v is not None}
    check("read mark: it is the mark of the player who read", got == {p.names[me]: 1}, got)


def gift(p, me, giver):
    where = p.bases[giver]
    sid = min(s["id"] for s in sep.soldiers(p.host, where) if s["owner"] == giver)
    sep.order(p.seat(giver), "soldier_gift", where, {"soldierId": sid, "newOwner": me})

    def owner(gc):
        return next(s["owner"] for s in sep.soldiers(gc, where) if s["id"] == sid)
    p.wait_all("the soldier has its new owner in every world", lambda gc: owner(gc) == me, timeout=NET_S)
    p.seat(me).wait_for("the notice", lambda: sep.top(p.seat(me)) == "GiftNoticeState" or None, timeout=NET_S, interval=0.1)
    said = sep.texts(p.seat(me))
    check("gift: the notice names the player who gave", f"{p.names[giver]} gifted" in said, said)
    sep.quiet()
    others = {n: sep.stack(p.seat(n)) for n in range(p.players) if n != me and sep.top(p.seat(n)) != "GeoscapeState"}
    check("gift: nobody else gets a window", not others, others)
    sep.close_windows(p)


def main():
    with party.Party("sep3orders", players=GAMES) as p:
        p.start_campaign("separate")
        p.slow_clock()
        sep.fund_all(p, MONEY)
        me, other = p.players - 1, p.players - 2
        own_order(p, me)
        no_money(p, me, other)
        others_base(p, me, other)
        read_mark(p, me)
        gift(p, me, other)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_orders_of_three")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
