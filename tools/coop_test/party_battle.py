"""Steps for a battle with two, three or four players, on top of party.Party. Every step works for any number of
players and sets up every machine: a unit that is placed on one machine only makes the copies differ.

The battle is New Battle STR_TERROR_MISSION on map seed 1. Four straight lanes of open street are known on it, one for
each player."""

import time

import session
from session import battle_state

MISSION, SEED_MAP = "STR_TERROR_MISSION", 1
LANES = (((14, 24, 0), (17, 24, 0)), ((12, 26, 0), (15, 26, 0)),   # start, end: free floor, heading east
         ((14, 22, 0), (17, 22, 0)), ((14, 30, 0), (17, 30, 0)))
EAST = 2
KEY_TAB, KEY_HOME = 9, 278
FULL_TU = 200
PLAYER, ALIEN = 0, 1
STEP_S = 30


class Checks:
    """Collects what is wrong, so that one run shows every wrong thing."""

    def __init__(self, name):
        self.name, self.wrong = name, []

    def want(self, what, got, wanted):
        ok = got == wanted
        print(f"{'ok   ' if ok else 'WRONG'} {what}: {got}" + ("" if ok else f", want {wanted}"), flush=True)
        if not ok:
            self.wrong.append(f"{what}: {got}, want {wanted}")
        return ok

    def step(self, what, fn, *args):
        """A step that does not finish is a wrong thing too, and the next one still runs."""
        try:
            return fn(*args)
        except Exception as e:
            print(f"WRONG {what}: {type(e).__name__}: {str(e)[:600]}", flush=True)
            self.wrong.append(f"{what}: {type(e).__name__}: {str(e)[:600]}")
            return None

    def done(self):
        print(f"\n{self.name}: {'FAILED, ' + str(len(self.wrong)) + ' wrong' if self.wrong else 'PASSED'}", flush=True)
        return 1 if self.wrong else 0


def on_all(p, req):
    """The same command for every machine, the host last. The host may send an event with the check value of the battle a
    moment after a change. So every client has applied what came after the last change before it gets the next one, and it
    gets the next one before the host does."""
    p.wait_battle_idle()
    answers = p.each(req, sorted(p._live(), reverse=True))
    bad = {s: a for s, a in answers.items() if not a.get("ok")}
    assert not bad, f"{req} was refused: {bad}"
    return answers


def seats_of(p):
    return list(range(len(p.all)))


def units(gc):
    return {u["id"]: u for u in battle_state(gc).get("units") or []}


def soldiers(gc, seat):
    """The living soldiers and tanks of this seat, as this machine sees them, by id."""
    return sorted(i for i, u in units(gc).items() if u.get("coop") == seat and u.get("faction") == PLAYER and not u.get("isOut"))


def pos(gc, uid):
    u = units(gc).get(uid) or {}
    return (u.get("x"), u.get("y"), u.get("z"))


def pin_aliens(p):
    """No unit without a player can act: the same three stats on every machine."""
    for uid in [i for i, u in units(p.host).items() if u.get("coop") == -1 and u.get("faction") != PLAYER and not u.get("isOut")]:
        for stat, more in (("psiSkill", {}), ("reactions", {}), ("tu", {"refill": True})):
            on_all(p, dict({"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": stat, "value": 0}, **more))
    p.assert_battles_equal("the aliens stand still")


def begin(p, seats, **more):
    """The battle on every screen, the aliens without a move."""
    p.start_battle(mission=MISSION, seats=seats, seed=SEED_MAP, **more)
    pin_aliens(p)


def stage(p, uid, lane):
    """The unit to the start of a lane, with time units. Returns the lane's end."""
    start, end = LANES[lane]
    on_all(p, {"cmd": "battle_teleport_unit", "unit": uid, "x": start[0], "y": start[1], "z": start[2], "dir": EAST})
    on_all(p, {"cmd": "battle_set_unit_state", "unit": uid, "tu": FULL_TU})
    return end


def send_back(p, uid, home):
    on_all(p, {"cmd": "battle_teleport_unit", "unit": uid, "x": home[0], "y": home[1], "z": home[2], "dir": EAST})


def select(gc, uid):
    """The TAB key until the unit is selected."""
    for _ in range(24):
        if battle_state(gc).get("selectedId") == uid:
            return
        gc.ok({"cmd": "inject_input", "kind": "key", "key": KEY_TAB})
        time.sleep(0.12)
    raise AssertionError(f"{gc.name}: TAB does not reach unit {uid}")


def order_walk(p, seat, uid, dest):
    """One walk, ordered by that player: the host with a real click on the map, a client with its order to the host."""
    gc = p.seat(seat)
    if seat == 0:
        select(gc, uid)
        gc.ok({"cmd": "inject_input", "kind": "key", "key": KEY_HOME})
        time.sleep(0.15)
        r = gc.cmd({"cmd": "map_tile_click", "x": dest[0], "y": dest[1], "z": dest[2]})
        assert r.get("clicked"), f"the host's click on {dest}: {r}"
    else:
        r = session.send_walk(gc, uid, dest)
        assert r.get("ok"), f"seat {seat}: the walk of unit {uid} to {dest} was not sent: {r}"


