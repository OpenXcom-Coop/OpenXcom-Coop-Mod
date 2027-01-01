"""PvP campaign world rules.

PvP campaigns are stored with campaign type Separate. Both game modes play on
the host's one world, the client holding a replica of it:

  gm3 (host = aliens, client = X-COM):
    - the X-COM client is a replica of the host's world;
    - the starting soldiers are owned by the X-COM player (the client's seat)
      on both machines, not the unowned PvP id;
    - the client's starting craft crew is not trimmed to a per-player quota;
    - no single-world profile/wallet is applied to the PvP world;
    - research the X-COM player starts at its base runs in the host's world
      and makes progress: the start is a command to the host, read once the
      host has applied it.
  gm2 (host = X-COM, client = aliens):
    - the alien client's copy of the X-COM base is the real base with X-COM's
      facilities, its finished radar among them, so the alien side's radar
      circle for that base is X-COM's (drawn once the base is shown to it).
  both, for the X-COM player (class XcomCraft, cells "gm2 <cell>" / "gm3 <cell>"): the whole Skyranger is
  X-COM's, 14 places and not one half per player as in a co-op Separate campaign. Every order goes through the
  X-COM machine's own screens and every result is read on both machines.
    - crew: one of the 8 starting soldiers gets off and back on;
    - base-info: the soldier count on the base information screen includes the hires still on their way;
    - soldier-owners: hired soldiers and the soldiers of an event belong to the X-COM player, whose crew
      screen lists them;
    - tank: a tank (4 places) goes on the craft with 10 soldiers aboard;
    - full: 14 soldiers get on, the 15th is refused;
    - rejoin, rehost, reload: one soldier gets off the craft and back on after the client process was replaced,
      after the host pressed DISCONNECT in the running campaign and hosted it again, and after both machines
      loaded the host's save.
  The campaign hosted again was never loaded from a save. It stays PvP (same cell prefix):
    - rehost-button: the button of the host's new lobby reads RESUME CAMPAIGN, also when the host's network thread starts
      after that lobby opened (held here until it has). It read RESUME GAME then: that closed the lobby and left the
      joining player in its own;
    - rehost-lobby: both players' lobbies show each player's team before RESUME, the joining player's from the
      first moment;
    - rehost-leave: once the joining player leaves that lobby, no game mode is left on its machine; it joins again;
    - rehost-mode: the session and the campaign play the same PvP mode, each player on its own side;
    - rehost-save: the host's next save holds the mode;
    - rehost-battle: in the next battle the X-COM player's seat commands the 14 soldiers and the alien player's
      seat the aliens, none of them run by the AI, on both machines;
    - rehost-turns: after X-COM's END TURN the alien turn waits for the alien player, whose END TURN starts turn 2.
  co-op, for comparison (cells "co-op <cell>"): a Separate campaign that goes the same way stays co-op, with both
  players on X-COM: rehost-button, rehost-lobby, rehost-leave, rehost-mode and rehost-save.

Run:  py -3 tools/coop_test/test_pvp_campaign_world_rules.py
Exit 0 = pass, 2 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import battle_end_helpers as BES
import geo
import pvp_fixture as PVP
import session
from repro_atom_side_begin import drive_side_change
from session import battle_state
from test_campaign_resume_roles import save_keys
from test_pvp_host_aliens_battle_saves import both_to_globe

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

PORT_GM3 = "52190"
PORT_GM2 = "52191"
# {game mode: (key of the campaign hosted again, key of the loaded campaign)}
PORTS_AGAIN = {3: ("53441", "53442"), 2: ("53443", "53444")}
PORT_COOP, PORT_COOP_AGAIN = "53451", "53452"
EVENT_MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_GeoEvent_Test")
BASE, SKYRANGER = "XcomBase", "STR_SKYRANGER"
PLACES, TANK_PLACES = 14, 4             # a Skyranger's places, and a tank's
TANK, SHELLS, SHELL_COUNT = "STR_TANK_CANNON", "STR_HWP_CANNON_SHELLS", 30  # one tank and its full load
EVENT, EVENT_SOLDIERS = "STR_GEOEV_EV_TRANSFER", 2
HIRES = 5                               # 8 + 5 + 2 = one soldier more than the craft holds
NO_SPACE = "STR_NOT_ENOUGH_CRAFT_SPACE"
RESUME = "RESUME CAMPAIGN"
REFUSED, WAIT_PLAYERS, HOST_LEFT = 556, 62, 21   # dialogs: an order the host refused, the host's wait, the client's loss
APPLY_S, GLOBE_S = 5, 60
SITE_POINT = (0.35, 0.10)               # the landing's site, from the X-COM base (longitude, latitude)
SEED = 1
LOBBY_S, LANDING_S, BATTLE_S, TURN_S, HOLD_S = 5, 60, 60, 30, 3
RADARS = ("STR_SMALL_RADAR_SYSTEM", "STR_LARGE_RADAR_SYSTEM", "STR_HYPERWAVE_DECODER")  # stock radar facilities


def _fail(fails, msg):
    print(f"  FAIL {msg}")
    fails.append(msg)


def _base(gc, name):
    for base in gc.ok({"cmd": "geo_state"})["bases"]:
        if base["name"] == name:
            return base
    return None


def _soldiers(gc, base_name):
    for base in gc.ok({"cmd": "get_soldiers"})["bases"]:
        if base["name"] == base_name:
            return base["soldiers"]
    return []


def join_and_resume(host, client, port, before_resume=None):
    """The client joins the running or hosted campaign; the host resumes it. before_resume is called once, when the
    host's RESUME can be pressed."""
    session.keep_waiting(host)
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": "ClientPlayer"})
    todo = [before_resume] if before_resume else []
    pressed = []    # the caption of the host's button at each press

    def held():
        close_joined(host, client)
        if session.has_state(host, "LobbyMenu") and host.ok({"cmd": "lobby_state"}).get("startEligible"):
            if todo:
                todo.pop()()
            pressed.append(host.ok({"cmd": "lobby_state"}).get("buttonText"))
            host.cmd({"cmd": "lobby_action"})   # RESUME
        return (session.has_state(client, "CoopState") and not session.has_state(host, "Profile")
                and host.ok({"cmd": "get_coop"}).get("resumeAck")) or None
    PVP.wait_joined(host, client, "the client loaded the world and waits for the host", held, pressed)
    session.press_back_when_shown(host, "host RESUME", codes=(60, WAIT_PLAYERS))


