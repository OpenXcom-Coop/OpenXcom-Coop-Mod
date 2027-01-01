"""The option "Only while idle" under "Follow Teammate Actions with Camera" (`coopFollowOnlyWhenIdle`).

With both on, the camera follows the other player only while this player has nothing to do: END TURN is pressed, it is
not this player's turn, or none of this player's soldiers is left. While there is something to do it stays where it is.

The options page (the host, before the lobby):
  page   the row is hidden while the option above it is off, shown when that is on, off at first, explained by its help
         text, kept in the settings file, and hidden again with the option above it.
Boot parallel (New Battle STR_TERROR_MISSION, the staging of test_follow_camera), both options on in both games:
  busy_client_stays           the host's soldier walks, the client has something to do: its camera stays
  ended_turn_client_follows   the client has pressed END TURN: its camera follows the same walk
  busy_host_stays             the client's soldier walks, the host has something to do: its camera stays
  ended_turn_host_follows     the host has pressed END TURN: its camera follows the same walk
  no_soldiers_client_follows  the client has given all its soldiers to the host: its camera follows the host's walk
Boot traditional (one player after the other), both options on in both games:
  other_turn_client_follows   the host's turn: the client's camera follows the host's walk
  other_turn_host_follows     the client's turn: the host's camera follows the client's walk
Every battle row also wants every hash bucket EQUAL and no desync.

Run:  python tools/coop_test/test_follow_camera_idle.py
Exit 0 = pass; 2 = failure.
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import test_alien_equip_default as PAGE  # noqa: E402
import test_client_shoot as CSH  # noqa: E402
import test_follow_camera as FC  # noqa: E402
import test_host_combat as HC  # noqa: E402
import test_seat_pacing as SPC  # noqa: E402

FOLLOW, IDLE = "coopFollowPeerActions", "coopFollowOnlyWhenIdle"
FOLLOW_ROW, IDLE_ROW = "Follow Teammate Actions with Camera", "Only while idle"
# how the help texts begin, by which the page finds a row (the first option's text has two wordings)
FOLLOW_HELP = ("Move the camera to what the other players' soldiers do", "The camera follows the other players' soldiers")
IDLE_HELP = "Follow only while you have nothing to do"
IDLE_WORDS = ("END TURN", "not your turn", "no soldiers")   # the three cases its help text names
KEYS = {"parallel": "46655", "traditional": "46656"}
STAY, MOVE = "stays", "follows"


def page_rows(gc):
    """{row text without the indent: value} of the open options page"""
    lists = gc.ok({"cmd": "top_lists"})["lists"]
    return {r[0].strip(): r[1] for x in lists for r in x["rows"] if r and len(r) > 1}


def in_file(gc, option):
    with open(os.path.join(gc.user_dir, "options.cfg"), encoding="utf-8") as f:
        m = re.search(r"^\s*" + option + r":\s*(\S+)\s*$", f.read(), re.M)
    return m.group(1) if m else None


def help_shown(gc):
    return " ".join(str(w.get("text", "")) for w in PAGE.widgets(gc))


def row_page(host):
    """-> list of what is wrong"""
    wrong, ev = [], {}

    def want(what, got, wanted):
        print(f"page: {what}: {got}", flush=True)
        if got != wanted:
            wrong.append(f"page: {what}: {got}, want {wanted}")

    def click(help_text):
        # from the top of the list, down in steps, until the pointer is on the row
        for _ in range(40):
            box = next(w for w in PAGE.widgets(host) if w["type"].endswith("TextList") and w["visible"])
            c = host.ok({"cmd": "click_widget", "match": "MULTIPLAYER"})
            s = c["winX"] / c["baseX"]
            host.ok({"cmd": "inject_input", "kind": "click", "x": int((box["x"] + 20) * s), "y": int((box["y"] + 20) * s),
                     "button": "wheelup"})
        PAGE.click_option(host, ev, help_text, scrolls=(0, 5, 5, 5, 5, 5, 5))
        time.sleep(0.3)

    PAGE.open_page(host, ev)
    rows = page_rows(host)
    want("follow row at first", rows.get(FOLLOW_ROW), "NO")
    want("idle row while the option above it is off", rows.get(IDLE_ROW), None)
    try:
        click(FOLLOW_HELP)
        rows = page_rows(host)
        want("follow row after a click", rows.get(FOLLOW_ROW), "YES")
        want("idle row while the option above it is on", rows.get(IDLE_ROW), "NO")
        click(IDLE_HELP)
        text = help_shown(host)
        want("words in the help text", [w for w in IDLE_WORDS if w in text], list(IDLE_WORDS))
        want("idle row after a click", page_rows(host).get(IDLE_ROW), "YES")
        click(FOLLOW_HELP)
        want("idle row after the option above it went off", page_rows(host).get(IDLE_ROW), None)
        click(FOLLOW_HELP)
        want("idle row when that is on again", page_rows(host).get(IDLE_ROW), "YES")
    except AssertionError as e:
        wrong.append(f"page: {e}")
    PAGE.close_page(host, ev)
    want("settings file", (in_file(host, FOLLOW), in_file(host, IDLE)), ("true", "true"))
    return wrong


def options_on(*games):
    wrong = []
    for gc in games:
        for option in (FOLLOW, IDLE):
            r = gc.cmd({"cmd": "set_option", "name": option, "value": True})
            if r.get("value") is not True:
                wrong.append(f"{gc.name}: {option} cannot be turned on: {r.get('error') or r}")
    return wrong


def judge(row, want, moved, detail, host, client):
    """-> list of what is wrong with one watched walk"""
    wrong = []
    print(f"{row}: the watching camera {'moved' if moved else 'stayed'} (want: it {want}); {detail}", flush=True)
    if moved != (want == MOVE):
        wrong.append(f"{row}: the camera {'moved' if moved else 'stayed'}, want: it {want}; {detail}")
    session.assert_hash_clean(host, client, full=True, what=row)
    seen = [event_state(gc).get("desyncSeen") for gc in (host, client)]
    if seen != [False, False]:
        wrong.append(f"{row}: desyncSeen host/client {seen}")
    return wrong


def client_watches(row, want, host, client):
    """The host's soldier walks with the host's own mouse, the client watches."""
    CSH.place(host, client, FC.H_ID, FC.HOST_WALK_START, FC.HOST_WALK_DIR)
    CSH.set_tu_both(host, client, FC.H_ID, FC.TU_MAX)
    session.wait_host_idle(host, client, timeout=FC.STEP_S)
    staged = HC.cam_offset(HC.stage_camera(client, HC.CAM_FAR_TERROR))
    seq0 = event_state(host).get("lastSeqEmitted") or 0
    if not SPC.tab_select(host, FC.H_ID):
        raise AssertionError(f"{row}: TAB does not reach the host's soldier {FC.H_ID}")
    SPC.real_click_walk(host, FC.HOST_WALK_DEST)
    there, _ = FC.wait_until(lambda: all(FC.upos(FC.units(gc).get(FC.H_ID)) == FC.HOST_WALK_DEST
                                         for gc in (host, client)), FC.STEP_S)
    if not there:
        raise AssertionError(f"{row}: the host's soldier did not reach {FC.HOST_WALK_DEST}")
    session.wait_host_idle(host, client, timeout=FC.STEP_S)
    cam = HC.camera_of(client)
    moves = sorted({m.get("reason") for m in HC.cam_moves(cam, seq0) if m.get("unit") == FC.H_ID})
    moved = HC.cam_offset(cam) != staged
    if moved != bool(moves):
        raise AssertionError(f"{row}: camera offset {staged} -> {HC.cam_offset(cam)}, but its moves are {moves}")
    return judge(row, want, moved, f"offset {staged} -> {HC.cam_offset(cam)}, moves {moves}", host, client)


def host_watches(row, want, host, client):
    """The client's soldier walks, the host watches."""
    CSH.place(host, client, FC.C_ID, FC.CLIENT_WALK_START, FC.CLIENT_WALK_DIR)
    CSH.set_tu_both(host, client, FC.C_ID, FC.TU_MAX)
    session.wait_host_idle(host, client, timeout=FC.STEP_S)
    ev = {}
    staged, cam0, cam1, _ = FC.partner_walk(host, client, FC.CLIENT_WALK_DEST, ev)
    if not ev["settled"]:
        raise AssertionError(f"{row}: the client's soldier did not reach {FC.CLIENT_WALK_DEST}: {ev}")
    before, after = HC.cam_offset(staged), HC.cam_offset(cam1["host"])
    moved = after != before
    if moved != (ev["hostSup"].get("walkLevel") == 0):
        raise AssertionError(f"{row}: host camera {before} -> {after}, but camera.suppressed changed by {ev['hostSup']}")
    return judge(row, want, moved, f"offset {before} -> {after}, camera.suppressed {ev['hostSup']}", host, client)


