"""The default of "Enable XCOM Equipment for Aliens in PVP" is off (issue #412). With it off the player who plays the
aliens gets no equipment screen before a PvP battle, with either player hosting. A player who turns it on in the options
gets the shared pile, the setting is kept over a restart, and Restore Defaults turns it off again.

Every battle is New Battle STR_SMALL_SCOUT, set_seed 1 (test_alien_equip's drive); its alien seat owns one alien with an
inventory, so with the option on that seat always has something to equip.

Boot new_install (key 49082): both games start with an empty user folder, so each writes its settings file from the
defaults. The client plays the aliens (gamemode 2).
  new_install_is_off      option_off_on_both (the player's own value and the session's value before any session),
                          settings_file_off_on_both
  alien_client_no_screen  session_off_on_both, only_xcom_counted, alien_sees_turn_screen (the Turn 1 screen is on top, no
                          InventoryState), xcom_equips
Boot alien_host (key 49083): both settings files exist and do not name the option, as after an update from a version
without it. The host plays the aliens (gamemode 3).
  missing_setting_is_off  option_off_on_both
  alien_host_no_screen    the cells of alien_client_no_screen
Boot turned_on (key 49078): the host starts with an empty user folder and turns the option on in the main menu's
OPTIONS > MULTIPLAYER, then hosts. The client plays the aliens (gamemode 2).
  turn_on_in_options      row_no_then_yes (the row's value before and after a click on it), settings_file_on
  turned_on_shares_pile   session_on_on_both, both_seats_counted, alien_equips, one_pile (the same items on the ground of
                          both equipment screens, at least one)
  setting_is_kept         the host's game quits and starts again with the same folder: option_still_on
  restore_defaults        OPTIONS > Restore Defaults > Yes: option_off_again, settings_file_off_again
A battle row ends with a common cell (<row>_common): every hash bucket EQUAL, desyncSeen false on both, no new crash file.

With the option on by default every cell fails except xcom_equips and the common cells. One EVIDENCE line per row, one
PASS/FAIL line per cell, then the row verdict; every row runs after a failure. A boot step past its bound prints ONE
CAPTURE line and fails that boot's battle row. One run is the result, with no skip path; exit 0 only when every cell
passes, else 2.

Run:  python tools/coop_test/test_alien_equip_default.py
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402
import test_alien_equip as AE  # noqa: E402
from test_synced_options_ui import click_exact  # noqa: E402

OPTION = "EnableXcomEquipmentAliensPVP"
ROW = "Enable XCOM Equipment for Aliens in PVP"        # the option's row on the page
HELP = "Allow the alien-side player to use XCOM equipment"   # the start of its help text under the list
# An empty folder has no settings file to turn the intro off and to name the language of the captions the test clicks.
FIRST_START = ("-playIntro", "false", "-language", "en-US")
SCREENS = ("InventoryState", "NextTurnState")         # what the end of a briefing leads to
MENU_S, SCREEN_S = 20, 15
NO_SCREEN = ("session_off_on_both", "only_xcom_counted", "alien_sees_turn_screen", "xcom_equips")


def folder(name, empty):
    d = make_user_dir(name)
    if empty:
        os.remove(os.path.join(d, "options.cfg"))
    return d


def start(gc, args=()):
    gc.spawn(args)
    gc.connect()
    gc.wait_for("main menu", lambda: G3F.top(gc) == "MainMenuState" or None, timeout=60)


def values(gc):
    """(the session's value, the player's own value) of the option on this machine."""
    s = gc.ok({"cmd": "multiplayer_options_state"})
    return s["runtime"]["xcomEquipmentAliensPvp"], s["configured"]["xcomEquipmentAliensPvp"]


def in_file(gc):
    """The option's value in the settings file, None without a line for it."""
    with open(os.path.join(gc.user_dir, "options.cfg"), encoding="utf-8") as f:
        m = re.search(r"^\s*" + OPTION + r":\s*(\S+)\s*$", f.read(), re.M)
    return m.group(1) if m else None


def both(fn, host, client):
    return [fn(host), fn(client)]


# ===================== the battle =====================


def battle(host, client, key, alien_player, tag):
    """The PvP lobby, the battle and both briefings closed; each machine is on the screen that follows its own."""
    m = (host, client)
    ctx = {"gm": G3F.guarded(tag, lambda: PF.start_pvp_skirmish_lobby(host, client, key, alien_player=alien_player), m)[0]}
    G3F.guarded(tag, lambda: AE.drive(host, client), m)
    G3F.guarded(tag, lambda: host.ok({"cmd": "click_widget", "match": "ok"}), m)
    _, ctx["hostS"] = AE.wait_until(lambda: G3F.top(host) in SCREENS, SCREEN_S)
    G3F.guarded(tag, lambda: session.dismiss_client_briefing(client), m)
    _, ctx["clientS"] = AE.wait_until(lambda: G3F.top(client) in SCREENS, SCREEN_S)
    # the screens open before the client has applied the host's first events, and the hashes compare what both hold
    G3F.guarded(tag, lambda: session.wait_seq_barrier(host, client, timeout=SCREEN_S), m)
    ctx.update(counted=((AE.es(host, "equip") or {}).get("counted") or [])[:2], stacks=both(G3F.stack, host, client),
               options=both(values, host, client), ground=both(AE.G, host, client))
    return ctx


