"""test_battle_not_loadable.py: the second player's game cannot load the battle the host made (issue 495).

The join check compares the mods' names, versions and order, not their files. A second player whose copy of a mod misses
a map file therefore joins, and its game fails on the first battle that needs the file. Both players have to read that,
with the player and the file, and nobody may be left waiting for a battle that never comes.

The test mod gives one map a set of map files of its own (COOPLANE, a copy of the game's PLANE): the Skyranger, the
X-COM base or the alien base. The host's copy is whole, the second player's copy has the same name and version and misses
the three files.

  landing   a Separate campaign, the host's Skyranger lands. The battle is called off as a refused start is: both on the
            globe, the craft on its way home, the site still there. Both read a window with the reason, and after both
            closed it the clock runs again.
  custom    a custom battle. Both read the reason. The session ends, both end at the main menu.
  rejoin    a custom battle runs with a whole copy, the second player drops, and comes back with the broken copy. The
            host's battle stays as it is, its waiting window names the player and the file. The second player reads the
            reason and its button leads to the main menu. It comes back with a whole copy, and the battle goes on.
  base      a Separate campaign, aliens attack the host's base. A base defence cannot be called off: the host waits on the
            globe with the reason, the base has its stores back, and the defence starts for both when the second player
            is back with a whole copy.
  part2     part 2 of a custom battle's Cydonia mission. The host waits inside part 2, and part 2 starts for both when the
            second player is back with a whole copy.

One EVIDENCE line and one PASS / FAIL line per cell. Every row runs after a failure. Exit 0 only when every cell passes,
else 2.
Run:  python tools/coop_test/test_battle_not_loadable.py [row ...]
"""
import json
import os
import shutil
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import test_failed_base_defense as BD  # noqa: E402
import test_failed_battle_start as FS  # noqa: E402
import test_multistage as MS  # noqa: E402
import test_skirmish_rejoin_battle as RJ  # noqa: E402
from harness import EXE, GameClient, make_user_dir  # noqa: E402
from test_handshake_teardown import drive_to_seated  # noqa: E402

SILENT_SKIP = "tests how one player joins the host's lobby"

MISSING = "COOPLANE"
MOD = "coop_craft_map"
METADATA = """\
name: "Coop craft map test"
version: 1.0
description: "Test-only: the Skyranger with map files of its own."
author: coop harness

master: xcom1
"""
CRAFT = f"""\
crafts:
  - type: STR_SKYRANGER
    battlescapeTerrainData:
      name: PLANE
      mapDataSets:
        - BLANKS
        - {MISSING}
      mapBlocks:
        - name: PLANE
          width: 10
          length: 20
"""
# one more map data set at the end of the terrain's list: the map itself stays as it is
TERRAIN = """\
terrains:
  - name: %s
    mapDataSets: [%s]
"""
RULES = {"craft": CRAFT,
         "xcom_base": TERRAIN % ("XBASE", "BLANKS, XBASE1, XBASE2, " + MISSING),
         "alien_base": TERRAIN % ("UBASE", "BLANKS, U_BASE, U_WALL02, U_PODS, BRAIN, " + MISSING)}
MAP_OF = {"landing": "craft", "custom": "craft", "rejoin": "craft", "base": "xcom_base", "part2": "alien_base"}
KEYS = {"landing": "48641", "custom": "48642", "rejoin": "48643", "base": "48644", "part2": "48645"}
SETTLE_S = 20.0      # a refused start settles in about two seconds
fails = []


def make_mod(root, rules, whole):
    mod = os.path.join(root, rules, "whole" if whole else "broken", MOD)
    os.makedirs(os.path.join(mod, "TERRAIN"))
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write(METADATA)
    with open(os.path.join(mod, "Ruleset", "map_files.rul"), "w", encoding="utf-8") as f:
        f.write(RULES[rules])
    if whole:
        game = os.path.join(os.path.dirname(os.path.abspath(EXE)), "UFO", "TERRAIN")
        for ext in ("MCD", "PCK", "TAB"):
            shutil.copyfile(os.path.join(game, "PLANE." + ext), os.path.join(mod, "TERRAIN", MISSING + "." + ext))
    return mod


