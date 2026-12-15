"""Screenshot every desync / crash report screen for visual review (not a test).

Three backgrounds: the main menu (crash), the geoscape of a fresh solo campaign (campaign desync) and
a solo battle (battle desync), the battle in a second boot. The window and the corner notice are
raised through the report_* test hooks with the values a real report moment passes.

Usage: python tools/coop_test/scenario_report_shots.py <outdir> [width height]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT
import session

PORT = 48780
SETTLE = 1.0  # the window's open animation


def states(gc):
    return gc.cmd({"cmd": "get_state"})["states"]


def top(gc):
    return states(gc)[-1]


def shot(gc, outdir, name):
    path = os.path.join(outdir, name + ".png")
    gc.ok({"cmd": "screenshot", "path": path})
    print("saved:", path)


def close_top(gc, expect):
    gc.ok({"cmd": "pop_state"})
    gc.wait_for("closed " + expect, lambda: (expect not in top(gc)) or None)


def window(gc, outdir, name, **report):
    gc.ok(dict({"cmd": "report_show"}, **report))
    gc.wait_for("report window", lambda: ("CoopReportState" in top(gc)) or None)
    time.sleep(SETTLE)
    shot(gc, outdir, name)
    close_top(gc, "CoopReportState")


def notice(gc, outdir, name, **report):
    gc.ok(dict({"cmd": "report_notice"}, **report))
    time.sleep(0.3)
    shot(gc, outdir, name)


def click_notice(gc, outdir, name):
    gc.ok({"cmd": "report_click_notice"})
    gc.wait_for("window from the notice", lambda: ("CoopReportState" in top(gc)) or None)
    time.sleep(SETTLE)
    shot(gc, outdir, name)
    close_top(gc, "CoopReportState")


def boot(name, width, height):
    gc = GameClient(name, PORT, make_user_dir(name, options={"displayWidth": width, "displayHeight": height}))
    gc.spawn()
    gc.connect()
    gc.wait_for("main menu", lambda: ("MainMenuState" in top(gc)) or None)
    time.sleep(1.0)
    return gc


def main(outdir, width=1280, height=800):
    os.makedirs(outdir, exist_ok=True)

    gc = boot("report_shots", width, height)
    try:
        # main menu: the crash found at the next launch
        window(gc, outdir, "01_crash_ask", kind="crash", outcome="pending")
        notice(gc, outdir, "02_crash_notice_sent", kind="crash", outcome="sent")
        notice(gc, outdir, "03_crash_notice_never", kind="crash", outcome="not_sent")
        notice(gc, outdir, "04_crash_notice_failed", kind="crash", outcome="failed")
        click_notice(gc, outdir, "05_crash_window_from_failed_notice")
        window(gc, outdir, "06_crash_window_sent", kind="crash", outcome="sent")
        gc.ok({"cmd": "report_hide_notice"})

        # the Multiplayer options row
        gc.ok({"cmd": "report_open_options"})
        gc.wait_for("multiplayer options", lambda: ("OptionsMultiplayerState" in top(gc)) or None)
        time.sleep(SETTLE)
        shot(gc, outdir, "07_options_row")
        close_top(gc, "OptionsMultiplayerState")

        # a solo campaign's geoscape: the campaign desync
        gc.ok({"cmd": "open_new_game", "mode": "solo"})
        gc.wait_for("new game", lambda: ("NewGameState" in top(gc)) or None)
        gc.ok({"cmd": "newgame_ok"})
        gc.wait_for("base placement", lambda: ("BuildNewBaseState" in top(gc)) or None, timeout=60)
        gc.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "Base"})
        gc.wait_for("geoscape", lambda: ("GeoscapeState" in top(gc)) or None, timeout=60)
        time.sleep(1.0)
        window(gc, outdir, "08_world_ask_repaired", kind="world", outcome="pending", repaired=True)
        notice(gc, outdir, "09_world_notice_sent", kind="world", outcome="sent", repaired=True)
        click_notice(gc, outdir, "10_world_window_from_sent_notice")
        window(gc, outdir, "11_world_window_not_repaired_never", kind="world", outcome="not_sent", repaired=False)
    finally:
        gc.shutdown()

    gc = boot("report_shots_battle", width, height)
    try:
        # a solo battle: the battle desync
        gc.ok({"cmd": "open_new_battle"})
        gc.wait_for("new battle", lambda: ("NewBattleState" in top(gc)) or None)
        gc.ok({"cmd": "newbattle_ok"})
        gc.wait_for("briefing or battle", lambda: ("BriefingState" in top(gc) or any("BattlescapeState" in s for s in states(gc))) or None,
                    timeout=60)
        while "BriefingState" in top(gc):
            gc.ok({"cmd": "inject_input", "kind": "key", "key": 27})
            time.sleep(0.5)
        gc.wait_for("battle", lambda: any("BattlescapeState" in s for s in states(gc)) or None, timeout=60)
        session.dismiss_battle_start_overlays(gc)
        time.sleep(1.0)
        window(gc, outdir, "12_battle_ask_repaired", kind="battle", outcome="pending", repaired=True)
        notice(gc, outdir, "13_battle_notice_sent", kind="battle", outcome="sent", repaired=True)
        notice(gc, outdir, "14_battle_notice_never", kind="battle", outcome="not_sent", repaired=True)
        notice(gc, outdir, "15_battle_notice_failed", kind="battle", outcome="failed", repaired=True)
        click_notice(gc, outdir, "16_battle_window_from_failed_notice")
        notice(gc, outdir, "17_battle_notice_sent_once", kind="battle", outcome="sent_once", repaired=True)
        window(gc, outdir, "18_battle_window_sent", kind="battle", outcome="sent", repaired=True)
        window(gc, outdir, "19_battle_ask_not_repaired", kind="battle", outcome="pending", repaired=False)
    finally:
        gc.shutdown()


if __name__ == "__main__":
    args = sys.argv[1:]
    main(args[0], *(int(a) for a in args[1:3]))
