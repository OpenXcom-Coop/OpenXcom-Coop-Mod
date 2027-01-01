"""Separate campaign with three players: the last player's craft lands with guests aboard while the second player is in a
base.

  question     the last player's craft reaches a mission site, and only that player is asked. The second player opens its
               base and a purchase window there while the question is open.
  battle       after the YES everybody is in the battle, also the player who was in the base. Every soldier is commanded by
               its owner's game, in every game: two soldiers of each player are aboard. All battles are equal.
  page         after the battle everybody who had a soldier in it can sell the recovered items.
  base         the base of the craft holds more than it has room for. The message "storage space exceeded" and its sell
               screen open at the owner of the base only. The other players come back to the globe without a window of
               that base.
  after        every soldier is back in the base it flew from, once, and still its owner's. All worlds are equal.

With two games the owner is the second player and the host waits in its base.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_third_players_craft.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402
import test_shared_page3 as p3  # noqa: E402

GAMES = 3
RIFLE, RIFLES = "STR_RIFLE", 300        # 60 of stores, more than a first base has
STORAGE, BOX = "SellState", "ErrorMessageState"
BASE_SCREENS = (STORAGE, "ManageAlienContainmentState", "CannotReequipState", BOX)
# "coopAutoReport" 2: a report is written, but no window about it stays open over the globe
OPTIONS = {"storageLimitsEnforced": True, "coopAutoReport": 2}
SCREEN_S = 20
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def question(p, owner, inside):
    """The craft lands. While its owner reads the question, `inside` opens the purchase window of its own base."""
    sep.fly_to_site(p, owner)
    sep.wait_landing_question(p, owner)
    asked = [n for n in range(p.players) if session.has_state(p.seat(n), "ConfirmLandingState")]
    check("question: only the owner of the craft is asked", asked == [owner], {n: sep.stack(p.seat(n)) for n in range(p.players)})
    session.click_widget_ready(p.seat(inside), "BASES")
    session.click_widget_ready(p.seat(inside), "PURCHASE/RECRUIT")
    p.seat(inside).wait_for("the purchase window", lambda: sep.top(p.seat(inside)) == "PurchaseState" or None, timeout=SCREEN_S)


def battle(p, owner, crew):
    sep.land(p, owner)
    want = {sid: seat for seat, ids in crew.items() for sid in ids}
    got = {n: sep.battle_seats(p.seat(n)) for n in range(p.players)}
    check("battle: every soldier is commanded by its owner's game", all(b == want for b in got.values()), f"want {want}, got {got}")
    who = {n: session.battle_state(p.seat(n)).get("battleOwnerPlayerName") for n in range(p.players)}
    check("battle: it belongs to the owner of the craft", set(who.values()) == {p.names[owner]}, who)
    p.assert_battles_equal("turn 1")


def debriefing(p, owner, inside):
    """Every alien falls. Then everybody reads the debriefing and presses OK, the owner last."""
    where = p.bases[owner]
    for gc in p.clients + [p.host]:
        gc.ok({"cmd": "give_items", "base": where, "item": RIFLE, "count": RIFLES})
    p.host.ok({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    aliens = [u["id"] for u in session.battle_state(p.host)["units"] if u.get("faction") == 1 and not u.get("isOut")]
    p.host.ok({"cmd": "battle_action", "action": "kill_units_real", "units": aliens})

    def read(gc):
        if sep.top(gc) == "NextTurnState":
            gc.cmd({"cmd": "dismiss_popup", "keep": ["DebriefingState"]})
        return sep.top(gc) == "DebriefingState"
    p.wait_all("the debriefing", read, timeout=ending.DEBRIEF_S + 60, interval=0.2)
    p.wait_all("the world after the battle", lambda gc: ending.record(gc).get("worldAdopted"),
               seats=range(1, p.players), timeout=60)
    sell = {}
    for n in range(p.players):
        gc = p.seat(n)
        assert p3.to_page2(gc), "no page with the recovered items at seat %d: %s" % (n, sep.stack(gc))
        sell[n] = p3.deb(gc).get("sellVisible")
    check("page: everybody who had a soldier in the battle can sell recovered items", all(sell.values()), sell)

    opened = {}
    for n in [n for n in range(p.players) if n != owner] + [owner]:
        gc = p.seat(n)
        gc.ok({"cmd": "click_widget", "match": "OK"})
        gc.wait_for("the debriefing of seat %d is closed" % n, lambda gc=gc: "DebriefingState" not in sep.stack(gc) or None,
                    timeout=60)
        opened[n] = [s for s in sep.stack(gc) if s in BASE_SCREENS]
    check("base: the storage message and its screen open at the owner of the base only",
          opened == {n: [STORAGE, BOX] if n == owner else [] for n in range(p.players)}, opened)
    if opened[owner] == [STORAGE, BOX]:
        gc = p.seat(owner)
        gc.cmd({"cmd": "dismiss_popup"})
        gc.ok({"cmd": "screen_set_amount", "item": RIFLE, "amount": RIFLES})
        gc.ok({"cmd": "click_widget", "match": "Sell/Sack"})
    p.seat(inside).ok({"cmd": "close_screens"})      # its purchase window, open since before the battle
    sep.close_windows(p)


def after(p, crew, before):
    got = {n: {(b, s["id"]): s["owner"] for b in p.bases for s in sep.soldiers(p.seat(n), b)} for n in range(p.players)}
    check("after: every soldier is back in its base, once, with its owner", all(r == before for r in got.values()),
          {n: sorted(set(r.items()) ^ set(before.items())) for n, r in got.items()})
    p.assert_worlds_equal("after the battle")


def main():
    with party.Party("sep3craft", players=GAMES, options=OPTIONS) as p:
        p.start_campaign("separate")
        p.slow_clock()
        owner, inside = p.players - 1, p.players - 2
        crew = sep.seat_guests(p, owner, {n: 2 for n in range(p.players) if n != owner})
        before = {(b, s["id"]): s["owner"] for b in p.bases for s in sep.soldiers(p.host, b)}
        question(p, owner, inside)
        battle(p, owner, crew)
        debriefing(p, owner, inside)
        after(p, crew, before)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_third_players_craft")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
