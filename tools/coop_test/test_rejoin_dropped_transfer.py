"""test_rejoin_dropped_transfer.py: a player who drops out while a world is on its way can rejoin, and the chat works
again after every rejoin.

A world travels in pieces of 48 KB, and the sender waits for the partner's answer to each piece. The client holds that
answer back (hold_blob_ack, scope "world"), so it leaves with the first of at least two pieces unanswered, every time.

Boot tcp (SHARED campaign over TCP, key 53911). `mission_stats_pad` makes the campaign larger than one piece.
  chat_start      a line each way, the reference for the later rows; the host's chat stays open from here on.
  world_left      the client leaves, rejoins, presses the download window's Disconnect after the first piece, rejoins.
  battle_killed   in a battle (its world is always larger than one piece): the client leaves, rejoins, its process is
                  killed after the first piece, a freshly started game rejoins. One of its soldiers walks.
Boot udp (SEPARATE campaign over UDP, in a room of the online list, key 53913)
  udp_world_left  as world_left. The client also drops the part it had received: the next world is not added to it.
Boot upload (PvP campaign whose host plays the aliens, over UDP as well, key 53915)
  upload_left     the X-COM player leaves while its first base is on its way to the host, which holds its answer back
                  (scope "upload"). It rejoins in the same process, places the base again, and the host gets it.
Cells of a rejoin row:
  dropped   the transfer had more pieces to send, and the sender gave it up.
  back      the rejoin reaches the world within REJOIN_S and the host offers RESUME.
  playing   after RESUME both machines show the same screen with equal worlds (a battle: every hash bucket).
  chat      the client has a chat. The host's line sent before RESUME is in it. The chat key opens it, a typed line
            arrives on the other machine, each way. The host's chat is still open and holds every line once, in order.
No new crash log. One PASS or FAIL line per cell. ONE run, no skip path; exit 0 only when every cell passes.

Run:  python tools/coop_test/test_rejoin_dropped_transfer.py [tcp] [udp] [upload]
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, LAND_LAT, LAND_LON, make_user_dir, shutdown_clients  # noqa: E402
from repro_atom_kneel import skirmish_client_at_browser  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402
from test_join_checks_udp import listed  # noqa: E402
import geo  # noqa: E402
import pvp_fixture  # noqa: E402
import separate_campaign_fixture as scf  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from test_campaign_rejoin import Stop, coop, dlg, hash_ok, log, pos, q, short, stack, top, wait, walk_far  # noqa: E402

SILENT_SKIP = "reads a text for two players: with more players the game names the player who is meant"

KEYS = {"tcp": "53911", "udp": "53913", "upload": "53915"}
PIECE = 48 * 1024                   # connectionTCP::loopData's piece size
PAD = 500                           # finished missions of about 200 bytes: the campaign needs three pieces
REJOIN_S, MERGE_S = 40.0, 30.0
BS, CS, GEO, MENU, PROFILE = "BattlescapeState", "CoopState", "GeoscapeState", "MainMenuState", "Profile"
WAIT_BASES, WAIT_PLAYERS, HOLD, DOWNLOAD = 60, 62, 68, 72
SENT = re.compile(r"streaming authoritative world to client \((\d+) bytes\)")
GAVE_UP = "streamer: connection torn down mid-transfer, abandoning stream"

fails = []


def cell(name, ok, ev):
    print("%s %s: %s" % ("PASS" if ok else "FAIL", name, json.dumps(ev, sort_keys=True, default=str)[:1200]), flush=True)
    if not ok:
        fails.append(name)
    return ok


def seen(pred, timeout, interval=0.1):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if pred():
            return True
        time.sleep(interval)
    return False


def lines(gc, needle):
    return [ln for ln in log(gc) if needle in ln]


def popups(*machines):
    """a player's OK on the join popups"""
    for gc in machines:
        if top(gc) == PROFILE and dlg(gc).get("code") != 52:
            q(gc, {"cmd": "profile_ok", "top": True})


# ---- the chat --------------------------------------------------------------------------------------------------------

