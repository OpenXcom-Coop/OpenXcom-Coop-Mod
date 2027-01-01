"""test_battle_save_many_players.py: the save of a custom battle with three players goes on with these three, each with the
own soldiers, in whatever order they come back.

Three games in a custom battle, two soldiers for each joined player. The host saves, everybody leaves, the host loads the
save and hosts it with CO-OP in the pause menu. One line per row, in this order.

  saved      the file names the three players by seat and has the format number for more than two players (5), so that a
             build for two players refuses it. Loaded and saved once more it names the same three
  missing    the third player joins first: the lobby names the second player as missing, on both machines, and there is no
             CONTINUE BATTLE. The third player has the third place already
  stranger   the other game joins under another name: refused with "The battle has already started."
  continue   the second player joins last. CONTINUE BATTLE: on every machine each player has the same soldiers as before

With two players (OXC_PARTY_PLAYERS=2) only `saved` runs: no names in the file, and the format number of every other custom
battle (2), as always.

usage: test_battle_save_many_players.py  Exit 0 only when every row passes, else 1."""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

GAMES = 3
SAVE, AGAIN = "battle3.sav", "battle3b.sav"
STARTED = "The battle has already started."


class Bad(Exception):
    """The game did something else than the row wants."""


def lobby(gc):
    return gc.cmd({"cmd": "lobby_state"})


def soldiers(gc):
    """{seat: its soldiers} on this machine."""
    out = {}
    for u in session.battle_state(gc).get("units", []):
        if u.get("isPlayerSoldier"):
            out.setdefault(u.get("coop"), []).append(u["id"])
    return {seat: sorted(ids) for seat, ids in out.items()}


def at_main_menu(gc):
    gc.wait_for("the main menu", lambda: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
        {"cmd": "get_state"}).get("mainMenuInitPending")) or None)


class Battle:
    def __init__(self, p):
        self.p, self.before = p, None

    def file(self, name):
        with open(os.path.join(self.p.dir(0), "xcom1", name), encoding="utf-8", errors="replace") as f:
            text = f.read()
        block = re.search(r"(?m)^( *)coopBattlePlayers:\r?\n((?: *- .*\r?\n)+)", text)
        names = [line.strip()[2:] for line in block.group(2).splitlines()] if block else []
        return int(re.search(r"(?m)^saveSchema: (\d+)", text).group(1)), names

    def save(self, name):
        self.p.host.ok({"cmd": "save_game", "file": name})
        return self.file(name)

    def load(self, name):
        h = self.p.host
        h.ok({"cmd": "load_save_menu", "file": name})
        h.wait_for("the saved battle", lambda: session.top_state(h) == "BattlescapeState" or None, timeout=90)

    def saved(self):
        p = self.p
        p.start_battle(seed=1)
        self.before = soldiers(p.host)
        want = (5, list(p.names)) if p.players > 2 else (2, [])
        got = self.save(SAVE)
        for gc in p.clients + [p.host]:
            gc.ok({"cmd": "disconnect_to_menu"})
        for gc in p.all:
            at_main_menu(gc)
        self.load(SAVE)     # before the comparison: the next row starts in the loaded battle
        again = self.save(AGAIN)
        if (got, again) != (want, want):
            raise Bad("the save has (format, names) %s, loaded and saved once more %s, right is %s" % (got, again, want))

    def join(self, n):
        """This player joins, and every game that is here shows the name. In any order."""
        p, gc = self.p, self.p.seat(n)
        gc.ok({"cmd": "open_new_battle"})
        gc.wait_for("the new battle screen", lambda: session.has_state(gc, "NewBattleState"))
        gc.ok({"cmd": "newbattle_coop"})
        gc.wait_for("the server list", lambda: session.has_state(gc, "ServerList"))
        self.here.append(gc)
        p.join_start(n)

        def there():
            p._close_join_windows()
            return all(p.names[n] in str(lobby(g).get("players")) and not session.has_state(g, "Profile") for g in self.here) or None
        p.host.wait_for("%s in every lobby" % p.names[n], there, timeout=30)

    def missing(self):
        p, h = self.p, self.p.host
        p.kind, self.here = "battle", [h]
        h.ok({"cmd": "open_pause_coop"})
        h.wait_for("the host window", lambda: session.top_state(h) == "HostMenu" or None)
        p._host_lobby(False)
        self.join(2)
        time.sleep(2.5)     # longer than one refresh of the list
        for gc in self.here:
            rows = {r[0].strip(): r[1] for r in lobby(gc).get("rows") or []}
            if sorted(rows) != sorted(p.names) or rows[p.names[1]] != "MISSING" or p.names[1] not in lobby(gc)["detailsText"]:
                raise Bad("%s shows %s, %r: right is %s as MISSING" % (gc.name, rows, lobby(gc).get("detailsText"), p.names[1]))
        if lobby(h).get("buttonText") == "CONTINUE BATTLE" and lobby(h).get("buttonVisible"):
            raise Bad("CONTINUE BATTLE is offered without %s" % p.names[1])
        seat = p.seat(2).ok({"cmd": "get_coop"})["localSeat"]
        if seat != 2:
            raise Bad("%s has the seat %s, right is 2" % (p.names[2], seat))

    def stranger(self):
        p, gc = self.p, self.p.seat(1)
        p.join_start(1, name="Stranger")
        shown = gc.wait_for("the refusal", lambda: gc.cmd({"cmd": "coop_dialog_info"}).get("title") or None, timeout=20)
        end = time.time() + 20
        while STARTED not in str(shown) and time.time() < end:
            time.sleep(0.05)
            shown = gc.cmd({"cmd": "coop_dialog_info"}).get("title")
        if STARTED not in str(shown):
            raise Bad("the window says %r, right is %r" % (shown, STARTED))
        gc.ok({"cmd": "disconnect_to_menu"})
        at_main_menu(gc)

    def goes_on(self):
        p, h = self.p, self.p.host
        self.join(1)
        h.wait_for("CONTINUE BATTLE", lambda: (lambda ls: ls.get("buttonVisible") and ls.get("startEligible") and ls.get(
            "buttonText") == "CONTINUE BATTLE")(lobby(h)) or None)
        h.ok({"cmd": "lobby_action"})
        p.wait_all("the battle", lambda gc: session.battle_state(gc).get("inBattle") and session.event_state(gc).get(
            "phase") == "Active" and session.top_state(gc) == "BattlescapeState", timeout=120)
        for n, gc in enumerate(p.all):
            seat = gc.ok({"cmd": "get_coop"})["localSeat"]
            if seat != n or soldiers(gc) != self.before:
                raise Bad("%s has the seat %s and the soldiers {seat: ids} %s, right is seat %d and %s" % (
                    p.names[n], seat, soldiers(gc), n, self.before))
        p.finish()


def main():
    wrong = []
    with party.Party("battlesave", players=GAMES, transport="tcp") as p:
        battle = Battle(p)
        rows = (("saved", battle.saved), ("missing", battle.missing), ("stranger", battle.stranger), ("continue", battle.goes_on))
        for name, row in rows[:1] if p.players == 2 else rows:
            t0, why = time.time(), ""
            try:
                row()
            except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:900])
                wrong.append(name)
            print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", name, time.time() - t0, why and ": " + why), flush=True)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
