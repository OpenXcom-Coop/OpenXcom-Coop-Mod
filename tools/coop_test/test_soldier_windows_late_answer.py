"""Shared Campaign: a soldier's window keeps to a living soldier when the host's answer to an earlier order comes in, and
the memorial counts what it lists.

The second player orders a soldier transformation and opens another window before the host has answered. The answer then
replaces the soldier, or takes it out of the base. Every row holds the answer back on the second player's machine
(shared_update_defer), clicks as a player does, lets the answer in and reads the window.

  memorial         one soldier of each player is dead: on both machines "lost" is the number of rows, and "recruited"
                   counts the player's own soldiers. A soldier brought back leaves the open memorial, and it closes the
                   dead soldier's diary over it
  arrow            the window of B is open while A leaves the base: the arrow passes over A
  left             the window of a soldier closes when that soldier leaves the base
  changed          the window of a soldier shows the new values when the first transformation lands, and its start
                   button orders the second one for that soldier under its name
  voice            the voice window over a soldier that was transformed gives the picked voice to that soldier, on both
                   machines, and closes when the soldier leaves
  diary            the diary of a transformed soldier still opens a mission, and the mission window closes when the
                   soldier leaves
  give             the window that gives a soldier to the partner closes when the soldier leaves

Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screen_clicks as ui
import shared_fixture
from test_separate_partner_craft import hire, roster, seat
from test_soldier_transformation import BOOST, OPTION, RAISE, RETIRE, ROCKET, dropdown

SILENT_SKIP = "needs more soldiers of each player than a craft has that three or four players share"

BASE = "HostBase"
HERE = os.path.dirname(os.path.abspath(__file__))
MODS = [os.path.join(HERE, "mods", m) for m in ("Coop_Transform_Test", "Coop_Voice_Test")]
PORTS = (49786, 49787, 49086)
WINDOW, LIST, INFO, MEMORIAL = "SoldierTransformationState", "SoldiersState", "SoldierInfoState", "SoldierMemorialState"
SETTLE_S = 1.0   # after the answer landed: a window that closes has closed by now

failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"), flush=True)
    if not ok:
        failures.append(row)


def ids(gc):
    return [s["id"] for s in roster(gc, BASE)]


def own(gc):
    return [s["id"] for s in roster(gc, BASE) if s["owner"] == seat(gc)]


def name(gc, sid):
    return next((s["name"] for s in roster(gc, BASE) if s["id"] == sid), None)


def probe(gc, sid):
    """What transform_probe says about the soldier, wherever it is."""
    return next((s for s in gc.ok({"cmd": "transform_probe"})["soldiers"] if s["id"] == sid), {})


def boosts(gc, sid):
    return (probe(gc, sid).get("history") or {}).get(BOOST, 0)


def title(gc):
    """The name in the transformation window, or in Soldier Info."""
    return next((w.get("editText") for w in ui.widgets(gc) if w["type"] == "TextEdit" and w["visible"]), None)


def hold_answers(client, host):
    """The host's answers wait on the second player's machine. The host stands on a screen meanwhile: on the globe it
    compares the two worlds, and an answer held for three seconds counts as a difference to repair."""
    host.ok({"cmd": "open_soldiers"})
    ui.wait_top(host, LIST)
    client.ok({"cmd": "shared_update_defer", "on": True})


def answer(client, host, landed):
    """Let the host's answer in and wait until the second player's world has it."""
    time.sleep(0.5)   # the host has applied the order by now, its answer waits
    client.ok({"cmd": "shared_update_defer", "on": False})
    assert ui.poll(lambda: landed(client), 10), "premise: the host's answer landed"
    ui.close_to_geoscape(host)
    time.sleep(SETTLE_S)


def pick_mode(gc, option):
    """The soldier list with a row of its action box picked."""
    gc.ok({"cmd": "open_soldiers"})
    ui.wait_top(gc, LIST)
    box = ui.shown(gc, lambda w: w["type"] == "ComboBox" and w["y"] == 176)
    for x, y in dropdown([box[k] for k in ("x", "y", "w", "h")], option):
        gc.ok({"cmd": "inject_input", "kind": "click", "x": x, "y": y})
        time.sleep(0.35)


def click_soldier(gc, row):
    ui.click(gc, ui.kind("TextList"), dx=40, dy=row * 8 + 4)
    ui.wait_top(gc, WINDOW)


def start(gc, rule, back):
    ui.click(gc, ui.button(rule))
    ui.wait_top(gc, back)


def start_from(gc, rule, sid, back, dead=False):
    gc.ok({"cmd": "open_transformation", "rule": rule, "soldierId": sid, "dead": dead})
    ui.wait_top(gc, WINDOW)
    start(gc, rule, back)


def info_shows_own(gc, row):
    """The window over Soldier Info closed because its soldier left: Soldier Info goes on to the player's next one."""
    shown = title(gc)
    mine = [name(gc, sid) for sid in own(gc)]
    check(f"{row}: Soldier Info goes on to a soldier of the player", ui.top(gc) == INFO and shown in mine,
          f"{ui.stack(gc)}, shows {shown!r}, the player's soldiers are {mine}")


