"""test_solo_battle_many_players.py: a custom battle that one player began alone goes on with three.

Three games. The host begins a custom battle alone, presses CO-OP in its pause menu and hosts it. Two players join. One line
per row, in this order.

  waits     while the room is open no soldier has changed hands: everybody is still the host's own, also after the third
            player has left the lobby and has come back
  split     CONTINUE BATTLE: the soldiers are dealt evenly over the three players who are there, in the order of the list of
            units: first the second player's, then the third player's, then the host's. Who is left over goes to the host
            first. All other X-COM units are the host's, all other units nobody's. The same on all three machines
  walk      each joined player walks one of the soldiers it got a tile on open ground. The battle is the same everywhere

usage: test_solo_battle_many_players.py  Exit 0 only when every row passes, else 1."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402

GAMES = 3
SEED = 1        # 14 soldiers, no tank, one alien


class Bad(Exception):
    """The game did something else than the row wants."""


def units(gc):
    return session.battle_state(gc).get("units", [])


def seats(gc):
    return {u["id"]: u.get("coop") for u in units(gc)}


def solo_battle(h):
    """The host alone in a custom battle, at its first turn."""
    h.ok({"cmd": "open_new_battle"})
    h.wait_for("the new battle screen", lambda: session.has_state(h, "NewBattleState"))
    h.ok({"cmd": "set_seed", "seed": SEED})
    h.ok({"cmd": "newbattle_ok"})
    h.wait_for("the briefing", lambda: session.has_state(h, "BriefingState"), timeout=180)
    h.ok({"cmd": "close_briefing"})
    h.wait_for("the equip screen", lambda: session.has_state(h, "InventoryState"))
    session.dismiss_battle_start_overlays(h)
    h.wait_for("the first turn", lambda: (session.top_state(h) == "BattlescapeState" and session.battle_state(h).get(
        "pendingStates") == 0 and session.battle_state(h).get("side") == 0) or None)


def to_browser(gc):
    gc.ok({"cmd": "open_new_battle"})
    gc.wait_for("the new battle screen", lambda: session.has_state(gc, "NewBattleState"))
    gc.ok({"cmd": "newbattle_coop"})
    gc.wait_for("the server list", lambda: session.has_state(gc, "ServerList"))


class Battle:
    def __init__(self, p):
        self.p, self.solo = p, None

    def alone(self):
        if set(seats(self.p.host).values()) != {-1}:
            raise Bad("the units have the seats %s before CONTINUE BATTLE" % seats(self.p.host))

    def waits(self):
        p, h = self.p, self.p.host
        solo_battle(h)
        self.solo = units(h)
        self.alone()
        p.kind = "battle"
        h.ok({"cmd": "open_pause_coop"})
        h.wait_for("the host window", lambda: session.top_state(h) == "HostMenu" or None)
        p._host_lobby(False)
        for n in range(1, p.players):
            to_browser(p.seat(n))
            p.join(n)
        self.alone()
        last = p.players - 1
        if last < 2:
            return
        gc = p.seat(last)
        p.leave(last)
        h.wait_for("the window about the player who left", lambda: h.cmd({"cmd": "coop_dialog_back"}).get("ok") or None)
        to_browser(gc)
        p.rejoin(last, wait=False)
        p.wait_joined(last)
        self.alone()

    def split(self):
        p, h = self.p, self.p.host
        h.wait_for("CONTINUE BATTLE", lambda: (lambda ls: ls.get("buttonVisible") and ls.get("startEligible") and ls.get(
            "buttonText") == "CONTINUE BATTLE")(h.cmd({"cmd": "lobby_state"})) or None)
        h.ok({"cmd": "lobby_action"})
        p.wait_all("the battle", lambda gc: session.battle_state(gc).get("inBattle") and session.event_state(gc).get(
            "phase") == "Active" and session.top_state(gc) == "BattlescapeState", timeout=120)
        soldiers = [u["id"] for u in self.solo if u.get("originalFaction") == 0 and u.get("isPlayerSoldier")]
        each, over = divmod(len(soldiers), p.players)
        want, rest = {u["id"]: 0 if u.get("originalFaction") == 0 else -1 for u in self.solo}, list(soldiers)
        for n in range(1, p.players):
            mine = each + (1 if n < over else 0)
            want.update({i: n for i in rest[:mine]})
            rest = rest[mine:]
        for gc in p.all:
            got = seats(gc)
            wrong = {i: (got.get(i), seat) for i, seat in want.items() if got.get(i) != seat}
            if wrong or len(got) != len(want):
                raise Bad("%d soldiers for %d players: %s has %s, right is %s: {unit: (seat, right)} %s" % (
                    len(soldiers), p.players, gc.name, [list(got.values()).count(n) for n in range(p.players)],
                    [list(want.values()).count(n) for n in range(p.players)], wrong))

    def walk(self):
        p = self.p
        p.wait_battle_idle()
        PB.pin_aliens(p)
        taken = {(u["x"], u["y"], u["z"]) for u in units(p.host)}
        size = p.host.ok({"cmd": "find_doors", "limit": 512})
        doors = [(d["x"], d["y"]) for d in size.get("doors", [])]

        def free(x, y):
            """Open ground: nobody and no door within two tiles."""
            return (session.tile_walkable(p.host, (x, y, 0), taken)
                    and all(max(abs(x - a), abs(y - b)) > 2 for a, b in doors + [t[:2] for t in taken]))
        grounds = ((x, y) for y in range(2, size["mapSizeY"] - 2, 4) for x in range(2, size["mapSizeX"] - 4, 4)
                   if free(x, y) and free(x + 1, y))
        for n in range(1, p.players):
            x, y = next(grounds)
            unit = PB.soldiers(p.host, n)[0]
            PB.on_all(p, {"cmd": "battle_teleport_unit", "unit": unit, "x": x, "y": y, "z": 0, "dir": PB.EAST})
            p.assert_battles_equal("seat %d on open ground" % n)
            PB.order_walk(p, n, unit, (x + 1, y, 0))
            p.host.wait_for("unit %d of seat %d is at (%d, %d) on every machine" % (unit, n, x + 1, y),
                            lambda: PB.arrived(p, unit, (x + 1, y, 0)) or None, timeout=15)
        p.finish()


def main():
    wrong = []
    with party.Party("solobattle", players=GAMES, transport="tcp") as p:
        battle = Battle(p)
        for name in ("waits", "split", "walk"):
            t0, why = time.time(), ""
            try:
                getattr(battle, name)()
            except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                wrong.append(name)
            print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", name, time.time() - t0, why and ": " + why), flush=True)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