def chat(gc):
    st = q(gc, {"cmd": "synced_options_state"})
    lines = [(m.get("player"), m.get("text")) for m in st.get("chat") or []]
    return {"exists": st.get("chatMenuExists"), "open": q(gc, {"cmd": "get_coop"}).get("chatActive"),
            # what the players have said; the chat also has a line about everybody who joins, in the same eight places
            "lines": [line for line in lines if line[0] != "System"], "room": 8 - sum(line[0] == "System" for line in lines)}


def say(gc, text):
    """opens the chat with its key unless it is open, types the text and Enter -> was it open?"""
    if not chat(gc)["open"]:
        q(gc, {"cmd": "inject_input", "kind": "key", "key": q(gc, {"cmd": "get_coop"}).get("keyChat")})
    opened = seen(lambda: chat(gc)["open"] is True, 3.0)
    if opened:                                      # with the chat closed the letters would be the screen's hotkeys
        for ch in text + "\r":
            q(gc, {"cmd": "inject_input", "kind": "key", "key": ord(ch)})
    return opened


def close_chat(gc):
    if chat(gc)["open"]:
        q(gc, {"cmd": "inject_input", "kind": "key", "key": 27})
        seen(lambda: chat(gc)["open"] is False, 3.0)


class Boot:
    def __init__(self, name, host, client, service=None):
        self.name, self.host, self.client = name, host, client
        self.service, self.rooms = service, []      # UDP: the online list, and the rooms the host has had there
        self.said, self.count = [], 0               # every line of this boot in order, as the host's chat must hold it

    def line(self, gc, player):
        """`gc` says a new line; both chats must show it"""
        self.count += 1
        text = "%s %d" % ("host" if gc is self.host else "client", self.count)
        opened = say(gc, text)
        self.said.append((player, text))
        return opened, (player, text)

    def join(self):
        cmd = {"cmd": "join_tcp", "ip": "127.0.0.1", "port": KEYS[self.name], "player": "ClientPlayer"}
        if self.service:
            room = self.service.wait_room("HostPlayer", after=self.rooms, timeout=30)
            self.rooms.append(room)
            skirmish_client_at_browser(self.client)
            if not room or not listed(self.client, room, 20.0):
                raise Stop("the host's room %s is not on the list" % room)
            cmd = {"cmd": "server_list_join", "room": room, "player": "ClientPlayer"}
        r = q(self.client, cmd)
        if not r.get("ok"):
            raise Stop("join: %s" % r)

    def open_room(self, host, _client):
        """the host's lobby in the online list, and the client in it"""
        host.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": KEYS[self.name], "player": "HostPlayer",
                 "password": ""})
        host.wait_for("host lobby", lambda: session.has_state(host, "LobbyMenu"), timeout=60)
        self.join()

    def host_waits(self, code=WAIT_PLAYERS):
        def waiting():
            popups(self.host)
            d = dlg(self.host)
            return d.get("code") == code and d.get("backVisible") is False and coop(self.host).get("onConnect") in (1, 2)
        wait("the host waits for the lost player", waiting, 60.0)

    def to_menu(self):
        q(self.client, {"cmd": "disconnect_to_menu"})
        wait("the client's main menu", lambda: stack(self.client) == [MENU], 30.0)

    def leave(self):
        self.to_menu()
        self.host_waits()

    def fresh_client(self, tag):
        self.client = GameClient("client", None, make_user_dir("rejoin_drop_%s_%s" % (self.name, tag)))
        self.client.spawn()
        self.client.connect()

    # ---- a rejoin that is lost in the middle of the download
    def drop_download(self, row, how):
        n_sent, n_gave_up = len(lines(self.host, "streaming authoritative world to client")), len(lines(self.host, GAVE_UP))
        q(self.client, {"cmd": "hold_blob_ack", "on": True, "scope": "world"})
        self.join()

        def first_piece():
            popups(self.client)
            return q(self.client, {"cmd": "hold_blob_ack"}).get("held") == 1 and dlg(self.client).get("code") == DOWNLOAD \
                and top(self.client) == CS
        wait("the first piece of the world on the client", first_piece, 60.0)
        window = dlg(self.client)
        if how == "killed":
            self.client.kill()
        else:
            q(self.client, {"cmd": "coop_dialog_back"})          # the window's own Disconnect button
            wait("the download window is gone", lambda: CS not in stack(self.client), 30.0)
            q(self.client, {"cmd": "hold_blob_ack", "on": False, "forget": True})
            if stack(self.client) != [MENU]:                     # it joined from the online list
                self.to_menu()
        gave_up = seen(lambda: len(lines(self.host, GAVE_UP)) == n_gave_up + 1, 40.0)
        sent = [int(SENT.search(ln).group(1)) for ln in lines(self.host, "streaming authoritative world to client")[n_sent:]]
        cell(row + " dropped", gave_up and len(sent) == 1 and sent[0] > PIECE,
             {"bytes": sent, "window": window.get("title"), "sender gave it up": gave_up})
        self.host_waits()

    # ---- the rejoin after it
    def back(self, row, screen, playing):
        n = len(self.said)
        session.keep_waiting(self.host)
        self.join()

        def held():
            popups(self.host, self.client)
            return stack(self.client)[-2:] == [screen, CS] and dlg(self.client).get("code") == HOLD \
                and dlg(self.host).get("code") == WAIT_PLAYERS and session.everybody_is_back(self.host)
        t0 = time.time()
        ok = seen(held, REJOIN_S)
        cell(row + " back", ok, {"s": round(time.time() - t0, 1), "client": [stack(self.client), dlg(self.client)],
                                 "host": [stack(self.host), dlg(self.host)]})
        if not ok:
            raise Stop("the rejoin did not reach the world")
        early = self.line(self.host, "HostPlayer")
        early_arrived = seen(lambda: early[1] in chat(self.client)["lines"], 3.0)
        session.press_back_when_shown(self.host, "host RESUME", codes=(WAIT_PLAYERS,))
        same = seen(lambda: top(self.host) == screen and top(self.client) == screen, 20.0)
        ok, ev = playing() if same else (False, {})
        cell(row + " playing", same and ok, dict(ev, host=stack(self.host), client=stack(self.client)))
        self.chat_cell(row, n, early, early_arrived)
        if not (same and ok):
            raise Stop("not back in the game")

    def chat_cell(self, row, n, early, early_arrived):
        exists = chat(self.client)["exists"]
        from_client = self.line(self.client, "ClientPlayer")
        if not from_client[0]:
            self.said.pop()                                      # never typed
        to_host = seen(lambda: from_client[1] in chat(self.host)["lines"], 3.0)
        from_host = self.line(self.host, "HostPlayer")
        to_client = seen(lambda: from_host[1] in chat(self.client)["lines"], 3.0)
        h, c = chat(self.host), chat(self.client)
        close_chat(self.client)
        cell(row + " chat", exists is True and early_arrived and from_client[0] and to_host and to_client
             and h["open"] is True and h["lines"] == self.said[-h["room"]:] and c["lines"] == self.said[n:][-c["room"]:],
             {"client has a chat": exists, "line before RESUME arrived": early_arrived, "chat key opened it": from_client[0],
              "client to host": to_host, "host to client": to_client, "host": h, "client": c, "said": self.said[-8:]})

    def geoscape(self):
        equal = scf.assert_same_world if self.service else shared_fixture.assert_world_equal     # Separate or Shared
        try:
            equal(self.host, self.client, self.name, timeout=20)
            return True, {"worlds": "equal"}
        except AssertionError as e:
            return False, {"worlds": short(e, 800)}