def open_info(gc, sid):
    gc.ok({"cmd": "open_soldier_info", "base": BASE, "soldierId": sid})
    ui.wait_top(gc, INFO)


# ---- the memorial -----------------------------------------------------------------------------------------------

def open_memorial(gc):
    pick_mode(gc, 1)
    ui.wait_top(gc, MEMORIAL)


def memorial(gc):
    """[rows, lost, recruited] as the open memorial shows them."""
    said = " ".join(ui.texts(gc))
    numbers = [re.search(what + r"\D*(\d+)", said, re.I) for what in ("lost", "recruited")]
    rows = next(w["rowCount"] for w in ui.widgets(gc) if w["type"] == "TextList")
    return [rows] + [int(n.group(1)) if n else said for n in numbers]


def back_home(both, sid):
    """The soldier brought back arrives at the base."""
    both[0].ok({"cmd": "force_transfer_arrivals", "base": BASE})
    assert ui.poll(lambda: all(sid in ids(gc) for gc in both), 20), ("premise: back at the base", sid)
    close_arrivals(both)


def close_arrivals(both):
    """The notice of the arrival, which each machine shows on the globe."""
    for gc in both:
        ui.poll(lambda gc=gc: ui.top(gc) != "GeoscapeState", 3)
        ui.close_to_geoscape(gc)


def rows_memorial(both):
    host, client = both
    fallen = {gc.name: own(gc)[-1] for gc in both}
    mine = fallen["client"]
    recruited = {gc.name: len(own(gc)) for gc in both}
    for gc in (client, host):
        for sid in fallen.values():
            gc.ok({"cmd": "set_soldier_dead", "soldierId": sid})
    for gc in both:
        open_memorial(gc)
        want = [1, 1, recruited[gc.name]]
        check(f"memorial, {gc.name}: the numbers count the player's own soldiers", memorial(gc) == want,
              f"[rows, lost, recruited] {memorial(gc)}, want {want}")
        ui.close_to_geoscape(gc)

    want = [0, 0, recruited["client"]]
    hold_answers(client, host)
    start_from(client, RAISE, mine, "GeoscapeState", dead=True)
    open_memorial(client)
    answer(client, host, lambda gc: probe(gc, mine).get("where") == "transfer")
    check("memorial: a soldier brought back leaves the open list", memorial(client) == want,
          f"[rows, lost, recruited] {memorial(client)}, want {want}")
    ui.close_to_geoscape(client)
    back_home(both, mine)

    for gc in (client, host):
        gc.ok({"cmd": "set_soldier_dead", "soldierId": mine})
    hold_answers(client, host)
    start_from(client, RAISE, mine, "GeoscapeState", dead=True)
    open_memorial(client)
    ui.click(client, ui.kind("TextList"), dx=40, dy=4)
    ui.wait_top(client, INFO)
    ui.click(client, ui.button("DIARY"))
    ui.wait_top(client, "SoldierDiaryOverviewState")
    answer(client, host, lambda gc: probe(gc, mine).get("where") == "transfer")
    check("memorial: the diary of a soldier brought back closes", ui.top(client) == MEMORIAL, ui.stack(client))
    ui.close_to_geoscape(client)
    back_home(both, mine)


# ---- the transformation window ----------------------------------------------------------------------------------

