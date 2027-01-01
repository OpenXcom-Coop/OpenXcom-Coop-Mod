"""Shared Campaign: names and looks reach the partner and the save, and a soldier's windows keep to that soldier.

Every row clicks and types on the real screens.

  craft name, craft skin, soldier look, mission site name
                  changed by the second player, then by the host: both machines have it. After the host saves and
                  loads and the second player joins again, both still have the last ones
  sack            the player's "Sack X?" question is open while the partner sacks a soldier in front of X in the base's
                  list: OK sacks X, and nobody else
  sack, last      the same with X as the last soldier of the list
  sack, gone      X itself goes while the question is open: the question closes and nobody else goes
  rank, armor     the rank and the armor go to the soldier the window names, although the list moved
  next soldier    after a sack Soldier Info shows another soldier of the player, not one of the partner
  diary           the arrows of the diary, on the overview and on the combat page, show the player's own soldiers only,
                  and so does Soldier Info after OK

Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import screen_clicks as ui
import session
import shared_fixture
from test_separate_partner_craft import INTERCEPTOR, craft_record, looks, make_mod, pick_craft, pick_look, roster, seat

BASE = "HostBase"
SAVE, RESUME_PORT = "names_and_looks.sav", 49077
ARMOR, ARMOR_ITEM = "STR_PERSONAL_ARMOR_UC", "STR_PERSONAL_ARMOR"
OPTIONS = {"oxceManualPromotions": True}
ROOKIE, SQUADDIE = 0, 1

failures = []


def check(row, ok, detail=""):
    print(("PASS " if ok else "[FAIL] ") + row + ("" if ok else f": {detail}"))
    if not ok:
        failures.append(row)


# ---- names and looks --------------------------------------------------------------------------------------------

def craft_fields(both, craft):
    return [{k: craft_record(gc, BASE, craft)[k] for k in ("name", "skin")} for gc in both]


def site_names(both, site):
    return [next((t["name"] for t in gc.ok({"cmd": "target_names"})["targets"]
                  if t["kind"] == "site" and t["id"] == site), None) for gc in both]


def row_craft(both, player, craft, name, skin):
    player.ok({"cmd": "open_craft_info", "base": BASE, "craft_id": craft["id"]})
    ui.wait_top(player, "CraftInfoState")
    ui.click(player, ui.kind("TextEdit"))
    ui.type_text(player, name)
    ui.press(player, 13, 13)
    ok = ui.poll(lambda: [f["name"] for f in craft_fields(both, craft)] == [name, name], 5)
    check(f"craft name typed by the {player.name}: both machines have it", ok, craft_fields(both, craft))
    ui.click(player, lambda w: w["type"] == "InteractiveSurface" and (w["w"], w["h"]) == (32, 40))
    ok = ui.poll(lambda: [f["skin"] for f in craft_fields(both, craft)] == [skin, skin], 5)
    check(f"craft skin picked by the {player.name}: both machines have it", ok, craft_fields(both, craft))
    ui.close_to_geoscape(player)


def row_site(both, player, site, name):
    player.ok({"cmd": "open_target_info", "kind": "site", "id": site})
    ui.wait_top(player, "TargetInfoState")
    ui.click(player, ui.kind("TextEdit"))
    ui.type_text(player, name)
    ui.press(player, 13, 13)
    ok = ui.poll(lambda: site_names(both, site) == [name, name], 5)
    check(f"mission site name typed by the {player.name}: both machines have it", ok, site_names(both, site))
    ui.close_to_geoscape(player)


def row_look(both, player):
    picked = pick_look(player, BASE)
    ok = ui.poll(lambda: [looks(gc, BASE) for gc in both] == [picked, picked], 5)
    check(f"soldier look picked by the {player.name}: both machines have it", ok,
          f"picked={picked} host={looks(both[0], BASE)} client={looks(both[1], BASE)}")
    return picked


def rows_names(both):
    host, client = both
    craft = pick_craft(host, BASE, INTERCEPTOR)
    base = shared_fixture.world_dump(host)["bases"][0]
    site = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                    "lon": base["lon"] + 0.5, "lat": base["lat"] + 0.1, "race": "STR_SECTOID", "hours": 240})["site_id"]
    client.wait_for("the mission site on both machines", lambda: site_names(both, site)[1] is not None or None,
                    timeout=30, interval=0.2)
    for gc in both:
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})
        ui.close_to_geoscape(gc)
    row_craft(both, host, craft, "HOST BIRD", 1)
    row_site(both, host, site, "HOST SITE")
    row_look(both, host)
    row_craft(both, client, craft, "CLIENT BIRD", 0)
    row_craft(both, client, craft, "CLIENT ONE", 1)
    row_site(both, client, site, "CLIENT SITE")
    picked = row_look(both, client)
    return craft, site, picked


def row_resume(both, craft, site, picked):
    session.save_and_resume(*both, SAVE, RESUME_PORT)
    want = [{"name": "CLIENT ONE", "skin": 1}] * 2
    check("after a save and a join: the craft's name and skin", craft_fields(both, craft) == want,
          craft_fields(both, craft))
    check("after a save and a join: the mission site's name", site_names(both, site) == ["CLIENT SITE"] * 2,
          site_names(both, site))
    check("after a save and a join: the soldier's look", [looks(gc, BASE) for gc in both] == [picked, picked],
          f"picked={picked} host={looks(both[0], BASE)} client={looks(both[1], BASE)}")


# ---- the windows of a soldier -----------------------------------------------------------------------------------

def ids(gc):
    return [s["id"] for s in roster(gc, BASE)]


def record(gc, sid):
    return next((s for s in roster(gc, BASE) if s["id"] == sid), None)


def named(gc, text):
    """Id and owner of the soldier a caption names."""
    return next(((s["id"], s["owner"]) for s in roster(gc, BASE) if s["name"] in text), None)


def sack_question(gc):
    """The soldier the open "Sack X?" question names."""
    ui.wait_top(gc, "SackSoldierState")
    return next(filter(None, (named(gc, t) for t in ui.texts(gc))), None)


def open_info(gc, sid):
    gc.ok({"cmd": "open_soldier_info", "base": BASE, "soldierId": sid})
    ui.wait_top(gc, "SoldierInfoState")


def partner_sacks_before(both, player, partner, sid):
    """The partner sacks one of its soldiers that stands in front of `sid` in the base's list."""
    front = next(s["id"] for s in roster(partner, BASE) if s["owner"] == seat(partner))
    assert ids(partner).index(front) < ids(partner).index(sid), ("premise: it stands in front", front, sid)
    sack(both, partner, front)