def close_joined(host, client):
    """The "player joined" popup on both machines, closed as a player would."""
    for gc in (host, client):
        if session.has_state(gc, "Profile"):
            gc.cmd({"cmd": "profile_ok", "top": True})


def host_again(host, client, port, want_teams, cell):
    """The host disconnects in the running campaign through the pause menu and hosts it again (cell rehost-button). The
    client joins, leaves the lobby, joins again, and the host resumes.
    Returns {"first": the teams in the client's lobby when it first shows them, on each join; "resume": the teams in the
    host's and in the client's lobby before RESUME, read once both are want_teams or after LOBBY_S (a lobby redraws its
    rows once a second); "left": the client's session mode after it left}."""
    on_top = lambda gc, name: gc.wait_for(name, lambda: name in session.states(gc)[-1] or None, timeout=30, interval=0.1)
    for button, screen in (("options", "PauseState"), ("CO-OP", "LobbyMenu"), ("DISCONNECT", "HostMenu")):
        session.click_widget_ready(host, button)
        on_top(host, screen)
    session.press_back_when_shown(client, "client: the host left", codes=(HOST_LEFT,))
    on_top(client, "MainMenuState")
    host.ok({"cmd": "hold_host_thread", "on": True})
    host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": port, "player": "HostPlayer"})
    on_top(host, "LobbyMenu")
    host.ok({"cmd": "hold_host_thread", "on": False})
    button = host.ok({"cmd": "lobby_state"})["buttonText"]
    cell("rehost-button", button == RESUME, f"the button of the host's new lobby reads {button!r}, want {RESUME!r}")
    if button != RESUME:
        raise RuntimeError(f"the host cannot resume from a lobby whose button reads {button!r}")
    seen = {}
    client.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": port, "player": "ClientPlayer"})
    seen["first"] = [PVP.first_teams(client)]
    session.click_widget_ready(client, "DISCONNECT")
    on_top(client, "MainMenuState")
    seen["left"] = client.ok({"cmd": "coop_sides"})["sessionGamemode"]
    host.wait_for("the host's lobby without the client", lambda: close_joined(host, client) or (
        PVP.lobby_teams(host)[1] is None) or None, timeout=30, interval=0.1)

    def read_teams():
        if len(seen["first"]) == 1:
            seen["first"].append(PVP.first_teams(client))
        seen["resume"] = [PVP.lobby_teams(gc) for gc in (host, client)]
        close_joined(host, client)
        return seen["resume"] == [want_teams, want_teams]
    join_and_resume(host, client, port, lambda: BES.wait_until(read_teams, LOBBY_S, 0.1))
    return seen


