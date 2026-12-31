"""Three players in a SHARED campaign: the host saves and quits while player 3 is missing, and everybody comes back to that
save later.

  save      the host's waiting window has SAVE & QUIT. The save holds all three names in their old order.
  half      the host opens the save again and only player 2 is there: RESUME is not possible, and the lobby names player 3
            as missing.
  stranger  somebody with another name is told that this name is not a player of the campaign and does not get in.
  resume    player 3 is there: RESUME works, everybody has the old seat, the old soldiers and one world.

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


def lobby(gc):
    return gc.cmd({"cmd": "lobby_state"})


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

    h = p.host
    h.ok({"cmd": "load_save_menu", "file": SAVE + ".sav"})
    h.wait_for("the host window", lambda: session.has_state(h, "HostMenu"))
    p._host_lobby(True)
    for n in range(1, last):
        p.join(n)
        p.ready()
    state = lobby(h)
    r.cell("half-no_resume", state.get("startEligible") is False, {k: state.get(k) for k in ("startEligible", "players", "detailsText", "buttonText")})
    r.cell("half-the_missing_name", p.names[last] in str(state.get("detailsText")) + str(state.get("players")), state)

    gc = p._new_game(last)
    p._to_menu(gc)
    gc.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": p.key, "player": "Stranger", "campaign": True})
    refused = L.wait(lambda: "not a player" in str(gc.cmd({"cmd": "coop_dialog_info"}).get("title")), 20.0)
    r.cell("stranger-is_refused", refused, {"stack": L.stack(gc), "window": L.window(gc), "lobby": lobby(h).get("players")})
    gc.cmd({"cmd": "coop_dialog_back"})
    L.wait(lambda: L.stack(gc)[-1:] == ["MainMenuState"], 10.0)

    p._games[last] = gc
    p.join(last)
    p.ready()
    h.wait_for("RESUME is possible", lambda: lobby(h).get("startEligible") or None, timeout=20)
    h.ok({"cmd": "lobby_action"})
    p._come_in(p.clients)
    p.wait_all("everybody on the globe", lambda gc: L.stack(gc) == ["GeoscapeState"])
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