def sack(both, player, sid):
    player.ok({"cmd": "sack", "base": BASE, "soldierId": sid})
    ui.poll(lambda: all(sid not in ids(gc) for gc in both), 10)
    assert all(sid not in ids(gc) for gc in both), ("premise: sacked on both machines", sid)


def own(gc):
    return [s["id"] for s in roster(gc, BASE) if s["owner"] == seat(gc)]


def row_sack(both, player, partner, sid, who):
    open_info(player, sid)
    ui.click(player, ui.button("SACK"))
    assert sack_question(player)[0] == sid, "premise: the question names the soldier"
    partner_sacks_before(both, player, partner, sid)
    left = ids(player)
    ui.click(player, ui.button("OK"))
    try:
        ui.poll(lambda: ids(both[0]) != left and ids(both[0]) == ids(both[1]), 5)
        gone = [[i for i in left if i not in ids(gc)] for gc in both]
    except Exception as e:  # noqa: BLE001 - the game ended at the click
        check(f"{who}: OK sacks the soldier the question names", False, f"the {player.name}'s game ended: {e!r}")
        raise
    check(f"{who}: OK sacks the soldier the question names", gone == [[sid], [sid]], f"named {sid}, gone {gone}")


def row_next_soldier(player):
    """Soldier Info is open again after row_sack: SACK names the soldier it shows."""
    if ui.poll(lambda: ui.top(player) == "SoldierInfoState", 3):
        time.sleep(0.3)
        ui.click(player, ui.button("SACK"))
        shown = sack_question(player)
        check("next soldier: after a sack Soldier Info shows a soldier of the player",
              shown and shown[1] == seat(player), f"shows (id, owner) {shown}, the player is {seat(player)}")
        ui.click(player, ui.button("CANCEL"))
    ui.close_to_geoscape(player)


def row_sack_gone(both, player):
    sid = own(player)[1]
    open_info(player, sid)
    ui.click(player, ui.button("SACK"))
    assert sack_question(player)[0] == sid, "premise: the question names the soldier"
    # only its owner can let it go: an order of the player that was still on its way
    index = [b["name"] for b in player.ok({"cmd": "geo_state"})["bases"]].index(BASE)
    player.ok({"cmd": "shared_cmd", "jcmd": "sack", "baseId": index, "payload": {"soldierId": sid}})
    ui.poll(lambda: all(sid not in ids(gc) for gc in both), 10)
    assert all(sid not in ids(gc) for gc in both), ("premise: sacked on both machines", sid)
    time.sleep(0.5)
    left = ids(player)
    if ui.top(player) == "SackSoldierState":
        ui.click(player, ui.button("OK"))
        time.sleep(1.0)
    check("sack, gone: the question closes and nobody else goes",
          ui.top(player) != "SackSoldierState" and [ids(gc) for gc in both] == [left, left],
          f"left={left} now={[ids(gc) for gc in both]} stack={ui.stack(player)}")
    ui.close_to_geoscape(player)


