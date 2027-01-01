"""test_room_not_opened_again.py: the second player left a public game, and the game cannot open a room for the next one.

Two games. The room service is room_service_stub.py on 127.0.0.1. It refuses a new room because there are too many or
does not answer, or another program holds the host's UDP port.

  campaign_lobby      the service has lost the room of a new campaign's lobby, and the player in it leaves: the host comes
                      back to the HOST window with the reason, keeps the campaign, and can host it again
  battle_lobby        the same in the lobby of a New Battle, under the message that the player has left: the host comes
                      back to the server list with the reason
  left_while_asking   the host goes to the main menu, and a player presses CANCEL, while the service still works on
                      their call: afterwards it has no room of that host and no place for that player
  campaign_refused    the player leaves the running campaign: the host's waiting window says that nobody can join and why,
                      and stays. Once the service takes rooms again, the room is open and the window no longer says it
  campaign_lost_touch the open room's service does not answer any more. For a moment: the window stays as it is. For
                      long: it says that nobody can join and why, until the service answers again, whether it still has
                      the room or not
  campaign_no_answer  the service has lost the room and does not answer when the game opens a new one: the window says so,
                      and the room is open once the service answers
  campaign_rejoin     the player joins that room, and the campaign goes on
  campaign_port_held  the player leaves again and another program takes the host's port: the waiting window says so, and
                      the room is open once the port is free
  campaign_lobby_open the player comes back, both open the CO-OP lobby over the running campaign, which offers RESUME
                      GAME, and the player leaves: the host's waiting window comes over the lobby and says that nobody can
                      join and why, and the room is open once the service takes rooms again
  loaded_lobby        the host loads that campaign. While another program has the port in the HOST window, the message
                      there says to choose another one. Then the room is lost: as in campaign_lobby
  closed_reopening    the service has lost the room again, and the host closes the game in the moment in which the next one
                      is opened: the game ends normally

In a running game the reason never names what only the HOST window has: the port and the visibility.

ONE run; exit 0 only all PASS, else 2."""

import os
import socket
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from repro_atom_kneel import skirmish_client_at_browser
from room_service_stub import RoomServiceStub
from test_join_checks_udp import listed
from test_lost_room import log_has
import join_checks as jc
import geo
import session

KEYS = iter(range(49901, 49930))  # one lobby key per hosted lobby (in-process only)
HOST, CLIENT = "HostPlayer", "ClientPlayer"
SAVE = "waiting.sav"
FAILED, WAITING = 560, 62         # dialog codes: could not start hosting, the host waits for the second player
HAS_LEFT = 572                    # the player has left. The host presses OK, and reads what is under it
TOO_MANY = "there are too many rooms, try again later"
NOBODY = "Nobody can join at the moment"
PORT_HELD = "(UDP) is already in use by another program"
CLOSE_IT, OTHER_PORT = "Close that program", "choose another port"
UNREACHABLE = "The matchmaking server cannot be reached"
HOST_WINDOW_ONLY = (OTHER_PORT, "Choose another port", "VISIBILITY", "host again")
TOLD_S = 15.0                     # the game asks a second after the player left, and gives a held port 1.5 s
REOPEN_S = 15.0                   # it tries again every 5 s
OPENED_HOLD_MS = 20000            # the longest that an opened room is held for the row that closes the game meanwhile
SLOW_SERVICE_S = 1.0              # the service needs this long for the call during which somebody leaves
LIMIT_MS = 6000                   # how long the service may be silent, 60000 in play
SHORT_LIMIT_MS = 2000
HOLD_MS = 500                     # how long the service holds a poll, 20000 in play: an outage starts with the next one


