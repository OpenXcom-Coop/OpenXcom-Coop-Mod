"""Separate campaign with four players: whose tank is it, before a battle, in it and after it.

An alien ship lands at the third player's base, and then at the last player's. Each of the two bases has a tank aboard its Skyranger and one in its stores, and a soldier of every other player lives there.

  places   the Skyranger has 14 places, the base's owner has four of them. The tank takes all four: the host refuses a
           soldier of the owner who wants to go aboard too.
  tanks    everybody is in the battle. Both tanks obey the owner of the base and every soldier its own player, in every game.
  orders   another player's order for a tank does nothing. The same order by the owner of the base moves it, in every game.
  after    the battle is won: one tank is aboard again and one in the stores, all worlds are equal, and the tank still
           takes the four places of its owner.

  mission  the second player's tank flies to a terror site in the host's Skyranger. In the battle and after it the tank is
           the second player's, in every game.

With three games the bases are those of the second and the third player, with two games that of the second one. Two games
have no other client, and the order of another player is left out.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_tanks_of_four.py [defence] [mission]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402
import test_separate_third_players_base as third  # noqa: E402

GAMES = 4
TANK, SHELLS = "STR_TANK_CANNON", "STR_HWP_CANNON_SHELLS"
STAYS_S = 1.5       # an order that the host refuses has had its time
check = third.check


def answer(p, seat, command, base_name, payload):
    """(accepted, reason) of an order that this player's game sends."""
    gc = p.seat(seat)
    yes, no = sep.answers(gc)
    sep.order(gc, command, base_name, payload)

    def told():
        now = sep.answers(gc)
        return (True, "") if now[0] > yes else (False, sep.refusals(gc)[1]) if now[1] > no else None
    return gc.wait_for("the host's answer to " + command, told, timeout=sep.NET_S, interval=0.05)


def tanks_at(p, owner):
    """{seat: [seats of the tanks aboard, tanks in the stores]} as each game has them."""
    where, craft = p.bases[owner], skyranger(p, owner)
    got = {}
    for n in range(p.players):
        aboard = p.seat(n).ok({"cmd": "craft_seat_shares", "base": where, "craft_id": craft, "craft_type": sep.SKYRANGER})["vehicles"]
        stores = p.seat(n).ok({"cmd": "base_report", "base": where})["storage"].get(TANK, 0)
        got[n] = [[v["seat"] for v in aboard], stores]
    return got


def skyranger(p, owner):
    return next(c for c in sep.base(p.host, p.bases[owner])["crafts"] if c["type"] == sep.SKYRANGER)["id"]


def no_room(p, owner, row):
    """With four players the owner's tank takes all of the owner's places."""
    where = p.bases[owner]
    if p.players < 4:
        return
    sid = next(s["id"] for s in sep.soldiers(p.host, where) if s["owner"] == owner)
    got = answer(p, owner, "craft_assign", where, {"craftId": skyranger(p, owner), "craftType": sep.SKYRANGER,
                                                   "soldierId": sid, "onOff": True})
    check(f"{row}, {where}: no soldier of the owner beside the tank", got == (False, "STR_NOT_ENOUGH_CRAFT_SPACE"), got)
    sep.close_windows(p)


def prepare(p, owner):
    """Returns {soldier: player} of the base."""
    where, others = p.bases[owner], [n for n in range(p.players) if n != owner]
    crew = sep.seat_guests(p, owner, {n: 1 for n in others})
    craft = {"craftId": skyranger(p, owner), "craftType": sep.SKYRANGER}
    for sid in crew[owner]:
        assert answer(p, owner, "craft_assign", where, dict(craft, soldierId=sid, onOff=False))[0], "setup: room for the tank"
    for gc in p.all:
        for item, count in ((TANK, 2), (SHELLS, 100)):
            gc.ok({"cmd": "give_items", "base": where, "item": item, "count": count})
    got = answer(p, owner, "craft_equip", where, dict(craft, item=TANK, count=1, vehicle=True))
    check(f"places, {where}: the owner's tank goes aboard", got == (True, ""), got)
    p.wait_all("one tank is aboard", lambda gc: len(gc.ok({
        "cmd": "craft_seat_shares", "base": where, "craft_id": craft["craftId"], "craft_type": sep.SKYRANGER})["vehicles"]) == 1)
    no_room(p, owner, "places")
    soldiers = {s["id"]: s["owner"] for s in sep.soldiers(p.host, where)}
    assert set(soldiers.values()) == set(range(p.players)), ("setup: a soldier of every player in the base", soldiers)
    return soldiers


def next_to(p, tank):
    """Tiles beside a tank on which it has room, by its first tile."""
    units = PB.units(p.host).values()
    full = {(u["x"], u["y"], u["z"]) for u in units if not u.get("isOut") and u["id"] != tank}
    full |= {(x + a, y + b, z) for u in units if u["id"] != tank and not u.get("isOut") and not u["isPlayerSoldier"]
             for x, y, z in [(u["x"], u["y"], u["z"])] for a in (0, 1) for b in (0, 1)}
    here = PB.pos(p.host, tank)
    own = {(here[0] + a, here[1] + b, here[2]) for a in (0, 1) for b in (0, 1)}
    for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
        place = [(here[0] + dx + a, here[1] + dy + b, here[2]) for a in (0, 1) for b in (0, 1)]
        if all(t in own or (t not in full and session.tile_walkable(p.host, t, full)) for t in place):
            yield place[0]


