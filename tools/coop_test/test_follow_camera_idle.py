"""The sub-option "Only while idle" of "Follow Teammate Actions with Camera": the camera follows the others' soldiers only
while this player has nothing to do.

Boot "screen" (one game, the MULTIPLAYER options):
  sub_option      no row while the option above is off. A click on the option shows it right below, off at first, with a help
                  text; a click on it turns it on; another click on the option takes the row away and keeps the value.
Boot "parallel" (terror skirmish, both options on on both machines):
  busy            the host's soldier walks while the second player may still act: that player's camera stays.
  end_turn        the same after the second player pressed END TURN: the camera follows.
  taken_back      the same after END TURN was taken back: the camera stays.
  host            the second player's soldier walks: the host's camera stays, and follows once the host pressed END TURN.
  no_soldiers     the second player's soldiers are all out: the camera follows the host's walk.
Boot "traditional" (one player after the other):
  not_my_turn     the host's turn: the second player's camera follows. The second player's turn: the host's follows.

EVIDENCE then PASS / FAIL per row; exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_follow_camera_idle.py [screen] [parallel] [traditional]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import screen_clicks as sc  # noqa: E402
import session  # noqa: E402
import test_client_shoot as CSH  # noqa: E402
import test_host_combat as HC  # noqa: E402
import test_seat_pacing as SPC  # noqa: E402

FOLLOW, IDLE = "coopFollowPeerActions", "coopFollowPeerActionsIdle"
FOLLOW_TEXT, IDLE_TEXT = "Follow Teammate Actions with Camera", "Only while idle"
KEYS = {"parallel": "46654", "traditional": "46655"}
HOST_MAN, CLIENT_MAN = 10, 8
HOST_ENDS, CLIENT_ENDS = ((14, 24, 0), (17, 24, 0)), ((12, 26, 0), (15, 26, 0))   # each walk goes to the other end
EAST, WEST = 2, 6
STEP_S = 30
RESULTS = {}


def row(name, checks, evidence):
    fails = [f"{what}: {got}" for what, ok, got in checks if not ok]
    print(f"EVIDENCE {name}: {json.dumps(evidence, default=str, sort_keys=True)}", flush=True)
    print(f"PASS {name}" if not fails else f"FAIL {name}: " + " | ".join(fails), flush=True)
    RESULTS[name] = not fails


def value(gc, name):
    return gc.cmd({"cmd": "option_values", "ids": [name]}).get("values", {}).get(name)


# ----- the options screen -----



def find_row(gc, text):
    """Scrolls down until the row is on the screen. None when the whole list has no such row."""
    box = sc.shown(gc, sc.kind("TextList"))
    inside = range(box["y"] * sc.SCALE, (box["y"] + box["h"]) * sc.SCALE)
    for button in ("wheelup", "wheeldown"):
        before = None
        while True:
            listed = gc.ok({"cmd": "top_list"})["rows"]
            for r in listed:
                if r["text"].strip().startswith(text) and r.get("wy") in inside:
                    return r
            if listed == before:
                break
            before = listed
            sc.click_at(gc, box["x"] + box["w"] / 3, box["y"] + box["h"] / 2, button)
    return None


def click_row(gc, text):
    r = find_row(gc, text)
    assert r, f"no row {text!r} on the MULTIPLAYER options"
    gc.ok({"cmd": "inject_input", "kind": "click", "x": r["wx"], "y": r["wy"], "button": "left"})
    time.sleep(0.3)


def screen_rows(shot=None):
    gc = GameClient("host", None, make_user_dir("follow_idle_screen"))
    try:
        gc.spawn()
        gc.connect()
        gc.wait_for("the main menu", lambda: session.has_state(gc, "MainMenuState"))
        for caption, state in (("Options", "OptionsVideoState"), ("MULTIPLAYER", "OptionsMultiplayerState")):
            sc.click(gc, sc.button(caption))
            sc.wait_top(gc, state)
        hidden = find_row(gc, IDLE_TEXT)
        click_row(gc, FOLLOW_TEXT)
        after = [value(gc, FOLLOW), value(gc, IDLE)]
        above, sub = find_row(gc, FOLLOW_TEXT), find_row(gc, IDLE_TEXT)
        help_text = ""
        if sub:
            gc.ok({"cmd": "inject_input", "kind": "motion", "x": sub["wx"], "y": sub["wy"]})
            time.sleep(0.5)
            help_text = next((t["text"] for t in gc.ok({"cmd": "top_texts"})["texts"] if t["x"] == 94), "")
            if shot:
                gc.ok({"cmd": "screenshot", "path": shot})
            click_row(gc, IDLE_TEXT)
        on = value(gc, IDLE)
        click_row(gc, FOLLOW_TEXT)
        gone = find_row(gc, IDLE_TEXT)
        row("sub_option", [("no row while the option is off", hidden is None, hidden),
                           ("off at first", after == [True, False], after),
                           ("right below its option", sub and above and sub["row"] == above["row"] + 1, (above, sub)),
                           ("a help text", len(help_text) > 20 and not help_text.endswith("_DESC"), help_text),
                           ("a click turns it on", on is True, on),
                           ("the row goes with the option", gone is None, gone),
                           ("the value stays", value(gc, IDLE) is True, value(gc, IDLE))],
            {"help": help_text, "above": above, "sub": sub})
    finally:
        gc.kill()


# ----- the battle -----


def boot(mode):
    options = {"coopGhostStepper": True}
    host = GameClient("host", 49896, make_user_dir(f"follow_idle_{mode}_host", options=options))
    client = GameClient("client", 49897, make_user_dir(f"follow_idle_{mode}_client", options=options))
    HC.bring_up_lobby_roster_pinned(host, client, KEYS[mode])

    def before_ok(h):
        h.ok({"cmd": "set_option", "name": "CoopTurnMode", "value": mode})
        h.ok({"cmd": "set_seed", "seed": HC.SEED_MAP})
    session.drive_to_battlescape(host, client, {}, mission=HC.MISSION, seat_count=2, pre_ok=before_ok)
    session.pin_ai_neutral(host, client, tag="follow_idle")
    session.wait_host_idle(host, client, timeout=STEP_S)
    modes = [session.event_state(gc).get("turnMode") for gc in (host, client)]
    assert modes == [mode, mode], f"setup: turn mode {modes}"
    for gc in (host, client):
        for name in (FOLLOW, IDLE):
            r = gc.cmd({"cmd": "set_option", "name": name, "value": True})
            assert r.get("ok") or name == IDLE, r
    return host, client


def place(host, client, uid, ends):
    """The soldier at the first end of its walk, facing the second."""
    CSH.place(host, client, uid, ends[0], EAST)
    CSH.set_tu_both(host, client, uid, 255)


def spot(gc, uid):
    u = session.units_by_id(session.battle_state(gc)).get(uid)
    return (u["x"], u["y"], u["z"])


def walk(host, client, walker, watcher):
    """`walker`'s soldier walks to the other end; True when `watcher`'s camera moved, after both machines are done."""
    uid, ends = (HOST_MAN, HOST_ENDS) if walker is host else (CLIENT_MAN, CLIENT_ENDS)
    dest = ends[1] if spot(host, uid) == ends[0] else ends[0]
    CSH.set_tu_both(host, client, uid, 255)
    far_away = HC.CAM_FAR_TERROR if watcher is client else HC.CAM_HOST_FAR_TERROR
    staged = HC.cam_offset(HC.stage_camera(watcher, far_away))
    if walker is host:
        SPC.tab_select(host, uid)
        SPC.real_click_walk(host, dest)
    else:
        r = session.send_walk(client, uid, dest)
        assert r.get("ok"), r
    host.wait_for(f"soldier {uid} at {dest} on both machines",
                  lambda: spot(host, uid) == dest and spot(client, uid) == dest or None, timeout=STEP_S, interval=0.1)
    session.wait_host_idle(host, client, timeout=STEP_S)
    time.sleep(0.3)
    return HC.cam_offset(HC.camera_of(watcher)) != staged


def end_turn(gc, others, want):
    gc.ok({"cmd": "battle_action", "action": "end_turn_button"})
    for m in (gc,) + others:
        m.wait_for(f"END TURN of {gc.name}: {want} ready",
                   lambda m=m: len((session.event_state(m).get("endTurn") or {}).get("ready") or []) == want or None,
                   timeout=10, interval=0.1)


def moved(name, got, want):
    row(name, [(what, got[what] is want[what], got[what]) for what in want], got)


def parallel_rows():
    host, client = boot("parallel")
    try:
        place(host, client, HOST_MAN, HOST_ENDS)
        place(host, client, CLIENT_MAN, CLIENT_ENDS)
        moved("busy", {"camera follows": walk(host, client, host, client)}, {"camera follows": False})
        end_turn(client, (host,), 1)
        moved("end_turn", {"camera follows": walk(host, client, host, client)}, {"camera follows": True})
        end_turn(client, (host,), 0)
        moved("taken_back", {"camera follows": walk(host, client, host, client)}, {"camera follows": False})
        got = {"before END TURN": walk(host, client, client, host)}
        end_turn(host, (client,), 1)
        got["after END TURN"] = walk(host, client, client, host)
        moved("host", got, {"before END TURN": False, "after END TURN": True})
        end_turn(host, (client,), 0)
        for uid in session.seat_units(host, 1):
            for gc in (client, host):
                gc.ok({"cmd": "battle_set_unit_state", "unit": uid, "health": 0})
        assert not session.seat_units(host, 1), "setup: the second player still has a soldier"
        moved("no_soldiers", {"camera follows": walk(host, client, host, client)}, {"camera follows": True})
    finally:
        for gc in (host, client):
            gc.shutdown()


def traditional_rows():
    host, client = boot("traditional")
    try:
        place(host, client, HOST_MAN, HOST_ENDS)
        place(host, client, CLIENT_MAN, CLIENT_ENDS)
        got = {"the host's turn": walk(host, client, host, client)}
        host.ok({"cmd": "battle_action", "action": "end_turn_button"})
        for gc in (host, client):
            gc.wait_for("the second player's turn", lambda gc=gc: session.event_state(gc).get("activeSeat") == 1 or None,
                        timeout=10, interval=0.1)
        got["the second player's turn"] = walk(host, client, client, host)
        moved("not_my_turn", got, {"the host's turn": True, "the second player's turn": True})
    finally:
        for gc in (host, client):
            gc.shutdown()


def main():
    boots = {"screen": screen_rows, "parallel": parallel_rows, "traditional": traditional_rows}
    for name in [a for a in sys.argv[1:] if a in boots] or list(boots):
        boots[name]()
    bad = [name for name, ok in RESULTS.items() if not ok]
    print("test_follow_camera_idle:", "PASS" if not bad else f"FAIL {bad}", flush=True)
    sys.exit(2 if bad else 0)


if __name__ == "__main__":
    main()