class Rows:
    def __init__(self, stub, host, client):
        self.stub, self.host, self.client = stub, host, client
        self.rooms, self.port, self.fails, self.record = [], None, [], {}

    # ------------------------------------------------------------------ steps
    def take_rooms(self, take):
        self.stub.settings["MAX_ROOMS"] = RoomServiceStub.SETTINGS["MAX_ROOMS"] if take else 0

    def press_host(self):
        """HOST in the open host window, for a PUBLIC room. Returns the room's id."""
        hosted = self.host.ok({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": str(next(KEYS)),
                               "player": HOST, "password": ""})
        self.host.wait_for("host lobby", lambda: session.has_state(self.host, "LobbyMenu"), timeout=60)
        self.port = int(hosted["port"])
        return self.next_room(30)

    def next_room(self, timeout):
        room = self.stub.wait_room(HOST, after=self.rooms, timeout=timeout)
        if room:
            self.rooms.append(room)
        return room

    def join(self):
        skirmish_client_at_browser(self.client)
        if not listed(self.client, self.rooms[-1], 20.0):
            raise AssertionError("room %s is not listed" % self.rooms[-1])
        self.client.ok({"cmd": "server_list_join", "room": self.rooms[-1], "player": CLIENT})

    def connect(self, host, client):
        self.press_host()
        self.join()

    def both_in_lobby(self):
        for gc in (self.host, self.client):
            gc.wait_for("%s join popup" % gc.name, lambda gc=gc: session.has_state(gc, "Profile"), timeout=60)
            gc.ok({"cmd": "profile_ok"})

    def client_leaves(self):
        self.client.ok({"cmd": "disconnect_to_menu"})
        self.client.wait_for("client main menu", lambda: jc.stack(self.client)[-1:] == ["MainMenuState"] or None, timeout=30)

    def dialog(self):
        d = self.host.cmd({"cmd": "coop_dialog_info"})
        return (d.get("code"), (d.get("title") or "").replace("\n", " ")) if d.get("present") else (None, "")

    def read_has_left(self):
        if self.dialog()[0] == HAS_LEFT:
            self.host.cmd({"cmd": "coop_dialog_back"})

    def dialog_says(self, text, timeout, says=True):
        """Waits until the top co-op dialog has `text` in it (or no longer has it). Returns the dialog."""
        end = time.time() + timeout
        while time.time() < end and (text in self.dialog()[1]) != says:
            self.read_has_left()
            time.sleep(0.05)
        return self.dialog()

    def told_and_back(self, under):
        """The host reads why it hosts no more, over `under` and nothing else."""
        end = time.time() + TOLD_S
        while time.time() < end and self.dialog()[0] in (None, 20, HAS_LEFT):  # 20: "... has left the server"
            self.read_has_left()
            time.sleep(0.05)
        code, title = self.dialog()
        stack = jc.stack(self.host)
        self.record.update(dialog=[code, title], stack=stack)
        fails = [] if code == FAILED and TOO_MANY in title else ["the host reads dialog %s %r" % (code, title)]
        if stack != under + ["CoopState"]:
            fails.append("the host is on %s" % stack)
        if not fails:
            self.host.ok({"cmd": "coop_dialog_back"})
            self.host.wait_for("the screen under the message", lambda: jc.stack(self.host) == under or None, timeout=10)
        return fails

    # ------------------------------------------------------------------ rows
    def campaign_lobby(self):
        jc.to_menu(self.host, self.client)
        self.host.ok({"cmd": "open_new_game", "mode": "coop"})
        self.host.wait_for("host difficulty", lambda: session.has_state(self.host, "NewGameState"))
        self.host.ok({"cmd": "newgame_ok"})
        self.host.wait_for("host window", lambda: session.has_state(self.host, "HostMenu"))
        return self.left_alone_in_lobby()

    def left_alone_in_lobby(self):
        """From the HOST window of a campaign."""
        self.connect(self.host, self.client)
        self.both_in_lobby()
        self.take_rooms(False)
        self.stub.forget_rooms()  # as long as the player is there, the lobby stays
        self.client_leaves()
        fails = self.told_and_back(["GeoscapeState", "HostMenu"])
        self.take_rooms(True)
        if not fails:
            self.record["again"] = self.press_host()
            if not self.record["again"]:
                fails.append("the host cannot open a room for the campaign afterwards")
        return fails

    def host_window_port_held(self):
        """HOST for a public room while another program has the port that is in the HOST window."""
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as hold:
            hold.bind(("0.0.0.0", 0))
            port = hold.getsockname()[1]
            self.host._send({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": str(port),
                             "player": HOST, "password": ""})  # not ok(), which asks for any free port
            end = time.time() + TOLD_S
            while time.time() < end and self.dialog()[0] is None:
                time.sleep(0.05)
            code, title = self.dialog()
        self.record["portHeld"] = [code, title]
        if code != FAILED or "Port %d %s" % (port, PORT_HELD) not in title or OTHER_PORT not in title:
            return ["with its port held the HOST window shows dialog %s %r" % (code, title)]
        self.host.ok({"cmd": "coop_dialog_back"})
        self.host.wait_for("host window", lambda: jc.stack(self.host) == ["GeoscapeState", "HostMenu"] or None, timeout=10)
        return []

    def loaded_lobby(self):
        self.host.ok({"cmd": "save_game", "file": SAVE})
        jc.to_menu(self.host, self.client)
        self.host.ok({"cmd": "load_save_menu", "file": SAVE})
        self.host.wait_for("host window", lambda: session.has_state(self.host, "HostMenu"), timeout=30)
        return self.host_window_port_held() or self.left_alone_in_lobby()

    def battle_lobby(self):
        jc.to_menu(self.host, self.client)
        self.host.ok({"cmd": "open_new_battle"})
        self.host.wait_for("host new battle", lambda: session.has_state(self.host, "NewBattleState"))
        self.host.ok({"cmd": "newbattle_coop"})
        self.host.wait_for("host browser", lambda: session.has_state(self.host, "ServerList"))
        self.host.ok({"cmd": "server_list_host"})
        self.host.wait_for("host window", lambda: session.has_state(self.host, "HostMenu"))
        self.connect(self.host, self.client)
        self.both_in_lobby()
        self.take_rooms(False)
        self.stub.forget_rooms()
        self.client_leaves()
        fails = self.told_and_back(["MainMenuState", "NewBattleState", "ServerList"])
        self.take_rooms(True)
        return fails

    def left_while_asking(self):
        jc.to_menu(self.host, self.client)
        skirmish_client_at_browser(self.host)
        try:
            for who in ("host", "player"):
                self.host.ok({"cmd": "server_list_host"})
                self.host.wait_for("host window", lambda: session.has_state(self.host, "HostMenu"))
                before, asked = len(self.stub.events("rooms/create")), len(self.stub.events("joins/create"))
                self.stub.delay_s = SLOW_SERVICE_S if who == "host" else 0.0
                if who == "player":
                    self.press_host()
                    self.stub.delay_s = 0.0
                    skirmish_client_at_browser(self.client)
                    if not listed(self.client, self.rooms[-1], 20.0):
                        raise AssertionError("room %s is not listed" % self.rooms[-1])
                    self.stub.delay_s = SLOW_SERVICE_S
                    self.client.ok({"cmd": "server_list_join", "room": self.rooms[-1], "player": CLIENT})
                    self.client.wait_for("the call for a place", lambda: len(self.stub.events("joins/create")) > asked or None)
                    self.client.ok({"cmd": "disconnect_to_menu"})
                    call, held = "joins/create", lambda: list(self.stub.rooms[self.rooms[-1]]["joins"])
                else:
                    self.host._send({"cmd": "host_menu_host", "visibility": 2, "server": "TestSrv", "port": str(next(KEYS)),
                                     "player": HOST, "password": ""})
                    self.host.wait_for("the call for a room", lambda: len(self.stub.events("rooms/create")) > before or None)
                    self.host.ok({"cmd": "disconnect_to_menu"})
                    call, held = "rooms/create", lambda: list(self.stub.open_rooms())
                self.stub.delay_s = 0.0
                end = time.time() + 10
                while not self.stub.events(call)[-1]["status"]:
                    if time.time() > end:
                        raise AssertionError("the service does not answer %s" % call)
                    time.sleep(0.02)
                there, end = held(), time.time() + 5
                while held() and time.time() < end:
                    time.sleep(0.05)
                self.record[who] = {"answer": self.stub.events(call)[-1]["status"], "there": there, "left": held()}
                if who == "host":
                    self.host.wait_for("host main menu", lambda: jc.stack(self.host)[-1:] == ["MainMenuState"] or None, timeout=30)
                    skirmish_client_at_browser(self.host)
        finally:
            self.stub.delay_s = 0.0
        return ["5 s after the %s left the service still has %s" % (who, r["left"]) for who, r in self.record.items() if r["left"]] + [
            "the call of the %s was not in time for this row: %s" % (who, r) for who, r in self.record.items() if r["answer"] != 200]

    def waits_and_says(self, text):
        """The running campaign waits, and its window says that nobody can join, with `text` as the reason."""
        code, title = self.dialog_says(text, TOLD_S)
        stack = jc.stack(self.host)
        self.record.update(dialog=[code, title], stack=stack)
        fails = [] if code == WAITING and "GeoscapeState" in stack else ["the host is on %s, dialog %s" % (stack, code)]
        if NOBODY not in title or text not in title or "Waiting for %s to reconnect" % CLIENT not in title:
            fails.append("the waiting window says %r" % title)
        fails += ["the waiting window advises %r: %r" % (a, title) for a in HOST_WINDOW_ONLY if a in title]
        return fails

    def open_again(self):
        t0 = time.time()
        room = self.next_room(REOPEN_S)
        code, title = self.dialog_says(NOBODY, 5, says=False)
        self.record.update(room=room, openAfterS=round(time.time() - t0, 1), dialogAfter=[code, title])
        fails = [] if room else ["no room within %d s" % REOPEN_S]
        if code != WAITING or NOBODY in title:
            fails.append("with an open room the host reads dialog %s %r" % (code, title))
        return fails

    def campaign_refused(self):
        jc.to_menu(self.host, self.client)
        session.new_campaign(self.host, self.client, campaign_mode="shared", connect=self.connect)
        geo.wait_both_ready(self.host, self.client)
        self.take_rooms(False)
        self.client_leaves()
        fails = self.waits_and_says(TOO_MANY)
        self.take_rooms(True)
        return fails + self.open_again()

    def lost_polls(self):
        return sum(c["lost"] == "request" for c in self.stub.events("rooms/poll"))

    def lose_polls(self):
        """The service is silent from the next poll on. Returns once a poll got no answer."""
        before, end = self.lost_polls(), time.time() + 10
        self.stub.lose = lambda name, n: "request"
        while self.lost_polls() == before:
            if time.time() > end:
                raise AssertionError("the host does not poll")
            time.sleep(0.02)

    def short_outage(self):
        """No poll gets an answer for half the limit, then the service is back. The window must not change."""
        t0, before, seen = time.time(), self.lost_polls(), set()

        def watch(until):
            while not until():
                if time.time() - t0 > LIMIT_MS / 1000 + 10:
                    raise AssertionError("the host does not poll")
                seen.add(self.dialog())
                time.sleep(0.02)
        self.stub.lose = lambda name, n: "request"
        watch(lambda: self.lost_polls() >= before + 2 and time.time() > t0 + LIMIT_MS / 2000)
        self.stub.up()
        took, answered = time.time() - t0, len(self.stub.events("rooms/poll"))
        if took * 1000 > LIMIT_MS - 1000:
            raise AssertionError("the short outage took %.1f s" % took)
        watch(lambda: len(self.stub.events("rooms/poll")) >= answered + 2)
        self.record["short"] = [round(took, 1), sorted(seen)]
        return ["after a short outage the window says %r" % (d,) for d in sorted(seen) if d[0] != WAITING or NOBODY in d[1]]

    def campaign_lost_touch(self):
        self.stub.settings["HOLD_MS"] = HOLD_MS
        try:
            self.stub.forget_rooms()  # its poll is held for 20 s, those of the next room for HOLD_MS
            room = self.next_room(REOPEN_S)
            if not room:
                raise AssertionError("the host did not open its room again")
            self.host.ok({"cmd": "host_offline_limit", "ms": LIMIT_MS})
            fails = self.short_outage()
            shorter = self.record.pop("short")

            self.lose_polls()
            fails += self.waits_and_says(UNREACHABLE)
            during = dict(self.record)
            self.stub.up()
            code, title = self.dialog_says(NOBODY, 10, says=False)
            if code != WAITING or NOBODY in title:
                fails.append("the service answers again, and the host reads dialog %s %r" % (code, title))
            if self.next_room(0):
                raise AssertionError("the host opened another room while the service still had the first one")
            kept = {"during": during, "after": [code, title]}

            self.host.ok({"cmd": "host_offline_limit", "ms": SHORT_LIMIT_MS})
            self.lose_polls()
            self.stub.forget_rooms()
            fails += self.waits_and_says(UNREACHABLE)
            during = dict(self.record)
            self.stub.up()
            fails += self.open_again()
            self.record = {"shortOutage": shorter, "roomKept": kept, "roomGone": [during, dict(self.record)]}
            return fails
        finally:
            self.stub.up()
            self.stub.settings["HOLD_MS"] = RoomServiceStub.SETTINGS["HOLD_MS"]
            self.host.ok({"cmd": "host_offline_limit", "ms": 0})

    def campaign_no_answer(self):
        try:
            self.stub.lose = lambda name, n: "request" if name == "rooms/create" else None
            self.stub.forget_rooms()
            fails = self.waits_and_says(UNREACHABLE)
        finally:
            self.stub.up()
        return fails + self.open_again()

    def campaign_rejoin(self):
        self.join()
        self.host.wait_for("the client holds the world", lambda: self.host.cmd({"cmd": "get_coop"}).get("resumeAck") or None,
                           timeout=60)
        if session.has_state(self.host, "Profile"):  # "... has joined the game", over the waiting window
            self.host.ok({"cmd": "profile_ok"})
        session.press_back_when_shown(self.host, "host RESUME", codes=(WAITING,))
        geo.wait_both_ready(self.host, self.client)
        return []

    def campaign_port_held(self):
        hold = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.client.ok({"cmd": "disconnect_to_menu"})
            # The game leaves its port when the player is gone, and takes it again a second later.
            end = time.time() + 10
            while True:
                try:
                    hold.bind(("0.0.0.0", self.port))
                    break
                except OSError:
                    if time.time() > end:
                        raise AssertionError("the host's port %d never came free" % self.port)
                    time.sleep(0.01)
            fails = self.waits_and_says("Port %d %s" % (self.port, PORT_HELD))
            if CLOSE_IT not in self.record["dialog"][1]:
                fails.append("the waiting window does not say %r: %r" % (CLOSE_IT, self.record["dialog"][1]))
            if self.next_room(0):
                raise AssertionError("the host opened a room while its port was held")
        finally:
            hold.close()
        return fails + self.open_again()

    def campaign_lobby_open(self):
        self.campaign_rejoin()
        buttons = []
        for gc in (self.client, self.host):
            gc.ok({"cmd": "open_coop_menu"})
            gc.wait_for("the lobby", lambda gc=gc: jc.stack(gc)[-1:] == ["LobbyMenu"] or None, timeout=10)
            lobby = gc.ok({"cmd": "lobby_state"})
            buttons.append(lobby.get("buttonText") if lobby.get("buttonVisible") else None)
        self.take_rooms(False)
        self.client_leaves()
        fails = [] if buttons == ["RESUME GAME"] * 2 else ["the lobby over the running campaign offers [client, host] %s" % buttons]
        fails += self.waits_and_says(TOO_MANY)
        stack = jc.stack(self.host)
        self.record.update(buttons=buttons, stack=stack)
        if stack[-2:] != ["LobbyMenu", "CoopState"]:
            fails.append("the host is on %s" % stack)
        self.take_rooms(True)
        return fails + self.open_again()

    def closed_reopening(self):
        self.join()
        self.both_in_lobby()
        self.host.ok({"cmd": "hold_opened_room", "ms": OPENED_HOLD_MS})
        self.stub.forget_rooms()
        self.client_leaves()
        self.host.wait_for("the next room", lambda: log_has(self.host, "the opened room is held") or None, timeout=REOPEN_S)
        fails = jc.shutdown(self.host, ())
        # False: the game ended first, on a busy machine, and this run says nothing about the crash
        self.record["openedDuringTheExit"] = log_has(self.host, "the opened room was held until the cancel")
        return fails

    def run(self, name):
        t0, self.record = time.time(), {}
        try:
            found = getattr(self, name)()
        except Exception as e:  # a row that cannot run fails, and the others still run
            found = ["%s: %s" % (type(e).__name__, str(e)[:600])]
            self.record.update(host=[jc.stack(self.host), self.dialog()], client=jc.stack(self.client),
                               calls=[(c["ev"], c["status"]) for c in self.stub.events()][-15:])
        self.take_rooms(True)
        jc.evidence(name, self.record)
        print("%s %s (%.1f s)%s" % ("PASS" if not found else "FAIL", name, time.time() - t0,
                                    "" if not found else ": " + "; ".join(found)), flush=True)
        self.fails += ["%s: %s" % (name, f) for f in found]