def orders(p, owner, tanks):
    """A tank that has room next to it: first another client orders it, then its owner."""
    other = next((n for n in range(1, p.players) if n != owner), None)
    for tank in tanks:
        home = PB.pos(p.host, tank)
        PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": tank, "tu": PB.FULL_TU})
        for dest in next_to(p, tank):
            if other is not None:
                session.send_walk(p.seat(other), tank, dest)
                time.sleep(STAYS_S)
            p.wait_battle_idle()
            at = {n: PB.pos(p.seat(n), tank) for n in range(p.players)}
            stayed = set(at.values()) == {home}
            session.send_walk(p.seat(owner), tank, dest)
            try:
                p.host.wait_for("the tank moves", lambda: PB.arrived(p, tank, dest) or None, timeout=5)
            except TimeoutError:        # a wall between the tiles
                p.wait_battle_idle()
                continue
            if other is not None:
                check(f"orders, {p.bases[owner]}: player {other + 1}'s order does not move the tank", stayed, (home, at))
            check(f"orders, {p.bases[owner]}: player {owner + 1}'s order moves it, in every game", True)
            p.assert_battles_equal("after the tank's step")
            return
    check(f"orders, {p.bases[owner]}: player {owner + 1} can move a tank", False, {t: PB.pos(p.host, t) for t in tanks})


def defence(p, owner):
    where = p.bases[owner]
    soldiers = prepare(p, owner)
    before = tanks_at(p, owner)
    assert all(b == [[owner], 1] for b in before.values()), ("setup: a tank aboard and one in the stores", before)
    third.attack(p, owner, "STR_BATTLESHIP")
    for gc in p.all:
        gc.ok({"cmd": "geo_set_speed", "idx": 1})
    p.enter_battle()
    kinds = {n: session.battle_state(p.seat(n)).get("missionType") for n in range(p.players)}
    check(f"tanks, {where}: everybody is in the battle", set(kinds.values()) == {"STR_BASE_DEFENSE"}, kinds)
    tanks = {}
    for n in range(p.players):
        mine = [u for u in session.battle_state(p.seat(n))["units"] if u["faction"] == PB.PLAYER]
        tanks[n] = {u["id"]: u["coop"] for u in mine if not u["isPlayerSoldier"]}
    check(f"tanks, {where}: both tanks obey player {owner + 1}, in every game",
          all(len(t) == 2 and set(t.values()) == {owner} for t in tanks.values()), tanks)
    got = {n: sep.battle_seats(p.seat(n)) for n in range(p.players)}
    check(f"tanks, {where}: every soldier obeys its own player, in every game", all(b == soldiers for b in got.values()),
          f"want {soldiers}, got {got}")
    PB.pin_aliens(p)
    orders(p, owner, sorted(tanks[0]))
    guest = next(sid for sid, seat in sorted(soldiers.items()) if seat != owner)
    third.won(p, owner, soldiers[guest], guest)
    after = tanks_at(p, owner)
    check(f"after, {where}: one tank is aboard and one in the stores, in every game", after == before, (before, after))
    no_room(p, owner, "after")


def mission(p, owner=0, guest=1):
    where, want = p.bases[owner], {n: [[guest], 0] for n in range(p.players)}
    sep.seat_guests(p, owner, {guest: 1})
    craft = {"craftId": skyranger(p, owner), "craftType": sep.SKYRANGER}
    for s in sep.soldiers(p.host, where):       # the tank takes the places of the guest's soldier
        if s["owner"] == guest and s["craftId"] >= 0:
            assert answer(p, guest, "craft_assign", where, dict(craft, soldierId=s["id"], onOff=False))[0], "setup: room"
    for gc in p.all:
        for item, count in ((TANK, 1), (SHELLS, 100)):
            gc.ok({"cmd": "give_items", "base": where, "item": item, "count": count})
    assert answer(p, guest, "craft_equip", where, dict(craft, item=TANK, count=1, vehicle=True))[0], "setup: the tank"
    p.wait_all("the tank is aboard", lambda gc: tanks_at(p, owner) == want)
    sep.fly_to_site(p, owner)
    sep.wait_landing_question(p, owner)
    sep.land(p, owner)
    tanks = {n: [u["coop"] for u in session.battle_state(p.seat(n))["units"]
                 if u["faction"] == PB.PLAYER and not u["isPlayerSoldier"]] for n in range(p.players)}
    check(f"mission: the tank obeys player {guest + 1}, in every game", all(t == [guest] for t in tanks.values()), tanks)
    third.win(p)
    after = tanks_at(p, owner)
    check(f"mission: after the battle it is still player {guest + 1}'s, in every game", after == want, (want, after))
    p.assert_worlds_equal("after the mission")


def main():
    parts = sys.argv[1:] or ("defence", "mission")
    party.PLACES = ((0.55, -0.45),) + party.PLACES[1:]     # the first bases are apart, so the ship lands where it is sent
    with party.Party("sep4tank", players=GAMES, options=third.OPTIONS) as p:
        p.start_campaign("separate")
        p.slow_clock()
        if "defence" in parts:
            for owner in range(max(1, p.players - 2), p.players):
                defence(p, owner)
        if "mission" in parts:
            mission(p)
        p.finish()
    print("FAILED: %d check(s)" % len(third.FAILS) if third.FAILS else "PASS test_separate_tanks_of_four")
    return 1 if third.FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