def row_no_screen(host, client, key, alien_player, row, crash0):
    ctx = battle(host, client, key, alien_player, row)
    a = 0 if alien_player == "host" else 1            # the alien player's index: the host's seat is 0, the client's 1
    alien, xcom = ctx["stacks"][a], ctx["stacks"][1 - a]
    want = [a == 1, a == 0]
    return {"session_off_on_both": ([v[0] for v in ctx["options"]] == [False, False],
                                    f"(session, own) value host/client {ctx['options']} (want the session's off on both)"),
            "only_xcom_counted": (ctx["counted"] == want, f"host equip.counted[:2] {ctx['counted']} (want {want}: only the "
                                                          f"X-COM player has something to equip)"),
            "alien_sees_turn_screen": (alien[-1:] == ["NextTurnState"] and "InventoryState" not in alien,
                                       f"the alien player's stack {alien} (want NextTurnState on top, no InventoryState)"),
            "xcom_equips": (xcom[-1:] == ["InventoryState"], f"the X-COM player's stack {xcom} (want InventoryState on top)"),
            row + "_common": G3F.common(host, client, crash0)}, ctx


# ===================== the options page =====================


def page_value(gc):
    lists = gc.ok({"cmd": "top_lists"})["lists"]
    return next((r[1] for x in lists for r in x["rows"] if r and r[0] == ROW), None)


def widgets(gc):
    return gc.ok({"cmd": "list_widgets"})["widgets"]


def open_page(gc, ev):
    for caption, state in (("Options", "OptionsVideoState"), ("MULTIPLAYER", "OptionsMultiplayerState")):
        assert click_exact(gc, caption, ev), f"no {caption} button: {ev}"
        gc.wait_for(state, lambda s=state: G3F.top(gc) == s or None, timeout=MENU_S)


