"""A custom battle in teams with four players, the parts that only a battle with two sides has. Two against two, three
against one, and the host on the aliens with an ally. test_teams_three and test_teams_four have the sides themselves.

Players who play at the same time:
  equip    X-COM's players equip, each sees the pointers and names of its own side only, the aliens' players have no such
           screen and nobody waits for them. The line of a player who is ready names the others of X-COM
  order    players of one side order at the same moment: whoever has waited longest is served next. An order of the other
           side in that time is refused and does not stand in the line. The same in the aliens' turn
  waits    while a unit walks, the allies of its player read whom they wait for, and the other side does not
  count    END TURN 1/2, 2/2 counts the side whose turn it is. The other side reads whose movement it is
One player after the other (traditional turns):
  turns    the players of X-COM one after the other, then those of the aliens. Only the active one can walk. Its allies read
           whose turn it is, the other side does not
Copies are equal after every part.

Run:  python tools/coop_test/test_party_battle_teams.py [XXAA] [XXXA] [AXXA]     (default: all three)
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import team_battle as TB  # noqa: E402
import test_party_battle_start as start  # noqa: E402
import test_party_battle_turns as turns  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402

GAMES = 4
SPLITS = ("XXAA", "XXXA", "AXXA")
# an alien who walks sees civilians: an order that waits is not given up for that here
KEEP = {"coopCancelOnEnemySpotted": False, "coopCancelOnVisibilityGain": False, "battleAutoEnd": False}
FACTION = {"X": PB.PLAYER, "A": PB.ALIEN}
MOVEMENT = {PB.PLAYER: "X-COM movement", PB.ALIEN: "Alien movement"}
WAITS = "Please wait for %s's action to finish"
ON_TURN = "It is %s's turn"
LONG = (PB.LANES[0][0], (21, 24, 0))
STEPS = (((12, 26, 0), (13, 26, 0)), ((15, 26, 0), (16, 26, 0)), ((18, 26, 0), (19, 26, 0)))


def own(p, split, seat):
    """The units of this player that take one tile, by id."""
    return sorted(i for i, u in PB.units(p.host).items() if u.get("coop") == seat and u.get("faction") == FACTION[split[seat]]
                  and not u.get("isOut") and "CYBERDISC" not in u["type"])


def setup(p, split):
    """The lobby with the teams, two soldiers for every client of X-COM, OK, and everybody past the briefing."""
    p.lobby("battle", teams={n: "Alien" for n in TB.seats_of(split, "A")})
    p.ready()
    p.press_start()
    p.host.ok({"cmd": "newbattle_mission", "type": PB.MISSION})
    for n, seat in enumerate([s for s in TB.seats_of(split, "X") for _ in range(2)]):
        if seat:
            p.host.ok({"cmd": "newbattle_seat_soldier", "seat": seat, "index": n})
    p.host.ok({"cmd": "set_seed", "seed": PB.SEED_MAP})
    p.host.ok({"cmd": "newbattle_ok"})
    start.close_briefings(p, PB.seats_of(p))


def equip(p, c, split):
    xcom, aliens = TB.seats_of(split, "X"), TB.seats_of(split, "A")
    start.on_equip_screen(p, xcom)
    for seat in xcom:
        start.move(p.seat(seat), start.POINTS[seat])
    time.sleep(1.5)
    for seat in PB.seats_of(p):
        drawn = (start.equip(p.seat(seat)).get("presence") or {}).get("seats") or {}
        c.want(f"seat {seat} sees the pointers of", sorted((int(s), d.get("name")) for s, d in drawn.items() if d.get("ptr")),
               [(s, p.names[s]) for s in xcom if s != seat and seat in xcom])
    c.want("the aliens' players have no equip screen", [bool(session.has_state(p.seat(s), "InventoryState")) for s in aliens],
           [False] * len(aliens))
    for n, seat in enumerate(xcom):
        start.press_ok(p.seat(seat))
        for reader in xcom[:n + 1] if n + 1 < len(xcom) else []:
            start.waits_for(p, c, reader, xcom[n + 1:])
    p.wait_all("turn 1", lambda gc: battle_state(gc).get("turn") == 1, timeout=60)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    p.assert_battles_equal("turn 1 begins")


def calm(p, split):
    """Nobody shoots back."""
    for uid in [i for i, u in PB.units(p.host).items() if not u.get("isOut") and u.get("coop") != -1]:
        PB.on_all(p, {"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "reactions", "value": 0})
    p.assert_battles_equal("nobody shoots back")


def put(p, uid, tile):
    PB.on_all(p, {"cmd": "battle_teleport_unit", "unit": uid, "x": tile[0], "y": tile[1], "z": tile[2], "dir": PB.EAST})
    PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": uid, "tu": PB.FULL_TU})


def turns_refused(p):
    return ((event_state(p.host).get("intentsReceived") or {}).get("turn") or {}).get("denied", 0)


def waits(p, c, split, letter):
    """One unit of the last player of this side walks: the allies read whom they wait for, the other side does not. The
    host's view is on the walk, off its screen a walk takes no time. So does one that the host's side does not see, and
    the allies' line is there too short to be read: then only the other side is looked at."""
    side = TB.seats_of(split, letter)
    uid = own(p, split, side[-1])[0]
    home = PB.pos(p.host, uid)
    tile, dest = PB.LANES[0]
    put(p, uid, tile)
    p.host.ok({"cmd": "battle_camera_center", "x": tile[0], "y": tile[1], "z": tile[2]})
    p.wait_battle_idle()
    read = {s: set() for s in PB.seats_of(p)}
    PB.order_walk(p, side[-1], uid, dest)
    end = time.time() + 15
    while time.time() < end and not PB.arrived(p, uid, dest):
        for s in read:
            read[s].add(battle_state(p.seat(s)).get("coopWaitText") or "")
    p.wait_battle_idle()
    text = WAITS % p.names[side[-1]]
    c.want(f"{letter}'s turn: who reads \"{text}\"", sorted(s for s in read if text in read[s] and (0 in side or s not in side)),
           side[:-1] if 0 in side else [])
    PB.send_back(p, uid, home)