def run_rows(boot, rows):
    """False when a row could not go on (the rows after it were not reached)"""
    for name, row in rows:
        t0 = time.time()
        try:
            row(name)
        except Exception as e:  # noqa: BLE001 - Stop, or a helper that raised: the boot ends here
            fails.append(name)
            print("FAIL %s stopped: %s | client %s %s | host %s %s" % (
                name, short(e, 400), stack(boot.client), dlg(boot.client), stack(boot.host), dlg(boot.host)), flush=True)
            left = [n for n, _ in rows][[n for n, _ in rows].index(name) + 1:]
            for n in left:
                fails.append(n)
                print("FAIL %s: not reached" % n, flush=True)
            return False
        finally:
            print("row %s %.1f s" % (name, time.time() - t0), flush=True)
    return True


def rejoin_row(boot, how, screen, playing):
    def row(name):
        if stack(boot.client) != [MENU]:
            boot.leave()
        boot.drop_download(name, how)
        if how == "killed":
            boot.fresh_client(name)
        boot.back(name, screen, playing)
    return row


def grow(*machines):
    """the campaign gets the same finished missions on both machines, the client first"""
    for gc in machines:
        gc.ok({"cmd": "mission_stats_pad", "count": PAD})


# ---- the boots -------------------------------------------------------------------------------------------------------