def row_rank_armor(both, player, partner):
    for gc in both:
        gc.ok({"cmd": "give_items", "item": ARMOR_ITEM, "count": 2, "base": BASE})
        for sid in ids(gc):   # a rookie cannot be promoted by hand, a squaddie can be made a rookie
            gc.ok({"cmd": "set_soldier_rank", "soldierId": sid, "rank": SQUADDIE})
    for row, window, value, line, press in (
            ("rank", "SoldierRankState", ROOKIE, 0,
             lambda w: w["type"] == "InteractiveSurface" and (w["w"], w["h"]) == (26, 23)),
            ("armor", "SoldierArmorState", ARMOR, 1,
             lambda w: w["type"] == "TextButton" and "armor" in (w.get("text") or "").lower())):
        sid = own(player)[1]
        before = {s["id"]: s[row] for s in roster(both[0], BASE)}
        open_info(player, sid)
        ui.click(player, press)
        ui.wait_top(player, window)
        partner_sacks_before(both, player, partner, sid)
        ui.click(player, ui.kind("TextList"), dx=40, dy=line * 8 + 4)
        ui.poll(lambda: all(record(gc, sid)[row] == value for gc in both), 5)
        changed = [{s["id"]: s[row] for s in roster(gc, BASE) if s[row] != before[s["id"]]} for gc in both]
        check(f"{row}: it goes to the soldier the window names", changed == [{sid: value}] * 2,
              f"named {sid}, changed {changed}")
        ui.close_to_geoscape(player)


def row_diary(player):
    """From an own soldier with one of the partner behind it in the list, one step on each of the two pages."""
    mates = roster(player, BASE)
    mine = seat(player)
    sid = next(a["id"] for a, b in zip(mates, mates[1:]) if a["owner"] == mine and b["owner"] != mine)
    for page, opens in (("overview", []), ("combat page", ["COMBAT"])):
        open_info(player, sid)
        ui.click(player, ui.button("DIARY"))
        ui.wait_top(player, "SoldierDiaryOverviewState")
        for caption in opens:
            ui.click(player, ui.button(caption))
            ui.wait_top(player, "SoldierDiaryPerformanceState")
        for step in (">>", "<<"):
            ui.click(player, ui.button(step))
            title = next(filter(None, (named(player, t) for t in ui.texts(player))), None)
            check(f"diary, {page}: {step} shows a soldier of the player", title and title[1] == mine,
                  f"shows (id, owner) {title}, from {sid}")
        ui.click(player, ui.button(">>"))
        last = next(filter(None, (named(player, t) for t in ui.texts(player))), None)
        for _ in range(len(opens) + 1):
            ui.click(player, ui.button("OK"))
        ui.wait_top(player, "SoldierInfoState")
        ui.click(player, ui.button("SACK"))
        shown = sack_question(player)
        check(f"diary, {page}: OK leaves Soldier Info on the player's soldier that the diary showed",
              shown and shown[1] == mine and shown == last, f"diary (id, owner) {last}, SACK names {shown}")
        ui.click(player, ui.button("CANCEL"))
        ui.close_to_geoscape(player)


def rows_windows(both):
    host, client = both
    owners = [s["owner"] for s in roster(host, BASE)]
    assert owners.count(0) >= 4 and owners.count(1) >= 4, ("premise: a mixed roster", owners)
    row_diary(host)
    row_diary(client)
    row_sack(both, client, host, own(client)[1], "sack")
    row_next_soldier(client)
    row_sack_gone(both, client)
    row_rank_armor(both, client, host)
    last = roster(host, BASE)[-1]
    player, partner = (host, client) if last["owner"] == 0 else (client, host)
    row_sack(both, player, partner, last["id"], "sack, last")
    for gc in both:
        ui.close_to_geoscape(gc)


def main():
    tmp = tempfile.mkdtemp(prefix="coop_shared_names_")
    try:
        js = shared_fixture.bring_up("shared_names", (49776, 49777, 49076), mods=[make_mod(tmp)],
                                     host_options=OPTIONS, client_options=OPTIONS)
        both = (js.host, js.client)
        try:
            row_resume(both, *rows_names(both))
            shared_fixture.soldiers_of_two(*both)
            rows_windows(both)
            js.assert_world_equal("the end")
        finally:
            js.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if failures:
        print(f"FAIL {len(failures)} row(s): {failures}")
        sys.exit(2)
    print("PASS names, looks and the windows of a soldier")


if __name__ == "__main__":
    main()
