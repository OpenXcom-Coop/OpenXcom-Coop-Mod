"""A co-op campaign can be hosted only under the player name that created it. START HOST under another name is refused
with a window that names the right player (issue #318).

ONE game, no partner: a saved Shared campaign (fixtures/shared_battle.sav) goes through the Load screen into the host
window, and the real START HOST button is pressed (host_menu_host) with the player name Bob.
  refused_text   the window says "This campaign can only be hosted by <the first player of the save>.", with an OK.
  back_to_host   OK returns to the host window, and nothing is hosted.
Without the fix the window says "Go to Geoscape to begin the co-op mission.".

Exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_wrong_host_name.py
"""

import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402

FIXTURE = "shared_battle.sav"
HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    t0, results = time.time(), {}
    path = os.path.join(HERE, "fixtures", FIXTURE)
    with open(path, encoding="utf-8", errors="replace") as f:
        owner = re.search(r"^coopPlayers:\s*(?:\[\s*|\n\s*-\s*)\"?([^\",\]\r\n]+)", f.read(), re.M).group(1).strip()
    user_dir = make_user_dir("wrong_host_name")
    os.makedirs(os.path.join(user_dir, "xcom1"), exist_ok=True)
    shutil.copyfile(path, os.path.join(user_dir, "xcom1", FIXTURE))
    host = GameClient("host", None, user_dir)
    try:
        host.spawn()
        host.connect()
        host.ok({"cmd": "load_save_menu", "file": FIXTURE})
        host.wait_for("the host window", lambda: session.has_state(host, "HostMenu"))
        assert owner != "Bob", owner
        host.ok({"cmd": "host_menu_host", "visibility": 0, "port": "0", "player": "Bob"})
        host.wait_for("the window over the host window", lambda: session.has_state(host, "CoopState"), timeout=10)
        d = host.cmd({"cmd": "coop_dialog_info"})
        results["refused_text"] = (d.get("title") == f"This campaign can only be hosted by {owner}."
                                   and d.get("backVisible") is True,
                                   {k: d.get(k) for k in ("code", "title", "backText", "backVisible")})
        host.ok({"cmd": "coop_dialog_back"})
        host.wait_for("the window closed", lambda: not session.has_state(host, "CoopState"), timeout=10)
        c = host.cmd({"cmd": "get_coop"})
        results["back_to_host"] = (session.has_state(host, "HostMenu") and not session.has_state(host, "LobbyMenu")
                                   and not c.get("coopSession"),
                                   {"stack": host.cmd({"cmd": "get_state"}).get("states"), "session": c.get("coopSession")})
    except Exception as e:
        results["run"] = (False, f"{type(e).__name__}: {str(e)[:500]}")
    finally:
        host.kill()
    for name in ("refused_text", "back_to_host", "run"):
        if name in results or name != "run":
            ok, why = results.get(name, (False, "not reached"))
            print(f"{'PASS' if ok else 'FAIL'} {name}: {why}", flush=True)
    good = len(results) == 2 and all(ok for ok, _ in results.values())
    print(f"\nwrong_host_name: {'PASS' if good else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    return 0 if good else 2


if __name__ == "__main__":
    sys.exit(main())