def cell(name, ok, seen):
    print("EVIDENCE %s: %s" % (name, json.dumps(seen, sort_keys=True, default=str)), flush=True)
    print("%s %s" % ("PASS" if ok else "FAIL", name), flush=True)
    if not ok:
        fails.append(name)


def look(gc):
    return {"stack": FS.stack(gc), "dialog": FS.dlg(gc), "battle": FS.bstate(gc)}


def reads(gc, *words):
    """the window on top holds every one of the words"""
    d = FS.dlg(gc)
    title = (d.get("title") or "").lower()
    return FS.stack(gc)[-1:] == ["CoopState"] and all(w.lower() in title for w in words)


def wait(pred, timeout=SETTLE_S):
    end = time.time() + timeout
    while time.time() < end:
        if pred():
            return True
        time.sleep(0.2)
    return bool(pred())


def pair(tag, client_mod, host_mod, spawn=True):
    host = GameClient("host", 1, make_user_dir("not_loadable_%s_host" % tag, mods=(host_mod,)))
    client = GameClient("client", 2, make_user_dir("not_loadable_%s_client" % tag, mods=(client_mod,)))
    if spawn:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
    return host, client


def both_read(row, host, client):
    """both players read who could not load the battle, and which file is missing"""
    ok = wait(lambda: reads(host, "ClientPlayer", MISSING) and reads(client, MISSING))
    cell(row + "-host_reads", reads(host, "ClientPlayer", MISSING), look(host))
    cell(row + "-client_reads", reads(client, MISSING), look(client))
    return ok


def row_landing(mods):
    host, client = pair("landing", mods["broken"], mods["whole"])
    try:
        x = SimpleNamespace(host=host, client=client, cid=None, site=None, b0=None)
        FS.camp(x, KEYS["landing"])
        host.ok({"cmd": "coop_mission_start"})
        both_read("landing", host, client)
        idle = wait(lambda: FS.bstate(host)["phase"] == "Idle" and FS.bstate(client)["phase"] == "Idle", 5.0)
        cell("landing-no_battle", idle and not FS.bstate(host)["inBattle"] and not FS.bstate(client)["inBattle"],
             {"host": FS.bstate(host), "client": FS.bstate(client)})
        craft, sites = FS.sky(host, x.cid), FS.sky(host, None, sites=True)
        cell("landing-world", craft.get("destKind") == "base" and x.site in sites, {"craft": craft, "sites": sites})
        for gc in (host, client):
            gc.cmd({"cmd": "coop_dialog_back"})
        globe = wait(lambda: FS.stack(host)[-1:] == ["GeoscapeState"] and FS.stack(client)[-1:] == ["GeoscapeState"], 10.0)
        cell("landing-globe", globe, {"host": FS.stack(host), "client": FS.stack(client)})
        # the game goes on: the clock of both runs

        def minutes(gc):
            t = gc.cmd({"cmd": "geo_state"}).get("time") or {}
            return (t.get("month"), t.get("day"), t.get("hour"), t.get("minute"))
        t0 = (minutes(host), minutes(client))
        for gc in (host, client):
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        runs = wait(lambda: minutes(host) != t0[0] and minutes(client) != t0[1], 15.0)
        cell("landing-clock_runs", runs, {"before": t0, "after": (minutes(host), minutes(client))})
    finally:
        shut(host, client)