def lobby_cells(cell, seen, want):
    """rehost-lobby and rehost-leave from what host_again returned."""
    cell("rehost-lobby", seen["first"] == [want, want] and seen["resume"] == [want, want],
         f"teams [host, client]: the client's lobby shows first {seen['first'][0]}, after it joined again "
         f"{seen['first'][-1]}; before RESUME the host's lobby {seen['resume'][0]}, the client's {seen['resume'][1]}; "
         f"want {want}")
    cell("rehost-leave", seen["left"] == 0, f"the client's session mode after it left the lobby: {seen['left']}, want 0")


def mode_and_sides(host, client):
    """[session's mode, campaign's mode, plays the aliens] on the host and on the client."""
    return [[s["sessionGamemode"], s["worldGamemode"], s["playsAliens"]]
            for s in (gc.ok({"cmd": "coop_sides"}) for gc in (host, client))]


def saved_mode(host, name):
    """The host saves on the globe; the game mode its file holds."""
    host.ok({"cmd": "save_game", "file": name})
    path = os.path.join(host.user_dir, "xcom1", name)
    host.wait_for(name, lambda: os.path.exists(path) and os.path.getsize(path) > 0 or None, timeout=10, interval=0.1)
    return [v for k, v in sorted(save_keys(path).items()) if k.startswith("coop_gamemode@")]


