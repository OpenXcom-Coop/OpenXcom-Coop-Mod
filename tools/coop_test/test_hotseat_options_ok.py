"""test_hotseat_options_ok.py: OK in the battle's options changes nothing in a hotseat battle (issue #357).

One hotseat New Battle (the bring-up, seed, soldier and alien of test_hotseat_turns). In turn 1 the soldier walks out
of the craft and player 2 walks one alien, so both explored maps hold tiles that the other side has not seen. Then:
  player1_ok  turn 2, player 1's turn: battle menu, GAME OPTIONS, OK, END TURN. Player 2 is on turn with real
              orders to give, and its map still holds everything the aliens explored in turn 1.
  player2_ok  turn 2, player 2's turn: the same OK. It is still player 2's turn. END TURN brings X-COM's turn 3 (not a
              second alien turn), every unit is back on its own side, and X-COM's map holds what X-COM explored and not
              what only the aliens did.

One line per check, exit 0 only when all pass.

Run:  py -3 tools/coop_test/test_hotseat_options_ok.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
import test_hotseat_turns as HT  # noqa: E402
from test_inventory_held import read_key  # noqa: E402
from test_synced_campaign_options import click_exact  # noqa: E402

HT.UDIR, HT.LABEL = "hotseat_options_ok", 49112
FAILS = []


def check(name, ok, detail):
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def options_ok(B):
    """The battle menu's key, GAME OPTIONS, OK, and the rebuilt battle screen on top again."""
    B.gc.ok({"cmd": "inject_input", "kind": "key", "key": read_key(B.gc.user_dir, "keyBattleOptions")})
    B.wait("battle menu", lambda: B.top() == "PauseState", 10)
    if not click_exact(B.gc, "GAME OPTIONS"):
        raise RuntimeError("no GAME OPTIONS button")
    B.wait("options", lambda: B.top() == "OptionsBattlescapeState", 10)
    if not click_exact(B.gc, "OK"):
        raise RuntimeError("no OK button")
    B.wait("battle screen after OK", lambda: B.top() == "BattlescapeState", 20)


def end_turn(B, what):
    """END TURN, the next side's turn screen (its side and turn), the screen closed with a key, the battle settled."""
    B.gc.ok({"cmd": "battle_action", "action": "end_turn_button"})
    B.wait("turn screen after " + what, lambda: B.top() == "NextTurnState", 60)
    b = B.bst()
    shown = (b.get("side"), b.get("turn"))
    B.gc.ok({"cmd": "inject_input", "kind": "key", "key": HT.SDLK_SPACE})
    settled, b, stack = B.settle(15)
    if not settled:
        raise RuntimeError("not settled after %s: side %r stack %s" % (what, b.get("side"), stack))
    return shown, {u["id"]: u for u in b["units"]}


