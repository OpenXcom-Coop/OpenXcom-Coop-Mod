"""test_lobby_ready.py: a game starts only after every player in the lobby has pressed READY.

Two games, TCP unless a row says otherwise, buttons pressed with the mouse. One line per row.

  new_shared     the lobby of a new Shared campaign: START CAMPAIGN is not offered while a player has not pressed READY,
                 whichever of the two pressed first. READY can be taken back, also under the open question of the start.
                 Both machines show the same two marks. With both READY the campaign starts
  new_separate   the same in a new Separate campaign. A switched team takes READY back for both players and says so
  resumed        the same for RESUME CAMPAIGN in the lobby of a saved campaign
  custom_battle  NEW BATTLE: BATTLE SETTINGS needs no READY, OK there starts nothing and names who has not pressed. READY is
                 in both windows of the host. A changed setting, the locked craft and the own EQUIP CRAFT take it back.
                 With both READY the battle starts on both machines
  guest_returns  the only guest leaves the lobby and comes back, over TCP and over UDP: the host stays READY, the guest has to
                 press again, and both machines have the same mode of game as before. New campaigns of both kinds and the
                 lobby of a custom battle. The same when the host's own send fails, which can be how the host hears of it

usage: test_lobby_ready.py [row ...]. ONE run; exit 0 only all PASS, else 2."""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
from repro_atom_kneel import skirmish_client_at_browser, skirmish_host
import session

SILENT_SKIP = "tests how one player joins the host's lobby"

SAVE = "ready.sav"
NAMES = ("HostPlayer", "ClientPlayer")
# One session key per lane: a UDP client also tries the ports next to its host's.
UDP_KEY = "ready-s%s" % os.environ.get("OXC_HARNESS_SLOT", "0")


class Bad(Exception):
    """The game did something else than the row wants."""