def boot_tcp():
    js = shared_fixture.bring_up("rejoin_drop_tcp", (None, None, KEYS["tcp"]))
    b = Boot("tcp", js.host, js.client)
    try:
        grow(b.client, b.host)

        def chat_start(name):
            first = b.line(b.client, "ClientPlayer")
            seen(lambda: first[1] in chat(b.host)["lines"], 3.0)
            second = b.line(b.host, "HostPlayer")
            seen(lambda: second[1] in chat(b.client)["lines"], 3.0)
            h, c = chat(b.host), chat(b.client)
            close_chat(b.client)
            if not cell(name, h["lines"] == c["lines"] == b.said and h["open"] is True and c["open"] is True, {"host": h, "client": c}):
                raise Stop("no chat before the first drop")

        if not run_rows(b, (("chat_start", chat_start), ("world_left", rejoin_row(b, "left", GEO, b.geoscape)))):
            print("FAIL battle_killed: not reached", flush=True)
            fails.append("battle_killed")
            return
        js.client = b.client
        close_chat(b.host)                                       # the bring-up below works with keys
        _h, _c, squad = session.bring_up_shared_mixed_battle(js, {0: 0, 1: 1})
        session.wait_host_idle(b.host, b.client)
        b.line(b.host, "HostPlayer")

        def battle():
            return hash_ok(b.host, b.client, "after the rejoin")
        if run_rows(b, (("battle_killed", rejoin_row(b, "killed", BS, battle)),)):
            close_chat(b.host)
            start, walked = pos(b.host, squad[1]), {}
            steps = (walk_far(b.host, b.client, squad[1], walked) or {}).get("steps") or []
            ends = [pos(gc, squad[1]) for gc in (b.host, b.client)]
            ok, ev = hash_ok(b.host, b.client, "after the walk")
            cell("battle_killed the rejoined player's soldier walks", ok and bool(steps) and ends[0] == ends[1] != start,
                 dict(ev, start=start, ends=ends, steps=len(steps)))
    finally:
        shutdown_clients(b.host, b.client)


def online(name):
    """a boot whose two games meet in the online list; the list is this test's own server"""
    def run(body):
        hdir = make_user_dir("rejoin_drop_%s_host" % name)
        service = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
        os.environ["OXC_RENDEZVOUS_CONFIG"] = service.write_config(os.path.join(hdir, "stub.json"))   # before any spawn
        b = Boot(name, GameClient("host", None, hdir), GameClient("client", None, make_user_dir("rejoin_drop_%s_client" % name)), service)
        try:
            for gc in (b.host, b.client):
                gc.spawn()
                gc.connect()
            body(b, b.host, b.client)
        finally:
            shutdown_clients(b.host, b.client)
            service.stop()
            os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    return run


def boot_udp():
    @online("udp")
    def rows(b, host, client):
        session.new_campaign(host, client, connect=b.open_room)
        geo.wait_both_ready(host, client)
        grow(client, host)
        b.line(host, "HostPlayer")
        run_rows(b, (("udp_world_left", rejoin_row(b, "left", GEO, b.geoscape)),))