class XcomCraft:
    """The X-COM player's Skyranger, crew and base in one layout."""
    CELLS = ("crew", "base-info", "soldier-owners", "tank", "full", "rejoin", "rehost-button", "rehost-lobby",
             "rehost-leave", "rehost-mode", "rehost", "rehost-save", "rehost-battle", "rehost-turns", "reload")
    SAVE = "whole_craft.sav"

    def __init__(self, fails, gm, host, client, port):
        self.fails, self.gm, self.host, self.client, self.port = fails, gm, host, client, port
        self.seat = 0 if gm == 2 else 1
        self.done = set()

    @property
    def xcom(self):
        return self.host if self.gm == 2 else self.client

    def both(self):
        return self.host, self.client

    def cell(self, name, ok, detail):
        self.done.add(name)
        print(f"{'PASS' if ok else '  FAIL'} gm{self.gm} {name}: {detail}", flush=True)
        if not ok:
            self.fails.append(f"gm{self.gm} {name}: {detail}")

    # ---- reads -------------------------------------------------------------------------
    def aboard(self, gc):
        return sorted(s["id"] for s in _soldiers(gc, BASE) if s.get("craft") == SKYRANGER)

    def refusals(self):
        r = self.xcom.ok({"cmd": "shared_stats"})
        return r["failCount"], r["lastFail"]

    def places(self):
        """What the X-COM player's screens show of the craft: [crew screen used, free], [equipment screen crew, used,
        free], [craft list crew]."""
        x, out = self.xcom, []
        x.ok({"cmd": "open_screen", "screen": "craft_soldiers", "base": BASE, "craft_id": self.craft})
        st = x.ok({"cmd": "screen_state"})
        out.append([st["usedNum"], st["availableNum"]])
        self.listed = st["displayed"]
        x.ok({"cmd": "pop_state"})
        x.ok({"cmd": "open_craft_equipment", "base": BASE, "craft_id": self.craft})
        st = x.ok({"cmd": "craft_equipment_state"})
        out.append([st["crew"], st["used"], st["available"]])
        x.ok({"cmd": "craft_equipment_ok"})
        x.ok({"cmd": "open_screen", "screen": "crafts", "base": BASE})
        out.append([x.ok({"cmd": "crafts_state", "craft_id": self.craft})["crew"]])
        x.ok({"cmd": "pop_state"})
        return out

    @staticmethod
    def shown(soldiers, tanks=0):
        used = soldiers + tanks * TANK_PLACES
        return [[used, PLACES - used], [soldiers, used, PLACES - used], [soldiers]]

    def tanks(self):
        """How many tanks the craft carries on each machine."""
        return [next(c for c in gc.ok({"cmd": "base_report", "base": BASE})["crafts"]
                     if c["type"] == SKYRANGER)["vehicles"].get(TANK, 0) for gc in self.both()]

    # ---- the X-COM player's orders -----------------------------------------------------
    def assign(self, soldier, on):
        """One soldier on or off the craft. Returns "" when both machines show it, else what happened."""
        n = self.refusals()[0]
        sent = self.xcom.cmd({"cmd": "craft_assign", "base": BASE, "craft_id": self.craft, "craft_type": SKYRANGER,
                              "soldier_id": soldier, "on": on})
        if not sent.get("ok"):
            return sent.get("error")
        done = lambda: all((soldier in self.aboard(gc)) == on for gc in self.both())
        BES.wait_until(lambda: done() or self.refusals()[0] != n, APPLY_S, 0.05)
        count, reason = self.refusals()
        if count != n:      # the refusal's message box, closed as a player would
            session.press_back_when_shown(self.xcom, "refused order", codes=(REFUSED,), timeout=10)
            return reason
        return "" if done() else f"not on both machines after {APPLY_S} s: {[self.aboard(gc) for gc in self.both()]}"

    def off_and_on(self, name, count):
        """A soldier of the crew of @a count gets off and back on."""
        crew = self.aboard(self.xcom)
        off = self.assign(crew[0], False)
        free = self.places()
        on = self.assign(crew[0], True)
        now, places = [self.aboard(gc) for gc in self.both()], self.places()
        self.cell(name, len(crew) == count and not off and not on and now == [crew, crew]
                  and free == self.shown(count - 1) and places == self.shown(count),
                  f"{len(crew)} of {count} aboard, soldier {crew[0]} off: {off or 'done'}, screens {free}; back on: {on or 'done'}, "
                  f"aboard (host, client) {[len(c) for c in now]}, screens {places}")

    def globe(self, what):
        ok, _s, _closed = both_to_globe(self.host, self.client, GLOBE_S)
        if not ok:
            raise RuntimeError(f"gm{self.gm} {what}: not both on the globe within {GLOBE_S} s "
                               f"(host {session.states(self.host)}, client {session.states(self.client)})")
        modes = [gc.ok({"cmd": "coop_sides"})["gamemode"] for gc in self.both()]
        if modes != [self.gm, self.gm]:
            raise RuntimeError(f"gm{self.gm} {what}: the campaign's game mode is {modes} (host, client)")

    # ---- the cells, in the order they run -------------------------------------------------
    def soldiers(self):
        """Hires and an event's soldiers: counted while on their way, the X-COM player's once there."""
        x, start = self.xcom, {s["id"] for s in _soldiers(self.host, BASE)}
        x.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": HIRES, "kind": "soldier", "base": BASE})
        coming = lambda gc: gc.ok({"cmd": "incoming_transfers", "base": BASE})["soldiers"]
        for gc in self.both():
            gc.wait_for("the hires are on their way", lambda gc=gc: coming(gc) == HIRES or None, timeout=30, interval=0.1)
        x.ok({"cmd": "open_screen", "screen": "basescape", "base": BASE})
        session.click_widget_ready(x, "BASE INFORMATION")
        x.wait_for("base information", lambda: "BaseInfoState" in session.states(x)[-1] or None, timeout=10, interval=0.1)
        texts = [w["text"] for w in x.ok({"cmd": "list_widgets"})["widgets"] if w.get("text")]
        count = texts[texts.index("Soldiers") + 1]
        self.cell("base-info", count.split(":")[-1] == str(len(start) + HIRES),
                  f"soldiers {count!r} with {len(start)} at the base and {HIRES} on their way")
        self.globe("base information closed")

        self.host.ok({"cmd": "spawn_event", "name": EVENT})     # comes up one hour from now
        geo.skip_ingame_time(self.host, self.client, 100, speed_idx=2)
        geo.settle(self.host, self.client)
        self.host.ok({"cmd": "force_transfer_arrivals", "base": BASE})
        new = lambda gc: {s["id"]: s["owner"] for s in _soldiers(gc, BASE) if s["id"] not in start}
        for gc in self.both():
            gc.wait_for("the new soldiers are at the base", lambda gc=gc: len(new(gc)) == HIRES + EVENT_SOLDIERS or None,
                        timeout=30, interval=0.1)
        self.globe("arrivals closed")
        geo.slow_clock(self.host, self.client)
        self.places()
        want = {i: self.seat for i in new(self.host)}
        missing = sorted((start | set(want)) - set(self.listed))
        self.cell("soldier-owners", new(self.host) == want and new(self.client) == want and not missing,
                  f"owners of {HIRES} hires and {EVENT_SOLDIERS} event soldiers: host {new(self.host)}, client "
                  f"{new(self.client)} (X-COM's seat {self.seat}); not in the crew screen's list: {missing}")

    def tank(self):
        waiting = sorted({s["id"] for s in _soldiers(self.host, BASE)} - set(self.aboard(self.host)))
        said = [self.assign(i, True) for i in waiting[:PLACES - TANK_PLACES - len(self.aboard(self.host))]]
        for gc in (self.client, self.host):
            for item, n in ((TANK, 1), (SHELLS, SHELL_COUNT)):
                gc.ok({"cmd": "give_items", "item": item, "count": n, "base": BASE})
        move = lambda n: self.xcom.ok({"cmd": "craft_equip", "item": TANK, "count": n, "base": BASE, "craft_id": self.craft})
        move(1)
        BES.wait_until(lambda: self.tanks() == [1, 1], APPLY_S, 0.05)
        crew, tanks, places = [len(self.aboard(gc)) for gc in self.both()], self.tanks(), self.places()
        want = PLACES - TANK_PLACES
        self.cell("tank", crew == [want, want] and tanks == [1, 1] and places == self.shown(want, 1),
                  f"soldiers aboard (host, client) {crew} (orders {[r or 'done' for r in said]}), tanks {tanks}, screens {places}")
        if tanks != [0, 0]:
            move(-1)
            self.host.wait_for("the tank is off the craft", lambda: self.tanks() == [0, 0] or None, timeout=10, interval=0.1)

    def full(self):
        waiting = sorted({s["id"] for s in _soldiers(self.host, BASE)} - set(self.aboard(self.host)))
        said = [self.assign(i, True) for i in waiting]
        crew, places = [self.aboard(gc) for gc in self.both()], self.places()
        self.cell("full", said == [""] * (len(waiting) - 1) + [NO_SPACE] and [len(c) for c in crew] == [PLACES, PLACES]
                  and crew[0] == crew[1] and places == self.shown(PLACES),
                  f"orders {[r or 'done' for r in said]}, aboard (host, client) {[len(c) for c in crew]}, screens {places}")

    def rejoin(self):
        self.client.kill()
        self.host.wait_for("the host's wait dialog after the client died", lambda: (
            self.host.ok({"cmd": "coop_dialog_info"}).get("code") == WAIT_PLAYERS) or None, timeout=60, interval=0.2)
        self.client = GameClient("client", None, make_user_dir(f"pvp_rules{self.gm}_rejoin", mods=(EVENT_MOD,)))
        self.client.spawn(); self.client.connect()
        join_and_resume(self.host, self.client, self.port)
        self.globe("rejoin")

    def rehost(self):
        """The host disconnects in the running campaign, which it never loaded from a save, and hosts it again."""
        want = ["XCOM", "Alien"] if self.gm == 2 else ["Alien", "XCOM"]
        seen = host_again(self.host, self.client, PORTS_AGAIN[self.gm][0], want, self.cell)
        self.globe("rehost")
        lobby_cells(self.cell, seen, want)
        modes = mode_and_sides(self.host, self.client)
        self.cell("rehost-mode", modes == [[self.gm, self.gm, self.gm == 3], [self.gm, self.gm, self.gm == 2]],
                  f"[session's mode, campaign's mode, plays the aliens] host {modes[0]}, client {modes[1]}, want mode {self.gm}")

    def save(self):
        mode = saved_mode(self.host, self.SAVE)
        self.cell("rehost-save", mode == [self.gm], f"the host's save holds the game mode {mode}, want [{self.gm}]")

    @staticmethod
    def commanders(gc):
        """Who commands the battle's units on one machine: {"soldiers" / "aliens": {seat, and AI if it plays them: units}}."""
        out = {}
        for u in battle_state(gc).get("units") or []:
            side = out.setdefault({0: "soldiers", 1: "aliens"}.get(u["faction"], "others"), {})
            who = f"seat {u['coop']}" + (" AI" if u["hasAI"] else "")
            side[who] = side.get(who, 0) + 1
        return out

    def turn(self):
        """[turn, side] on the host and on the client; side 0 is X-COM's, 1 the aliens'."""
        return [[battle_state(gc).get("turn"), battle_state(gc).get("side")] for gc in self.both()]

    def land(self):
        """The X-COM player's craft lands with its whole crew at a site; both machines on turn 1."""
        host, client, x, base = self.host, self.client, self.xcom, _base(self.host, BASE)
        lon, lat = base["lon"] + SITE_POINT[0], base["lat"] + SITE_POINT[1]
        site = host.ok(dict(PVP.LANDING_SITE, cmd="spawn_mission_site", lon=lon, lat=lat))["site_id"]
        client.wait_for("the client's copy of the site", lambda: any(
            m["id"] == site for m in client.ok({"cmd": "geo_state"}).get("missionSites") or []) or None, timeout=10, interval=0.1)
        host.ok({"cmd": "craft_force", "craft_id": self.craft, "craft_type": SKYRANGER, "status": "STR_OUT",
                 "lon": lon - 0.01, "lat": lat, "dest": f"site:{site}", "fuel": 999999, "lowFuel": False})

        def prompt():
            if session.has_state(x, "ConfirmLandingState"):
                return True
            for gc in self.both():
                geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
                gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        x.wait_for("landing prompt", prompt, timeout=LANDING_S, interval=0.1)
        geo.slow_clock(host, client)
        host.ok({"cmd": "set_seed", "seed": SEED})
        x.ok({"cmd": "confirm_landing"})
        for gc in self.both():
            gc.wait_for("in the battle", lambda gc=gc: battle_state(gc).get("inBattle") or None, timeout=BATTLE_S, interval=0.1)
        session.briefings_to_battlescape(host, client)

    def battle(self):
        """The first battle of the campaign hosted again. It is left by the reload that follows."""
        try:
            self.land()
        except Exception as e:  # noqa: BLE001
            self.cell("rehost-battle", False, f"no battle on both machines: {str(e)[:300]}; screens "
                                              f"{[session.states_stripped(gc) for gc in self.both()]}")
            return
        alien = 1 - self.seat
        got, modes = [self.commanders(gc) for gc in self.both()], [battle_state(gc).get("coopGamemode") for gc in self.both()]
        aliens = sum((got[0].get("aliens") or {}).values())
        want = {"soldiers": {f"seat {self.seat}": PLACES}, "aliens": {f"seat {alien}": aliens}}
        self.cell("rehost-battle", aliens > 0 and got == [want, want] and modes == [self.gm, self.gm],
                  f"units on the host {got[0]}, on the client {got[1]}, X-COM is seat {self.seat}, the battle's mode "
                  f"(host, client) {modes}")

        players = (self.xcom, self.host if self.gm == 3 else self.client)
        seen, error = [self.turn()], ""
        try:
            players[0].cmd({"cmd": "battle_action", "action": "end_turn_button"})
            drive_side_change(self.host, self.client, 1, timeout=TURN_S)
            seen.append(self.turn())
            time.sleep(HOLD_S)
            seen.append(self.turn())
            players[1].cmd({"cmd": "battle_action", "action": "end_turn_button"})
            drive_side_change(self.host, self.client, 0, want_turn_min=2, timeout=TURN_S)
        except Exception as e:  # noqa: BLE001
            error = f"; {type(e).__name__}: {str(e)[:120]}, screens {[session.states_stripped(gc) for gc in self.both()]}"
        seen.append(self.turn())
        self.cell("rehost-turns", seen == [[want, want] for want in ([1, 0], [1, 1], [1, 1], [2, 0])],
                  f"[turn, side] on (host, client): at the start {seen[0]}, after X-COM's END TURN and {HOLD_S} s later "
                  f"{seen[1:-1]}, after the aliens' {seen[-1]}{error}")

    def reload(self):
        for gc in (self.client, self.host):
            gc.ok({"cmd": "disconnect_to_menu"})
            gc.wait_for("main menu", lambda gc=gc: "MainMenuState" in session.states(gc)[-1] or None, timeout=60, interval=0.2)
        session.resume_campaign(self.host, self.client, self.SAVE, port=PORTS_AGAIN[self.gm][1])
        self.globe("reload")

    def run(self):
        """Every cell; one that is not reached fails."""
        t0 = time.time()
        try:
            geo.slow_clock(self.host, self.client)
            self.craft = next(c["id"] for c in _base(self.xcom, BASE)["crafts"] if c["type"] == SKYRANGER)
            self.off_and_on("crew", 8)
            self.soldiers()
            self.tank()
            self.full()
            for step in ("rejoin", "rehost", "reload"):
                getattr(self, step)()
                self.off_and_on(step, PLACES)
                if step == "rehost":
                    self.save()
                    self.battle()
        finally:
            for name in self.CELLS:
                if name not in self.done:
                    self.cell(name, False, "not reached")
            print(f"    gm{self.gm} craft checks: {time.time() - t0:.1f} s", flush=True)