def row_arrow(both):
    host, client = both
    mine = own(client)
    names = [name(client, sid) for sid in mine]
    pick_mode(client, OPTION[RETIRE])
    hold_answers(client, host)
    click_soldier(client, 0)
    assert title(client) == names[0], ("premise: the window names the first soldier", title(client), names)
    start(client, RETIRE, LIST)
    click_soldier(client, 1)
    assert title(client) == names[1], ("premise: the window names the second soldier", title(client), names)
    answer(client, host, lambda gc: mine[0] not in ids(gc))
    check("arrow: the window of a soldier that is still there stays", ui.top(client) == WINDOW
          and title(client) == names[1], f"{ui.stack(client)}, names {title(client)!r}, want {names[1]!r}")
    seen = []
    for arrow in ("<<", ">>"):
        ui.click(client, ui.button(arrow))
        seen.append(title(client))
    check("arrow: it passes over the soldier that left", seen == [names[-1], names[1]],
          f"<< {seen[0]!r}, then >> {seen[1]!r}; want {names[-1]!r}, then {names[1]!r}; {names[0]!r} left")
    ui.close_to_geoscape(client)


def row_left(both):
    host, client = both
    sid = own(client)[0]
    pick_mode(client, OPTION[RETIRE])
    hold_answers(client, host)
    click_soldier(client, 0)
    start(client, RETIRE, LIST)
    click_soldier(client, 0)
    answer(client, host, lambda gc: sid not in ids(gc))
    check("left: the window of a soldier that left closes", ui.top(client) == LIST,
          f"{ui.stack(client)}, the window names {title(client)!r}")
    ui.close_to_geoscape(client)


def shown_firing(gc):
    """The firing accuracy in the "current stats" row of the window."""
    cells = gc.ok({"cmd": "transform_probe"}).get("shownStats") or [""] * 11
    return int(re.sub(r"\D", "", cells[5]) or -1)


def row_changed(both):
    host, client = both
    sid = own(client)[0]
    called = name(client, sid)
    pick_mode(client, OPTION[BOOST])
    hold_answers(client, host)
    click_soldier(client, 0)
    start(client, BOOST, LIST)
    click_soldier(client, 0)
    before = shown_firing(client)
    answer(client, host, lambda gc: boosts(gc, sid) == 1)
    now, firing = shown_firing(client), probe(client, sid)["stats"]["firing"]
    check("changed: the window shows the soldier's new values", firing > before and now == firing
          and title(client) == called, f"firing {before} -> {now}, the soldier has {firing}; it names {title(client)!r}")
    failed = client.ok({"cmd": "shared_stats"})["failCount"]
    if ui.top(client) == WINDOW:
        start(client, BOOST, LIST)
    ui.poll(lambda: [boosts(gc, sid) for gc in both] == [2, 2], 5)
    after = client.ok({"cmd": "shared_stats"})
    check("changed: the start button orders for that soldier", [boosts(gc, sid) for gc in both] == [2, 2]
          and [name(gc, sid) for gc in both] == [called, called],
          f"boosts {[boosts(gc, sid) for gc in both]}, names {[name(gc, sid) for gc in both]}, want {called!r}, refused "
          f"{after['failCount'] - failed} {after['lastFail']!r}")
    ui.close_to_geoscape(client)


# ---- the voice and the diary ------------------------------------------------------------------------------------

def open_voice(gc):
    gc.ok({"cmd": "inject_input", "kind": "modstate", "mod": "ctrl"})
    ui.click(gc, lambda w: w["type"] == "TextButton" and "armor" in (w.get("text") or "").lower())
    gc.ok({"cmd": "inject_input", "kind": "modstate", "mod": "none"})
    ui.wait_top(gc, "SoldierVoiceState")


def voice(gc, sid):
    return next((s["voice"] for s in gc.ok({"cmd": "voice_probe"})["soldiers"] if s["id"] == sid), None)