def order(p, c, split, letter):
    """The last player of this side walks a long way, the others of the side and then the last one again order meanwhile."""
    side = TB.seats_of(split, letter)
    other = TB.seats_of(split, "A" if letter == "X" else "X")[-1]
    asked = side[:-1][::-1] + [side[-1]]
    who, homes = {}, {}
    walker = own(p, split, side[-1])[0]
    stranger = own(p, split, other)[0]
    for n, seat in enumerate(asked):
        who[seat] = (next(u for u in own(p, split, seat) if u != walker), STEPS[n])
    for uid in [walker, stranger] + [w[0] for w in who.values()]:
        homes[uid] = PB.pos(p.host, uid)
    for uid, (tile, _end) in who.values():
        put(p, uid, tile)
    put(p, walker, LONG[0])
    PB.on_all(p, {"cmd": "battle_set_unit_state", "unit": stranger, "tu": PB.FULL_TU})
    if 0 in who:
        PB.select(p.host, who[0][0])
        p.host.ok({"cmd": "inject_input", "kind": "key", "key": PB.KEY_HOME})
    p.wait_battle_idle()
    PB.order_walk(p, side[-1], walker, LONG[1])
    p.host.wait_for("the long walk runs", lambda: event_state(p.host).get("busyOwnerSeat") not in (-1, None) or None,
                    timeout=10, interval=0.02)
    x, y, z = homes[stranger]
    refused = turns_refused(p)
    if other:       # past the gate of its own machine
        p.seat(other).cmd({"cmd": "battle_intent", "kind": "turn", "actor": stranger, "dir": 6})
    else:
        p.host.cmd({"cmd": "map_tile_click", "x": x, "y": y + 1, "z": z, "button": "right"})
    seen, done = set(), []
    for seat in asked:
        if seat == 0:
            tile = who[0][1][1]
            p.host.cmd({"cmd": "map_tile_click", "x": tile[0], "y": tile[1], "z": tile[2]})
        else:
            PB.order_walk(p, seat, *(who[seat][0], who[seat][1][1]))
        time.sleep(0.15)
        seen |= set(event_state(p.host).get("orderLine") or [])
    end = time.time() + 25
    while len(done) < len(asked) and time.time() < end:
        seen |= set(event_state(p.host).get("orderLine") or [])
        done += [s for s in asked if s not in done and PB.pos(p.host, who[s][0]) == who[s][1][1]]
        time.sleep(0.02)
    p.wait_battle_idle()
    c.want(f"{letter}'s turn: served in this order", done, asked)
    c.want(f"{letter}'s turn: orders to turn that the host refused", turns_refused(p) - refused, 1 if other else 0)
    c.want(f"{letter}'s turn: nobody of the other side stood in the line", sorted(seen - set(side)), [])
    c.want(f"{letter}'s turn: the unit of the other side has not moved", PB.pos(p.host, stranger), homes[stranger])
    c.want(f"{letter}'s turn: the line is empty again", event_state(p.host).get("orderLine"), [])
    p.assert_battles_equal(f"{letter}'s orders are done")
    for uid, home in homes.items():
        if uid != stranger:
            PB.send_back(p, uid, home)