def row_custom(mods):
    host, client = pair("custom", mods["broken"], mods["whole"])
    try:
        drive_to_seated(host, client, KEYS["custom"])
        host.ok({"cmd": "newbattle_ok"})
        both_read("custom", host, client)
        idle = wait(lambda: FS.bstate(host)["phase"] == "Idle" and FS.bstate(client)["phase"] == "Idle", 5.0)
        cell("custom-no_battle", idle, {"host": FS.bstate(host), "client": FS.bstate(client)})
        for gc in (host, client):
            for _ in range(3):
                if FS.stack(gc)[-1:] == ["CoopState"]:
                    gc.cmd({"cmd": "coop_dialog_back"})
                    time.sleep(0.5)
        menu = wait(lambda: FS.stack(host) == ["MainMenuState"] and FS.stack(client) == ["MainMenuState"], 10.0)
        cell("custom-main_menu", menu, {"host": FS.stack(host), "client": FS.stack(client)})
    finally:
        shut(host, client)


def waits_for_the_file(row, host, client):
    """the battle waits for the player whose game cannot load it: both read why, the host can wait or quit, the client leaves"""
    def host_reads():
        RJ.clear_popups(host, 1)
        return reads(host, "ClientPlayer", MISSING)
    wait(lambda: host_reads() and reads(client, MISSING), 60.0)
    d = host.cmd({"cmd": "coop_dialog_info"})
    cell(row + "-host_reads", reads(host, "ClientPlayer", MISSING) and d.get("code") == 62, look(host))
    cell(row + "-client_reads", reads(client, MISSING), look(client))
    cell(row + "-host_can_wait_or_quit", d.get("saveQuitVisible") is True and d.get("abandonVisible") is True
         and not d.get("backVisible"), d)


def leaves(row, host, client):
    client.cmd({"cmd": "coop_dialog_back"})
    cell(row + "-client_leaves", wait(lambda: FS.stack(client) == ["MainMenuState"], 10.0), look(client))
    again = wait(lambda: "to reconnect" in (FS.dlg(host).get("title") or ""), 20.0)
    cell(row + "-host_waits_again", again, look(host))


def resumes(host):
    """the second player is back: the host's RESUME comes, and is pressed"""
    def ready():
        RJ.clear_popups(host, 1)
        return session.everybody_is_back(host)
    back = wait(ready, 60.0)
    if back:
        session.press_back_when_shown(host, "everybody is back", codes=(62,))
    return back


def returning(tag, mod, slot):
    gc = GameClient("client%d" % slot, slot, make_user_dir("not_loadable_%s_client%d" % (tag, slot), mods=(mod,)))
    gc.spawn()
    gc.connect()
    return gc


def row_rejoin(mods):
    host, client = pair("rejoin", mods["whole"], mods["whole"])
    more = []
    try:
        RJ.start_skirmish_battle(host, client, KEYS["rejoin"])
        before = {"turn": RJ.battle(host).get("turn"), "units": len(RJ.battle(host).get("units", []))}
        client.kill()
        host.wait_for("host waits", lambda: FS.dlg(host).get("code") == 62 or None, timeout=60)

        broken = returning("rejoin", mods["broken"], 3)
        more.append(broken)
        RJ.rejoin_skirmish(broken, KEYS["rejoin"])
        waits_for_the_file("rejoin", host, broken)
        b = FS.bstate(host)
        cell("rejoin-battle_stays", b["phase"] == "Active" and b["peerAbsent"] is True and b["inBattle"] is True, b)
        leaves("rejoin", host, broken)

        whole = returning("rejoin", mods["whole"], 4)
        more.append(whole)
        RJ.rejoin_skirmish(whole, KEYS["rejoin"])
        on = resumes(host) and wait(lambda: FS.stack(host)[-1:] == ["BattlescapeState"]
                                    and FS.stack(whole)[-1:] == ["BattlescapeState"], 30.0)
        after = {"turn": RJ.battle(host).get("turn"), "units": len(RJ.battle(host).get("units", []))}
        cell("rejoin-battle_goes_on", on and after == before and RJ.battle(whole).get("phase") == "Active",
             {"before": before, "after": after, "host": look(host), "client": look(whole)})
    finally:
        shut(host, client, *more)


