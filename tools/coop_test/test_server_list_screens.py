"""test_server_list_screens.py: the windows around the server list: ADD SERVER, FILTER, DIRECT CONNECT, HOST.

One game, New Battle > CO-OP, every button and key a real press. The room service is room_service_stub.py on 127.0.0.1.

  add_server_keys   a key other than OK adds nothing and leaves the ADD SERVER window open, Escape closes that window
                    only, and the OK key adds the server
  filter_keys       the same for the FILTER window: only OK writes the filters
  filter_shown      the FILTER window shows the saved filters, and OK without a change keeps them
  filter_hint       the server list says how many servers and rooms the filter hides, and nothing when none is hidden
  remove_picked     of two saved servers that differ only in the port, the removed one is the picked one
  port_*            a port that is not 1 to 65535 (too long, empty, 0, too high, no number) gives a message and the player
                    stays on the screen: ADD SERVER, a saved server, DIRECT CONNECT and HOST, over TCP and UDP
  address_*         an empty address, and the text that stands in the ADD SERVER window's field at first, give a message
                    and the player stays on the screen: ADD SERVER, and DIRECT CONNECT over TCP and UDP
  port_default      an empty saved port shows the default port in the HOST window

A game that ends during a row fails that row, and the next row starts a new one.

ONE run; exit 0 only all PASS, else 2."""

import json
import os
import sys
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from room_service_stub import RoomServiceStub
import session

LONG, KEY_A, KEY_ESCAPE = "6100861009", 97, 27
BAD_PORT, NO_ADDRESS = "This is not a valid port (1 to 65535)", "The address of the host is missing"
ANY = {"NetworkProtocol": "NETWORK: ANY", "Region": "ANY REGION", "Campaign": "Any game mode",
       "Password": "With or without password", "ModCompatibility": "All mods", "ManualServers": "ANY SERVER"}


