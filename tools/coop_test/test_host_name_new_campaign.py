"""test_host_name_new_campaign.py: the host of a co-op campaign has the name that the server list shows, also when that list
was never open.

The name a player typed in the server list is saved. A new co-op campaign, and a saved one that is loaded, go straight to the
host window. One line per row, two games, TCP. The host's saved name is Anna.

  new          a new Shared campaign: both lists show Anna, and the campaign is saved with Anna as its first player
  loaded       the host's game is started again and loads that campaign: it opens, and RESUME brings both back to it
  old_name     a campaign that was started under the name Player, because nobody had asked for one, still opens for its
               host, after a visit to the server list too. The saved name stays Anna
  next         a new campaign after that one is Anna's again, and so is one after a loaded campaign of somebody else
  never_typed  nobody typed a name yet: a new campaign is hosted by Player as before, so a friend with the name that the
               server list suggests can join

Exit 0 only when every row passes, else 2."""

import json
import os
import re
import shutil
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import LAND_LAT, LAND_LON, GameClient, make_user_dir, shutdown_clients  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "compares the whole list of players in a saved file"

HERE = os.path.dirname(os.path.abspath(__file__))
SAVED, FRIEND, OLD, SUGGESTED = "Anna", "ClientPlayer", "Player", "Jane Kelly"
OTHERS = "shared_battle.sav"        # a campaign of another host


class Bad(Exception):
    """The game did something else than the row wants."""