def check_gm3_client_world(fails):
    print("\n--- gm3: host = aliens, client = X-COM ---")
    host = GameClient("host", 52890, make_user_dir("pvp_rules3_host", mods=(EVENT_MOD,)))
    client = GameClient("client", 52891, make_user_dir("pvp_rules3_client", mods=(EVENT_MOD,)))
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        gm = PVP.start_pvp_campaign(host, client, PORT_GM3, alien_player="host")
        if gm != 3:
            _fail(fails, f"expected gamemode 3, got {gm}")
            return

        coop = client.ok({"cmd": "get_coop"})
        print(f"    client get_coop: serverOwner={coop.get('serverOwner')} "
              f"gamemode={coop.get('gamemode')} "
              f"campaignReplica={coop.get('campaignReplica')} "
              f"separateWorld={coop.get('separateWorld')} "
              f"localSeat={coop.get('localSeat')}")
        if coop.get("campaignReplica") is not True:
            _fail(fails, f"gm3 client is not a replica of the host's world: "
                         f"campaignReplica {coop.get('campaignReplica')!r}")
        else:
            print("PASS gm3 replica: the X-COM client is a replica of the host's world")
        xcom_seat = coop.get("localSeat")

        # ---- starting crew is the template crew, not a per-player quota ----
        roster = _soldiers(client, "XcomBase")
        on_craft = [s for s in roster if s.get("craft")]
        off_craft = [s for s in roster if not s.get("craft")]
        print(f"    client XcomBase soldiers={len(roster)} on craft={len(on_craft)} "
              f"owners={sorted({s['owner'] for s in roster})} "
              f"coop={sorted({s['coop'] for s in roster})}")
        if not on_craft:
            _fail(fails, "no starting soldier is on a craft; crew check is vacuous")
        elif off_craft:
            _fail(fails, f"gm3 client starting crew was trimmed: {len(off_craft)} "
                         f"of {len(roster)} soldiers lost their craft seat")
        else:
            print("PASS gm3 crew: every starting soldier keeps its craft seat")
        host_roster = _soldiers(host, "XcomBase")
        owners = {label: sorted({s["owner"] for s in r}) for label, r in (("host", host_roster), ("client", roster))}
        print(f"    soldier owners {owners} (the X-COM player's seat {xcom_seat})")
        if not isinstance(xcom_seat, int) or xcom_seat == 999 or not host_roster \
                or any(o != [xcom_seat] for o in owners.values()):
            _fail(fails, f"gm3 starting soldiers are not owned by the X-COM player (seat {xcom_seat!r}): "
                         f"owners {owners}, host soldiers {len(host_roster)}")
        else:
            print(f"PASS gm3 soldiers: the starting soldiers are owned by the X-COM player (seat {xcom_seat}) "
                  f"on both machines ({len(host_roster)} on the host, {len(roster)} on the client)")

        # ---- no single-world player wallet in PvP ---------------------------
        for gc, label in ((host, "host"), (client, "client")):
            report = gc.ok({"cmd": "month_report"})
            print(f"    {label} month_report playerFunds={report.get('playerFunds')} "
                  f"funds={report.get('funds')}")
            if report.get("playerFunds"):
                _fail(fails, f"gm3 {label} has Separate player wallets in PvP: "
                             f"{report.get('playerFunds')}")

        # ---- X-COM research runs in the host's world -----------------------
        topics = [t for t in client.ok({"cmd": "available_research", "base": "XcomBase"})["topics"]
                  if "GEOEV" not in t]      # the event mod's own topics
        if not topics:
            _fail(fails, "gm3 client has no available research topic")
            return
        topic = topics[0]
        r = client.cmd({"cmd": "research_start", "topic": topic,
                        "scientists": 10, "base": "XcomBase"})
        print(f"    client research_start {topic}: {r}")

        # The start is a command to the host: read once the host's world runs the
        # project and the client's replica shows it.
        def _research(gc):
            return {p["name"]: p["spent"] for p in (_base(gc, "XcomBase") or {}).get("research", [])}
        try:
            host.wait_for(f"host applies research {topic}",
                          lambda: topic in _research(host) or None, timeout=10, interval=0.1)
            client.wait_for(f"client replica shows research {topic}",
                            lambda: topic in _research(client) or None, timeout=10, interval=0.1)
        except Exception as e:
            _fail(fails, f"research {topic} did not start in the host's world and on the gm3 client: "
                         f"host {_research(host)}, client {_research(client)} ({e})")
            return
        before = _research(client)
        geo.skip_ingame_time(host, client, minutes=60 * 24 * 3,
                             speed_idx=5, real_timeout=120)
        geo.slow_clock(host, client)
        after = _research(client)
        # A project's cost is rolled at 50-150 % of the rule's (STR_LASER_WEAPONS:
        # 50), so 10 scientists can finish it inside the 3 days. A finished project
        # leaves the list; its discovery is progress too.
        done = client.ok({"cmd": "is_researched", "topic": topic})["researched"]
        host_done = host.ok({"cmd": "is_researched", "topic": topic})["researched"]
        print(f"    client research spent: {before.get(topic)} -> {after.get(topic)} "
              f"(completed={done}; host {_research(host).get(topic)}, completed={host_done})")
        if not done and after.get(topic, 0) <= before.get(topic, 0):
            _fail(fails, "gm3 X-COM research made no progress over 3 in-game days "
                         f"({before} -> {after})")
        else:
            print("PASS gm3 research: X-COM research progressed in the host's world, shown on the client")

        # The alien host holds the X-COM client's real base in its one world, so no mirror radar is left to read.
        # The alien player owns no base in the one world, so the X-COM client's base list holds no alien copy to hide.
        craft = XcomCraft(fails, 3, host, client, PORT_GM3)
        try:
            craft.run()
        finally:
            client = craft.client
    except Exception as e:
        print(f"[ERROR] gm3: {e!r}")
        _fail(fails, repr(e))
    finally:
        host.shutdown()
        client.shutdown()


