"""test_missing_player_window.py: a player who stays reads whom the game waits for.

Two games and a third player, Carl, who only has a row in the host's table of players (player_row). The host tells the real
client about that row with its normal message, so the client's window opens and closes by itself. One boot with a Separate
campaign, one with a custom battle.

  start         Carl loads together with everybody at a start: that is no wait, no window opens.
  gone          Carl loses the connection while the client is in a base's soldier list. The window lies over the list, names
                Carl and nobody else, and has one button, Disconnect.
  loading       Carl is back and loads: the same window says so.
  back          Carl plays again: the window closes by itself, the soldier list is still there.
  two           Carl is gone and Dora loads: one window, one line for each.
  question      Disconnect asks first. NO goes back to the window. Carl comes back while the question is open: both close.
  leaves        the client presses Disconnect and YES while Carl is missing. The host's window names both.
  returns       the client comes back, Carl does not: the host's window names Carl alone and has no RESUME, the client's
                window names Carl. Carl comes back: RESUME is there, and the client waits for the host.
  host_leaves   the host's game ends while the window is open: the client reads that the connection is lost.
  walk          battle: Carl leaves while a soldier of the host walks. The window waits until the client has shown the walk.
  left          battle: a player who left with Disconnect "has left the battle".
  repair        battle: the host sends Carl a fresh copy, the client reads that the battle is repaired with Carl.
  equal         battle: afterwards both games have the same battle.

One EVIDENCE line and one PASS / FAIL line per cell. Exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_missing_player_window.py [globe] [battle]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drop_fixture as D  # noqa: E402
import party_leave as L  # noqa: E402
import repro_atom_walk as RAW  # noqa: E402
import session  # noqa: E402
import test_delta_core as DC  # noqa: E402
import test_rejoin_battle_screens as RB  # noqa: E402
import test_rejoin_globe_screens as RG  # noqa: E402
import test_seat_pacing as SP  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402

GLOBE_KEY, BATTLE_KEY = "48651", "48652"
WAIT, GLOBE = "CoopState", "GeoscapeState"
QUIET_S = 2.5           # how long nothing may open
cell, wait = RG.cell, RG.wait


def row(host, name, state, **more):
    host.ok({"cmd": "player_row", "name": name, "state": state, **more})


def says(gc, *parts):
    """the window on top has these parts of text, and names nobody but the players in them"""
    title = (L.window(gc).get("title") or "").replace("\n", " ")
    others = [n for n in ("Carl", "Dora", "ClientPlayer", "HostPlayer") if n in title and not any(n in p for p in parts)]
    return all(p in title for p in parts) and not others


def reads(name, gc, *parts, under=None, buttons=("DISCONNECT",)):
    up = wait(lambda: says(gc, *parts), 10.0)
    w = L.window(gc)
    ok = up and [b.upper() for b in w.get("buttons", [])] == list(buttons)
    cell(name, ok and (under is None or D.stk(gc) == under + [WAIT]), {"window": w, "want": parts, "stack": D.stk(gc), "under": under})


def closes(name, gc, stack):
    cell(name, wait(lambda: D.stk(gc) == stack, 10.0), {"stack": D.stk(gc), "want": stack, "window": L.window(gc)})


def globe():
    g = RG.Globe(GLOBE_KEY)
    try:
        g.boot()
        session.new_campaign(g.host, g.client, port=g.key, campaign_mode="coop")
        host, client = g.host, g.client
        row(host, "Carl", "playing")
        before = D.stk(client)
        row(host, "Carl", "loading")
        cell("start-no_window", not wait(lambda: D.stk(client) != before, QUIET_S), {"stack": D.stk(client)})
        row(host, "Carl", "playing")

        client.ok({"cmd": "open_soldiers", "base": "ClientBase"})
        wait(lambda: D.top(client) == "SoldiersState", 5.0)
        under = D.stk(client)
        row(host, "Carl", "gone")
        reads("gone", client, "Waiting for Carl to reconnect", under=under)
        row(host, "Carl", "loading")
        reads("loading", client, "Waiting for Carl to load", under=under)
        row(host, "Carl", "playing")
        closes("back", client, under)

        row(host, "Dora", "playing")
        row(host, "Carl", "gone")
        row(host, "Dora", "gone")
        reads("two-both_gone", client, "Waiting for Carl and Dora to reconnect", under=under)
        row(host, "Dora", "loading")
        reads("two", client, "Waiting for Carl to reconnect", "Waiting for Dora to load", under=under)
        row(host, "Dora", "playing")
        reads("two-one_is_back", client, "Waiting for Carl to reconnect", under=under)

        D.real_click(client, "Disconnect", 5.0)
        asked = wait(lambda: D.stk(client) == under + [WAIT, WAIT], 5.0)
        D.real_click(client, "NO", 5.0)
        cell("question-no", asked and wait(lambda: D.stk(client) == under + [WAIT], 5.0), {"asked": asked, "stack": D.stk(client)})
        D.real_click(client, "Disconnect", 5.0)
        asked = wait(lambda: D.stk(client) == under + [WAIT, WAIT], 5.0)
        row(host, "Carl", "playing")
        closes("question-closes_too", client, under)

        row(host, "Dora", "free")       # a player without a game counts as gone once no real one is there
        row(host, "Carl", "gone")
        wait(lambda: D.stk(client) == under + [WAIT], 5.0)
        D.real_click(client, "Disconnect", 5.0)
        wait(lambda: D.stk(client) == under + [WAIT, WAIT], 5.0)
        D.real_click(client, "YES", 5.0)
        out = wait(lambda: D.stk(client) == ["MainMenuState"], 15.0)
        cell("leaves-main_menu", out, D.stk(client))
        reads("leaves-host_names_both", host, "ClientPlayer and Carl", buttons=("SAVE & QUIT", "ABANDON GAME"))

        g.gone.append(client)
        client.kill()
        client = g.client = GameClient("client2", 3, make_user_dir("missing_window_client2"))
        rec = D.rejoin(host, client, g.key, "ClientPlayer", ack_s=5.0)
        reads("returns-host_waits_for_the_other", host, "Waiting for Carl to reconnect", buttons=("SAVE & QUIT", "ABANDON GAME"))
        reads("returns-client_reads_it_too", client, "Waiting for Carl to reconnect", buttons=())
        row(host, "Carl", "playing")
        reads("returns-resume_is_there", host, "All players connected", buttons=("RESUME",))
        reads("returns-client_waits_for_the_host", client, "Waiting for host to resume the game", buttons=())
        D.real_click(host, "RESUME")
        cell("returns-goes_on", wait(lambda: D.stk(host) == D.stk(client) == [GLOBE], 15.0),
             {"host": D.stk(host), "client": D.stk(client), "t68": rec["t68"]})

        row(host, "Carl", "gone")
        reads("host_leaves-waits", client, "Waiting for Carl to reconnect")
        g.gone.append(host)
        host.kill()
        told = wait(lambda: L.window(client).get("code") == 21, 30.0)
        client.cmd({"cmd": "coop_dialog_back"})
        cell("host_leaves-is_told", told and wait(lambda: D.stk(client) == ["MainMenuState"], 15.0), {"told": told, "stack": D.stk(client)})
    finally:
        g.shut()


def battle():
    b = RB.Battle()
    host, client = b.host, b.client
    try:
        RAW.bring_up_lobby(host, client, BATTLE_KEY)
        session.bring_up_to_briefings(host, client, {}, pre_ok=lambda gc: gc.ok({"cmd": "set_seed", "seed": RB.SEED}))
        session.briefings_to_battlescape(host, client)
        row(host, "Carl", "playing")

        (x, y, z), way = DC.BURNFLOOR_H_TILE, DC.BURNFLOOR_H_DIR     # open ground on this map
        session.place_deterministic(host, client, [{"cmd": "battle_teleport_unit", "unit": RB.H, "x": x, "y": y, "z": z, "dir": way}], what="walk")
        DC.tu_both(host, client, RB.H)
        SP.tab_select(host, RB.H)
        prev, before, dest = session.walk_action_id(host), D.stk(client), DC.BURNFLOOR_WALK_DEST
        SP.real_click_walk(host, dest)
        host.wait_for("the walk", lambda: session.walk_action_id(host) != prev or None, timeout=10)
        row(host, "Carl", "gone", byChoice=True)
        seen, up = [], False
        end = time.monotonic() + 30.0
        while time.monotonic() < end and not up:
            up = D.stk(client) == before + [WAIT]
            e = session.event_state(client)
            seen.append([up, e.get("ghostQueueDepth"), list(session.pos_of(session.unit_of(client, RB.H)))])
        shown = up and seen[-1][1] == 0 and seen[-1][2] == list(dest)
        cell("walk-window_after_the_walk", shown and len(seen) > 1 and seen[0][0] is False, {"first": seen[:2], "last": seen[-2:], "dest": dest, "polls": len(seen)})
        reads("left", client, "Carl has left the battle. Waiting for them to reconnect", under=before)
        row(host, "Carl", "loading")
        reads("left-loads", client, "Waiting for Carl to load", under=before)
        row(host, "Carl", "playing")
        closes("left-back", client, before)

        row(host, "Carl", "loading", repair=True)
        reads("repair", client, "Repairing the battle with Carl", under=before)
        row(host, "Carl", "playing")
        closes("repair-back", client, before)
        b.one_battle("equal")
    finally:
        b.shut()


def main():
    want = sys.argv[1:] or ["globe", "battle"]
    crash0 = session._crash_log_snapshot()
    for name, part in (("globe", globe), ("battle", battle)):
        if name in want:
            try:
                part()
            except Exception as e:  # noqa: BLE001 - a part that breaks off has failed, the next one still runs
                cell(name + "-reached_its_end", False, "%s: %s" % (type(e).__name__, str(e)[:600]))
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no_crash_log", not new, new)
    print("test_missing_player_window %s: %s" % ("FAIL" if RG.fails else "PASS", " ".join(RG.fails) or "every cell"), flush=True)
    sys.exit(2 if RG.fails else 0)


if __name__ == "__main__":
    main()
