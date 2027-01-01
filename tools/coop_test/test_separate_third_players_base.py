"""Separate campaign with three players: the last player's base is visited, attacked, lost and built again.

  visit    the second player opens the last player's base on the globe. The screen names its owner, shows the owner's money
           and has no BUILD NEW BASE.
  defence  an alien ship lands at that base, where two soldiers of the second player live too. Everybody is in the battle,
           also the host, who has nobody there. Every soldier is commanded by its owner's game, in every game.
  gift     in the battle the last player opens the gift window for a soldier. It has one button for each other player. The
           second player gets the soldier, in every game, and only that player reads a notice, with the giver's name.
  won      after the battle the base stands, and the soldier is still the second player's. All worlds are equal.
  lost     a battleship with missiles (the test's rules give it some) destroys the base. Everybody reads which base fell, the campaign goes on, and nobody's money
           changes.
  new      the owner has no base now. BASES shows another player's base with BUILD NEW BASE, and the owner builds one with
           real clicks. Only the owner pays, and every world lists the base with its owner.

With two games the last player is the second one, and the host has the two soldiers and the gift.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_third_players_base.py
"""
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import geo  # noqa: E402
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402
import test_separate_campaign_base_loss as loss  # noqa: E402
import test_separate_new_base_after_loss as newbase  # noqa: E402
from test_battle_gift import GIVE_KEY, buttons_shown, notices, widgets  # noqa: E402
from test_seat_pacing import tab_select  # noqa: E402

GAMES = 3
# with two games the first bases are almost in one place, and a ship lands at the first base it meets
party.PLACES = ((0.55, -0.45),) + party.PLACES[1:]
NEW = "lastnew"
LOST = "Alien missiles have destroyed our base "
OPTIONS = {"coopAutoReport": 2}     # a report is written, but no window about it stays open over the globe
STEP_S = 30
LOSS_S = 120
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def visit(p, owner, guest):
    for n in range(p.players):
        for gc in p.all:
            gc.ok({"cmd": "set_funds", "player": p.names[n], "value": 3000000 + n * 1000000})
    p.wait_all("the same money in every world", lambda gc: sep.wallets(gc) == sep.wallets(p.host), timeout=STEP_S)
    gc = p.seat(guest)
    gc.ok({"cmd": "globe_click_base", "base": p.bases[owner]})
    gc.wait_for("the other player's base", lambda: sep.top(gc) == "BasescapeState" or None, timeout=STEP_S)
    look = newbase.base_screen(gc)
    check("visit: the base screen names its owner", (look["base"], look["owner"]) == (p.bases[owner], f"Owner: {p.names[owner]}"), look)
    check("visit: it shows the owner's money", look["money"] == sep.wallets(gc)[p.names[owner]], look["funds"])
    check("visit: no BUILD NEW BASE for a player with a base", "newBase" not in look["buttons"], look["buttons"])
    gc.ok({"cmd": "close_screens"})
    p.wait_globe()


def attack(p, owner, kind):
    p.host.ok({"cmd": "spawn_base_assault", "base": p.bases[owner], "type": kind, "mission": "STR_ALIEN_RESEARCH"})


def defence(p, owner, guest):
    crew = sep.seat_guests(p, owner, {guest: 2})
    want = {s["id"]: s["owner"] for s in sep.soldiers(p.host, p.bases[owner])}
    assert set(crew[guest]) <= set(want), ("setup: the guests are in the base", crew, want)
    attack(p, owner, "STR_TERROR_SHIP")
    for gc in p.all:
        gc.ok({"cmd": "geo_set_speed", "idx": 1})
    p.enter_battle()
    kinds = {n: session.battle_state(p.seat(n)).get("missionType") for n in range(p.players)}
    check("defence: everybody is in the battle", set(kinds.values()) == {"STR_BASE_DEFENSE"}, kinds)
    got = {n: sep.battle_seats(p.seat(n)) for n in range(p.players)}
    check("defence: every soldier is commanded by its owner's game", all(b == want for b in got.values()), f"want {want}, got {got}")
    p.assert_battles_equal("turn 1")


def gift(p, owner, guest):
    """Returns the number of the soldier who was given away."""
    gc = p.seat(owner)
    sid = next(i for i, seat in sorted(sep.battle_seats(p.host).items()) if seat == owner)
    assert tab_select(gc, sid, 40), ("setup: the owner selects a soldier", sid, session.battle_state(gc).get("selectedId"))
    gc.ok({"cmd": "inject_input", "kind": "key", "key": GIVE_KEY})
    gc.wait_for("the gift window", lambda: sep.top(gc) == "GiftSoldierMenu" and buttons_shown(gc) or None, timeout=STEP_S)
    buttons = [w["text"] for w in widgets(gc)[1] if "TextButton" in (w.get("type") or "")]
    check("gift: one button for each other player", buttons == [n for i, n in enumerate(p.names) if i != owner] + ["Cancel"], buttons)
    before = {n: len(notices(p.seat(n))) for n in range(p.players)}
    gc.ok({"cmd": "click_widget", "match": p.names[guest]})
    try:
        p.wait_all("the soldier has the new player", lambda m: sep.battle_seats(m)[sid] == guest, timeout=STEP_S)
    except TimeoutError:
        pass
    got = {n: sep.battle_seats(p.seat(n))[sid] for n in range(p.players)}
    check("gift: the soldier is the other player's, in every game", set(got.values()) == {guest}, got)
    sep.quiet()
    new = {n: notices(p.seat(n))[before[n]:] for n in range(p.players)}
    check("gift: only the player who got the soldier reads a notice, with the giver's name", all(
        len(m) == (n == guest) for n, m in new.items()) and new[guest] and new[guest][0].startswith(p.names[owner] + " gave "), new)
    while sep.top(p.seat(guest)) == "GiftNoticeState":
        p.seat(guest).cmd({"cmd": "dismiss_notice"})
        time.sleep(0.2)
    p.assert_battles_equal("after the gift")
    return sid


