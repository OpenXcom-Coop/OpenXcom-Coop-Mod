"""test_custom_battle_many_squads.py: in a custom battle of three players everybody brings soldiers of its own.

Three games. The host chooses the battle and locks its craft with one soldier on it. Then each of the two others opens
EQUIP CRAFT in the lobby and keeps one soldier on its own craft.

  settings   only the host has the battle settings: the others have no button for them, and EQUIP CRAFT only after the host
             has locked the craft. Opening EQUIP CRAFT takes back the READY of that player and of nobody else
  start      with one player not READY the host's OK starts nothing and names exactly that player
  squads     the battle has three soldiers on every machine, one for each seat, and each has the name it had on the craft of
             the player who brought it
  equip      the host waits for the equip screens of all three
  one_world  all three machines hold the same battle, nothing was repaired

Exit 0 only when every row passes, else 1."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from test_skirmish_client_squad import craft_crew, keep_one  # noqa: E402

GAMES = 3
CONFIRM_EQUIP_CRAFT, NOT_READY = 557, 571       # the host's question before it locks the craft, and the window at OK


class Bad(Exception):
    """The game did something else than the row wants."""


def lobby(gc):
    return gc.ok({"cmd": "lobby_state"})


def marks(gc):
    return {row[0]: row[1] for row in lobby(gc).get("rows") or []}


def kept_name(gc):
    """The name of the one soldier on this machine's craft."""
    crew = craft_crew(gc)[2]
    return [s["name"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"] if s["id"] in crew]


class Squads:
    def __init__(self, p):
        self.p, self.names = p, {}

    def settings(self):
        p, h = self.p, self.p.host
        for gc in p.clients:
            if lobby(gc)["buttonVisible"]:
                raise Bad("%s has the button %s before the host has locked the craft" % (gc.name, lobby(gc)["buttonText"]))
        h.ok({"cmd": "lobby_action"})
        h.wait_for("the battle settings", lambda: session.top_state(h) == "NewBattleState" or None)
        h.ok({"cmd": "newbattle_equip"})
        h.wait_for("the question about the craft",
                   lambda: h.cmd({"cmd": "coop_dialog_info"}).get("code") == CONFIRM_EQUIP_CRAFT or None)
        h.ok({"cmd": "coop_dialog_yes"})
        h.wait_for("the host's craft", lambda: session.has_state(h, "CraftInfoState"))
        keep_one(h, "host")
        self.names[0] = kept_name(h)
        h.ok({"cmd": "dismiss_popup"})
        h.wait_for("the battle settings again", lambda: session.top_state(h) == "NewBattleState" or None)
        for gc in p.clients:
            gc.wait_for("EQUIP CRAFT", lambda gc=gc: lobby(gc)["buttonVisible"] or None)
        for n in range(1, p.players):
            gc = p.seat(n)
            others = [m for m in range(1, p.players) if m != n]
            for m in range(1, p.players):
                p.seat(m).ok({"cmd": "auto_ready", "on": False})
                p.seat(m).ok({"cmd": "press_ready"})
            everybody = {p.names[m]: "READY" for m in range(1, p.players)}
            p.wait_all("both READY", lambda g: g is p.host or everybody.items() <= marks(g).items())
            gc.ok({"cmd": "lobby_action"})
            gc.wait_for("the craft of %s" % gc.name, lambda gc=gc: session.has_state(gc, "CraftInfoState"))
            keep_one(gc, gc.name)
            self.names[n] = kept_name(gc)
            gc.ok({"cmd": "dismiss_popup"})
            gc.wait_for("the lobby", lambda gc=gc: session.top_state(gc) == "LobbyMenu" or None)
            time.sleep(1.5)     # the squad goes to the host twice in a second
            want = {p.names[n]: "NOT READY"}
            want.update({p.names[m]: "READY" for m in others})
            p.wait_all("the marks %s" % want, lambda g: g is p.host or want.items() <= marks(g).items(), timeout=5)

    def start(self):
        p, h, late = self.p, self.p.host, self.p.players - 1
        for n in range(1, p.players):
            p.seat(n).ok({"cmd": "press_ready", "on": n != late})
        h.ok({"cmd": "auto_ready", "on": False})
        h.ok({"cmd": "press_ready"})
        time.sleep(1)
        h.ok({"cmd": "newbattle_ok"})
        info = h.wait_for("the window about READY", lambda: (lambda d: d if d.get("code") == NOT_READY else None)(
            h.cmd({"cmd": "coop_dialog_info"})))
        named = [name for name in p.names if name in info["title"]]
        if named != [p.names[late]]:
            raise Bad("the window names %s, right is %s: %r" % (named, p.names[late], info["title"]))
        h.ok({"cmd": "coop_dialog_back"})
        h.wait_for("the battle settings", lambda: session.top_state(h) == "NewBattleState" or None)

    def squads(self):
        p = self.p
        for gc in p.all:
            gc.ok({"cmd": "auto_ready", "on": True})
        p.host.ok({"cmd": "newbattle_ok"})
        p.enter_battle()
        for gc in p.all:
            units = [u for u in gc.ok({"cmd": "battle_state"})["units"] if u.get("faction") == 0 and not u.get("isOut")]
            got = {seat: [u["name"] for u in units if u.get("coop") == seat] for seat in range(p.players)}
            if got != self.names or len(units) != p.players:
                raise Bad("%s has %d soldiers, by seat %s, the players brought %s" % (gc.name, len(units), got, self.names))

    def equip(self):
        counted = (self.p.host.ok({"cmd": "event_state"}).get("equip") or {}).get("counted") or []
        if counted[:self.p.players] != [True] * self.p.players:
            raise Bad("the host counted these seats at the equip screens: %s" % counted)

    def one_world(self):
        self.p.finish()


def main():
    wrong = []
    with party.Party("squadsmany", players=GAMES) as p:
        p.lobby("battle")
        cells = Squads(p)
        for name in ("settings", "start", "squads", "equip", "one_world"):
            t0, why = time.time(), ""
            try:
                getattr(cells, name)()
            except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                wrong.append(name)
            print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", name, time.time() - t0, why and ": " + why), flush=True)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