def both_in(host, client, mission):
    return wait(lambda: FS.bstate(host)["phase"] == FS.bstate(client)["phase"] == "Active"
                and FS.bstate(host)["battleId"] == FS.bstate(client)["battleId"]
                and host.cmd({"cmd": "battle_state"}).get("missionType") == mission, 60.0)


def row_base(mods):
    host, client = pair("base", mods["broken"], mods["whole"])
    more = []
    try:
        x = SimpleNamespace(host=host, client=client, cid=None, hbase=None)
        BD.basedef_head(x, KEYS["base"])
        stores = host.ok({"cmd": "base_report"})["storage"]
        ufo = BD.hook_cmd(host, BD.UFO)
        BD.hook_cmd(host, {"cmd": "trigger_base_defense", "ufo_id": ufo.get("ufo_id")})
        waits_for_the_file("base", host, client)
        time.sleep(3.0)     # a defence that starts again at once would show now
        now = host.ok({"cmd": "base_report"})["storage"]
        b, st = FS.bstate(host), FS.stack(host)
        cell("base-waits_on_the_globe", st[-2:] == ["GeoscapeState", "CoopState"] and b["phase"] == "Idle" and not b["inBattle"]
             and now == stores, {"host": look(host), "stores_back": now == stores})
        leaves("base", host, client)

        whole = returning("base", mods["whole"], 3)
        more.append(whole)
        whole.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEYS["base"], "player": "ClientPlayer"})
        on = resumes(host) and both_in(host, whole, "STR_BASE_DEFENSE")
        cell("base-defence_starts", on, {"host": look(host), "client": look(whole)})
    finally:
        shut(host, client, *more)


def row_part2(mods):
    host, client = pair("part2", mods["broken"], mods["whole"], spawn=False)     # boot_landing starts both
    more = []
    try:
        MS.PORT = KEYS["part2"]
        MS.boot_landing(host, client)
        guards = MS.trigger_stage_change(host, client, {})
        cell("part2-stage_change", not guards, guards)
        waits_for_the_file("part2", host, client)
        b, st = FS.bstate(host), FS.stack(host)
        cell("part2-waits_in_part_2", st[-2:] == ["BriefingState", "CoopState"] and b["phase"] == "Idle" and b["inBattle"] is True,
             look(host))
        leaves("part2", host, client)

        whole = returning("part2", mods["whole"], 3)
        more.append(whole)
        RJ.rejoin_skirmish(whole, KEYS["part2"])
        on = resumes(host) and both_in(host, whole, "STR_MARS_THE_FINAL_ASSAULT")
        cell("part2-starts", on, {"host": look(host), "client": look(whole)})
    finally:
        shut(host, client, *more)


def shut(*gcs):
    for gc in gcs:
        try:
            if gc.proc is not None and gc.proc.poll() is None:
                gc.shutdown()
        except Exception as e:  # noqa: BLE001 - a machine that is gone is a value here
            print("EVIDENCE shutdown %s: %s" % (gc.name, str(e)[:200]), flush=True)


ROWS = {"landing": row_landing, "custom": row_custom, "rejoin": row_rejoin, "base": row_base, "part2": row_part2}


def main():
    root = tempfile.mkdtemp(prefix="coop_craft_map_")
    try:
        mods = {rules: {"whole": make_mod(root, rules, True), "broken": make_mod(root, rules, False)} for rules in RULES}
        crash0 = session._crash_log_snapshot()
        for name in sys.argv[1:] or list(ROWS):
            try:
                ROWS[name](mods[MAP_OF[name]])
            except Exception as e:  # noqa: BLE001 - a row that breaks off is a failed row, the next one still runs
                cell(name + "-reached_its_end", False, "%s: %s" % (type(e).__name__, str(e)[:600]))
        new = sorted(session._crash_log_snapshot() - crash0)
        cell("no_crash_log", not new, new)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("test_battle_not_loadable %s: %s" % ("FAIL" if fails else "PASS", " ".join(fails) or "every cell"), flush=True)
    sys.exit(2 if fails else 0)


if __name__ == "__main__":
    main()
