"""test_host_again_in_campaign.py: the host of a running campaign presses DISCONNECT in the CO-OP lobby and hosts again.

The other player joins, the host presses RESUME CAMPAIGN and then RESUME. The host is then back on the screen from which it
opened the pause menu: on the globe the clock runs for both players, in a battle both play on with equal battles. The pause
menu does not stay open.

Boot shared (SHARED campaign, key 49231): the globe. Its battle is the row shared_again of test_host_again_in_battle.py.
Boot separate (SEPARATE campaign, key 49232) and boot pvp (PvP campaign, the second player plays the aliens, key 49233): the
globe, then a battle.
No new crash log. Each cell prints PASS or FAIL with the values read. A row that cannot go on fails, and the rows after it in
that boot fail as not run. ONE run is the result, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_host_again_in_campaign.py [shared|separate|pvp ...]
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import separate_campaign_fixture as scf  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_campaign_battle_gm2 as G2F  # noqa: E402
import test_campaign_resume_gm2 as RG2  # noqa: E402
import test_host_again_in_battle as HA  # noqa: E402
import test_leave_waiting_window as LW  # noqa: E402
import test_partner_leaves_behind_lobby as PB  # noqa: E402
from test_campaign_rejoin import Stop, hash_ok, q, short, stack, top, wait, walk_far  # noqa: E402
from test_leave_waiting_window import BS, ESC, GEO, cell, key, seen  # noqa: E402

SILENT_SKIP = "tests what the host does when its only other player is gone: with more players the game goes on or waits"

KEY_SHARED, KEY_SEPARATE, KEY_PVP = 49231, 49232, 49233
RESUME = "RESUME CAMPAIGN"
CLOCK_S = 5.0            # the globe's clock moves about 5 minutes a second at the speed set here


def again(name, host, client, port, screen):
    """DISCONNECT, START HOST, the player joins, RESUME CAMPAIGN, RESUME"""
    HA.disconnect(host, client, HA.WINDOW)
    HA.start_host(host, str(port))
    LW.join(host, client, port)

    def offered():
        LW.popups(host, client)
        return top(client) == HA.LOBBY and HA.lobby(host).get("buttonVisible") is True and HA.lobby(host).get("buttonText") == RESUME
    wait("the host's " + RESUME, offered, HA.JOIN_S)
    session.click_widget_ready(host, RESUME)
    LW.resume(host)
    ok = seen(lambda: top(host) == screen and top(client) == screen, 10.0)
    cell(name + " RESUME leads the host back to the game", ok and HA.PAUSE not in stack(host),
         {"host": stack(host), "client": stack(client)})
    return ok


def close_menu(host, screen):
    """the rows after a failed one start from the game too"""
    if top(host) == HA.PAUSE:
        key(host, ESC)
        wait("the host's game", lambda: top(host) == screen, 10.0)


def globe(name, host, client, port):
    geo.slow_clock(host, client)
    again(name, host, client, port, GEO)
    before = [geo.game_minutes(gc) for gc in (host, client)]
    for gc in (host, client):
        q(gc, {"cmd": "geo_set_speed", "idx": 2})
    ran = seen(lambda: all(geo.game_minutes(gc) > b for gc, b in zip((host, client), before)), CLOCK_S)
    cell(name + " the clock runs for both", ran, {"before": before, "after": [geo.game_minutes(gc) for gc in (host, client)],
                                                  "host": stack(host), "client": stack(client)})
    close_menu(host, GEO)
    geo.slow_clock(host, client)
    geo.drain_popups(host)
    geo.drain_popups(client)
    LW.same_world(name, host, client)


def battle(name, host, client, port, walker):
    session.wait_host_idle(host, client)
    session.pin_ai_neutral(host, client, name)
    again(name, host, client, port, BS)
    close_menu(host, BS)
    ok, ev = hash_ok(host, client, name)
    cell(name + " equal battles", ok, ev)
    if walker is not None:
        ev = {}
        walk = walk_far(host, client, walker, ev)
        cell(name + " the second player's soldier walks", bool(walk) and hash_ok(host, client, name + " walk")[0], ev)


def boot_shared():
    js = shared_fixture.bring_up("again_shared", (1, 2, KEY_SHARED))
    try:
        PB.run_rows((("shared_globe", lambda: globe("shared_globe", js.host, js.client, KEY_SHARED)),))
    finally:
        js.shutdown()


def boot_separate():
    js = scf.bring_up("again_separate", (3, 4, KEY_SEPARATE))
    host, client = js.host, js.client

    def separate_battle():
        session.bring_up_separate_guest_battle(host, client, start_campaign=False)
        guest = next(u["id"] for u in session.battle_state(host)["units"]
                     if u.get("coop") == 1 and u.get("isPlayerSoldier") and not u.get("isOut"))
        battle("separate_battle", host, client, KEY_SEPARATE, guest)
    try:
        geo.drain_popups(host)
        geo.drain_popups(client)
        PB.run_rows((("separate_globe", lambda: globe("separate_globe", host, client, KEY_SEPARATE)),
                     ("separate_battle", separate_battle)))
    finally:
        js.shutdown()


def boot_pvp():
    host = GameClient("host", 5, make_user_dir("again_pvp_host"))
    client = GameClient("client", 6, make_user_dir("again_pvp_client"))

    def pvp_battle():
        both, detail, _squad = RG2.to_battle(host, client, {}, True)
        passed, spine = G2F.spine(host, client, {})
        if not (both and passed):
            raise Stop("no PvP battle: %s, %s" % (detail, spine))
        battle("pvp_battle", host, client, KEY_PVP, None)
    try:
        for gc in (host, client):
            gc.spawn()
        for gc in (host, client):
            gc.connect()
        pvp_fixture.start_pvp_campaign(host, client, str(KEY_PVP), "client")
        PB.run_rows((("pvp_globe", lambda: globe("pvp_globe", host, client, KEY_PVP)), ("pvp_battle", pvp_battle)))
    finally:
        shutdown_clients(host, client)


def main():
    t0, crash0 = time.time(), session._crash_log_snapshot()
    only = sys.argv[1:]
    for name, boot in (("shared", boot_shared), ("separate", boot_separate), ("pvp", boot_pvp)):
        if only and name not in only:
            continue
        tb = time.time()
        try:
            boot()
        except Exception as e:  # noqa: BLE001 - a boot that failed is a failure, the next boot still runs
            cell(name + " boot", False, {"error": short(e, 800)})
        print("boot %s %.1f s" % (name, time.time() - tb), flush=True)
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no crash", not new, new)
    print("test_host_again_in_campaign: %s in %.1f s %s" % ("PASS" if not LW.fails else "FAIL", time.time() - t0, LW.fails or ""),
          flush=True)
    return 0 if not LW.fails else 2


if __name__ == "__main__":
    sys.exit(main())