class Table:
    def __init__(self):
        self.port = 48610
        self.folder = make_user_dir("host_name_host")
        self.host = GameClient("host", None, self.folder)
        self.client = GameClient("client", None, make_user_dir("host_name_client"))
        os.makedirs(self.path(""), exist_ok=True)
        with open(self.path("player_name.json"), "w", encoding="utf-8") as f:
            json.dump({"name": SAVED}, f)

    def path(self, file):
        return os.path.join(self.folder, "xcom1", file)

    def saved_name(self):
        with open(self.path("player_name.json"), encoding="utf-8") as f:
            return json.load(f)["name"]

    def players(self, file):
        with open(self.path(file), encoding="utf-8", errors="replace") as f:
            block = re.search(r"(?m)^coopPlayers:\r?\n((?:  - .*\r?\n)+)", f.read())
        return [line.strip()[2:] for line in block.group(1).splitlines()] if block else []

    @staticmethod
    def at_menu(gc):
        """The main menu is on top and has ended what was before it. A command sent earlier is undone by that."""
        gc.wait_for("the main menu", lambda: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
            {"cmd": "get_state"}).get("mainMenuInitPending")) or None)

    def start(self, gc):
        gc.spawn()
        gc.connect()
        self.at_menu(gc)

    def to_menu(self, gc):
        gc.ok({"cmd": "disconnect_to_menu"})
        self.at_menu(gc)

    def new_window(self):
        self.host.ok({"cmd": "open_new_game", "mode": "shared"})
        self.host.wait_for("the difficulty screen", lambda: session.has_state(self.host, "NewGameState"))
        self.host.ok({"cmd": "newgame_ok", "difficulty": 0})
        self.host.wait_for("the host window", lambda: session.has_state(self.host, "HostMenu"))

    def load_window(self, file):
        self.host.ok({"cmd": "load_save_menu", "file": file})
        self.host.wait_for("the host window", lambda: session.has_state(self.host, "HostMenu"))

    def see_server_list(self):
        self.host.ok({"cmd": "open_new_battle"})
        self.host.wait_for("the battle settings", lambda: session.has_state(self.host, "NewBattleState"))
        self.host.ok({"cmd": "newbattle_coop"})
        self.host.wait_for("the server list", lambda: session.has_state(self.host, "ServerList"))
        self.to_menu(self.host)

    def press_host(self, **more):
        """START HOST. Without a name in the command it is the one the game has by itself."""
        self.port += 1
        self.host.ok(dict({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": str(self.port)}, **more))
        self.host.wait_for("the lobby or a window", lambda: session.top_state(self.host) in ("LobbyMenu", "CoopState") or None)
        if session.top_state(self.host) == "CoopState":
            raise Bad("not hosted: %r" % self.host.cmd({"cmd": "coop_dialog_info"}).get("title"))

    def join(self, name=FRIEND):
        self.client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": str(self.port), "player": name})
        for gc in (self.host, self.client):
            gc.wait_for("the join window", lambda gc=gc: session.has_state(gc, "Profile"))
            gc.ok({"cmd": "profile_ok"})

    def shown(self, name, friend=FRIEND):
        for gc in (self.host, self.client):
            def rows(gc=gc):
                return sorted(row[0].strip() for row in gc.ok({"cmd": "lobby_state"}).get("rows") or [])
            try:
                gc.wait_for("two rows", lambda: rows() == sorted([name, friend]) or None, timeout=5)
            except TimeoutError:
                raise Bad("%s shows the players %s, right is %s and %s" % (gc.name, rows(), name, friend)) from None

    def start_and_save(self, file):
        session.start_campaign_via_button(self.host)
        self.host.wait_for("the first base", lambda: session.has_state(self.host, "BuildNewBaseState"), timeout=60)
        for lon, lat in ((session.HOST_LON, session.HOST_LAT), (LAND_LON, LAND_LAT)):
            if self.host.cmd({"cmd": "place_first_base", "lon": lon, "lat": lat, "name": "Base"}).get("ok"):
                break
        session.press_back_when_shown(self.host, "BEGIN", codes=(60, 62), timeout=60)
        self.on_globe()
        self.host.ok({"cmd": "save_game", "file": file})

    def on_globe(self):
        for gc in (self.host, self.client):
            gc.wait_for("the globe", lambda gc=gc: session.top_state(gc) == "GeoscapeState" or None, timeout=60)

    def resume(self):
        self.host.wait_for("RESUME", lambda: self.host.ok({"cmd": "lobby_state"}).get("startEligible") or None)
        self.host.ok({"cmd": "lobby_action"})
        session.press_back_when_shown(self.host, "RESUME", codes=(60, 62), timeout=60)
        self.on_globe()

    def leave(self):
        for gc in (self.client, self.host):
            self.to_menu(gc)

    # ---- the rows ---------------------------------------------------------------------------------------------------

    def new(self):
        self.new_window()
        self.press_host()
        self.join()
        self.shown(SAVED)
        self.start_and_save("anna.sav")
        self.leave()
        if self.players("anna.sav") != [SAVED, FRIEND]:
            raise Bad("the campaign is saved for %s" % self.players("anna.sav"))

    def restart_host(self):
        shutdown_clients(self.host)
        self.host = GameClient("host", None, self.folder)
        self.start(self.host)

    def loaded(self):
        self.restart_host()
        self.load_window("anna.sav")
        self.press_host()
        self.join()
        self.shown(SAVED)
        self.resume()
        self.leave()

    def old_name(self):
        self.new_window()
        self.press_host(player=OLD)     # as every campaign from the menu was hosted before
        self.join()
        self.start_and_save("player.sav")
        self.leave()
        if self.players("player.sav") != [OLD, FRIEND]:
            raise Bad("FIXTURE: the campaign is saved for %s" % self.players("player.sav"))
        self.see_server_list()
        self.load_window("player.sav")
        self.press_host()
        self.join()
        self.shown(OLD)
        self.resume()
        self.leave()
        if self.saved_name() != SAVED:
            raise Bad("the saved name is %r now" % self.saved_name())

    def next(self):
        shutil.copyfile(os.path.join(HERE, "fixtures", OTHERS), self.path(OTHERS))
        for before in (None, OTHERS):
            if before:
                self.load_window(before)
                self.to_menu(self.host)
            self.new_window()
            self.press_host()
            self.join()
            self.shown(SAVED)
            self.leave()

    def never_typed(self):
        os.remove(self.path("player_name.json"))
        self.restart_host()
        self.new_window()
        self.press_host()
        self.join(SUGGESTED)
        self.shown(OLD, SUGGESTED)
        self.leave()


def main():
    table, wrong = Table(), []
    try:
        for gc in (table.host, table.client):
            table.start(gc)
        for name in ("new", "loaded", "old_name", "next", "never_typed"):
            t0, why = time.time(), ""
            try:
                getattr(table, name)()
            except Exception as e:  # noqa: BLE001 - one broken row does not hide the others
                why = "%s%s" % ("" if isinstance(e, Bad) else type(e).__name__ + ": ", str(e)[:600])
                wrong.append(name)
                for gc in (table.client, table.host):
                    try:
                        table.to_menu(gc)
                    except Exception as again:  # noqa: BLE001
                        print("     not back at the menu: %s" % str(again)[:200])
            print("%s %s (%.1f s)%s" % ("FAIL" if why else "PASS", name, time.time() - t0, why and ": " + why), flush=True)
    finally:
        shutdown_clients(table.host, table.client)
    print("RESULT: %s" % ("FAIL " + " ".join(wrong) if wrong else "PASS"), flush=True)
    return 2 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