def check_gm2_alien_radar(fails):
    print("\n--- gm2: host = X-COM, client = aliens ---")
    host = GameClient("host", 52892, make_user_dir("pvp_rules2_host", mods=(EVENT_MOD,)))
    client = GameClient("client", 52893, make_user_dir("pvp_rules2_client", mods=(EVENT_MOD,)))
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        gm = PVP.start_pvp_campaign(host, client, PORT_GM2, alien_player="client")
        if gm != 2:
            _fail(fails, f"expected gamemode 2, got {gm}")
            return

        def facilities(base):
            return sorted((f["type"], f["x"], f["y"], f["buildTime"]) for f in (base or {}).get("facilities", []))
        real = _base(host, "XcomBase")
        radars = [f for f in facilities(real) if f[0] in RADARS and f[3] == 0]
        if not radars:
            _fail(fails, f"gm2 premise: the host's XcomBase has no finished radar ({facilities(real)})")
            return
        copy = client.wait_for(
            "X-COM base on the alien client",
            lambda: _base(client, "XcomBase"), timeout=60, interval=0.5)
        # The base arrives whole with the host's world.
        deadline = time.time() + 30
        while time.time() < deadline and facilities(copy) != facilities(real):
            time.sleep(1.0)
            copy = _base(client, "XcomBase")
        print(f"    client copy: coopBase={copy.get('coopBase')} "
              f"coopIcon={copy.get('coopIcon')} coopBaseId={copy.get('coopBaseId')} "
              f"facilities={facilities(copy)}; host coopBaseId={real.get('coopBaseId')} radars={radars}")
        if copy.get("coopIcon") or copy.get("coopBaseId") != real.get("coopBaseId")                 or facilities(copy) != facilities(real):
            _fail(fails, "gm2 alien client's copy of the X-COM base is not the real base with X-COM's radar: "
                         f"coopIcon {copy.get('coopIcon')} coopBaseId {copy.get('coopBaseId')} (host "
                         f"{real.get('coopBaseId')}) facilities {facilities(copy)} (host {facilities(real)})")
        else:
            print("PASS gm2 radar: the alien side's copy of the X-COM base holds X-COM's radar")
        craft = XcomCraft(fails, 2, host, client, PORT_GM2)
        try:
            craft.run()
        finally:
            client = craft.client
    except Exception as e:
        print(f"[ERROR] gm2: {e!r}")
        _fail(fails, repr(e))
    finally:
        host.shutdown()
        client.shutdown()


