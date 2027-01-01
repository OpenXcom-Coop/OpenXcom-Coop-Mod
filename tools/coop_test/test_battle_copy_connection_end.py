"""test_battle_copy_connection_end.py: the connection ends while a game writes its copy of the battle.

After every action the second player's game (the client) writes its whole battle into a copy and compares the copy's hash
with the one the host sent. The network thread can end the connection in the middle of that. The copy must still be the
co-op battle from its first unit to its last: the units written after the end lacked the values only a co-op battle
writes (`coopDark`, `coopMaxArmor`), so the player got a false desync report on top of the lost connection. A save the
host makes has the same rule.

THREE boots, terror mission skirmish (host set_seed 1 before newbattle_ok, two seats, AI pinned neutral), lobby key 49739.
The test command battle_save_hold stops the next written battle in front of its second non-soldier unit (or in front of
everything) until the connection has ended, so the end always falls inside the copy.
  client_check   the host kneels a soldier and its game quits while the client checks that action: the client reports no
                 desync (no DESYNC log line, no report file, no report window) and shows "Server connection lost".
  host_save      the client's game dies while the host saves: every non-soldier unit in the file has its co-op values.
  paused_save    (same boot) the host saves again while its battle waits for the lost partner: the same, and the
                 file still names the battle's turn mode.
  host_save_start  as host_save, but the connection ends ahead of the first line of the battle.
  solo_after     (same boot) the host leaves for the main menu, starts a single-player battle and saves it: the file has no
                 co-op values at all.
Every boot also asserts no new crash file.

One EVIDENCE line and one PASS / FAIL line per row. One run is the result, no skip path. Exit 0 only when every row
passes, else 2.

Run:  python tools/coop_test/test_battle_copy_connection_end.py
"""

import glob
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import test_hash_coverage as HV  # noqa: E402
import test_host_combat as HC  # noqa: E402

SILENT_SKIP = "tests what the host does when its only other player is gone: with more players the game goes on or waits"

KEY = "49739"
MISSION, SEED_MAP = "STR_TERROR_MISSION", 1
HELD = "[coop-test] battle_save_hold: held at unit record"
GOES_ON = "[coop-test] battle_save_hold: goes on"
DESYNC = "[coop-hash] DESYNC:"
LOST_CODE, WAIT_CODE = 21, 62      # "Server connection lost"; "Waiting for <name> to reconnect..."
UNIT_KEYS = ("coopDark:", "coopMaxArmor:")
BATTLE_KEYS = UNIT_KEYS + ("coopTurnMode:", "coopItemIdCtr:", "coopActiveSeat:", "coopDeployment:")
WAIT_S = 20


def log_lines(gc, text):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return [line.strip() for line in f if text in line]


def wait_until(pred, timeout=WAIT_S, interval=0.05):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(interval)
    return bool(pred())


def dialog(gc):
    return gc.cmd({"cmd": "coop_dialog_info"}).get("code")


