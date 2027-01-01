"""test_lobby_lines.py: what the lobby tells the players, and leaving a running campaign from the HOST window.

Two games, TCP, buttons and rows pressed with the mouse. One line per row, all rows in one boot.

  line_custom_battle   New Battle > CO-OP: the lobby's line says that the second player is missing, and once both are ready
                       it says so on both machines and who acts next. The team hint shows, and a click switches the team
  line_choose_soldiers the same lobby: a player without soldiers reads about EQUIP CRAFT, the host until the craft is chosen
                       there, the other until the own crew was open. Nobody reads it afterwards, or on the aliens
  line_new_campaign    the same in the lobby of a new Separate campaign, which has the host's name for the game on both
  line_shared_campaign the same in the lobby of a new Shared campaign. No team hint, since everybody plays X-COM there
  cancel_new_campaign  DISCONNECT and CANCEL before the campaign has started: the main menu at once, no question
  cancel_running       Options, CO-OP, DISCONNECT, CANCEL in a running campaign: a question first. CANCEL there goes back
                       to the HOST window, SAVE & QUIT writes the campaign as it was and leaves for the main menu
  line_resumed         the lobby of that saved campaign: the missing player's name, then both there and the host's button.
                       No team hint, since a click on a row changes nothing
  cancel_loaded        CANCEL in the HOST window of a loaded campaign that was not continued: no question
  abandon_running      the question's ABANDON GAME: the main menu, and no save was written

ONE run; exit 0 only all PASS, else 2."""

import glob
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
from repro_atom_kneel import skirmish_client_at_browser
import geo
import session

SILENT_SKIP = "reads a text for two players: with more players the game names the player who is meant"

KEY_ESCAPE = 27
SAVE, EARLIER = "Kept campaign", "Earlier.sav"
HINT = "switch player"