def check_coop_hosted_again(fails):
    print("\n--- co-op: a Separate campaign hosted again ---")
    host = GameClient("host", None, make_user_dir("pvp_rules_coop_host"))
    client = GameClient("client", None, make_user_dir("pvp_rules_coop_client"))

    def cell(name, ok, detail):
        print(f"{'PASS' if ok else '  FAIL'} co-op {name}: {detail}", flush=True)
        if not ok:
            fails.append(f"co-op {name}: {detail}")
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        session.new_campaign(host, client, port=PORT_COOP)
        geo.slow_clock(host, client)
        want = ["XCOM", "XCOM"]
        seen = host_again(host, client, PORT_COOP_AGAIN, want, cell)
        ok, _s, _closed = both_to_globe(host, client, GLOBE_S)
        if not ok:
            raise RuntimeError(f"not both on the globe within {GLOBE_S} s (host {session.states(host)}, client "
                               f"{session.states(client)})")
        lobby_cells(cell, seen, want)
        modes = mode_and_sides(host, client)
        separate = [gc.ok({"cmd": "coop_sides"})["separateEconomy"] for gc in (host, client)]
        cell("rehost-mode", all(m[0] == 1 and m[1] in (0, 1) and m[2] is False for m in modes) and separate == [True, True],
             f"[session's mode, campaign's mode, plays the aliens] host {modes[0]}, client {modes[1]}, Separate {separate}")
        mode = saved_mode(host, "coop_again.sav")
        cell("rehost-save", mode == [1], f"the host's save holds the game mode {mode}")
    except Exception as e:  # noqa: BLE001
        print(f"[ERROR] co-op: {e!r}")
        _fail(fails, f"co-op: {e!r}")
    finally:
        host.shutdown()
        client.shutdown()


def main():
    fails = []
    check_gm3_client_world(fails)
    check_gm2_alien_radar(fails)
    check_coop_hosted_again(fails)
    print("\n==== PvP world rules summary ====")
    if fails:
        for f in fails:
            print(f"  FAIL {f}")
        sys.exit(2)
    print("  PvP world rules hold in both game modes, and a co-op campaign hosted again stays co-op")
    sys.exit(0)


if __name__ == "__main__":
    main()