def only_in(a, b):
    """Tiles whose floor is in map a and not in map b."""
    return [i for i in range(len(a) // 2) if int(a[2 * i:2 * i + 2], 16) & 4 and not int(b[2 * i:2 * i + 2], 16) & 4]


def has(bits, tiles):
    return sum(1 for i in tiles if int(bits[2 * i:2 * i + 2], 16) & 4)


def bring_up(B):
    gc = B.gc
    gc.spawn()
    gc.connect()
    gc.ok({"cmd": "open_new_battle"})
    B.wait("NewBattleState", lambda: session.has_state(gc, "NewBattleState"), 60)
    gc.ok({"cmd": "newbattle_mission", "type": HT.MISSION})
    gc.ok({"cmd": "newbattle_race", "race": HT.RACE})
    gc.ok({"cmd": "newbattle_hotseat", "on": True})
    gc.ok({"cmd": "set_seed", "seed": HT.SEED_A})
    gc.ok({"cmd": "newbattle_ok"})
    B.wait("BriefingState", lambda: session.has_state(gc, "BriefingState"), 180, 0.25)
    gc.ok({"cmd": "close_briefing"})
    B.wait("equip screen", lambda: session.has_state(gc, "InventoryState"), 30, 0.2)
    session.dismiss_battle_start_overlays(gc)
    B.wait("BattlescapeState on top", lambda: B.top() == "BattlescapeState", 30)
    fd = gc.ok({"cmd": "find_doors", "limit": 0})
    B.X, B.Y, B.Z = fd["mapSizeX"], fd["mapSizeY"], fd["mapSizeZ"]
    x, y, z = HT.S_HOME
    gc.ok({"cmd": "battle_teleport_unit", "unit": HT.S_WALK, "x": x, "y": y, "z": z, "dir": HT.S_DIR})
    for uid in list(B.units()):  # no reaction fire: every unit lives through both turns
        gc.ok({"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "reactions", "value": 0})


def play(B):
    walked, rec = B.walk(HT.S_WALK, HT.S_DEST)
    if not walked:
        raise RuntimeError("the soldier's walk: %s" % rec)
    shown, us = end_turn(B, "player 1's turn 1")
    if shown != (1, 1) or not HT.swapped(us)[0]:
        raise RuntimeError("no hand-over to player 2 in turn 1: %s" % (shown,))
    walked, rec = B.walk(HT.A, HT.A_DEST)
    if not walked:
        raise RuntimeError("the alien's walk: %s" % rec)
    aliens1 = B.bits()
    shown, us = end_turn(B, "player 2's turn 1")
    if shown != (0, 2):
        raise RuntimeError("no turn 2 for player 1: %s" % (shown,))
    xcom = B.bits()
    alien_only, xcom_only = only_in(aliens1, xcom), only_in(xcom, aliens1)
    if not alien_only or not xcom_only:
        raise RuntimeError("the two maps do not differ: %d / %d tiles" % (len(alien_only), len(xcom_only)))

    options_ok(B)
    check("player1_ok-map", B.bits() == xcom, "player 1's map is the same after OK: %r" % (B.bits() == xcom))
    shown, us = end_turn(B, "player 1's turn 2")
    ok, bad = HT.swapped(us)
    check("player1_ok-handover", shown == (1, 2) and ok, "turn screen (side, turn) %s (want (1, 2)), units on the wrong "
          "side %s" % (shown, bad))
    aliens2 = B.bits()
    check("player1_ok-alien_map", has(aliens2, alien_only) == len(alien_only) and has(aliens2, xcom_only) == 0,
          "player 2 sees %d of the %d tiles the aliens explored in turn 1 and %d of X-COM's %d own (want all, 0)"
          % (has(aliens2, alien_only), len(alien_only), has(aliens2, xcom_only), len(xcom_only)))

    options_ok(B)
    b = B.bst()
    ok, bad = HT.swapped({u["id"]: u for u in b["units"]})
    check("player2_ok-turn", b.get("side") == 0 and b.get("turn") == 2 and ok and B.bits() == aliens2,
          "side %r turn %r, units on the wrong side %s, map unchanged %r"
          % (b.get("side"), b.get("turn"), bad, B.bits() == aliens2))
    shown, us = end_turn(B, "player 2's turn 2")
    wrong = [[u["id"], u["faction"], u["originalFaction"]] for u in us.values()
             if not u["isOut"] and u["faction"] != u["originalFaction"]]
    check("player2_ok-xcom_turn", shown == (0, 3), "next turn screen (side, turn) %s (want (0, 3))" % (shown,))
    check("player2_ok-factions", not wrong, "units not on their own side %s" % wrong)
    xcom3 = B.bits()
    check("player2_ok-xcom_map", has(xcom3, xcom_only) == len(xcom_only) and has(xcom3, alien_only) == 0,
          "X-COM sees %d of its %d own tiles and %d of the %d only the aliens explored (want all, 0)"
          % (has(xcom3, xcom_only), len(xcom_only), has(xcom3, alien_only), len(alien_only)))


def main():
    t0, crash0 = time.time(), HT.crash_files()
    B = HT.Boot(harness.GameClient("hotseat_options_ok", HT.LABEL, harness.make_user_dir(HT.UDIR)))
    try:
        bring_up(B)
        play(B)
    except Exception as e:  # noqa: BLE001
        B.capture(repr(e))
        check("play", False, repr(e))
    finally:
        B.gc.shutdown()
    new = sorted(HT.crash_files() - crash0)
    check("no_crash", not new, "new crash files %s" % new)
    print("test_hotseat_options_ok: %s in %.1f s" % ("FAIL %s" % FAILS if FAILS else "PASS", time.time() - t0), flush=True)
    return 2 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