class Pair:
    def __init__(self):
        self.host = GameClient("host", 48996, make_user_dir("ready_host"))
        self.client = GameClient("client", 48997, make_user_dir("ready_client"))
        self.failed = []

    def boot(self):
        for gc in (self.host, self.client):
            gc.spawn()
            gc.connect()

    def run(self, name):
        t0, why = time.time(), ""
        for gc in (self.host, self.client):
            self.auto(gc, False)
        try:
            getattr(self, name)()
        except Bad as e:
            why = str(e)
        except Exception as e:  # noqa: BLE001 - one broken row does not stop the others
            why = "%s: %s; host %s, client %s" % (type(e).__name__, str(e)[:300], session.states_stripped(self.host),
                                                  session.states_stripped(self.client))
        print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", name, time.time() - t0, why and ": " + why), flush=True)
        if why:
            self.failed.append(name)

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def auto(gc, on):
        """The harness presses READY by itself in every lobby. These rows press it themselves."""
        gc.cmd({"cmd": "auto_ready", "on": on})

    @staticmethod
    def wait_top(gc, state, timeout=30):
        gc.wait_for(state, lambda: session.top_state(gc) == state or None, timeout=timeout)

    def to_menu(self):
        for gc in (self.client, self.host):
            gc.ok({"cmd": "disconnect_to_menu"})
        for gc in (self.client, self.host):
            gc.wait_for("main menu", lambda: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
                {"cmd": "get_state"}).get("mainMenuInitPending")) or None)

    def press(self, gc, caption):
        r = session.click_widget_ready(gc, caption)
        if not r.get("ok") or r["readyS"] is None:
            raise Bad("no button %r on %s of %s" % (caption, session.top_state(gc), gc.name))

    @staticmethod
    def lobby(gc):
        return gc.ok({"cmd": "lobby_state"})

    def join(self, port, udp=False):
        ask = {"cmd": "join_udp", "localport": "0", "password": UDP_KEY} if udp else {"cmd": "join_tcp"}
        self.client.ok(dict(ask, ip="127.0.0.1", port=port, player=NAMES[1]))
        for gc in (self.host, self.client):
            gc.wait_for("the join popup", lambda: session.has_state(gc, "Profile"))
            gc.ok({"cmd": "profile_ok"})
            self.wait_top(gc, "LobbyMenu")
        self.host.wait_for("both rows", lambda: self.lobby(self.host).get("clientRowName", "").strip() or None)

    def not_offered(self, button, when):
        """The host's start button stays away for longer than one refresh of the window, and its handler does nothing."""
        end = time.time() + 1.5
        while time.time() < end:
            st = self.lobby(self.host)
            if st["buttonVisible"]:
                raise Bad("%s is offered %s" % (st["buttonText"], when))
            time.sleep(0.1)
        self.host.ok({"cmd": "lobby_action"})
        time.sleep(0.3)
        if session.top_state(self.host) != "LobbyMenu" or self.lobby(self.host)["sessionLocked"]:
            raise Bad("%s went on %s: %s" % (button, when, session.states_stripped(self.host)))

    def marks(self, host, client, when):
        """Both machines show who has pressed READY."""
        want, got = [host, client], None
        end = time.time() + 5
        while time.time() < end:
            got = [self.lobby(gc).get("ready") for gc in (self.host, self.client)]
            rows = [self.lobby(gc).get("rowStatus") for gc in (self.host, self.client)]
            text = {NAMES[i]: "READY" if want[i] else "NOT READY" for i in (0, 1)}
            if got == [want, want] and rows == [text, text]:
                return
            time.sleep(0.05)
        raise Bad("%s: want %s on both machines, got %s, rows %s" % (when, want, got, rows))

    def offered(self, button):
        self.host.wait_for(button, lambda: (lambda s: s["buttonVisible"] and s["buttonText"] == button or None)(
            self.lobby(self.host)), timeout=5)

    def start_needs_both(self, button):
        """The common part of the three campaign lobbies. Ends with both READY."""
        self.not_offered(button, "though nobody has pressed READY")
        self.marks(False, False, "at first")
        self.press(self.client, "READY")
        self.marks(False, True, "after the client's READY")
        self.not_offered(button, "though the host has not pressed READY")
        self.press(self.client, "READY")
        self.marks(False, False, "after the client took it back")
        self.press(self.host, "READY")
        self.marks(True, False, "after the host's READY")
        self.not_offered(button, "though the client has not pressed READY")
        self.press(self.client, "READY")
        self.marks(True, True, "after both")
        self.offered(button)

    def start(self):
        """START CAMPAIGN, the question goes away when a player takes READY back, then the start."""
        self.press(self.host, "START CAMPAIGN")
        self.wait_top(self.host, "ConfirmStartCampaignState")
        self.press(self.client, "READY")
        self.wait_top(self.host, "LobbyMenu", 5)
        self.marks(True, False, "after a READY taken back under the question")
        self.press(self.client, "READY")
        self.marks(True, True, "after both again")
        self.offered("START CAMPAIGN")
        self.press(self.host, "START CAMPAIGN")
        self.wait_top(self.host, "ConfirmStartCampaignState")
        self.press(self.host, "OK")
        self.wait_top(self.host, "BuildNewBaseState")

    def new_lobby(self, mode):
        self.host.ok({"cmd": "open_new_game", "mode": mode})
        self.wait_top(self.host, "NewGameState")
        self.host.ok({"cmd": "newgame_ok"})
        self.host_window()

    def host_window(self):
        self.wait_top(self.host, "HostMenu")
        r = self.host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "Ready", "port": "0", "player": NAMES[0]})
        self.wait_top(self.host, "LobbyMenu")
        self.join(str(r["port"]))

    # ------------------------------------------------------------------ rows
    def new_shared(self):
        self.new_lobby("shared")
        self.start_needs_both("START CAMPAIGN")
        self.start()

    def new_separate(self):
        self.new_lobby("coop")
        self.start_needs_both("START CAMPAIGN")
        for team in ("Alien", "XCOM"):
            self.host.ok({"cmd": "lobby_set_team", "row": 0, "team": team})
            self.marks(False, False, "after the host switched a team to %s" % team)
            for gc in (self.host, self.client):
                line = self.lobby(gc)["detailsText"].replace("\n", " ")
                if "settings have changed" not in line:
                    raise Bad("%s does not say why READY is gone: %r" % (gc.name, line))
            self.not_offered("START CAMPAIGN", "after a switched team")
            for gc in (self.host, self.client):
                self.press(gc, "READY")
            self.marks(True, True, "after both pressed again")
            self.offered("START CAMPAIGN")
        self.start()

    def resumed(self):
        for gc in (self.host, self.client):
            self.auto(gc, True)
        session.new_campaign(self.host, self.client, port="47953")
        self.host.ok({"cmd": "save_game", "file": SAVE})
        for gc in (self.host, self.client):
            self.auto(gc, False)
        self.to_menu()
        self.host.ok({"cmd": "load_save_menu", "file": SAVE})
        self.host_window()
        self.start_needs_both("RESUME CAMPAIGN")
        self.press(self.host, "RESUME CAMPAIGN")
        self.host.wait_for("the client's world", lambda: self.host.cmd({"cmd": "get_coop"}).get("resumeAck") or None)

    def custom_battle(self):
        host, client = self.host, self.client
        skirmish_host(host, "47954")
        skirmish_client_at_browser(client)
        self.join("47954")
        self.offered("BATTLE SETTINGS")
        self.press(host, "BATTLE SETTINGS")
        self.wait_top(host, "NewBattleState")
        self.battle_waits(list(NAMES))
        self.press(client, "READY")
        self.both_know("the client's READY", [False, True])
        self.battle_waits([NAMES[0]])
        self.both_ready()

        host.ok({"cmd": "newbattle_mission", "type": "STR_TERROR_MISSION"})
        self.taken_back("a changed mission")
        self.battle_waits(list(NAMES))
        self.both_ready()

        self.press(host, "EQUIP CRAFT")  # asks, then locks the craft for both and opens the host's crew
        host.wait_for("the question", lambda: host.cmd({"cmd": "coop_dialog_info"}).get("code") == 557 or None)
        self.press(host, "YES")
        self.wait_top(host, "CraftInfoState")
        self.taken_back("the locked craft")
        self.press(host, "OK")
        self.wait_top(host, "NewBattleState")
        self.both_ready()

        self.press(client, "EQUIP CRAFT")
        self.wait_top(client, "CraftInfoState")
        self.taken_back("the client's EQUIP CRAFT", [True, False])
        self.battle_waits([NAMES[1]])
        self.press(client, "OK")
        self.wait_top(client, "LobbyMenu")
        self.press(client, "READY")
        self.both_know("both READY", [True, True])

        self.press(host, "OK")
        for gc in (host, client):
            gc.wait_for("the briefing", lambda: session.has_state(gc, "BriefingState") or None, timeout=60)

    def guest_returns(self):
        wrong = []
        for kind, udp, lost in (("shared", False, False), ("coop", False, False), ("battle", False, False), ("shared", True, False),
                                ("coop", True, False), ("shared", False, True), ("battle", False, True)):
            where = "%s over %s%s" % ({"coop": "separate"}.get(kind, kind), "UDP" if udp else "TCP", ", a failed send" if lost else "")
            try:
                self.guest_returns_to(kind, udp, where, lost)
            except (Bad, TimeoutError) as e:
                wrong.append("%s: %s" % (where, e))
            self.to_menu()
        if wrong:
            raise Bad(" | ".join(wrong))

    def guest_returns_to(self, kind, udp, where, lost):
        host, client = self.host, self.client
        if kind == "battle":
            skirmish_host(host, "47955")
            skirmish_client_at_browser(client)
            port = "47955"
        else:
            host.ok({"cmd": "open_new_game", "mode": kind})
            self.wait_top(host, "NewGameState")
            host.ok({"cmd": "newgame_ok"})
            self.wait_top(host, "HostMenu")
            if udp:
                port = str(host.ok({"cmd": "host_udp", "port": "0", "player": NAMES[0], "password": UDP_KEY, "campaign": True,
                                    "lobby": True})["port"])
            else:
                port = str(host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "Ready", "port": "0",
                                    "player": NAMES[0]})["port"])
            self.wait_top(host, "LobbyMenu")
        self.join(port, udp)
        mode = host.ok({"cmd": "coop_sides"})["sessionGamemode"]
        self.press(host, "READY")
        self.marks(True, False, "after the host's READY")
        if lost:
            host.ok({"cmd": "force_send_failure"})
            client.wait_for("the lost connection", lambda: client.cmd({"cmd": "coop_dialog_info"}).get("code") == 21 or None)
        client.ok({"cmd": "disconnect_to_menu"})
        host.wait_for("the lobby without the guest", lambda: len(self.lobby(host).get("rows") or "xx") == 1 or None, timeout=20)
        end = time.time() + 1.5
        while time.time() < end:
            rows = self.lobby(host)["rows"]
            if [row[:2] for row in rows] != [[NAMES[0], "READY"]]:
                raise Bad("the host is not READY any more after the guest has left: %s" % rows)
            time.sleep(0.05)
        window = host.cmd({"cmd": "coop_dialog_info"})
        if session.top_state(host) != "CoopState" or window.get("title") != NAMES[1] + " has left the server":
            raise Bad("the host gets no window about the guest who has left: %s %r" % (session.states_stripped(host), window.get("title")))
        self.press(host, "OK")
        self.wait_top(host, "LobbyMenu")
        client.wait_for("main menu", lambda: session.top_state(client) == "MainMenuState" or None)
        if kind == "battle":
            skirmish_client_at_browser(client)
        self.join(port, udp)
        self.marks(True, False, "after the guest has come back")
        self.press(client, "READY")
        self.marks(True, True, "after both")
        self.offered("BATTLE SETTINGS" if kind == "battle" else "START CAMPAIGN")
        now = [gc.ok({"cmd": "coop_sides"})["sessionGamemode"] for gc in (host, client)]
        if now != [mode, mode]:
            raise Bad("the mode of the game is %s, it was %s" % (now, mode))

    def both_ready(self):
        self.press(self.host, "READY") if not self.lobby(self.client)["ready"][0] else None
        self.press(self.client, "READY") if not self.lobby(self.client)["ready"][1] else None
        self.both_know("both READY", [True, True])

    def both_know(self, what, want):
        """On both machines: a player's own press shows at once there, and reaches the other machine later."""
        for gc in (self.host, self.client):
            gc.wait_for(what, lambda: self.lobby(gc).get("ready") == want or None, timeout=5)

    def taken_back(self, by, want=(False, False)):
        try:
            self.both_know("READY taken back", list(want))
        except TimeoutError:
            raise Bad("%s leaves READY at %s, want %s" % (by, [self.lobby(gc).get("ready") for gc in (self.host, self.client)],
                                                          list(want)))

    def battle_waits(self, names):
        """OK of the battle settings: a window with the names of the players who have not pressed READY, no battle."""
        self.host.ok({"cmd": "newbattle_ok"})
        time.sleep(0.5)
        top, d = session.top_state(self.host), self.host.cmd({"cmd": "coop_dialog_info"})
        if session.has_state(self.host, "BriefingState"):
            raise Bad("the battle starts though %s did not press READY" % " and ".join(names))
        text = d.get("title", "").replace("\n", " ")
        if top != "CoopState" or not all(n in text for n in names) or any(n in text for n in NAMES if n not in names):
            raise Bad("OK shows %s %r, want the names %s" % (top, text, names))
        self.press(self.host, "OK")
        self.wait_top(self.host, "NewBattleState")


ROWS = ("new_shared", "new_separate", "resumed", "custom_battle", "guest_returns")


def main():
    rows = [a for a in sys.argv[1:] if a in ROWS] or ROWS
    pair = Pair()
    try:
        pair.boot()
        for i, row in enumerate(rows):
            if i:
                pair.to_menu()
            pair.run(row)
    finally:
        shutdown_clients(pair.host, pair.client)
    print("RESULT: %s" % ("FAIL " + " ".join(pair.failed) if pair.failed else "PASS"))
    sys.exit(2 if pair.failed else 0)


if __name__ == "__main__":
    main()