def bring_up(row):
    host, client = (GameClient(who, 0, make_user_dir(f"battle_copy_{row}_{who}")) for who in ("host", "client"))
    try:
        HC.bring_up_lobby_roster_pinned(host, client, KEY)
        session.drive_to_battlescape(host, client, {}, mission=MISSION, seat_count=2,
                                     pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": SEED_MAP}))
        session.pin_ai_neutral(host, client, tag=row)
        session.wait_host_idle(host, client, timeout=30)
        session.assert_hash_clean(host, client, full=True, what=f"{row} bring-up")
    except BaseException:
        shutdown(host, client)
        raise
    return host, client


def shutdown(*games):
    for gc in games:
        try:
            gc.shutdown()
        except Exception as e:
            print(f"[battle_copy] shutdown {gc.name}: {type(e).__name__}: {e}", flush=True)


def arm(gc, at_start=False):
    """Holds gc's next written battle in front of its second non-soldier unit, or ahead of everything; returns how many
    non-soldier units it has."""
    units = battle_state(gc)["units"]
    others = [i for i, u in enumerate(units, 1) if u["id"] >= 1000000]
    assert len(others) >= 3, f"setup: {len(others)} non-soldier units (want >= 3)"
    gc.ok({"cmd": "battle_save_hold", "unit": 0 if at_start else others[1]})
    return len(others)


def row_client_check(host, client, ev):
    ev["others"] = arm(client)
    kneeler = min(u["id"] for u in battle_state(host)["units"]
                  if u.get("faction") == 0 and u.get("coop") == 0 and not u.get("isOut"))
    notes = []
    ev["seq"] = HV.host_kneel(host, client, kneeler, notes, wait_client=False)[2]
    assert not notes, f"setup: {notes}"
    assert wait_until(lambda: log_lines(client, HELD)), "setup: the client never wrote its copy of the battle"
    host.shutdown()
    assert wait_until(lambda: log_lines(client, GOES_ON)), "setup: the client's copy never went on"
    ev["hold"] = client.cmd({"cmd": "battle_save_hold"}).get("hold")
    assert ev["hold"] == {"armed": False, "held": True, "linkEnded": True}, f"setup: {ev['hold']}"
    ev["lost"] = wait_until(lambda: dialog(client) == LOST_CODE)
    report = client.cmd({"cmd": "report_state"})
    ev.update(desync=log_lines(client, DESYNC), window=report.get("window"), raised=report.get("raiseCount"),
              dialog=dialog(client), stack=session.states_stripped(client), desyncSeen=event_state(client).get("desyncSeen"),
              reports=[os.path.basename(p) for p in glob.glob(os.path.join(client.user_dir, "desync-reports", "*"))])
    fails = []
    if ev["desync"] or ev["reports"] or ev["window"] or ev["raised"]:
        fails.append(f"a false desync: {ev['desync']}, reports {ev['reports']}, window {bool(ev['window'])}")
    if not ev["lost"]:
        fails.append(f"the client shows dialog {ev['dialog']} (want {LOST_CODE}: Server connection lost)")
    return fails


def saved_text(gc, name):
    with open(os.path.join(gc.user_dir, "xcom1", name), encoding="utf-8", errors="replace") as f:
        return f.read()


def saved_battle(gc, name):
    """The battle in the save `name`: how often each co-op unit value occurs, and the saved turn mode."""
    text = saved_text(gc, name)
    mode = [line.split(":", 1)[1].strip() for line in text.splitlines() if line.strip().startswith("coopTurnMode:")]
    return dict({k: text.count(k) for k in UNIT_KEYS}, turnMode=mode)


def check_save(ev, others):
    fails = [f"{ev[k]} of {others} non-soldier units have {k[:-1]}" for k in UNIT_KEYS if ev[k] != others]
    if ev["turnMode"] != ["parallel"]:
        fails.append(f"saved turn mode {ev['turnMode']} (want ['parallel'])")
    return fails


def row_host_save(host, client, ev, at_start=False):
    ev["others"] = arm(host, at_start)

    def drop():
        if wait_until(lambda: log_lines(host, HELD)):
            client.kill()
    killer = threading.Thread(target=drop)
    killer.start()
    try:
        host.ok({"cmd": "save_game", "file": "held.sav"})
    finally:
        killer.join()
    ev["hold"] = host.cmd({"cmd": "battle_save_hold"}).get("hold")
    assert ev["hold"] == {"armed": False, "held": True, "linkEnded": True}, f"setup: {ev['hold']}"
    ev.update(saved_battle(host, "held.sav"))
    return check_save(ev, ev["others"])


def row_host_save_start(host, client, ev):
    return row_host_save(host, client, ev, at_start=True)


def row_paused_save(host, _client, ev):
    ev["others"] = len([u for u in battle_state(host)["units"] if u["id"] >= 1000000])
    assert wait_until(lambda: dialog(host) == WAIT_CODE), f"setup: the host shows dialog {dialog(host)}"
    host.ok({"cmd": "save_game", "file": "paused.sav"})
    ev.update(saved_battle(host, "paused.sav"))
    return check_save(ev, ev["others"])


def row_solo_after(host, _client, ev):
    assert wait_until(lambda: dialog(host) == WAIT_CODE), f"setup: the host shows dialog {dialog(host)}"
    host.ok({"cmd": "disconnect_to_menu"})
    host.wait_for("main menu", lambda: session.top_state(host) == "MainMenuState" or None, timeout=WAIT_S)
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("new battle screen", lambda: session.has_state(host, "NewBattleState") or None, timeout=WAIT_S)
    host.ok({"cmd": "newbattle_mission", "type": MISSION})
    host.ok({"cmd": "newbattle_ok"})
    host.wait_for("briefing", lambda: session.has_state(host, "BriefingState") or None, timeout=60)
    host.ok({"cmd": "close_briefing"})
    host.wait_for("battlescape", lambda: session.has_state(host, "BattlescapeState") or None, timeout=60)
    host.ok({"cmd": "save_game", "file": "solo.sav"})
    text = saved_text(host, "solo.sav")
    ev["units"] = len(battle_state(host)["units"])
    ev["found"] = {k: text.count(k) for k in BATTLE_KEYS}
    assert ev["units"] and "\nbattleGame:" in text, "setup: the save holds no battle"
    return [f"a single-player save holds co-op values: {ev['found']}"] if any(ev["found"].values()) else []


def main():
    t0, results = time.time(), []
    for boot, rows in (("check", (("client_check", row_client_check),)),
                       ("save", (("host_save", row_host_save), ("paused_save", row_paused_save))),
                       ("start", (("host_save_start", row_host_save_start), ("solo_after", row_solo_after)))):
        crash0 = session._crash_log_snapshot()
        host, client = bring_up(boot)
        try:
            for name, row in rows:
                ev = {}
                try:
                    fails = row(host, client, ev)
                except Exception as e:
                    fails = [f"{type(e).__name__}: {e}"]
                print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
                print(f"{'FAIL' if fails else 'PASS'} {name}{': ' + '; '.join(fails) if fails else ''}", flush=True)
                results.append(not fails)
        finally:
            shutdown(host, client)
        crash = sorted(session._crash_log_snapshot() - crash0)
        if crash:
            print(f"FAIL {boot}: new crash files {crash}", flush=True)
            results.append(False)
    print(f"\ntest_battle_copy_connection_end: {sum(results)}/{len(results)} passed in {time.time() - t0:.1f}s", flush=True)
    return 0 if all(results) else 2


if __name__ == "__main__":
    sys.exit(main())