class Rows:
    def __init__(self, stub):
        self.stub, self.dir, self.gc, self.fails = stub, make_user_dir("srvlist"), None, []

    # ------------------------------------------------------------------ the game
    def alive(self):
        return self.gc is not None and self.gc.proc.poll() is None

    def to_list(self):
        """The game with the server list on top."""
        if not self.alive():
            self.gc = GameClient("player", 48990, self.dir)
            self.gc.spawn()
            self.gc.connect()
            self.gc.sock.settimeout(8)  # a crashed game shows a message and stops answering
        gc = self.gc
        for _ in range(8):
            if self.top() == "ServerList":
                return gc
            if self.top() in ("MainMenuState", "GoToMainMenuState"):
                break
            gc.cmd({"cmd": "dismiss_popup"}) if self.top() == "Profile" else self.key(KEY_ESCAPE)
            time.sleep(0.4)
        if self.top() != "ServerList":
            gc.ok({"cmd": "disconnect_to_menu"})
            gc.wait_for("main menu", lambda: self.top() == "MainMenuState" or None)
            gc.ok({"cmd": "open_new_battle"})
            gc.ok({"cmd": "newbattle_coop"})
        gc.wait_for("server list", lambda: self.top() == "ServerList" or None)
        return gc

    def reopen_list(self):
        """Closes the server list and opens it again, so that it reads its files."""
        self.to_list()
        self.press("CANCEL")
        self.gc.wait_for("New Battle", lambda: self.top() == "NewBattleState" or None)
        self.gc.ok({"cmd": "newbattle_coop"})
        self.gc.wait_for("server list", lambda: self.top() == "ServerList" or None)
        assert session.wait_widget_ready(self.gc, "CANCEL") is not None, "the server list did not open"

    def top(self):
        return session.top_state(self.gc)

    def key(self, sym):
        self.gc.ok({"cmd": "inject_input", "kind": "key", "key": sym})
        time.sleep(0.4)  # what must not happen has no state to wait for

    def press(self, caption):
        r = session.click_widget_ready(self.gc, caption)
        assert r.get("ok") and r["readyS"] is not None, "no button %r on %s: %s" % (caption, self.top(), r)
        self.scale = r["winX"] / r["baseX"], r["winY"] / r["baseY"]

    def click(self, x, y, button="left"):
        """A real click on a point of the game's screen, which the window shows enlarged (press() noted how much)."""
        self.gc.ok({"cmd": "inject_input", "kind": "click", "button": button,
                    "x": round(x * self.scale[0]), "y": round(y * self.scale[1])})

    def widgets(self, field):
        return [w for w in self.gc.ok({"cmd": "list_widgets"})["widgets"] if field in w]

    def edit(self, nth, text):
        """Puts `text` into the nth visible text field of the top window."""
        self.gc.ok({"cmd": "set_edit_text", "idx": self.widgets("editText")[nth]["idx"], "text": text})

    def open_window(self, caption, state):
        self.to_list()
        self.press(caption)
        self.gc.wait_for(state, lambda: self.top() == state or None)
        assert session.wait_widget_ready(self.gc, "CANCEL") is not None, "%s did not open" % state

    def dialog(self):
        return (self.gc.cmd({"cmd": "coop_dialog_info"}).get("title") or "").replace("\n", " ")

    # ------------------------------------------------------------------ the files
    def path(self, name):
        return os.path.join(self.dir, name)

    def read(self, name):
        for folder in (self.dir, os.path.join(self.dir, "xcom1")):
            if os.path.exists(os.path.join(folder, name)):
                return self.load(os.path.join(folder, name))
        return None

    @staticmethod
    def load(path):
        """The file's content. The game empties a file before it writes it, so a look in between is repeated."""
        end = time.time() + 3
        while True:
            try:
                with open(path, encoding="utf-8") as f:
                    return json.load(f)
            except ValueError:
                if time.time() > end:
                    raise
            time.sleep(0.05)

    def write(self, name, data):
        """In the folder the game itself uses for this file."""
        with open(os.path.join(self.dir, "xcom1", name), "w", encoding="utf-8") as f:
            json.dump(data, f)

    def servers(self):
        return [(s["server"], s["port"]) for s in (self.read("servers.json") or {}).get("servers", [])]

    def save_servers(self, *entries):
        self.write("servers.json", {"servers": [
            {"server": n, "ipAddress": "127.0.0.1", "port": p, "region": r, "campaign": True, "isUDP": u}
            for n, p, r, u in entries]})

    # ------------------------------------------------------------------ the rows
    def run(self, name, fn, *args):
        t0 = time.time()
        try:
            found = fn(*args)
        except Exception as e:
            found = ["%s: %s" % (type(e).__name__, str(e)[:200])]
        if self.fatal():  # the game shows its crash message and answers no more
            found.append("the game crashed: " + self.fatal())
            self.gc.kill()
        print("%s %s (%.1f s)%s" % ("FAIL" if found else "PASS", name, time.time() - t0,
                                    ": " + "; ".join(found) if found else ""), flush=True)
        self.fails += ["%s: %s" % (name, f) for f in found]

    def fatal(self):
        with open(self.path("openxcom.log"), encoding="utf-8", errors="replace") as f:
            lines = [line.strip() for line in f if "fatal error" in line]
        return lines[-1][-90:] if lines else ""

    def click_row(self, row, button="left"):
        """A real click on a row of the server list."""
        box = [w for w in self.gc.ok({"cmd": "list_widgets"})["widgets"] if "TextList" in w["type"]][0]
        self.click(box["x"] + 30, box["y"] + 8 * row + 4, button)

    def click_saved(self, port, button="left"):
        """A click on the saved server with this port (None: the only one). The room of filter_hint comes in after the
        saved servers and moves them down, so the click waits for it."""
        rows = lambda: self.gc.ok({"cmd": "server_list_rows"})["rows"]
        self.wait_refreshed(lambda: any(not r["added"] for r in rows()), "the room")
        self.click_row([i for i, r in enumerate(rows()) if r["added"] and port in (None, r["port"])][0], button)

    def add_server_keys(self):
        found = []
        self.save_servers()
        self.open_window("ADD SERVER", "AddServerMenu")
        self.key(KEY_A)
        if self.top() != "AddServerMenu" or self.servers():
            found.append("the letter A: %s on top, saved %s" % (self.top(), self.servers()))
        self.open_window("ADD SERVER", "AddServerMenu") if self.top() != "AddServerMenu" else None
        before = self.servers()
        self.key(KEY_ESCAPE)
        if self.top() != "ServerList" or self.servers() != before:
            found.append("Escape: %s on top, saved %s" % (self.top(), self.servers()))
        self.save_servers()
        self.open_window("ADD SERVER", "AddServerMenu")
        self.edit(0, "127.0.0.1")
        self.edit(1, "61008")
        self.gc.ok({"cmd": "inject_input", "kind": "key"})  # the OK key
        self.gc.wait_for("the window to close", lambda: self.top() == "ServerList" or None, timeout=10)
        if self.servers() != [("Server", "61008")]:
            found.append("the OK key saved %s" % self.servers())
        return found

    def filter_keys(self):
        found = []
        saved = dict(ANY, Region="EUROPE")
        self.write("filters.json", saved)
        self.open_window("FILTER", "FilterMenu")
        self.key(KEY_A)
        if self.top() != "FilterMenu" or self.read("filters.json") != saved:
            found.append("the letter A: %s on top, region %s" % (self.top(), self.read("filters.json")["Region"]))
        self.open_window("FILTER", "FilterMenu") if self.top() != "FilterMenu" else None
        before = self.read("filters.json")
        self.key(KEY_ESCAPE)
        if self.top() != "ServerList" or self.read("filters.json") != before:
            found.append("Escape: %s on top, region %s" % (self.top(), self.read("filters.json")["Region"]))
        return found

    def filter_shown(self):
        # one filter of each kind, none of them the first row of its list
        saved = {"NetworkProtocol": "NETWORK: UDP ONLY", "Region": "EUROPE", "Campaign": "Campaign",
                 "Password": "Without password", "ModCompatibility": "Compatible mods only",
                 "ManualServers": "NOT MANUALLY ADDED"}
        self.write("filters.json", saved)
        self.open_window("FILTER", "FilterMenu")
        shown = [w["selected"] for w in self.widgets("selected")]
        self.press("OK")
        self.gc.wait_for("the window to close", lambda: self.top() == "ServerList" or None, timeout=10)
        kept = self.read("filters.json")
        # the drop-down lists in the order the window adds them
        want = [2, 5, 1, 1, 2, 2]
        return ([] if shown == want else ["the window shows rows %s, want %s" % (shown, want)]) \
            + ([] if kept == saved else ["OK without a change wrote %s" % kept])

    def list_line(self):
        return [w["text"] for w in self.widgets("text") if "click to join" in w["text"]][0]

    def filter_hint(self):
        found = []
        self.save_servers(("Near", "61008", "EUROPE", False), ("Far", "61008", "ARCTIC", False))
        self.open_room("Arctic room", "ARCTIC")
        self.write("filters.json", ANY)
        self.reopen_list()
        rows = lambda: sorted(r["name"] for r in self.gc.ok({"cmd": "server_list_rows"})["rows"])
        self.wait_refreshed(lambda: rows() == ["Arctic room", "Far", "Near"], "all three listed")
        if self.list_line() != "Left click to join.":
            found.append("no filter, but the list says %r" % self.list_line())
        self.write("filters.json", dict(ANY, Region="EUROPE"))
        self.reopen_list()
        try:
            self.wait_refreshed(lambda: "2 hidden" in self.list_line(), "the hint")
        except TimeoutError:
            found.append("the list says %r" % self.list_line())
        if rows() != ["Near"]:
            found.append("rows %s" % rows())
        self.write("filters.json", ANY)
        return found

    def wait_refreshed(self, ready, what):
        """Presses REFRESH until `ready()`: a list opened during a call shows that call's older answer."""
        for _ in range(10):
            end = time.time() + 1
            while time.time() < end:
                if ready():
                    return
                time.sleep(0.05)
            self.press("REFRESH")
        raise TimeoutError(what)

    def open_room(self, name, region):
        """Another player's public room on the stub, on this game's version."""
        version = self.gc.wait_for("a list call", lambda: self.stub.list_version, timeout=30)
        body = {"name": name, "hostName": "Other", "region": region, "campaign": True, "listed": True, "maxPlayers": 2,
                "version": version, "modHash": "none", "salt": "", "passwordProof": "", "hostKey": "A" * 43}
        req = urllib.request.Request(self.stub.url + "/v1/rooms/create", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=10).read()

    def remove_picked(self):
        self.save_servers(("Friend", "61008", "EUROPE", False), ("Friend", "61009", "EUROPE", False))
        self.reopen_list()
        self.click_saved(61009, "right")  # the entry that is second in the file
        self.gc.wait_for("the question", lambda: self.top() == "CoopState" or None, timeout=10)
        self.press("YES")
        self.gc.wait_for("server list", lambda: self.top() == "ServerList" or None, timeout=10)
        self.gc.wait_for("an entry removed", lambda: len(self.servers()) == 1 or None, timeout=10)
        return [] if self.servers() == [("Friend", "61008")] else ["picked port 61009, left in the file %s" % self.servers()]

    def refused(self, what, stays, message=BAD_PORT):
        """The message, and `stays` on top once it is closed."""
        end = time.time() + 6
        while time.time() < end and message not in self.dialog():
            time.sleep(0.1)
        if message not in self.dialog():
            found = ["%s: %s on top, message %r" % (what, self.top(), self.dialog())]
            self.gc.cmd({"cmd": "disconnect_to_menu"})
            return found
        self.press("OK")
        self.gc.wait_for("the message to close", lambda: self.top() != "CoopState" or None, timeout=10)
        if self.top() != stays:
            return ["%s: %s on top after the message" % (what, self.top())]
        coop = self.gc.ok({"cmd": "get_coop"})
        if coop.get("serverOwner") or coop.get("coopStatic"):
            return ["%s: a session was opened: %s" % (what, coop)]
        return []

    def port_add_server(self):
        found = []
        for port in ("PORT", LONG, "", "0", "65536"):
            self.save_servers()
            self.open_window("ADD SERVER", "AddServerMenu")
            self.edit(1, port)
            self.press("ADD")
            found += self.refused("port %r" % port, "AddServerMenu")
            if self.servers():
                found.append("port %r was saved" % port)
        return found

    def address_add_server(self):
        found = []
        for address in ("IP-ADDRESS", "", "  "):
            self.save_servers()
            self.open_window("ADD SERVER", "AddServerMenu")
            if address != "IP-ADDRESS":  # the window opens with that one
                self.edit(0, address)
            self.edit(1, "61008")
            self.press("ADD")
            found += self.refused("address %r" % address, "AddServerMenu", NO_ADDRESS)
            if self.servers():
                found.append("address %r was saved" % address)
        return found

    def address_direct(self, udp):
        self.open_window("DIRECT CONNECT", "DirectConnect")
        self.pick_network(udp)
        self.edit(0, "")
        self.edit(1, "61008")
        self.press("JOIN")
        return self.refused("no address", "DirectConnect", NO_ADDRESS)

    def port_saved(self, port, udp):
        self.save_servers(("Old", port, "EUROPE", udp))
        self.reopen_list()
        self.click_saved(None)
        return self.refused("a saved server with port %r" % port, "ServerList")

    def pick_network(self, udp):
        """The window's network drop-down list, opened and picked with the mouse."""
        box = self.widgets("selected")[0]
        for y in ([box["y"] + 9] + ([box["y"] + 32] if udp else [box["y"] + 22])):
            self.click(box["x"] + 40, y)
            time.sleep(0.3)
        got = self.widgets("selected")[0]["selected"]
        assert got == (1 if udp else 0), "the network list shows row %s" % got

    def port_direct(self, port, udp):
        self.open_window("DIRECT CONNECT", "DirectConnect")
        self.pick_network(udp)
        self.edit(1, port)
        self.press("JOIN")
        return self.refused("port %r" % port, "DirectConnect")

    def port_host(self, port, visibility):
        self.open_window("HOST", "HostMenu")
        self.gc.ok({"cmd": "host_menu_visibility", "label": visibility})
        self.edit(0, port)
        self.press("START HOST")
        return self.refused("port %r" % port, "HostMenu")

    def port_default(self):
        self.write("host_address.json", {"server": "Mine", "port": "", "password": ""})
        self.open_window("HOST", "HostMenu")
        shown = self.widgets("editText")[0]["editText"]
        return [] if shown == "61008" else ["the HOST window shows port %r" % shown]