def press_end_turn(gc, on):
    gc.ok({"cmd": "battle_action", "action": "end_turn_button"})
    gc.wait_for(f"END TURN {'pressed' if on else 'taken back'}",
                lambda: battle_state(gc).get("coopReadyLock") is on or None, timeout=10)


def give_all_away(client, host):
    mine = [u["id"] for u in battle_state(client)["units"] if u.get("coop") == 1 and u.get("faction") == 0 and not u.get("isOut")]
    for uid in mine:
        client.ok({"cmd": "battle_gift", "unit_id": uid, "owner": 0})
    host.wait_for("the soldiers are the host's",
                  lambda: all((FC.units(gc).get(u) or {}).get("coop") == 0 for gc in (host, client) for u in mine) or None,
                  timeout=20)
    for _ in mine:
        if session.top_state(host) == "GiftNoticeState":
            host.ok({"cmd": "dismiss_notice"})
            time.sleep(0.3)
    host.wait_for("the notices are closed", lambda: session.top_state(host) == "BattlescapeState" or None, timeout=10)


def battle(mode):
    tag = "follow_idle_" + mode
    opts = {"coopGhostStepper": True, "CoopTurnMode": mode}
    host = GameClient("host", None, make_user_dir(tag + "_host", options=opts))
    client = GameClient("client", None, make_user_dir(tag + "_client", options=opts))
    wrong = []

    def step(fn, *args):
        try:
            found = fn(*args)
        except Exception as e:
            found = [f"{args[0] if args else fn.__name__} did not finish: {type(e).__name__}: {str(e)[:500]}"]
        wrong.extend(found or [])

    try:
        FC.KEY = KEYS[mode]
        FC.bring_up(host, client)
        wrong += options_on(host, client)
        if mode == "parallel":
            step(client_watches, "busy_client_stays", STAY, host, client)
            press_end_turn(client, True)
            step(client_watches, "ended_turn_client_follows", MOVE, host, client)
            press_end_turn(client, False)
            step(host_watches, "busy_host_stays", STAY, host, client)
            press_end_turn(host, True)
            step(host_watches, "ended_turn_host_follows", MOVE, host, client)
            press_end_turn(host, False)
            give_all_away(client, host)
            step(client_watches, "no_soldiers_client_follows", MOVE, host, client)
        else:
            step(client_watches, "other_turn_client_follows", MOVE, host, client)
            host.ok({"cmd": "battle_action", "action": "end_turn_button"})
            client.wait_for("the client's turn",
                            lambda: event_state(client).get("coopActiveSeat") == 1 or None, timeout=20)
            session.wait_host_idle(host, client, timeout=FC.STEP_S)
            step(host_watches, "other_turn_host_follows", MOVE, host, client)
    except Exception as e:
        wrong.append(f"{mode}: {type(e).__name__}: {str(e)[:500]}")
    finally:
        FC.shut(host, client)
    return wrong


def page():
    gc = GameClient("host", None, make_user_dir("follow_idle_page"))
    try:
        PAGE.start(gc)
        return row_page(gc)
    except Exception as e:
        return [f"page did not finish: {type(e).__name__}: {str(e)[:500]}"]
    finally:
        FC.shut(gc)


def main():
    wrong = []
    for name, fn in (("page", page), ("parallel", lambda: battle("parallel")),
                     ("traditional", lambda: battle("traditional"))):
        t0 = time.time()
        found = fn()
        print(f"{'FAIL' if found else 'PASS'} {name} in {time.time() - t0:.1f}s", flush=True)
        for line in found:
            print("  " + line, flush=True)
        wrong += found
    print(f"\ntest_follow_camera_idle: {'FAILED, ' + str(len(wrong)) + ' wrong' if wrong else 'PASSED'}")
    return 2 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
