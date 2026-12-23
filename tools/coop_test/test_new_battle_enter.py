"""Enter on the NEW BATTLE screen starts the battle and does nothing else (one game).

  ENTER   the key that is bound to OK, pressed once: the battle's briefing comes up, and no co-op screen (server list or
          lobby) is on the stack, then or QUIET_S later.
  COOP    the COOP button still opens the co-op screen by a mouse click (a second NEW BATTLE screen).

Run:  python tools/coop_test/test_new_battle_enter.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session
from harness import GameClient, make_user_dir

K_RETURN = 13
QUIET_S = 1.0
COOP_SCREENS = ("ServerList", "LobbyMenu", "HostMenu", "DirectConnect")


def stack(g):
    return [s.split("::")[-1] for s in g.ok({"cmd": "get_state"})["states"]]


def new_battle(g):
    g.ok({"cmd": "open_new_battle"})
    g.wait_for("the NEW BATTLE screen", lambda: stack(g)[-1] == "NewBattleState", timeout=15)
    assert session.wait_widget_ready(g, "COOP") is not None, "NEW BATTLE shows no COOP button"


def main():
    t0 = time.time()
    g = GameClient("new-battle", None, make_user_dir("new_battle_enter"))
    try:
        g.spawn()
        g.connect(timeout=60)
        g.wait_for("the main menu", lambda: "MainMenuState" in stack(g), timeout=60)

        new_battle(g)
        session.click_widget_ready(g, "COOP")
        g.wait_for("the co-op screen after a click on COOP", lambda: stack(g)[-1] in COOP_SCREENS, timeout=15)
        print(f"PASS COOP: a click on COOP opens {stack(g)[-1]}")
        g.ok({"cmd": "close_screens"})
        g.wait_for("the main menu again", lambda: stack(g)[-1] == "MainMenuState", timeout=15)

        new_battle(g)
        g.ok({"cmd": "inject_input", "kind": "key", "key": K_RETURN, "unicode": K_RETURN})
        g.wait_for("the briefing after Enter", lambda: "BriefingState" in stack(g), timeout=60)
        time.sleep(QUIET_S)
        now = stack(g)
        assert now[-1] == "BriefingState" and not set(now) & set(COOP_SCREENS), (
            f"Enter on NEW BATTLE starts the battle and opens a co-op screen over it: {now}")
        print(f"PASS ENTER: the battle's briefing is on top: {now}")
    finally:
        g.shutdown()
    print(f"PASS test_new_battle_enter ({time.time() - t0:.1f} s)")


if __name__ == "__main__":
    main()
