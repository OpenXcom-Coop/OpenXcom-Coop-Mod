"""Three players: the host saves and quits while player 3 is missing, and everybody comes back to that save later.

  shared, separate   on the globe of a campaign.
  mission            in a battle of a SHARED campaign, after every player has walked a soldier.
  custom             in a custom battle.

In every row the host's waiting window has SAVE & QUIT, the save holds all three names in their old order, and player 2
reads that the game has ended. Then the host opens the save and both players join: everybody has the old seat and the old
soldiers, at the places where they stood, and all copies are equal.

What the lobby of a save says while a player is missing is in test_resume_many_players.py and
test_battle_save_many_players.py.

Run:  python tools/coop_test/test_party_save_missing.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
import test_battle_save_many_players as SB  # noqa: E402

GAMES = 3
LAST = GAMES - 1
SAVE = "one_missing"
GLOBE, MAP = "GeoscapeState", "BattlescapeState"


def owners(gc):
    return {s["id"]: s.get("owner") for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def places(gc):
    """{seat: {soldier: where it stands}}"""
    return {n: {uid: PB.pos(gc, uid) for uid in PB.soldiers(gc, n)} for n in range(GAMES)}


def saved_names(path):
    """The names of the players in the head of the file, a custom battle has its own list."""
    with open(path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    for key in ("coopPlayers", "coopBattlePlayers"):
        block = re.search(r"(?m)^( *)%s:\r?\n((?: *- .*\r?\n)+)" % key, text)
        if block:
            return [line.strip()[2:] for line in block.group(2).splitlines()]
    return None


def saves_and_quits(r, row, p):
    """player 3 is gone, the host saves and quits. Ends with everybody at the main menu, player 3 with a new game."""
    before = L.screens(p)
    p.drop(LAST)
    L.missing(r, row + "-save", p, before, LAST)
    session.click_widget_ready(p.host, "SAVE & QUIT")
    p.host.wait_for("the list of saves", lambda: L.stack(p.host)[-1:] == ["ListSaveState"] or None, timeout=15)
    p.host.ok({"cmd": "list_save_confirm", "name": SAVE})
    r.cell(row + "-save-the_host_is_out", L.wait(lambda: L.stack(p.host) == ["MainMenuState"], 30.0), L.stack(p.host))
    path = os.path.join(p.dir(0), "xcom1", SAVE + ".sav")
    names = saved_names(path) if os.path.exists(path) else None
    r.cell(row + "-save-all_names_are_in_it", names == list(p.names), names)
    for n in range(1, LAST):        # who was still there reads that the game has ended
        gc = p.seat(n)
        r.cell(row + "-save-seat_%d_is_told" % n, L.wait(lambda gc=gc: L.window(gc).get("code") == 21, 30.0), L.window(gc) or L.stack(gc))
        gc.cmd({"cmd": "coop_dialog_back"})
        gc.wait_for("the main menu", lambda gc=gc: L.stack(gc) == ["MainMenuState"] or None, timeout=20)
    gc = p._new_game(LAST)
    p._to_menu(gc)
    p._games[LAST] = gc


def same(r, row, p, what, now, before):
    for n in range(1, GAMES):
        L.seat_is_kept(r, "%s-resume-seat_%d" % (row, n), p, n)
    r.cell(row + "-resume-same_" + what, all(v == before for v in now.values()), {"before": before, "now": now})


def row_globe(r, row, p):
    p.start_campaign(row)
    p.slow_clock()
    mine = owners(p.host)
    saves_and_quits(r, row, p)
    p.resume(SAVE + ".sav")
    p.wait_all("everybody on the globe", lambda g: L.stack(g) == [GLOBE])
    same(r, row, p, "soldiers", {p.seat_of(g): owners(g) for g in p.all}, mine)
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def everybody_walks(r, row, p):
    r.cell(row + "-everybody_walks", all([bool(PB.step(p, n)) for n in range(GAMES)]), L.screens(p))
    L.battle_equal(r, row, p)


def row_mission(r, row, p):
    p.start_campaign("shared")
    p.slow_clock()
    p.land({n: 2 for n in range(GAMES)}, seed=1)
    L.pin_aliens(p)
    everybody_walks(r, row + "-before", p)
    stood = places(p.host)
    saves_and_quits(r, row, p)
    p.resume(SAVE + ".sav")
    p.wait_all("everybody in the battle", lambda g: L.stack(g)[-1:] == [MAP])
    same(r, row, p, "places", {p.seat_of(g): places(g) for g in p.all}, stood)
    everybody_walks(r, row + "-resume", p)


def row_custom(r, row, p):
    p.start_battle(mission=PB.MISSION, seed=1)
    L.pin_aliens(p)
    everybody_walks(r, row + "-before", p)
    stood, battle = places(p.host), SB.Battle(p)
    battle.before = SB.soldiers(p.host)
    saves_and_quits(r, row, p)
    battle.load(SAVE + ".sav")
    battle.missing()        # player 3 joins first, then player 2
    battle.join(1)
    p.host.wait_for("CONTINUE BATTLE", lambda: (lambda ls: ls.get("buttonVisible") and ls.get("startEligible"))(
        p.host.cmd({"cmd": "lobby_state"})) or None, timeout=30)
    p.host.ok({"cmd": "lobby_action"})
    p.wait_all("everybody in the battle", lambda g: L.stack(g)[-1:] == [MAP] and session.battle_state(g).get("phase") == "Active", timeout=90)
    same(r, row, p, "places", {p.seat_of(g): places(g) for g in p.all}, stood)
    everybody_walks(r, row + "-resume", p)


ROWS = {"shared": row_globe, "separate": row_globe, "mission": row_mission, "custom": row_custom}


def main():
    r = L.Rows("test_party_save_missing")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        def one(row=name):
            with party.Party("save_missing_" + row, players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
                ROWS[row](r, row, p)
        r.run(name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
