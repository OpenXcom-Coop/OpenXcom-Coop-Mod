"""test_rejoin_first_base.py: the second player drops while it places its first base in a new Separate campaign.

Nothing of its start world has reached the host yet, so the returning player places its base again, and the campaign
starts with both bases. Without that the player came back to a globe without a base of its own, and the host waited for
ever in "Waiting for all players to place their bases".

  host_waits    the host has placed its base and waits for the second player's.
  host_places   the host is still placing its own base when the second player drops, and goes on after the return.
  client_placed the second player has placed its base and drops while the host still places its own. It comes back, the host
                can place its base and no window lies over that, and the second player reads that the host's base is missing.
                Without that the host got one "Save failed (MEMORY)" after the other, and the campaign never began.

Every cell prints EVIDENCE and PASS / FAIL. Both rows run after a failure. Exit 0 only when every cell passes, else 2.
Run:  python tools/coop_test/test_rejoin_first_base.py [row ...]
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import drop_fixture as D  # noqa: E402
import separate_campaign_fixture as SC  # noqa: E402
import session  # noqa: E402
import test_rejoin_globe_screens as RG  # noqa: E402
from harness import GameClient, LAND_LAT, LAND_LON, make_user_dir  # noqa: E402

KEYS = {"host_waits": "48647", "host_places": "48648", "client_placed": "48649"}
cell, wait = RG.cell, RG.wait


def host_base(host):
    if not host.cmd({"cmd": "place_first_base", "lon": session.HOST_LON, "lat": session.HOST_LAT, "name": "HostBase"}).get("ok"):
        host.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "HostBase"})


def to_first_base(host, client, key):
    """a new Separate campaign up to the two first bases"""
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": key, "player": "HostPlayer", "campaign": True})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"))
    time.sleep(2.0)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": key, "player": "ClientPlayer", "campaign": True})
    for gc in (host, client):
        gc.wait_for("join popup", lambda gc=gc: session.has_state(gc, "Profile"))
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("start", lambda: host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    session.start_campaign_via_button(host)
    for gc in (host, client):
        gc.wait_for(gc.name + " base placement", lambda gc=gc: session.has_state(gc, "BuildNewBaseState"))


def both_bases(g, name):
    """the host presses BEGIN: both are on the globe and both worlds have both bases"""
    host = g.host

    def begun():
        for gc in (host, g.client):
            if D.top(gc) == "Profile":
                gc.cmd({"cmd": "profile_ok"})
        q = host.cmd({"cmd": "coop_dialog_info"})
        if q.get("code") in (60, 62) and q.get("backVisible"):
            host.cmd({"cmd": "coop_dialog_back"})
        return D.stk(host) == [RG.GLOBE] and D.stk(g.client) == [RG.GLOBE]
    on = wait(begun, 60.0, 0.5)
    bases = [sorted(b["name"] for b in SC.geo(gc)["bases"]) for gc in (host, g.client)]
    cell(name + "-starts_with_both_bases", on and bases == [["ClientBase", "HostBase"]] * 2,
         {"host": D.stk(host), "client": D.stk(g.client), "dialog": D.dlg(host), "bases": bases})


def client_placed(name):
    g = RG.Globe(KEYS[name])
    host = g.host
    try:
        g.boot()
        to_first_base(host, g.client, g.key)
        g.client.ok({"cmd": "place_first_base", "lon": LAND_LON + 0.3, "lat": LAND_LAT, "name": "ClientBase"})
        there = wait(lambda: "ClientBase" in [b["name"] for b in SC.geo(host)["bases"]], 30.0)
        before = D.stk(host)
        g.client.kill()
        g.gone.append(g.client)
        lost = wait(lambda: "reconnect" in (D.dlg(host).get("title") or ""), 30.0)
        cell(name + "-waits", there and lost and D.stk(host) == before + ["CoopState"], {"host": D.stk(host), "dialog": D.dlg(host)})
        g.client = GameClient("client2", 3, make_user_dir("rejoin_first_base_client2"))
        g.client.spawn()
        g.client.connect()
        g.client.wait_for("main menu", lambda: session.has_state(g.client, "MainMenuState"), timeout=60)
        g.client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": g.key, "player": "ClientPlayer"})

        def free():
            for gc in (host, g.client):
                if D.top(gc) == "Profile":
                    gc.cmd({"cmd": "profile_ok"})
            return D.stk(host) == before and "HostPlayer" in (D.dlg(g.client).get("title") or "")
        on = wait(free, 30.0, 0.2)
        time.sleep(3.0)     # its game asks for the world again every two seconds
        cell(name + "-the_host_can_place", on and D.stk(host) == before, {"host": D.stk(host), "dialogs": [D.dlg(host), D.dlg(g.client)]})
        host_base(host)
        both_bases(g, name)
        g.end_row(name)
    finally:
        g.shut()


def row(name):
    if name == "client_placed":
        return client_placed(name)
    g = RG.Globe(KEYS[name])
    host = g.host
    try:
        g.boot()
        to_first_base(host, g.client, g.key)
        if name == "host_waits":
            host_base(host)
            wait(lambda: D.dlg(host).get("code") == 60, 20.0)
        before = D.stk(host)
        g.client.kill()
        g.gone.append(g.client)
        lost = wait(lambda: "reconnect" in (D.dlg(host).get("title") or ""), 30.0)
        time.sleep(RG.STANDS_S)
        d = D.dlg(host)
        cell(name + "-waits", lost and d.get("code") == 62 and d.get("backVisible") is False and "ClientPlayer" in d["title"]
             and D.stk(host) == before + ["CoopState"], {"before": before, "host": D.stk(host), "dialog": d})

        g.client = GameClient("client2", 3, make_user_dir("rejoin_first_base_client2"))
        rec = D.rejoin(host, g.client, g.key, "ClientPlayer", join_s=5.0)
        cell(name + "-places_again", D.top(g.client) == "BuildNewBaseState" and D.stk(host) == before,
             {"client": D.stk(g.client), "host": D.stk(host), "dialog": D.dlg(host), "trail": rec["trail"][-4:]})
        if name == "host_places":
            host_base(host)
        g.client.ok({"cmd": "place_first_base", "lon": LAND_LON + (0.3 if name == "host_places" else 0.0), "lat": LAND_LAT, "name": "ClientBase"})
        both_bases(g, name)
        g.end_row(name)
    finally:
        g.shut()


def main():
    crash0 = session._crash_log_snapshot()
    for name in sys.argv[1:] or list(KEYS):
        try:
            row(name)
        except Exception as e:  # noqa: BLE001 - a row that breaks off is a failed row, the next one still runs
            cell(name + "-reached_its_end", False, "%s: %s" % (type(e).__name__, str(e)[:500]))
    new = sorted(session._crash_log_snapshot() - crash0)
    cell("no_crash_log", not new, new)
    print("test_rejoin_first_base %s: %s" % ("FAIL" if RG.fails else "PASS", " ".join(RG.fails) or "every cell"), flush=True)
    sys.exit(2 if RG.fails else 0)


if __name__ == "__main__":
    main()
