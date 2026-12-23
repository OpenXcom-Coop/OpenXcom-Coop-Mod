"""A host's game loads BMP pictures while it waits for a player.

A mod's BMP picture loads when a screen first shows it. While the host's game listened for players (TCP), its network
thread left the text "accept() failed" many times a millisecond. SDL shares that text between the threads, and its BMP
loader takes any text for a failure of its own. So the picture failed to load and the game ended with "<file>.bmp:accept()
failed", for example at EQUIP CRAFT with a mod whose background there is a BMP file.

One instance. The mod Coop_BmpPicture_Test holds one BMP picture.

  main_menu   No lobby: the picture loads 5000 times without a failure.
  in_lobby    The host has opened a TCP lobby and waits: the picture loads as often, also without a failure.

Before the fix in_lobby fails on a PC with several cores (22 to 83 percent of the loads on 16 cores). On one core the two
threads take turns and it passes.

EVIDENCE then PASS / FAIL per row; ONE run; exit 0 only if all pass, else 2.
Run:  py -3 tools/coop_test/test_host_bmp_pictures.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
from test_join_checks_tcp import host_lobby  # noqa: E402

MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_BmpPicture_Test")
PICTURE = "coop_picture.bmp"
LOADS = 5000


def load(gc, row):
    r = gc.ok({"cmd": "load_pictures", "file": PICTURE, "times": LOADS})
    ok = r["loaded"] == LOADS and r["failed"] == 0
    print(f"EVIDENCE {row}: loaded={r['loaded']} failed={r['failed']} error={r['error']!r}", flush=True)
    print(f"{'PASS' if ok else 'FAIL'} {row}", flush=True)
    return ok


def main():
    gc = harness.GameClient("bmp_host", 47996, harness.make_user_dir("host_bmp_pictures", mods=[MOD]))
    try:
        gc.spawn()
        gc.connect()
        gc.wait_for("main menu", lambda: session.has_state(gc, "MainMenuState") or None, timeout=120)
        ok = load(gc, "main_menu")
        host_lobby(gc, "")
        ok = load(gc, "in_lobby") and ok
        still = session.has_state(gc, "LobbyMenu")
        if not still:
            print("FAIL in_lobby: the lobby is gone", flush=True)
        ok = ok and still
    finally:
        harness.shutdown_clients(gc)
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