def boot_upload():
    @online("upload")
    def rows(b, host, client):
        def upload_left(name):
            place_from_lobby(b)
            wait("the client's base placement", lambda: top(client) == "BuildNewBaseState", 60.0)
            grow(client)
            q(host, {"cmd": "hold_blob_ack", "on": True, "scope": "upload"})
            client.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "XcomBase"})
            wait("the first piece of the base on the host", lambda: q(host, {"cmd": "hold_blob_ack"}).get("held") == 1, 30.0)
            n = len(lines(client, GAVE_UP))
            b.to_menu()
            gave_up = seen(lambda: len(lines(client, GAVE_UP)) == n + 1, 10.0)
            bases = [x.get("name") for x in q(host, {"cmd": "geo_state"}).get("bases") or []]
            cell(name + " dropped", gave_up and bases == [], {"sender gave it up": gave_up, "bases on the host": bases})
            q(host, {"cmd": "hold_blob_ack", "on": False, "forget": True})
            b.host_waits(WAIT_BASES)
            b.join()
            wait("the client's base placement after the rejoin", lambda: (
                popups(host, client), top(client) == "BuildNewBaseState" and top(host) == CS)[1], 60.0)
            grow(client)
            client.ok({"cmd": "place_first_base", "lon": LAND_LON, "lat": LAND_LAT, "name": "XcomBase"})

            def merged():
                popups(host)
                got = [(x.get("name"), x.get("ownerPlayerName")) for x in q(host, {"cmd": "geo_state"}).get("bases") or []]
                return got == [("XcomBase", "ClientPlayer")] and dlg(host).get("backVisible") is True
            ok = seen(merged, MERGE_S)
            cell(name + " back", ok, {"host": [stack(host), dlg(host)], "client": [stack(client), dlg(client)],
                                      "bases on the host": [x.get("name") for x in q(host, {"cmd": "geo_state"}).get("bases") or []]})
            if not ok:
                raise Stop("the base did not reach the host")
            session.press_back_when_shown(host, "host RESUME", codes=(WAIT_BASES, WAIT_PLAYERS))
            up = seen(lambda: top(host) == GEO and top(client) == GEO, 60.0)
            same = up and seen(lambda: world_sums(host) == world_sums(client) != {}, 20.0, 0.5)
            cell(name + " playing", same, {"host": [stack(host), world_sums(host)], "client": [stack(client), world_sums(client)]})
        run_rows(b, (("upload_left", upload_left),))


def world_sums(gc):
    """the checksums of the world: in a PvP world a base's owner fields read differently on each machine"""
    return {k: v for k, v in q(gc, {"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def place_from_lobby(b):
    """a new PvP campaign up to the X-COM player's base placement, the host on the alien side"""
    host, client = b.host, b.client
    host.ok({"cmd": "open_new_game", "mode": "coop"})
    host.wait_for("difficulty", lambda: session.has_state(host, "NewGameState"))
    host.ok({"cmd": "newgame_ok"})
    host.wait_for("host window", lambda: session.has_state(host, "HostMenu"))
    b.open_room(host, client)
    for gc in (client, host):
        gc.wait_for("the lobby and the join popup", lambda gc=gc: session.has_state(gc, "LobbyMenu") and session.has_state(gc, PROFILE),
                    timeout=60)
        gc.ok({"cmd": "profile_ok"})
    host.wait_for("START CAMPAIGN shown", lambda: host.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None, timeout=30)
    mode = host.ok({"cmd": "lobby_set_team", "row": pvp_fixture.row_for(host, "HostPlayer"), "team": "Alien"})["gamemode"]
    if mode != 3:
        raise Stop("game mode %s (want 3, the host plays the aliens)" % mode)
    session.start_campaign_via_button(host)


BOOTS = {"tcp": boot_tcp, "udp": boot_udp, "upload": boot_upload}


def main():
    t0, crashes = time.time(), session._crash_log_snapshot()
    names = sys.argv[1:] or list(BOOTS)
    for name in names:
        t = time.time()
        try:
            BOOTS[name]()
        except Exception as e:  # noqa: BLE001 - a bring-up or a shutdown that failed: the other boots still run
            fails.append("boot " + name)
            print("FAIL boot %s: %s" % (name, short(e, 800)), flush=True)
        print("boot %s %.1f s" % (name, time.time() - t), flush=True)
    new = sorted(session._crash_log_snapshot() - crashes)
    cell("no new crash log", not new, {"new": new})
    print("\ntest_rejoin_dropped_transfer: %s in %.1f s" % ("PASS" if not fails else "FAIL " + ", ".join(fails), time.time() - t0),
          flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
