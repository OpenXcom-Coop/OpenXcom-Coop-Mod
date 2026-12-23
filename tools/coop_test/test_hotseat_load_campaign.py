"""test_hotseat_load_campaign.py: a campaign has the hotseat setting it was saved with, whatever way it is loaded
(issue #360).

One solo campaign (the bring-up and landing of test_hotseat_campaign) gives the saves: solo.sav on the globe before
hotseat was ever on, hotseat.sav on the globe with hotseat and reaction fire on (both switched on in the HOTSEAT window),
hotseat_battle.sav in the hotseat battle after that, and broken.sav, the same battle with a damaged unit record.
  solo_over_battle   solo.sav loaded over the hotseat battle: hotseat is off
  solo_battle        its next battle has a computer opponent: after END TURN no alien is handed to a second player
  failed_load        broken.sav, whose load fails, over the solo campaign: that campaign goes on with hotseat off
  hotseat_from_menu  hotseat.sav loaded from the main menu: hotseat and reaction fire are on again
  hotseat_in_game    hotseat.sav loaded over the solo campaign: the same
  battle_from_menu   hotseat_battle.sav loaded from the main menu: hotseat is on
  original_format    a globe save without the setting (as older versions write it), loaded over a hotseat campaign: off

One line per check, exit 0 only when all pass.

Run:  py -3 tools/coop_test/test_hotseat_load_campaign.py
"""
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
import test_hotseat_campaign as HC  # noqa: E402

HC.UDIR, HC.LABEL = "hotseat_load_campaign", 49113
SQUAD = 4                         # enough soldiers for a landing, few enough for a short enemy turn
FAILS = []


def check(name, ok, detail):
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, detail), flush=True)
    if not ok:
        FAILS.append(name)
    return ok


def hotseat(B):
    c = B.gc.ok({"cmd": "get_coop"})
    return c.get("hotseat"), c.get("hotseatReactionFire")


def load(B, name, want_top):
    B.gc.ok({"cmd": "load_save_menu", "file": name})
    B.wait("%s after loading %s" % (want_top, name),
           lambda: B.top() == want_top and "LoadGameState" not in B.states(), 60)
    time.sleep(0.3)


def to_main_menu(B):
    B.gc.ok({"cmd": "disconnect_to_menu"})
    B.wait("main menu", lambda: B.top() == "MainMenuState", 60)


def save(B, name):
    B.gc.ok({"cmd": "save_game", "file": name})
    path = os.path.join(B.gc.user_dir, "xcom1", name)
    B.wait(name, lambda: os.path.exists(path), 20)
    return path


