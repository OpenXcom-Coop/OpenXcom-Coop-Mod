"""An order for a craft can reach the host when that craft's battle has just begun: it was on its way when the host started
the battle. The host refuses it, and the battle ends as it would without the order.

Before, the host carried the order out in the middle of the battle. The end of a battle reads from the craft's destination
what was fought over. After "go home" that was the craft's own base: the game took the battle for a lost defence of the base
and destroyed the base with everything in it. The host could crash as well.

Two players, a Separate campaign. Player 2's craft lands at a terror site. Each order comes without a screen's checks before
it. Rows:
  patrol  player 2 tells the fighting craft to patrol: refused, it is still at the site
  point   player 2 sends it somewhere else: refused, it is still at the site
  home    player 2 sends it home: refused, it is still at the site
  base    the battle is given up. Both games still have every base, and player 2's base still has its soldiers

Run: python tools/coop_test/test_order_for_fighting_craft.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 2


def main():
    good, bad = [], []

    def check(row, ok, told=""):
        print("%s %s%s" % ("PASS" if ok else "FAIL", row, "" if ok else ": %s" % (told,)), flush=True)
        (good if ok else bad).append(row)

    with party.Party("fighting_craft", players=GAMES) as p:
        p.start_campaign("separate")
        home, guest = p.bases[1], p.seat(1)
        bases = sorted(sep.owners(p.host).items())
        craft = sep.fly_to_site(p, 1)
        sep.wait_landing_question(p, 1)
        sep.land(p, 1)

        def now():
            return next(c for c in sep.base(p.host, home)["crafts"] if (c["type"], c["id"]) == (craft["type"], craft["id"]))
        assert now()["destKind"] == "site", ("setup: the craft is at the site", now())

        def order(row, command, more):
            count = sep.refusals(p.host)[0]
            sep.order(guest, command, home, dict({"craftId": craft["id"], "craftType": craft["type"]}, **more))
            end = time.monotonic() + 5
            while time.monotonic() < end and sep.refusals(p.host)[0] == count and now()["destKind"] == "site":
                time.sleep(0.05)
            count, reason, where = sep.refusals(p.host)[0] - count, sep.refusals(p.host)[1], now()["destKind"]
            check(row, (count, reason, where) == (1, "craft not ready", "site"),
                  "refusals %d, last reason %r, the craft's destination: %s" % (count, reason, where))
            for gc in p.all:        # the window of the refusal
                if session.top_state(gc) == "CoopState":
                    gc.ok({"cmd": "coop_dialog_back"})

        order("patrol", "craft_patrol", {"auto": False})
        order("point", "craft_retarget", {"targetType": "point", "lon": craft["lon"] + 0.5, "lat": craft["lat"]})
        order("home", "craft_return", {})

        guest.ok({"cmd": "battle_ui_press", "control": "abort"})
        guest.wait_for("the window ABORT MISSION", lambda: session.top_state(guest) == "AbortMissionState" or None, timeout=20)
        guest.ok({"cmd": "dismiss_popup"})
        p.wait_all("the page after the battle", lambda gc: not gc.cmd({"cmd": "battle_state"}).get("inBattle")
                   or any("Debriefing" in s for s in session.states_stripped(gc)), timeout=60)
        sep.close_windows(p)
        left = [sorted(sep.owners(gc).items()) for gc in p.all]
        check("base", all(x == bases for x in left) and all(sep.soldiers(gc, home) for gc in p.all),
              "the bases before the battle %s, after it %s" % (bases, left))
        p.assert_worlds_equal("after the battle")
    print("%d of %d rows" % (len(good), len(good) + len(bad)))
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
