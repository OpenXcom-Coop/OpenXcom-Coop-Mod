"""test_ambient_sound_ends.py: the background sound of a battle ends when the player is back in the main menu.

A mod gives every terrain a background sound, and the game writes what it plays into a file. The file is read when the games
have ended: a part of it is loud (a battle runs) or holds nothing but silence (everything else, as the music is off).

Boot custom (NEW BATTLE co-op, key 49816):
  the second player's battle is loud; the host leaves for the main menu: silent; "Server connection lost.", OK: silent.
Boot campaign (a Shared campaign, key 49817):
  the second player's battle is loud; DISCONNECT in the CO-OP lobby over it: the server list and, after CANCEL, the main menu
  are silent.
No new crash log. Each cell prints PASS or FAIL with the values read. ONE run is the result, no skip path; exit 0 only when
every cell passes.

Run:  python tools/coop_test/test_ambient_sound_ends.py [custom|campaign ...]
"""

import array
import os
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["OXC_HARNESS_SOUND_FILE"] = "1"  # before any spawn
import harness  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
from repro_atom_walk import bring_up_lobby  # noqa: E402
from test_campaign_rejoin import dlg, q, short, stack, wait  # noqa: E402
from test_leave_waiting_window import cell, seen  # noqa: E402

KEY_CUSTOM, PORT_CAMPAIGN = "49816", 49817
MENU, LIST = "MainMenuState", "ServerList"
LOST = 21
TERRAINS = ("CULTA", "DESERT", "FOREST", "JUNGLE", "MARS", "MOUNT", "POLAR", "UBASE", "URBAN", "XBASE")
LOUD = 1000  # of 32767; the sound of the mod peaks at about 11000
harness.HERMETIC_OPTIONS = harness.HERMETIC_OPTIONS.replace("soundVolume: 0", "soundVolume: 80")


def make_mod():
    mod = os.path.join(harness.TEST_ROOT, "s%d_ambient_mod" % harness.HARNESS_SLOT, "Ambient_Test_Mod")
    shutil.rmtree(mod, ignore_errors=True)
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write("name: Ambient_Test_Mod\nversion: 1.0\ndescription: every terrain has a background sound\nauthor: test\n\n"
                "master: xcom1\n")
    with open(os.path.join(mod, "Ruleset", "ambient.rul"), "w", encoding="utf-8") as f:
        f.write("terrains:\n" + "".join("  - name: %s\n    ambience: 5\n    ambientVolume: 1.0\n" % t for t in TERRAINS))
    return mod


class Sound:
    """notes when to listen, and reads the files once the games have ended"""

    def __init__(self):
        self.parts = []

    def listen(self, name, gc, loud, wait_s=0.0):
        time.sleep(wait_s)
        begin = time.time()
        time.sleep(1.5)
        self.parts.append((name, gc, loud, begin + 0.3, time.time() - 0.2, stack(gc)))

    def check(self):
        for name, gc, loud, begin, end, states in self.parts:
            path = os.path.join(gc.user_dir, "audio.raw")
            info, start = os.stat(path), harness.file_created(path)
            a, b = (int(info.st_size * (t - start) / (info.st_mtime - start)) // 4 * 4 for t in (begin, end))
            with open(path, "rb") as f:
                f.seek(a)
                samples = array.array("h", f.read(b - a))
            peak = max((abs(x) for x in samples), default=None)
            cell(name, peak is not None and len(samples) > 1000 and (peak >= LOUD if loud else peak == 0),
                 {"peak": peak, "samples": len(samples), "stack": states})


def boot_custom(mod):
    host, client = (GameClient(name, i, make_user_dir("ambient_" + name, mods=(mod,))) for i, name in ((1, "host"), (2, "client")))
    sound = Sound()
    try:
        bring_up_lobby(host, client, KEY_CUSTOM)
        session.drive_to_battlescape(host, client, {}, seat_count=2)
        session.wait_host_idle(host, client)
        sound.listen("custom the second player hears the battle", client, True)
        sound.listen("custom the host hears the battle", host, True)
        q(host, {"cmd": "disconnect_to_menu"})
        wait("the player reads that the connection is lost", lambda: dlg(client).get("code") == LOST, 15.0)
        q(client, {"cmd": "coop_dialog_back"})
        cell("custom both are in the main menu", seen(lambda: stack(client) == stack(host) == [MENU], 10.0),
             {"host": stack(host), "player": stack(client)})
        sound.listen("custom the main menu is silent after the connection was lost", client, False, wait_s=3.0)
        sound.listen("custom the main menu is silent for the host who left", host, False)
    finally:
        shutdown_clients(host, client)
    sound.check()


def boot_campaign(mod):
    os.environ["OXC_TEST_EXTRA_MOD"] = mod
    sound = Sound()
    try:
        js = shared_fixture.bring_up("ambient_c", (1, 2, PORT_CAMPAIGN))
        try:
            host, client = js.host, js.client
            geo.slow_clock(host, client)
            session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
            sound.listen("campaign the second player hears the battle", client, True, wait_s=2.0)
            PB.open_lobby(client)
            session.click_widget_ready(client, "DISCONNECT")
            wait("the server list", lambda: stack(client)[-1:] == [LIST], 10.0)
            sound.listen("campaign the server list after DISCONNECT is silent", client, False, wait_s=3.0)
            session.click_widget_ready(client, "CANCEL")
            cell("campaign CANCEL leads to the main menu", seen(lambda: stack(client) == [MENU], 5.0), stack(client))
            sound.listen("campaign the main menu is silent", client, False, wait_s=3.0)
        finally:
            js.shutdown()
        sound.check()
    finally:
        os.environ.pop("OXC_TEST_EXTRA_MOD", None)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only, mod = sys.argv[1:], make_mod()
    for name, boot in (("custom", boot_custom), ("campaign", boot_campaign)):
        if only and name not in only:
            continue
        tb = time.time()
        try:
            boot(mod)
        except Exception as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            cell(name + " boot", False, {"error": short(e, 800)})
        print("boot %s %.1f s" % (name, time.time() - tb), flush=True)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no crash", not new, new)
    print("test_ambient_sound_ends: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0, LW.fails or ""),
          flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