def click_option(gc, ev, help_text=HELP, scrolls=(40,)):
    """Scrolls the page with the mouse wheel (to its end, or in the steps given), moves the pointer down the list until
    the help text is the option's, and clicks there. The page is found by its help text, so no row position is pinned."""
    c = gc.ok({"cmd": "click_widget", "match": "MULTIPLAYER"})   # the open page's own button: only its window scale is used
    scale = c["winX"] / c["baseX"]
    box = next(w for w in widgets(gc) if w["type"].endswith("TextList") and w["visible"])
    x, top, bottom = (int((box["x"] + box["w"] / 3) * scale), int(box["y"] * scale), int((box["y"] + box["h"]) * scale))
    gc.wait_for("the options page", lambda: G3F.top(gc) == "OptionsMultiplayerState" or None, timeout=MENU_S)
    for notches in scrolls:
        for _ in range(notches):
            gc.ok({"cmd": "inject_input", "kind": "click", "x": x, "y": (top + bottom) // 2, "button": "wheeldown"})
        for y in range(top + 4, bottom, 8):
            gc.ok({"cmd": "inject_input", "kind": "motion", "x": x, "y": y})
            time.sleep(0.05)   # two frames: Game::run hands the motion to the list, which sets the help text
            if any(str(w.get("text", "")).startswith(help_text) for w in widgets(gc)):
                ev["clickedAt"] = (x, y)
                gc.ok({"cmd": "inject_input", "kind": "click", "x": x, "y": y})
                return
    raise AssertionError(f"no row of the page shows the help text '{help_text}...'")


def close_page(gc, ev):
    assert click_exact(gc, "OK", ev), f"no OK button: {ev}"
    gc.wait_for("main menu", lambda: G3F.top(gc) == "MainMenuState" or None, timeout=MENU_S)


# ===================== boots =====================


def off_cells(host, client, row, with_file):
    vals, files = both(values, host, client), both(in_file, host, client)
    cells = {"option_off_on_both": (vals == [(False, False)] * 2,
                                    f"(session, own) value host/client {vals} (want off, off on both)")}
    if with_file:
        cells["settings_file_off_on_both"] = (files == ["false"] * 2, f"settings files host/client {files} (want false on both)")
    return cells, {"values": vals, "files": files}


def boot_off(tag, key, alien_player, empty, first_row, battle_row):
    host = GameClient("host", None, folder("alien_equip_default_" + tag + "_host", empty))
    client = GameClient("client", None, folder("alien_equip_default_" + tag + "_client", empty))
    crash0 = session._crash_log_snapshot()
    order = ("option_off_on_both",) + (("settings_file_off_on_both",) if empty else ())
    try:
        for gc in (host, client):
            start(gc, FIRST_START if empty else ())
        fails = G3F.run_row(first_row, order, lambda: off_cells(host, client, first_row, empty))
        return fails + G3F.run_row(battle_row, NO_SCREEN + (battle_row + "_common",),
                                   lambda: row_no_screen(host, client, key, alien_player, battle_row, crash0))
    finally:
        G3F.shut(host, client)


def row_turn_on(host):
    ev = {}
    open_page(host, ev)
    ev["before"] = page_value(host)
    click_option(host, ev)
    AE.wait_until(lambda: page_value(host) != ev["before"], MENU_S)
    ev["after"] = page_value(host)
    close_page(host, ev)
    ev["file"] = in_file(host)
    return {"row_no_then_yes": ((ev["before"], ev["after"]) == ("NO", "YES"),
                                f"the row says {ev['before']}, after a click {ev['after']} (want NO, YES)"),
            "settings_file_on": (ev["file"] == "true", f"settings file {ev['file']} (want true)")}, ev


def row_shares_pile(host, client, key, row, crash0):
    ctx = battle(host, client, key, "client", row)
    g = ctx["ground"]
    return {"session_on_on_both": ([v[0] for v in ctx["options"]] == [True, True],
                                   f"(session, own) value host/client {ctx['options']} (want the session's on on both)"),
            "both_seats_counted": (ctx["counted"] == [True, True], f"host equip.counted[:2] {ctx['counted']} (want both)"),
            "alien_equips": (ctx["stacks"][1][-1:] == ["InventoryState"],
                             f"the alien player's stack {ctx['stacks'][1]} (want InventoryState on top)"),
            "one_pile": (bool(g[0]) and g[0] == g[1], f"{len(g[0])} items on the host's ground, {len(g[1])} on the client's, "
                                                      f"the same ids {g[0] == g[1]} (want at least one, the same)"),
            row + "_common": G3F.common(host, client, crash0)}, ctx


def row_kept(host):
    start(host, FIRST_START)
    vals = values(host)
    return {"option_still_on": (vals[1] is True, f"the host's own value after a restart {vals[1]} (want on)")}, {"values": vals}


def row_restore(host):
    ev = {}
    open_page(host, ev)
    assert click_exact(host, "Restore Defaults", ev), f"no Restore Defaults button: {ev}"
    host.wait_for("the question", lambda: G3F.top(host) == "OptionsDefaultsState" or None, timeout=MENU_S)
    assert click_exact(host, "Yes", ev), f"no Yes button: {ev}"
    host.wait_for("main menu", lambda: G3F.top(host) == "MainMenuState" or None, timeout=MENU_S)
    ev.update(values=values(host), file=in_file(host))
    return {"option_off_again": (ev["values"][1] is False, f"the host's own value {ev['values'][1]} (want off)"),
            "settings_file_off_again": (ev["file"] == "false", f"settings file {ev['file']} (want false)")}, ev


def boot_turned_on(key):
    host = GameClient("host", None, folder("alien_equip_default_on_host", True))
    client = GameClient("client", None, folder("alien_equip_default_on_client", True))
    crash0 = session._crash_log_snapshot()
    row = "turned_on_shares_pile"
    try:
        for gc in (host, client):
            start(gc, FIRST_START)
        fails = G3F.run_row("turn_on_in_options", ("row_no_then_yes", "settings_file_on"), lambda: row_turn_on(host))
        fails += G3F.run_row(row, ("session_on_on_both", "both_seats_counted", "alien_equips", "one_pile", row + "_common"),
                             lambda: row_shares_pile(host, client, key, row, crash0))
        G3F.shut(host, client)
        fails += G3F.run_row("setting_is_kept", ("option_still_on",), lambda: row_kept(host))
        return fails + G3F.run_row("restore_defaults", ("option_off_again", "settings_file_off_again"),
                                   lambda: row_restore(host))
    finally:
        G3F.shut(host, client)


def main():
    t0 = time.time()
    fails = boot_off("new", "49082", "client", True, "new_install_is_off", "alien_client_no_screen")
    fails += boot_off("gm3", "49083", "host", False, "missing_setting_is_off", "alien_host_no_screen")
    fails += boot_turned_on("49078")
    print("ALL ROWS PASS" if not fails else f"FAILED: {fails} cell(s)", flush=True)
    print(f"test_alien_equip_default: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
