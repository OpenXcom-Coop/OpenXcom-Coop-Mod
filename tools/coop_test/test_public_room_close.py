"""test_public_room_close.py: a host who closes its own public room is not told "Server connection lost".

The host opens a PUBLIC room on the online server list (served by rendezvous_stub.py) and closes it with nobody in
it. The room's listing wait runs on its own thread and notices the close up to 300 ms later, so each row watches
the host for a full second after the close: no dialog may open, and the host must stay on the screen the close
left it on. The host then opens a second room from that screen.

  campaign_disconnect  a campaign host presses DISCONNECT in the lobby: it stays on the host window with its
                       campaign under it, and HOST opens a new lobby.
  skirmish_reopen      a skirmish host leaves for the main menu and opens NEW BATTLE at once: it stays there, and
                       HOST in the server browser opens a new lobby.

One game. ONE run; exit 0 only all PASS, else 2."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import EXE, TEST_ROOT, HARNESS_SLOT, GameClient, make_user_dir
from rendezvous_stub import RendezvousStub
import join_checks as jc
import session

TAG = "room_close"
KEYS = iter(range(49516, 49520))   # one lobby key per hosted lobby (in-process only)
HOSTS = iter(range(1, 100))        # one host player name per room, so the stub tells the rooms apart
WATCH_S = 1.0                      # more than three of the listing wait's 300 ms polls


def open_room(host, stub):
    """Press HOST in the open host window for a PUBLIC room. Returns the stub's room id once the lobby is up."""
    player = "HostPlayer%d" % next(HOSTS)
    host.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": str(next(KEYS)),
             "player": player, "password": "roompw"})
    host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
    room = stub.wait_room(player, timeout=30)
    if not room:
        raise AssertionError("no stub room by %s within 30 s" % player)
    return room


def host_window_from_new_battle(host):
    host.ok({"cmd": "newbattle_coop"})
    host.wait_for("host browser", lambda: session.has_state(host, "ServerList"))
    host.ok({"cmd": "server_list_host"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))


def watch(host, want):
    """Poll the host for WATCH_S. Returns (polls, first): first is the first poll whose screen stack is not `want`
    or that reports a co-op dialog, else None."""
    t0 = time.time()
    polls = 0
    while time.time() - t0 < WATCH_S:
        stack = jc.stack(host)
        dialog = host.cmd({"cmd": "get_coop"}).get("coopDialog")
        polls += 1
        if stack != want or dialog != -1:
            return polls, {"afterMs": int((time.time() - t0) * 1000), "stack": stack, "coopDialog": dialog}
        time.sleep(0.02)
    return polls, None


def verdict(name, host, stub, want, first):
    """Watch the host after the close, then open the second room. Returns the failure list."""
    polls, changed = watch(host, want)
    rec = {"firstRoom": first, "want": want, "polls": polls, "changed": changed}
    f = []
    if changed:
        f.append("%d ms after the close the host left %s: stack %s, co-op dialog %s"
                 % (changed["afterMs"], want, changed["stack"], changed["coopDialog"]))
    else:
        try:
            if want[-1] != "HostMenu":
                host_window_from_new_battle(host)
            rec["secondRoom"] = open_room(host, stub)
            if rec["secondRoom"] == first:
                f.append("the second room has the first room's id %s" % first)
        except Exception as e:  # the lobby or the stub room never came
            rec["stackAtFailure"] = jc.stack(host)
            f.append("the second room did not open: %s" % e)
    jc.evidence(name, rec)
    print("%s %s%s" % ("PASS" if not f else "FAIL", name, "" if not f else ": " + "; ".join(f)), flush=True)
    return f


def campaign_disconnect(host, stub):
    jc.to_menu(host)
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("host difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    first = open_room(host, stub)
    host.ok({"cmd": "lobby_disconnect"})
    return verdict("campaign_disconnect", host, stub, ["GeoscapeState", "HostMenu"], first)


def skirmish_reopen(host, stub):
    jc.to_menu(host)
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    host_window_from_new_battle(host)
    first = open_room(host, stub)
    jc.to_menu(host)
    host.ok({"cmd": "open_new_battle"})
    host.wait_for("host new battle", lambda: session.has_state(host, "NewBattleState"))
    return verdict("skirmish_reopen", host, stub, ["MainMenuState", "NewBattleState"], first)


def main():
    t0 = time.time()
    hdir = os.path.join(TEST_ROOT, "s%d_%s_stub" % (HARNESS_SLOT, TAG))
    os.makedirs(hdir, exist_ok=True)
    log = os.path.join(hdir, "stub_events.jsonl")
    if os.path.exists(log):
        os.remove(log)
    stub = RendezvousStub(dll_dir=os.path.dirname(EXE), log_path=log).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before the spawn
    host = GameClient("host", None, make_user_dir("%s_host" % TAG))
    fails = []
    try:
        host.spawn()
        host.connect()
        fails += campaign_disconnect(host, stub)
        fails += skirmish_reopen(host, stub)
    except Exception as e:  # a staging step that could not run is a failure of the whole run
        fails.append("setup: %s" % e)
        print("FAIL setup: %s" % e, flush=True)
    finally:
        fails += jc.shutdown(host, (), rendezvous_host=True)
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