def row_voice(both):
    host, client = both
    sid = own(client)[0]
    had = boosts(client, sid)
    open_info(client, sid)
    hold_answers(client, host)
    start_from(client, BOOST, sid, INFO)
    open_voice(client)
    answer(client, host, lambda gc: boosts(gc, sid) == had + 1)
    ui.click(client, ui.kind("TextList"), dx=40, dy=12)   # the second voice
    ui.poll(lambda: [voice(gc, sid) for gc in both] == ["STR_VOICETEST_B"] * 2, 5)
    check("voice: the picked voice goes to the transformed soldier", [voice(gc, sid) for gc in both]
          == ["STR_VOICETEST_B"] * 2, f"voices {[voice(gc, sid) for gc in both]}, stack {ui.stack(client)}")
    if ui.top(client) != INFO:
        ui.close_to_geoscape(client)
        open_info(client, sid)
    hold_answers(client, host)
    start_from(client, RETIRE, sid, INFO)
    open_voice(client)
    answer(client, host, lambda gc: sid not in ids(gc))
    check("voice: the window closes when the soldier left", "SoldierVoiceState" not in ui.stack(client), ui.stack(client))
    info_shows_own(client, "voice")
    ui.close_to_geoscape(client)


def row_diary(both):
    host, client = both
    sid = own(client)[0]
    for gc in (client, host):
        gc.ok({"cmd": "mission_stats_pad", "soldierId": sid, "count": 2})
    had = boosts(client, sid)
    open_info(client, sid)
    hold_answers(client, host)
    start_from(client, BOOST, sid, INFO)
    ui.click(client, ui.button("DIARY"))
    ui.wait_top(client, "SoldierDiaryOverviewState")
    answer(client, host, lambda gc: boosts(gc, sid) == had + 1)
    ui.click(client, ui.kind("TextList"), dx=40, dy=4)
    opened = ui.poll(lambda: ui.top(client) == "SoldierDiaryMissionState", 3)
    said = ui.texts(client)
    check("diary: a mission of the transformed soldier opens", opened and "coop_test_pad" in said,
          f"{ui.stack(client)}, says {said}")
    ui.close_to_geoscape(client)

    open_info(client, sid)
    hold_answers(client, host)
    start_from(client, RETIRE, sid, INFO)
    ui.click(client, ui.button("DIARY"))
    ui.wait_top(client, "SoldierDiaryOverviewState")
    ui.click(client, ui.kind("TextList"), dx=40, dy=4)
    ui.wait_top(client, "SoldierDiaryMissionState")
    answer(client, host, lambda gc: sid not in ids(gc))
    check("diary: the mission window closes when the soldier left", "SoldierDiaryMissionState" not in ui.stack(client),
          ui.stack(client))
    ui.close_to_geoscape(client)


def row_give(both):
    host, client = both
    sid = own(client)[0]
    open_info(client, sid)
    hold_answers(client, host)
    start_from(client, RETIRE, sid, INFO)
    ui.press(client, ui.KEY_GIVE_UNIT)
    ui.wait_top(client, "GiftSoldierMenu")
    answer(client, host, lambda gc: sid not in ids(gc))
    check("give: the window closes when the soldier left", "GiftSoldierMenu" not in ui.stack(client), ui.stack(client))
    ui.close_to_geoscape(client)


ROWS = (rows_memorial, row_arrow, row_left, row_changed, row_voice, row_diary, row_give)


def main():
    js = shared_fixture.bring_up("late_answer", PORTS, mods=MODS)
    both = host, client = js.host, js.client
    try:
        for gc in (client, host):
            gc.ok({"cmd": "geo_set_speed", "idx": 0})
            gc.ok({"cmd": "give_items", "item": ROCKET, "count": 10, "base": BASE})
        hire(client, both, BASE, 1)
        close_arrivals(both)
        assert len(own(client)) >= 5, ("premise: a soldier for every row that loses one", roster(host, BASE))
        only = sys.argv[1:]
        for row in ROWS:
            if only and row.__name__ not in only:
                continue
            try:
                row(both)
            except Exception as e:  # noqa: BLE001 - a row that ends early is a failure, the others still run
                check(f"{row.__name__}: ran to its end", False,
                      f"{type(e).__name__}: {str(e)[:600]}; exit codes {[gc.proc.poll() for gc in both]}")
                if any(gc.proc.poll() is not None for gc in both):
                    break
                client.cmd({"cmd": "shared_update_defer", "on": False})
                for gc in both:
                    gc.cmd({"cmd": "close_screens"})
    finally:
        js.shutdown()
    if failures:
        print(f"FAIL {len(failures)} row(s): {failures}")
        sys.exit(2)
    print("PASS a soldier's window keeps to a living soldier, and the memorial counts what it lists")


if __name__ == "__main__":
    main()
