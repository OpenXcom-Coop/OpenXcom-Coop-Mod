"""test_player_arrives_too_late.py: a player gets through to a game in the moment in which that game leaves or closes.

Two games, a public room of a new campaign. The room service is room_service_stub.py on 127.0.0.1. The arrived player is
held in the game that is about to go until it has gone, so its connection to the other player starts just too late.

  host_leaves     the host presses DISCONNECT in its lobby: it is in no session afterwards, and hosts again as usual
  host_closes     the player leaves that lobby and comes back, and the host closes the game: it ends normally
  joiner_closes   the player joins, and closes the game: it ends normally

ONE run; exit 0 only all PASS, else 2."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from room_service_stub import RoomServiceStub
from test_room_not_opened_again import Rows
import join_checks as jc
import session

TAG = "too_late"
HOLD_MS = 20000                   # the longest that the arrived player is held
JOIN_S = 45.0
ALONE_S = 2.0                     # the start of a connection takes a few ms
HELD, RELEASED = "test: the arrived player is held", "test: the arrived player was held until the cancel"


def count(gc, needle):
    with open(os.path.join(gc.user_dir, "openxcom.log"), encoding="utf-8", errors="replace") as f:
        return f.read().count(needle)


def crash_files():
    return set(os.listdir(jc.CRASH_DIR)) if os.path.isdir(jc.CRASH_DIR) else set()


class Late(Rows):
    def host_window(self):
        jc.to_menu(self.host)
        self.host.ok({"cmd": "open_new_game", "mode": "coop"})
        self.host.wait_for("host difficulty", lambda: session.has_state(self.host, "NewGameState"))
        self.host.ok({"cmd": "newgame_ok"})
        self.host.wait_for("host window", lambda: session.has_state(self.host, "HostMenu"))

    def join_held(self, gc):
        """The client joins the open room, and `gc` holds that until it goes."""
        before = count(gc, HELD)
        gc.ok({"cmd": "hold_arrived_player", "ms": HOLD_MS})
        self.join()
        gc.wait_for("the arrived player", lambda: count(gc, HELD) > before or None, timeout=JOIN_S)

    def closes(self, gc):
        """Closes the game: it must end by itself, with exit code 0 and without a crash log."""
        before, released, fails = crash_files(), count(gc, RELEASED), []
        try:
            gc.shutdown()
        except Exception as e:
            fails.append(str(e))
        logs = sorted(crash_files() - before)
        self.record.update(rc=gc.proc.returncode, crashFiles=logs)
        # False: the game ended first, on a busy machine, and this run says nothing about the start that comes too late
        self.record["releasedDuringTheExit"] = count(gc, RELEASED) > released
        return fails + ["%s left %s" % (gc.name, logs)] * bool(logs)

    # ------------------------------------------------------------------ rows
    def host_leaves(self):
        self.host_window()
        self.press_host()
        self.join_held(self.host)
        self.host.ok({"cmd": "lobby_disconnect"})
        self.host.wait_for("the start of the connection", lambda: count(self.host, RELEASED) or None, timeout=10)
        seen, end = set(), time.time() + ALONE_S
        while time.time() < end:
            c = self.host.cmd({"cmd": "get_coop"})
            seen.add((bool(c.get("coopSession")), bool(c.get("udpActive")), c.get("onConnect")))
            time.sleep(0.05)
        self.record.update(afterDisconnect=sorted(seen, key=str), stack=jc.stack(self.host))
        fails = ["the host that left is in a session: (coopSession, udpActive, onConnect) = %s" % (s,)
                 for s in self.record["afterDisconnect"] if s[0] or s[1]]
        if fails:
            self.host_window()
        self.client_leaves()
        self.press_host()
        self.join()
        self.both_in_lobby()
        return fails

    def host_closes(self):
        self.client_leaves()
        self.host.wait_for("the player's place is free", lambda: not self.host.cmd({"cmd": "get_coop"}).get("coopSession") or None,
                           timeout=15)
        self.join_held(self.host)
        return self.closes(self.host)

    def joiner_closes(self):
        self.client_leaves()
        self.host = GameClient("host2", None, make_user_dir(TAG + "_host2"))
        self.host.spawn()
        self.host.connect()
        self.host_window()
        self.press_host()
        self.join_held(self.client)
        return self.closes(self.client)


def main():
    t0 = time.time()
    hdir = make_user_dir(TAG + "_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    first = GameClient("host", None, hdir)
    client = GameClient("client", None, make_user_dir(TAG + "_client"))
    rows, fails = Late(stub, first, client), []
    try:
        for gc in (first, client):
            gc.spawn()
        for gc in (first, client):
            gc.connect()
        for name in ("host_leaves", "host_closes", "joiner_closes"):
            rows.run(name)
    except Exception as e:
        fails.append("setup: %s" % e)
        print("FAIL setup: %s" % e, flush=True)
    finally:
        # a game that a row has closed, and that row has judged, is not judged again
        left = [gc for gc in {first, rows.host, client} if gc.proc is not None and gc.proc.poll() is None]
        fails += rows.fails + jc.shutdown(left[0], left[1:]) if left else rows.fails
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