def arrived(p, uid, dest):
    return all(pos(gc, uid) == dest for gc in p.all)


def walk(p, seat, uid, lane):
    """That player walks one unit down the lane. The copies are equal afterwards and the unit goes home."""
    home = pos(p.host, uid)
    dest = stage(p, uid, lane)
    order_walk(p, seat, uid, dest)
    p.host.wait_for(f"unit {uid} of seat {seat} on {dest} on every machine", lambda: arrived(p, uid, dest) or None, timeout=STEP_S)
    p.assert_battles_equal(f"after the walk of seat {seat}")
    send_back(p, uid, home)


def step(p, seat, wait_s=3):
    """That player walks one of its soldiers to a tile next to it, on any map: the first one that has a free tile it can
    reach. The copies are equal afterwards. Returns (unit, tile)."""
    occupied = {(u["x"], u["y"], u["z"]) for u in units(p.host).values() if not u.get("isOut")}
    tried = []
    for uid in soldiers(p.host, seat):
        here = pos(p.host, uid)
        on_all(p, {"cmd": "battle_set_unit_state", "unit": uid, "tu": FULL_TU})
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0), (1, -1), (1, 1), (-1, 1), (-1, -1)):
            dest = (here[0] + dx, here[1] + dy, here[2])
            if dest not in occupied and here[2] and not session.tile_walkable(p.host, dest, occupied):
                dest = (dest[0], dest[1], here[2] - 1)          # down the ramp of a craft
            if dest in occupied or not session.tile_walkable(p.host, dest, occupied):
                continue
            tried.append((uid, dest))
            try:
                order_walk(p, seat, uid, dest)
                p.host.wait_for("the step", lambda: arrived(p, uid, dest) or None, timeout=wait_s)
            except (AssertionError, TimeoutError):      # a wall between the two tiles: no walk is sent, or none starts
                p.wait_battle_idle()
                if pos(p.host, uid) == here:
                    continue
                dest = pos(p.host, uid)             # a long way round, at the ramp of a craft: it has walked all the same
            p.assert_battles_equal(f"after the step of seat {seat}")
            return uid, dest
    return None


def everybody_steps(p, rounds=12):
    """Every player walks a soldier. In a full craft somebody else has to make room first."""
    left = set(seats_of(p))
    for _ in range(rounds):
        for seat in seats_of(p):
            if step(p, seat):
                left.discard(seat)
        if not left:
            return
    raise AssertionError(f"no soldier of seat {sorted(left)} could step anywhere")


def end_turn_text(gc):
    return battle_state(gc).get("coopEndTurnText")


def press_end_turn(gc):
    gc.ok({"cmd": "battle_action", "action": "end_turn_button"})


def next_turn(p, turn):
    """Every machine is on the players' side of the next turn, with the map on top."""
    def step():
        there = [(s.get("side"), s.get("turn")) for s in (battle_state(gc) for gc in p.all)]
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(t == (PLAYER, turn + 1) for t in there) and all(session.top_state(gc) == "BattlescapeState" for gc in p.all) or None
    p.host.wait_for(f"turn {turn + 1} on every machine", step, timeout=90, interval=0.1)
    p.wait_battle_idle()


def give(p, giver, uid, receiver):
    """That player gives one unit away. Every machine shows the new owner."""
    r = p.seat(giver).cmd({"cmd": "battle_gift", "unit_id": uid, "owner": receiver})
    assert r.get("ok"), f"seat {giver} gives unit {uid} to seat {receiver}: {r}"
    p.wait_all(f"unit {uid} belongs to seat {receiver}", lambda gc: (units(gc).get(uid) or {}).get("coop") == receiver, timeout=STEP_S)


def names(p, seats):
    """The players' names as a text lists them: "Anna", "Anna and Ben", "Anna, Ben and Carl"."""
    n = [p.names[s] for s in seats]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def settled(p, quiet_s=1.5):
    """No action has run on the host for a while: a falling cyberdisc explodes a moment after its death."""
    since = [time.time()]

    def step():
        s = battle_state(p.host)
        if s.get("isBusy") or s.get("pendingStates"):
            since[0] = time.time()
        return time.time() - since[0] >= quiet_s or None
    p.host.wait_for("the host's battle stands still", step, timeout=60, interval=0.1)
    p.wait_battle_idle()


def win(p):
    """The last alien falls, the turn ends and every player gets the page after the battle."""
    def none_stands():
        if not [u for u in units(p.host).values() if u.get("faction") == ALIEN and not u.get("isOut")]:
            return True
        s = battle_state(p.host)
        if not s.get("isBusy") and not s.get("pendingStates"):      # a zombie that falls becomes a new alien
            p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "faction": ALIEN})
        return None
    p.host.wait_for("no alien stands", none_stands, timeout=60)
    settled(p)
    p.assert_battles_equal("the last alien is down")


def close_report(gc):
    """Closes the window about a repaired copy. True when this player is on the map."""
    if session.top_state(gc) == "CoopReportState":
        gc.cmd({"cmd": "dismiss_popup"})
    return session.top_state(gc) == "BattlescapeState"


def page_open(gc):
    return session.has_state(gc, "DebriefingState")
