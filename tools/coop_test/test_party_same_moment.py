"""Three players: player 3's game is gone in the same moment in which the host starts something. The host's game stands still
for that moment, so it reads the press of its player and the end of the connection in one go.

  start_shared, start_separate   the host says yes to START CAMPAIGN. The campaign begins with the players who are in it:
             without player 3 when the host read the leave first, else it waits for player 3.
  resume     the host presses RESUME in the lobby of a save.
  battle     the host presses OK on the settings of a custom battle.
  land       the host says yes to a landing in a SHARED campaign.
  quit       player 3 is on its way back and loads the world when the host presses SAVE & QUIT. Both clients read that the game
             has ended, player 3 does not go into the old world, and the save brings all three back.

Every other row ends with everybody in the same game, one equal copy, and nobody reads a waiting window.

Run:  python tools/coop_test/test_party_same_moment.py [row ...]
Exit 0 = pass, 1 = fail.
"""
import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import session  # noqa: E402

GAMES = 3
LAST = GAMES - 1
GLOBE = "GeoscapeState"
LEFT = 572       # "... has left the server"
LOST = 21        # "Server connection lost"


def at_once(p, press):
    """The host's command and the end of player 3's game reach the host in the same moment. Returns the host's answer."""
    got = []
    p.freeze(0)
    sender = threading.Thread(target=lambda: got.append(p.host.cmd(press)))
    sender.start()
    p.drop(LAST)
    L.wait(lambda: False, 0.3)
    p.thaw(0)
    sender.join(30)
    return got[0] if got else None


def comes_back(r, row, p, top):
    """player 3 joins again, and everybody ends on the screen `top`"""
    L.wait(lambda: L.states(p).get(LAST) == "gone", 20.0)
    r.cell(row + "-the_host_knows", L.states(p).get(LAST) == "gone", {"states": L.states(p), "stacks": L.screens(p)})
    p.rejoin(LAST, wait=False)

    def there():
        L.close_join_windows(p)
        for gc in p.all:
            if L.stack(gc)[-1:] == ["BriefingState"]:
                session.dismiss_client_briefing(gc) if gc is not p.host else gc.cmd({"cmd": "click_widget", "match": "ok"})
        return all(L.stack(gc)[-1:] == [top] for gc in p.all)
    r.cell(row + "-goes_on_for_all", L.wait(there, 90.0, 0.2),
           {"stacks": L.screens(p), "windows": {p.seat_of(gc): L.window(gc) for gc in p.all}, "states": L.states(p)})
    r.cell(row + "-everybody_plays", set(L.states(p).values()) == {"playing"}, L.states(p))