def main():
    t0 = time.time()
    hdir = make_user_dir("room_again_host")
    stub = RoomServiceStub(log_path=os.path.join(hdir, "stub_events.jsonl")).start()
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(hdir, "stub.json"))  # before any spawn
    host = GameClient("host", None, hdir)
    client = GameClient("client", None, make_user_dir("room_again_client"))
    rows, fails = Rows(stub, host, client), []
    try:
        for gc in (host, client):
            gc.spawn()
            gc.connect()
        for name in ("campaign_lobby", "battle_lobby", "left_while_asking", "campaign_refused", "campaign_lost_touch",
                     "campaign_no_answer", "campaign_rejoin", "campaign_port_held", "campaign_lobby_open", "loaded_lobby",
                     "closed_reopening"):
            rows.run(name)
    except Exception as e:
        fails.append("setup: %s" % e)
        print("FAIL setup: %s" % e, flush=True)
    finally:
        fails += rows.fails + jc.shutdown(host, (client,))
        stub.stop()
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
    print("wall %.1f s" % (time.time() - t0), flush=True)
    print("RESULT %s (%d failure(s))" % ("PASS" if not fails else "FAIL", len(fails)), flush=True)
    return 0 if not fails else 2


if __name__ == "__main__":
    sys.exit(main())
