"""Shared campaign: alien missiles destroy the only base. As in single player, the second player reads the message that
the base is destroyed and presses OK, and only then does its ending start.

A throwaway mod gives the Battleship a nuclear payload (missilePower < 0), so the base is lost without a battle. The
client closes the attack alert and is back on its globe when the host presses OK on its base-destroyed window. The
host's ending starts at once. The client's message must stay up with no end screen until the client's OK, and the
client opens one message and one ending (lose_last_base in test_separate_campaign_base_loss.py). A client that starts
its ending with the host fails with "the client opened ['CutsceneState', ...] before its message was closed".

Run:  py -3 tools/coop_test/test_shared_last_base_lost.py
"""

import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo
import shared_fixture
import test_separate_campaign_base_loss as base_loss


def main():
    tmp = tempfile.mkdtemp(prefix="coop_nuclear_mod_")
    failed = False
    try:
        js = shared_fixture.bring_up("shared_last_base", (49054, 49055, 49056), mods=[base_loss.make_mod(tmp)])
        host, client = js.host, js.client
        try:
            geo.slow_clock(host, client)
            assert base_loss.base_names(host) == base_loss.base_names(client) == {"HostBase"}, (
                base_loss.base_names(host), base_loss.base_names(client))
            how = base_loss.lose_last_base(host, client, "HostBase", shared=True)
            print(f"PASS the last shared base is lost: the client's ending starts after its OK on the message ({how})")
        except AssertionError as exc:
            failed = True
            print(f"FAIL the last shared base is lost: {exc}")
        finally:
            js.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