class ListeningStub(RoomServiceStub):
    """Notes the version the game lists rooms for."""
    list_version = None

    def _rooms_list(self, version, modHash):
        self.list_version = version
        return super()._rooms_list(version, modHash)


def main():
    stub = ListeningStub()
    stub.start()
    rows = Rows(stub)
    os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(rows.dir, "rooms.json"))
    try:
        rows.run("add_server_keys", rows.add_server_keys)
        rows.run("filter_keys", rows.filter_keys)
        rows.run("filter_shown", rows.filter_shown)
        rows.run("filter_hint", rows.filter_hint)
        rows.run("remove_picked", rows.remove_picked)
        rows.run("port_default", rows.port_default)
        rows.run("port_add_server", rows.port_add_server)
        for port, udp in ((LONG, False), ("PORT", True)):
            rows.run("port_saved_%s" % ("udp" if udp else "tcp"), rows.port_saved, port, udp)
        for name, port, udp in (("tcp_long", LONG, False), ("tcp_empty", "", False), ("udp_high", "70000", True)):
            rows.run("port_direct_" + name, rows.port_direct, port, udp)
        for name, port, kind in (("tcp_long", LONG, "PRIVATE (TCP)"), ("tcp_empty", "", "PRIVATE (TCP)"),
                                 ("udp_empty", "", "PRIVATE (UDP)"), ("public_high", "70000", "PUBLIC (UDP)")):
            rows.run("port_host_" + name, rows.port_host, port, "VISIBILITY: " + kind)
        rows.run("address_add_server", rows.address_add_server)
        for udp in (False, True):
            rows.run("address_direct_%s" % ("udp" if udp else "tcp"), rows.address_direct, udp)
    finally:
        os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
        if rows.alive():
            rows.gc.shutdown()
        stub.stop()
    print("RESULT: %s" % ("PASS" if not rows.fails else "FAIL (%d)" % len(rows.fails)))
    return 2 if rows.fails else 0


if __name__ == "__main__":
    sys.exit(main())
