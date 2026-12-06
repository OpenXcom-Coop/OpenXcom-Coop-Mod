"""test_end_turn_indicator.py: in a parallel-turn co-op battle, each machine
shows who has pressed END TURN.

The END TURN tally text ("END TURN 1/2") is green on a machine whose player
has pressed END TURN (or cannot press it right now) and red on a machine whose
player can still press it and has not. The END TURN button of the player who
pressed it shows the EndTurnButtonPressed frame; pressing again restores the
button's normal pixels exactly.

ONE boot: the seated parallel-turn fixture of test_end_turn_tally.py
(STR_SMALL_SCOUT, `set_seed 1`, seat_count=2, AI-neutral pin). Every cell is
asserted on both machines and prints one PASS/FAIL line; the exit code is 0
only when every cell passes.

Stock UFO colours: green = 54 (the `squadsightUnits` interface colour), red = 32.

Run:  py -3 tools/coop_test/test_end_turn_indicator.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
from session import battle_state, pin_ai_neutral, assert_hash_clean, FACTION_PLAYER
from test_end_turn_tally import bring_up_lobby, MISSION

GREEN = 54
RED = 32
TEXT_1_OF_2 = "END TURN 1/2"

RESULTS = []


def cell(name, ok, detail):
    RESULTS.append((name, bool(ok)))
    print(f"{'PASS' if ok else 'FAIL'}: {name}: {detail}")


def probe(gc):
    bs = battle_state(gc)
    return {k: bs.get(k) for k in ("coopEndTurnText", "coopEndTurnArmed", "coopEndTurnTextColor",
                                   "coopEndTurnNotReady", "coopEndTurnPressedShown",
                                   "coopEndTurnButtonCrc")}


def states(gc):
    return [s.replace("class OpenXcom::", "") for s in session.states(gc)]


def wait_text(host, client, text, what):
    def both():
        return True if (battle_state(host).get("coopEndTurnText") == text
                        and battle_state(client).get("coopEndTurnText") == text) else None
    host.wait_for(what, both, timeout=15)


def check_pressed(name, presser, other, pw, ow):
    """Cells for one machine pressed and the other not."""
    p = probe(presser)
    o = probe(other)
    cell(f"{name} {pw} text", p["coopEndTurnText"] == TEXT_1_OF_2, p)
    cell(f"{name} {ow} text", o["coopEndTurnText"] == TEXT_1_OF_2, o)
    cell(f"{name} {pw} green, ready, pressed frame",
         p["coopEndTurnTextColor"] == GREEN and p["coopEndTurnNotReady"] is False
         and p["coopEndTurnPressedShown"] is True, p)
    cell(f"{name} {ow} red, not ready, normal button",
         o["coopEndTurnTextColor"] == RED and o["coopEndTurnNotReady"] is True
         and o["coopEndTurnPressedShown"] is False, o)


def run():
    port = "48163"
    host = GameClient("host", 49556, make_user_dir("test_end_turn_indicator_host"))
    client = GameClient("client", 49557, make_user_dir("test_end_turn_indicator_client"))
    seated = {}
    try:
        bring_up_lobby(host, client, port)
        session.drive_to_battlescape(host, client, seated, mission=MISSION, seat_count=2,
                                     pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": 1}))
        pinned = pin_ai_neutral(host, client, tag="end_turn_indicator")
        assert pinned, "pin_ai_neutral pinned no unit"

        # 1. Nobody pressed.
        base = {}
        for gc, who in ((host, "host"), (client, "client")):
            p = probe(gc)
            base[who] = p["coopEndTurnButtonCrc"]
            cell(f"1 {who} hidden, normal button",
                 p["coopEndTurnText"] == "" and p["coopEndTurnPressedShown"] is False, p)

        # 2. The client presses END TURN.
        client.ok({"cmd": "battle_action", "action": "end_turn_button"})
        wait_text(host, client, TEXT_1_OF_2, "both show END TURN 1/2 after the client's press")
        check_pressed("2", client, host, "client", "host")

        # 3. The client opens its own soldier's inventory over the battlescape and closes it.
        cs = battle_state(client)
        uid = next((u["id"] for u in cs["units"] if u.get("coop") == 1
                    and u.get("faction") == FACTION_PLAYER and not u.get("isOut")), None)
        r = client.cmd({"cmd": "battle_open_inventory", "unit": uid})
        opened = r.get("opened") is True and "InventoryState" in states(client)
        cell("3 client inventory opened while armed", opened, r)
        client.ok({"cmd": "battle_close_inventory"})
        client.wait_for("client inventory closed",
                        lambda: ("InventoryState" not in states(client)) or None, timeout=15)
        p = probe(client)
        cell("3 client pressed frame and green after the screen closed",
             p["coopEndTurnPressedShown"] is True and p["coopEndTurnTextColor"] == GREEN, p)

        # 4. The client presses again.
        client.ok({"cmd": "battle_action", "action": "end_turn_button"})
        wait_text(host, client, "", "both hide the text after the client's second press")
        for gc, who in ((host, "host"), (client, "client")):
            p = probe(gc)
            cell(f"4 {who} hidden, normal button restored exactly",
                 p["coopEndTurnText"] == "" and p["coopEndTurnPressedShown"] is False
                 and p["coopEndTurnButtonCrc"] == base[who], dict(p, baselineCrc=base[who]))

        # 5. The host presses.
        host.ok({"cmd": "battle_action", "action": "end_turn_button"})
        wait_text(host, client, TEXT_1_OF_2, "both show END TURN 1/2 after the host's press")
        check_pressed("5", host, client, "host", "client")

        # 6. Hash check.
        try:
            hh, _ = assert_hash_clean(host, client, full=True, what="end of test_end_turn_indicator")
            cell("6 hash clean", True, f"{len(hh)} buckets equal")
        except AssertionError as e:
            cell("6 hash clean", False, e)
    finally:
        host.shutdown()
        client.shutdown()


def main():
    t0 = time.time()
    try:
        run()
    except (AssertionError, TimeoutError) as e:
        print(f"FAIL: fixture: {type(e).__name__}: {e}")
        RESULTS.append(("fixture", False))
    failed = [n for n, ok in RESULTS if not ok]
    print(f"test_end_turn_indicator: {len(RESULTS) - len(failed)}/{len(RESULTS)} cells pass "
          f"({time.time() - t0:.1f} s)")
    if failed:
        print("test_end_turn_indicator: FAIL")
        sys.exit(2)
    print("test_end_turn_indicator: PASS")


if __name__ == "__main__":
    main()