class Pair:
    def __init__(self):
        self.host = GameClient("host", 48992, make_user_dir("lines_host"))
        self.client = GameClient("client", 48993, make_user_dir("lines_client"))
        self.fails, self.minutes = [], None

    def run(self, name, fn, *args):
        t0 = time.time()
        try:
            found = fn(*args)
        except Exception as e:
            found = ["%s: %s" % (type(e).__name__, str(e)[:300]), "host %s" % session.states_stripped(self.host)]
        print("%s %s (%.1f s)%s" % ("FAIL" if found else "PASS", name, time.time() - t0,
                                    ": " + "; ".join(found) if found else ""), flush=True)
        self.fails += found

    # ------------------------------------------------------------------ helpers
    @staticmethod
    def wait_top(gc, state, timeout=30):
        gc.wait_for(state, lambda: session.top_state(gc) == state or None, timeout=timeout)

    def press(self, gc, caption):
        r = session.click_widget_ready(gc, caption)
        assert r.get("ok") and r["readyS"] is not None, \
            "no button %r on %s: %s" % (caption, session.top_state(gc), r)

    def to_menu(self):
        for gc in (self.client, self.host):
            gc.ok({"cmd": "disconnect_to_menu"})
        for gc in (self.client, self.host):
            gc.wait_for("main menu", lambda: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
                {"cmd": "get_state"}).get("mainMenuInitPending")) or None)

    def line(self, gc):
        return gc.ok({"cmd": "lobby_state"}).get("detailsText", "").replace("\n", " ")

    def want_line(self, gc, *parts):
        """The lobby's line holds every part within a few of its one-second updates."""
        end, text = time.time() + 5, ""
        while time.time() < end:
            text = self.line(gc)
            if all(p in text for p in parts):
                return []
            time.sleep(0.1)
        return ["%s reads %r, want %s" % (gc.name, text, list(parts))]

    def want_title(self, gc, title):
        """The lobby is called what the host typed, on both machines."""
        end, texts = time.time() + 5, []
        while time.time() < end:
            texts = [t["text"] for t in gc.ok({"cmd": "top_texts"})["texts"] if t["visible"]]
            if title in texts:
                return []
            time.sleep(0.1)
        return ["%s has no title %r: %s" % (gc.name, title, texts[:3])]

    def widgets(self, gc):
        return gc.ok({"cmd": "list_widgets"})["widgets"]

    def hint(self, gc):
        return any(HINT in w.get("text", "") and w["visible"] for w in self.widgets(gc))

    def teams(self):
        return self.host.ok({"cmd": "lobby_state"}).get("playerTeams")

    def row_at(self, row):
        """A point on a player's row, on the 320x200 screen."""
        def shown():  # a window that is still opening hides its list, and a hidden list takes no click
            found = [w for w in self.widgets(self.host) if "TextList" in w["type"]][0]
            return None if found["hidden"] else found
        box = self.host.wait_for("the open lobby", shown)
        return box["x"] + 30, box["y"] + 8 * row + 4

    def click_row(self, row):
        x, y = self.row_at(row)
        self.host.ok({"cmd": "inject_input", "kind": "click", "x": 2 * x, "y": 2 * y})  # the window is twice the screen

    def mouse_to(self, x, y):
        """The line holds a player's details while the mouse is on that row, and is the lobby's own again beside it."""
        self.host.ok({"cmd": "inject_input", "kind": "motion", "x": 2 * x, "y": 2 * y})

    def join(self, port):
        self.client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": "ClientPlayer"})
        for gc in (self.host, self.client):
            gc.wait_for("the join popup", lambda: session.has_state(gc, "Profile"))
            gc.ok({"cmd": "profile_ok"})
            self.wait_top(gc, "LobbyMenu")

    def host_window(self, port, name="Lines"):
        self.wait_top(self.host, "HostMenu")
        r = self.host.ok({"cmd": "host_menu_host", "visibility": 0, "server": name, "port": port, "player": "HostPlayer"})
        self.wait_top(self.host, "LobbyMenu")
        return str(r["port"])

    def both_there(self, host_part, client_part):
        """Both lines once the second player is in, the hint, and one switch of a team by a click."""
        found = self.want_line(self.host, "Everybody is ready. ", host_part)
        found += self.want_line(self.client, "Everybody is ready. ", client_part)
        if not self.hint(self.host):
            found.append("no team hint in a lobby whose teams can be switched")
        if self.hint(self.client):
            found.append("the second player sees the team hint")
        before = self.teams()
        self.click_row(1)
        try:
            self.host.wait_for("a switched team", lambda: self.teams() != before or None, timeout=5)
        except TimeoutError:
            found.append("a click did not switch the team: %s" % self.teams())
        return found

    # ------------------------------------------------------------------ rows
    def line_custom_battle(self):
        self.host.ok({"cmd": "open_new_battle"})
        self.host.ok({"cmd": "newbattle_coop"})
        self.wait_top(self.host, "ServerList")
        self.host.ok({"cmd": "server_list_host"})
        port = self.host_window("0")
        found = self.want_line(self.host, "Waiting for players on port " + port)
        skirmish_client_at_browser(self.client)
        self.join(port)
        return found + self.both_there("BATTLE SETTINGS", "HostPlayer")

    def line_choose_soldiers(self):
        for gc in (self.host, self.client):
            gc.ok({"cmd": "auto_ready", "on": False})
        self.click_row(1)  # back to X-COM, which also takes READY back
        self.mouse_to(160, 6)
        found = self.want_line(self.host, "BATTLE SETTINGS", "EQUIP CRAFT", "READY")
        self.mouse_to(*self.row_at(1))
        found += self.want_line(self.host, "Funds")
        self.mouse_to(160, 6)
        found += self.want_line(self.host, "BATTLE SETTINGS", "EQUIP CRAFT", "READY")
        self.press(self.host, "BATTLE SETTINGS")
        self.wait_top(self.host, "NewBattleState")
        self.press(self.host, "EQUIP CRAFT")
        self.wait_top(self.host, "CoopState")
        self.press(self.host, "YES")
        self.wait_top(self.host, "CraftInfoState")
        self.press(self.host, "OK")
        self.wait_top(self.host, "NewBattleState")
        self.press(self.host, "COOP")
        self.wait_top(self.host, "LobbyMenu")
        found += self.no_equip(self.host)
        found += self.want_line(self.client, "Press EQUIP CRAFT", "soldiers", "READY")
        self.press(self.client, "EQUIP CRAFT")
        self.wait_top(self.client, "CraftInfoState")
        self.press(self.client, "OK")
        self.wait_top(self.client, "LobbyMenu")
        found += self.no_equip(self.client)
        self.client.ok({"cmd": "auto_ready", "on": True})
        self.host.ok({"cmd": "auto_ready", "on": True})
        found += self.want_line(self.host, "Everybody is ready. ")
        return found

    def no_equip(self, gc):
        """The line asks for READY within a few updates and no longer names EQUIP CRAFT."""
        found = self.want_line(gc, "READY")
        end = time.time() + 5
        while time.time() < end and "EQUIP CRAFT" in self.line(gc):
            time.sleep(0.1)
        text = self.line(gc)
        return found + (["%s still reads %r" % (gc.name, text)] if "EQUIP CRAFT" in text else [])

    def line_new_campaign(self):
        self.to_menu()
        self.host.ok({"cmd": "open_new_game", "mode": "coop"})
        self.wait_top(self.host, "NewGameState")
        self.host.ok({"cmd": "newgame_ok"})
        port = self.host_window("0", "Other lines")
        found = self.want_line(self.host, "Waiting for players on port " + port)
        self.join(port)
        for gc in (self.host, self.client):
            found += self.want_title(gc, "Other lines  [SEPARATE]")
        return found + self.both_there("START CAMPAIGN", "HostPlayer")

    def line_shared_campaign(self):
        self.to_menu()
        self.host.ok({"cmd": "open_new_game", "mode": "shared"})
        self.wait_top(self.host, "NewGameState")
        self.host.ok({"cmd": "newgame_ok"})
        self.join(self.host_window("0"))
        found = self.want_line(self.host, "Everybody is ready. ", "START CAMPAIGN")
        found += self.want_line(self.client, "Everybody is ready. ", "HostPlayer")
        return found + ["%s sees the team hint, and a Shared campaign has no alien team" % gc.name
                        for gc in (self.host, self.client) if self.hint(gc)]

    def cancel_new_campaign(self):
        self.press(self.host, "DISCONNECT")
        self.wait_top(self.host, "HostMenu")
        self.press(self.host, "CANCEL")
        self.wait_top(self.host, "MainMenuState", 10)
        return []

    def saves(self):
        return sorted(os.path.basename(p) for p in glob.glob(os.path.join(self.host.user_dir, "xcom1", "*.*sav")))

    def to_question(self):
        """The host's way out of the running campaign: Options, CO-OP, DISCONNECT, CANCEL."""
        self.wait_top(self.host, "GeoscapeState")
        self.host.ok({"cmd": "inject_input", "kind": "key", "key": KEY_ESCAPE})
        self.wait_top(self.host, "PauseState")
        self.press(self.host, "CO-OP")
        self.wait_top(self.host, "LobbyMenu")
        self.press(self.host, "DISCONNECT")
        self.wait_top(self.host, "HostMenu")
        return self.ask()

    def ask(self):
        self.press(self.host, "CANCEL")
        self.host.wait_for("an answer to CANCEL",
                           lambda: session.top_state(self.host) != "HostMenu" or None, timeout=10)
        time.sleep(0.5)
        d = self.host.cmd({"cmd": "coop_dialog_info"})
        if session.top_state(self.host) == "CoopState" and d.get("saveQuitVisible") and d.get("abandonVisible"):
            return []
        return ["CANCEL led to %s without a question, saves %s" % (session.top_state(self.host), self.saves())]

    def running_campaign(self, port):
        self.to_menu()
        session.new_campaign(self.host, self.client, port=port)
        geo.skip_ingame_time(self.host, self.client, 60)
        geo.slow_clock(self.host, self.client)

    def cancel_running(self):
        self.running_campaign("47951")
        self.host.ok({"cmd": "save_game", "file": EARLIER})
        before = self.saves()
        found = self.to_question()
        if found:
            return found
        self.press(self.host, "CANCEL")
        self.wait_top(self.host, "HostMenu", 10)
        self.minutes = geo.game_minutes(self.host)
        found = self.ask()
        self.press(self.host, "SAVE & QUIT")
        self.wait_top(self.host, "ListSaveState", 10)
        self.host.ok({"cmd": "list_save_confirm", "name": SAVE})
        self.wait_top(self.host, "MainMenuState")
        new = [s for s in self.saves() if s not in before]
        return found + ([] if new == [SAVE + ".sav"] else ["new saves: %s" % new])

    def line_resumed(self):
        kept = SAVE + ".sav" in self.saves()  # else cancel_running failed: the lobby is still worth a look
        self.to_menu()
        self.host.ok({"cmd": "load_save_menu", "file": SAVE + ".sav" if kept else EARLIER})
        self.wait_top(self.host, "HostMenu")
        found = []
        if kept and geo.game_minutes(self.host) != self.minutes:
            found.append("saved at minute %s, left at %s" % (geo.game_minutes(self.host), self.minutes))
        port = self.host_window("0")
        found += self.want_line(self.host, "Waiting for ClientPlayer on port " + port)
        self.join(port)
        found += self.want_line(self.host, "Everybody is ready. ", "RESUME CAMPAIGN")
        found += self.want_line(self.client, "Everybody is ready. ", "HostPlayer")
        before = self.teams()
        self.click_row(1)
        time.sleep(1.5)  # one update of the list
        if self.teams() != before:
            found.append("a click changed the teams of a resumed campaign: %s" % self.teams())
        elif self.hint(self.host):
            found.append("the team hint shows, and a click on a row changes nothing")
        return found

    def cancel_loaded(self):
        self.press(self.host, "DISCONNECT")
        self.wait_top(self.host, "HostMenu")
        self.press(self.host, "CANCEL")
        self.wait_top(self.host, "MainMenuState", 10)
        return []

    def abandon_running(self):
        self.running_campaign("47952")
        before = self.saves()
        found = self.to_question()
        if found:
            return found
        self.press(self.host, "ABANDON GAME")
        self.wait_top(self.host, "MainMenuState", 10)
        return [] if self.saves() == before else ["saves %s, before %s" % (self.saves(), before)]


def main():
    p = Pair()
    try:
        for gc in (p.host, p.client):
            gc.spawn()
        for gc in (p.host, p.client):
            gc.connect()
        p.run("line_custom_battle", p.line_custom_battle)
        p.run("line_choose_soldiers", p.line_choose_soldiers)
        p.run("line_shared_campaign", p.line_shared_campaign)
        p.run("line_new_campaign", p.line_new_campaign)
        p.run("cancel_new_campaign", p.cancel_new_campaign)
        p.run("cancel_running", p.cancel_running)
        p.run("line_resumed", p.line_resumed)
        p.run("cancel_loaded", p.cancel_loaded)
        p.run("abandon_running", p.abandon_running)
    finally:
        shutdown_clients(p.host, p.client)
    print("RESULT: %s" % ("PASS" if not p.fails else "FAIL (%d)" % len(p.fails)))
    return 2 if p.fails else 0


if __name__ == "__main__":
    sys.exit(main())