def row_start(r, row, p):
    kind = row.split("_")[1]
    p.lobby(kind)
    p.ready()
    h = p.host
    h.wait_for("START is possible", lambda: h.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    h.ok({"cmd": "lobby_action"})
    h.wait_for("the question whether to start", lambda: L.stack(h)[-1:] == ["ConfirmStartCampaignState"] or None)
    answer = at_once(p, {"cmd": "lobby_confirm_ok"})
    L.wait(lambda: L.states(p).get(LAST) in (None, "gone"), 20.0)
    if not (answer or {}).get("clicked"):       # the window about the leave lies on the question: the host closes it and presses again
        r.cell(row + "-the_question_is_still_there", L.window(h).get("code") == LEFT and "ConfirmStartCampaignState" in L.stack(h),
               {"stack": L.stack(h), "window": L.window(h)})
        h.ok({"cmd": "coop_dialog_back"})
        h.wait_for("the question on top", lambda: L.stack(h)[-1:] == ["ConfirmStartCampaignState"] or None)
        h.ok({"cmd": "lobby_confirm_ok"})
    kept = L.states(p).get(LAST) == "gone"
    print("  the host answered %s, the campaign %s player 3" % (answer, "waits for" if kept else "has no"), flush=True)
    if kept:
        p.rejoin(LAST, wait=False)
    here = range(GAMES if kept else LAST)
    for n in here if kind == "separate" else [0]:
        up = L.wait(lambda n=n: (L.close_join_windows(p), L.stack(p.seat(n))[-1:] == ["BuildNewBaseState"])[1], 60.0, 0.2)
        if not r.cell(row + "-player_%d_picks_a_site" % (n + 1), up, {"stacks": L.screens(p), "windows": {
                p.seat_of(gc): L.window(gc) for gc in p.all}, "states": L.states(p)}):
            return
        p._place(n)

    def globe():
        L.close_join_windows(p)
        for gc in p.all:
            if L.window(gc).get("code") in (party.WAIT_START, party.WAIT_RESUME) and "BEGIN" in " ".join(L.window(gc)["buttons"]).upper():
                gc.cmd({"cmd": "coop_dialog_back"})
        return all(L.stack(gc) == [GLOBE] for gc in p.all)
    r.cell(row + "-begins_for_all", L.wait(globe, 90.0, 0.2),
           {"stacks": L.screens(p), "windows": {p.seat_of(gc): L.window(gc) for gc in p.all}, "states": L.states(p)})
    r.cell(row + "-everybody_plays", sorted(L.states(p)) == list(here) and set(L.states(p).values()) == {"playing"}, L.states(p))
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def row_resume(r, row, p):
    p.start_campaign("shared")
    p.slow_clock()
    p.host.ok({"cmd": "save_game", "file": "moment.sav"})
    games = p.clients + [p.host]
    for gc in games:
        gc.ok({"cmd": "disconnect_to_menu"})
    for gc in games:
        gc.wait_for("the main menu", lambda gc=gc: L.stack(gc) == ["MainMenuState"] or None)
    p.open_save("moment.sav")
    for n in range(1, GAMES):
        p.join(n)
    p.ready()
    p.host.wait_for("RESUME is possible", lambda: p.host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    print("  the host answered %s" % at_once(p, {"cmd": "lobby_action"}), flush=True)
    if L.wait(lambda: L.states(p).get(LAST) == "gone", 20.0) and "LobbyMenu" in L.stack(p.host):
        print("  the host read the leave first: no RESUME without player 3", flush=True)
        p.rejoin(LAST, wait=False)
        p.wait_joined(LAST)
        p.ready()
        p.press_resume()
    else:
        comes_back(r, row, p, GLOBE)
    r.cell(row + "-one_screen", all(L.stack(gc) == [GLOBE] for gc in p.all), L.screens(p))
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def row_battle(r, row, p):
    p.lobby("battle")
    p.ready()
    p.press_start()
    h = p.host
    h.cmd({"cmd": "newbattle_mission", "type": PB.MISSION})
    for n in range(1, GAMES):
        h.ok({"cmd": "newbattle_seat_soldier", "seat": n, "index": n})
    h.ok({"cmd": "set_seed", "seed": 1})
    print("  the host answered %s" % at_once(p, {"cmd": "newbattle_ok"}), flush=True)
    L.wait(lambda: False, 5.0)
    print("  then: %s %s" % (L.states(p), L.screens(p)), flush=True)
    if L.states(p).get(LAST) == "gone":
        comes_back(r, row, p, "InventoryState")
    r.cell(row + "-in_a_battle", all(session.battle_state(gc).get("inBattle") for gc in p.all), L.screens(p))
    L.battle_equal(r, row, p)


def row_land(r, row, p):
    p.start_campaign("shared")
    p.slow_clock()
    ok = p.host.ok

    def landing(req):       # the last step of land(): the host's yes
        return at_once(p, req) if req.get("cmd") == "confirm_landing" else ok(req)
    p.host.ok = landing
    p.land({n: 2 for n in range(GAMES)}, seed=1, enter=False)
    p.host.ok = ok
    L.wait(lambda: False, 5.0)
    print("  then: %s %s" % (L.states(p), L.screens(p)), flush=True)
    comes_back(r, row, p, "InventoryState")
    r.cell(row + "-in_a_battle", all(session.battle_state(gc).get("inBattle") for gc in p.all), L.screens(p))
    L.battle_equal(r, row, p)


def row_quit(r, row, p):
    p.start_campaign("shared")
    p.slow_clock()
    h = p.host
    p.drop(LAST)
    L.wait(lambda: L.states(p).get(LAST) == "gone" and L.window(h).get("buttons"), 30.0)
    back = p._games[LAST] = p._new_game(LAST)
    p._to_menu(back)
    back.ok({"cmd": "hold_world_load", "on": True})
    p.join_start(LAST)
    loads = L.wait(lambda: (L.close_join_windows(p), L.states(p).get(LAST) == "loading")[1], 30.0)
    r.cell(row + "-player_3_loads", loads, {"states": L.states(p), "stacks": L.screens(p)})
    session.click_widget_ready(h, "SAVE & QUIT")
    h.wait_for("the list of saves", lambda: L.stack(h)[-1:] == ["ListSaveState"] or None, timeout=15)
    h.ok({"cmd": "list_save_confirm", "name": "moment_quit"})
    r.cell(row + "-the_host_is_out", L.wait(lambda: L.stack(h) == ["MainMenuState"], 30.0), L.stack(h))
    back.ok({"cmd": "hold_world_load", "on": False})
    for gc in p.clients:
        n = p.seat_of(gc)
        r.cell(row + "-seat_%d_is_told" % n, L.wait(lambda gc=gc: L.window(gc).get("code") == LOST, 30.0), {"window": L.window(gc), "stack": L.stack(gc)})
        gc.cmd({"cmd": "coop_dialog_back"})
        L.wait(lambda: False, 2.0)
        r.cell(row + "-seat_%d_ends_at_the_menu" % n, L.stack(gc) == ["MainMenuState"], L.stack(gc))
    p.open_save("moment_quit.sav")
    for n in range(1, GAMES):
        p.join(n)
    p.ready()
    p.press_resume()
    r.cell(row + "-all_are_back", all(L.stack(gc) == [GLOBE] for gc in p.all), L.screens(p))
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


ROWS = {"quit": row_quit, "start_shared": row_start, "start_separate": row_start, "resume": row_resume, "battle": row_battle, "land": row_land}


def main():
    r = L.Rows("test_party_same_moment")
    for name in [n for n in ROWS if n in sys.argv[1:]] or list(ROWS):
        def one(row=name):
            with party.Party("moment_" + row, players=GAMES, transport="tcp") as p:
                ROWS[row](r, row, p)
        r.run(name, one)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
