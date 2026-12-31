"""Three players in a SHARED campaign: the host saves and quits while player 3 is missing, and everybody comes back to that
save later.

  save      the host's waiting window has SAVE & QUIT. The save holds all three names in their old order, and player 2 reads
            that the game has ended.
  resume    the host opens the save, both players join: everybody has the old seat, the old soldiers and one world.

What the lobby of a save says while a player is missing is test_resume_many_players.py.

Run:  python tools/coop_test/test_party_save_missing.py
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402
import yaml  # noqa: E402

GAMES = 3
SAVE = "one_missing"


def owners(gc):
    return {s["id"]: s.get("owner") for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def saved_names(path):
    with open(path, encoding="utf-8") as f:
        return next(yaml.safe_load_all(f)).get("coopPlayers")


def run(r, p):
    last = p.players - 1
    p.start_campaign("shared")
    p.slow_clock()
    before, mine = L.screens(p), owners(p.host)
    p.drop(last)
    L.missing(r, "save", p, before, last)
    session.click_widget_ready(p.host, "SAVE & QUIT")
    p.host.wait_for("the list of saves", lambda: L.stack(p.host)[-1:] == ["ListSaveState"] or None, timeout=15)
    p.host.ok({"cmd": "list_save_confirm", "name": SAVE})
    r.cell("save-the_host_is_out", L.wait(lambda: L.stack(p.host) == ["MainMenuState"], 30.0), L.stack(p.host))
    path = os.path.join(p.dir(0), "xcom1", SAVE + ".sav")
    names = saved_names(path) if os.path.exists(path) else None
    r.cell("save-all_names_are_in_it", names == list(p.names), names)
    for n in range(1, last):        # who was still there reads that the game has ended
        gc = p.seat(n)
        r.cell("save-seat_%d_is_told" % n, L.wait(lambda gc=gc: L.window(gc).get("code") == 21, 30.0), L.window(gc) or L.stack(gc))
        gc.cmd({"cmd": "coop_dialog_back"})
        gc.wait_for("the main menu", lambda gc=gc: L.stack(gc) == ["MainMenuState"] or None, timeout=20)

    gc = p._new_game(last)
    p._to_menu(gc)
    p._games[last] = gc
    p.resume(SAVE + ".sav")
    p.wait_all("everybody on the globe", lambda g: L.stack(g) == ["GeoscapeState"])
    for n in range(1, p.players):
        L.seat_is_kept(r, "resume-seat_%d" % n, p, n)
    r.cell("resume-same_soldiers", all(owners(g) == mine for g in p.all), {p.seat_of(g): owners(g) for g in p.all})
    L.world_equal(r, "resume", p)


def main():
    r = L.Rows("test_party_save_missing")
    with party.Party("save_missing", players=GAMES, transport="tcp") as p:
        r.run("save_missing", run, r, p)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