def rewrite(src, dst, change):
    with open(src, encoding="utf-8", newline="") as f:
        text = f.read()
    new = change(text)
    with open(dst, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    return new != text


def damage_a_unit(text):
    """The first unit of the battle gets an id that is no number."""
    at = text.index("\n  units:")
    return text[:at] + re.sub(r"(\bid: )-?\d+", r"\1damaged", text[at:], count=1)


def play(B):
    gc = B.gc
    HC.bring_up(B)
    solo = save(B, "solo.sav")
    HC.open_host_window(B)
    for caption, done in (("ENABLE REACTION FIRE", lambda: hotseat(B)[1] is True),
                          ("ENABLE HOTSEAT", lambda: hotseat(B)[0] is True)):
        B.click(caption)
        B.wait(caption, done, 5)
    HC.back_to_geoscape(B)
    save(B, "hotseat.sav")

    base = HC.roster(gc)
    ids, cid = sorted(s["id"] for s in base["soldiers"]), HC.skyranger(gc)["id"]
    for sid in ids:
        gc.cmd({"cmd": "craft_assign", "craft_id": cid, "soldier_id": sid, "on": sid in ids[:SQUAD], "base": base["name"]})
    squad_solo = save(B, "solo_ready.sav")  # the campaign without hotseat, its squad seated
    HC.land(B, cid, 0.10)
    battle = save(B, "hotseat_battle.sav")
    if hotseat(B) != (True, True):
        raise RuntimeError("the hotseat battle is not armed: %s" % (hotseat(B),))
    if not rewrite(battle, os.path.join(os.path.dirname(battle), "broken.sav"), damage_a_unit):
        raise RuntimeError("no unit record found to damage")

    load(B, "solo.sav", "GeoscapeState")
    check("solo_over_battle", hotseat(B)[0] is False, "hotseat %r (want False)" % hotseat(B)[0])

    B.gc.ok({"cmd": "geo_set_speed", "idx": 0})
    for sid in ids:
        gc.cmd({"cmd": "craft_assign", "craft_id": cid, "soldier_id": sid, "on": sid in ids[:SQUAD], "base": base["name"]})
    HC.land(B, cid, 0.10)
    nts = B.end_turn_to(1, 40)
    gc.ok({"cmd": "close_nextturn"})
    seen = []
    t0 = time.time()
    while time.time() - t0 < 60:  # the enemy's turn: no unit may change sides, then X-COM's turn 2 or the end
        b = B.bst()
        bad = [u["id"] for u in b.get("units", []) if not u["isOut"] and u["originalFaction"] == 1 and u["faction"] == 0]
        if bad:
            seen = bad
            break
        if B.top() in ("NextTurnState", "DebriefingState") and b.get("side") != 1:
            break
        time.sleep(0.1)
    check("solo_battle", bool(nts) and not seen, "aliens handed to a second player: %s" % seen)

    to_main_menu(B)
    load(B, "solo.sav", "GeoscapeState")
    before = hotseat(B)[0]
    gc.ok({"cmd": "load_save_menu", "file": "broken.sav"})
    B.wait("the load error", lambda: B.top() == "ErrorMessageState", 60)
    check("failed_load", before is False and hotseat(B)[0] is False,
          "hotseat %r before and %r after the failed load (want False, False)" % (before, hotseat(B)[0]))

    to_main_menu(B)
    load(B, "hotseat.sav", "GeoscapeState")
    check("hotseat_from_menu", hotseat(B) == (True, True), "hotseat, reaction fire %s (want both True)" % (hotseat(B),))
    load(B, "solo.sav", "GeoscapeState")
    off = hotseat(B)[0]
    load(B, "hotseat.sav", "GeoscapeState")
    check("hotseat_in_game", off is False and hotseat(B) == (True, True),
          "solo.sav %r (want False), then hotseat, reaction fire %s (want both True)" % (off, hotseat(B)))

    to_main_menu(B)
    load(B, "hotseat_battle.sav", "BattlescapeState")
    check("battle_from_menu", hotseat(B) == (True, True), "hotseat, reaction fire %s (want both True)" % (hotseat(B),))
    old = os.path.join(os.path.dirname(solo), "old.sav")
    rewrite(squad_solo, old, lambda t: re.sub(r"\ncoopHotseat\w*:[^\n]*", "", t))
    load(B, "old.sav", "GeoscapeState")
    check("original_format", hotseat(B)[0] is False, "hotseat %r (want False)" % hotseat(B)[0])


def main():
    t0, crash0 = time.time(), HC.crash_files()
    gc = harness.GameClient("hotseat_load_campaign", HC.LABEL, harness.make_user_dir(HC.UDIR))
    B = HC.Boot(gc)
    try:
        gc.spawn()
        gc.connect()
        play(B)
    except Exception as e:  # noqa: BLE001
        B.capture(repr(e))
        check("play", False, repr(e))
    finally:
        gc.shutdown()
    new = sorted(HC.crash_files() - crash0)
    check("no_crash", not new, "new crash files %s" % new)
    print("test_hotseat_load_campaign: %s in %.1f s" % ("FAIL %s" % FAILS if FAILS else "PASS", time.time() - t0),
          flush=True)
    return 2 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