def win(p):
    """The last alien falls, everybody closes the page after the battle and is on the globe."""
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
    for gc in p.all:
        ending.press_ok(gc)
    sep.close_windows(p)
    p.slow_clock()


def won(p, owner, guest, given):
    win(p)
    at = {n: {s["id"]: s["owner"] for s in sep.soldiers(p.seat(n), p.bases[owner])}.get(given) for n in range(p.players)}
    check("won: the base stands, and the soldier is still the other player's", set(at.values()) == {guest}, at)
    p.assert_worlds_equal("after the defence")


def lost(p, owner):
    """The ship destroys the base. Every window that opens is noted and closed."""
    money = sep.wallets(p.host)
    attack(p, owner, "STR_BATTLESHIP")
    told, end = {n: set() for n in range(p.players)}, time.monotonic() + LOSS_S
    there = lambda gc: p.bases[owner] in sep.owners(gc)   # noqa: E731
    while time.monotonic() < end:
        gone = not any(there(gc) for gc in p.all)
        for n in range(p.players):
            gc, shown = p.seat(n), sep.stack(p.seat(n))
            if shown[-1] != "GeoscapeState":
                if LOST + p.bases[owner] in sep.texts(gc):
                    told[n].add(shown[-1])
                gc.cmd({"cmd": "dismiss_popup"})
            elif not gone:
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        if gone and all(sep.top(gc) == "GeoscapeState" for gc in p.all):
            break
        time.sleep(0.2)
    p.slow_clock()
    check("lost: the base is gone in every world", not any(there(gc) for gc in p.all), {n: sep.owners(p.seat(n)) for n in told})
    check("lost: everybody reads which base fell", all(w == {"ErrorMessageState"} for w in told.values()), told)
    now = {n: sep.wallets(p.seat(n)) for n in range(p.players)}
    check("lost: nobody's money changes", all(w == money for w in now.values()), f"{money} -> {now}")
    p.skip_minutes(60)
    p.slow_clock()
    endings = {n: p.seat(n).ok({"cmd": "geo_state"}).get("ending") or 0 for n in told}
    check("lost: the campaign goes on for everybody", set(endings.values()) == {0} and all(
        geo.on_geoscape(gc) for gc in p.all), endings)
    p.assert_worlds_equal("after the loss")


def new(p, owner):
    gc, before = p.seat(owner), sep.wallets(p.host)
    clicks = newbase.Test(p.host, gc)
    newbase.press(gc, "BASES", "BasescapeState")
    look = newbase.base_screen(gc)
    check("new: BASES shows another player's base with BUILD NEW BASE", look["foreign"] and "newBase" in look["buttons"]
          and look["owner"] in [f"Owner: {n}" for i, n in enumerate(p.names) if i != owner], look)
    check("new: the money on it is the own money", look["money"] == before[p.names[owner]], f"{look['funds']}, {before}")
    price = clicks.pick_site(gc, "client")
    newbase.press(gc, "OK", "BaseNameState")
    gc.wait_for("the name field takes keys", lambda: any(
        w.get("focused") and w.get("hidden") is False for w in newbase.widgets(gc)) or None, timeout=STEP_S)
    for letter in NEW:
        gc.ok({"cmd": "inject_input", "kind": "key", "key": ord(letter)})
    gc.wait_for("the name is typed", lambda: any(w.get("editText") == NEW for w in newbase.widgets(gc)) or None, timeout=STEP_S)
    newbase.press(gc, "OK", "PlaceLiftState")
    grid = next(w for w in newbase.widgets(gc) if newbase.kind(w) == "BaseView")
    newbase.click_at(gc, grid["x"] + 2 * 32 + 16, grid["y"] + 2 * 32 + 16)
    p.wait_all("the new base", lambda m: NEW in sep.owners(m), timeout=STEP_S)
    check("new: it is the player's own in every world", all(sep.owners(m)[NEW] == p.names[owner] for m in p.all),
          {n: sep.owners(p.seat(n)) for n in range(p.players)})
    paid = {n: {k: before[k] - v for k, v in sep.wallets(p.seat(n)).items() if v != before[k]} for n in range(p.players)}
    check("new: only the player who builds pays the shown price", all(d == {p.names[owner]: price} for d in paid.values()),
          f"price {price}, paid {paid}")
    for m in p.all:
        m.ok({"cmd": "close_screens"})
    p.wait_globe()


def main():
    with tempfile.TemporaryDirectory(prefix="coop_third_base_") as root, \
            party.Party("sep3base", players=GAMES, mods=(loss.make_mod(root),), options=OPTIONS) as p:
        p.start_campaign("separate")
        p.slow_clock()
        owner, guest = p.players - 1, p.players - 2
        visit(p, owner, guest)
        defence(p, owner, guest)
        given = gift(p, owner, guest)
        won(p, owner, guest, given)
        lost(p, owner)
        new(p, owner)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_third_players_base")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