def count(p, c, split, letter, then):
    """Everybody of this side presses END TURN, one after the other."""
    side = TB.seats_of(split, letter)
    idle = [s for s in PB.seats_of(p) if s not in side]
    for n, seat in enumerate(side[:-1]):
        PB.press_end_turn(p.seat(seat))
        text = f"END TURN {n + 1}/{len(side)}"
        c.step(text, p.wait_all, text, lambda gc: PB.end_turn_text(gc) == text, side, 10)
        c.want(f"{letter}'s turn, {text}: the other side reads", [PB.end_turn_text(p.seat(s)) for s in idle],
               [MOVEMENT[FACTION[letter]]] * len(idle))
    PB.press_end_turn(p.seat(side[-1]))
    next_side(p, then)


def next_side(p, then):
    p.wait_all(f"side and turn {then}", lambda gc: (TB.close_turn_window(gc), TB.side_turn(gc) == then)[1]
               and session.top_state(gc) == "BattlescapeState", timeout=90)
    p.wait_battle_idle()


def parallel(split):
    c = PB.Checks(f"test_party_battle_teams {split}, at the same time")
    with party.Party(f"t{split}p", players=GAMES, options=KEEP) as p:
        setup(p, split)
        c.step("equip", equip, p, c, split)
        calm(p, split)
        for turn in (1, 2):
            for letter, then in (("X", (1, turn)), ("A", (0, turn + 1))):
                if turn == 1:
                    c.step(f"order, {letter}", order, p, c, split, letter)
                else:
                    c.step(f"waits, {letter}", waits, p, c, split, letter)
                c.step(f"count, {letter}", count, p, c, split, letter, then)
                p.assert_battles_equal(f"side and turn {then}")
        c.step("end", p.finish)
    return c.done()


def traditional(split):
    c = PB.Checks(f"test_party_battle_teams {split}, one after the other")
    with party.Party(f"t{split}t", players=GAMES, options=dict(KEEP, CoopTurnMode="traditional")) as p:
        setup(p, split)
        for seat in TB.seats_of(split, "X"):
            start.on_equip_screen(p, [seat])
            start.press_ok(p.seat(seat))
        p.wait_all("turn 1", lambda gc: battle_state(gc).get("turn") == 1, timeout=60)
        for gc in p.all:
            session.dismiss_battle_start_overlays(gc)
        calm(p, split)
        for turn in (1, 2):
            for letter, then in (("X", (1, turn)), ("A", (0, turn + 1))):
                for seat in TB.seats_of(split, letter):
                    turns.wait_holder(p, c, seat)
                    who_reads_whose_turn(p, c, split, seat)
                    if turn == 1:
                        c.step(f"seat {seat} walks alone", walks_alone, p, c, split, seat)
                    PB.press_end_turn(p.seat(seat))
                c.step(f"side and turn {then}", next_side, p, then)
                p.assert_battles_equal(f"side and turn {then}")
        c.step("end", p.finish)
    return c.done()


def who_reads_whose_turn(p, c, split, active):
    """The line stands above the map once the windows of the new turn are closed."""
    text = ON_TURN % p.names[active]
    allies = [s for s in TB.seats_of(split, split[active]) if s != active]
    read, begin = set(), time.time()
    while time.time() < begin + 1 or (time.time() < begin + 5 and not set(allies) <= read):
        for s in PB.seats_of(p):
            TB.close_turn_window(p.seat(s))
            if text in (battle_state(p.seat(s)).get("coopWaitText") or ""):
                read.add(s)
    c.want(f"who reads \"{text}\"", sorted(read), allies)


def walks_alone(p, c, split, active):
    """The order of everybody else does nothing, the walk of the active player arrives."""
    for seat in [s for s in PB.seats_of(p) if s != active] + [active]:
        uid = own(p, split, seat)[0]
        home = PB.pos(p.host, uid)
        tile, dest = STEPS[0]
        put(p, uid, tile)
        try:
            if seat or active == 0:
                PB.order_walk(p, seat, uid, dest)
            else:       # not the host's turn: TAB need not reach the unit, the click is what counts
                p.host.cmd({"cmd": "map_tile_click", "x": dest[0], "y": dest[1], "z": dest[2]})
        except AssertionError as e:
            print(f"     seat {seat} cannot send its order: {str(e)[:120]}", flush=True)
        time.sleep(1.2)
        p.wait_battle_idle()
        c.want(f"seat {active}'s turn: the unit of seat {seat} is on", PB.pos(p.host, uid), dest if seat == active else tile)
        PB.send_back(p, uid, home)
    p.assert_battles_equal(f"after the walk of seat {active}")


if __name__ == "__main__":
    wrong = [f"{split} {part.__name__}" for split in (sys.argv[1:] or SPLITS) for part in (parallel, traditional) if part(split)]
    print(f"\ntest_party_battle_teams: {'FAILED: ' + ', '.join(wrong) if wrong else 'PASSED'}")
    sys.exit(1 if wrong else 0)
