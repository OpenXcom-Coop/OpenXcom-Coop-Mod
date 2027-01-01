"""Two, three or four games in one co-op session, for tests: start them, put them in one lobby, one campaign or one
battle, give a command to one seat, wait for all, compare all worlds, and make one player slow, silent, gone and back.

    GAMES = 3                                               # read by the test runners, at the start of a line

    with party.Party("p3buy", players=GAMES) as p:
        p.start_campaign("shared")                          # everybody on the globe
        p.seat(2).ok({"cmd": "buy", "base": 0, "item": "STR_PISTOL", "qty": 3})
        p.wait_all("the pistols are ordered", lambda gc: party.transfers(gc, "STR_PISTOL") == 3)
        p.finish()                                          # one world, no repair, no client wrote a save

Seat 0 is the host, the clients are 1, 2, 3 in the order in which they joined. With players=2 it drives the same session
as the pair helpers (session.py, geo.py, shared_fixture.py). These take a list of clients too: geo.slow_clock(p.host,
p.clients). `python party.py [players] [shared|separate|battle] [udp|tcp]` starts a party, compares and ends it.
"""
import ctypes
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
from harness import LAND_LAT, LAND_LON, GameClient, make_user_dir, shutdown_clients  # noqa: E402
from slow_link import SlowLink  # noqa: E402

NAMES = ("HostPlayer", "ClientPlayer", "Player3", "Player4")
BASES = ("HostBase", "ClientBase", "Base3", "Base4")
DIRS = ("host", "p2", "p3", "p4")
# first bases, on land and well apart: Europe, southern Africa, North America, Asia
PLACES = ((session.HOST_LON, session.HOST_LAT), (LAND_LON, LAND_LAT), (4.45, -0.70), (1.70, -0.60))
MODES = {"shared": "shared", "separate": "coop"}    # open_new_game's names of the two campaigns
KEYS = iter(range(61000, 61999))                    # one lobby key per hosted lobby, in this process only
WAIT_START, WAIT_RESUME = 60, 62                    # the host's two waiting windows with BEGIN / RESUME
BRING_UP_S = 120


class Gone(RuntimeError):
    """A command for a player who is not there."""


def transfers(gc, item):
    """How many pieces of an item are under way to this machine's bases."""
    return sum(t["qty"] for b in gc.ok({"cmd": "geo_state"})["bases"] for t in b["transfers"] if t["rule"] == item)


def _suspend(proc, stop):
    """Stop a whole process or let it go on."""
    if os.name != "nt":
        os.kill(proc.pid, signal.SIGSTOP if stop else signal.SIGCONT)
        return
    call = ctypes.windll.ntdll.NtSuspendProcess if stop else ctypes.windll.ntdll.NtResumeProcess
    call.argtypes = (ctypes.c_void_p,)
    if call(ctypes.c_void_p(int(proc._handle))) != 0:
        raise OSError("the process could not be %s" % ("stopped" if stop else "continued"))


def players_of(wanted):
    """How many games a party of `wanted` players starts: OXC_PARTY_PLAYERS wins."""
    return int(os.environ.get("OXC_PARTY_PLAYERS") or wanted)


class Party:
    """See the module text. tag: prefix of the user folders. options: options.cfg values for every game, seat_options:
    {seat: values} on top. relay: seats whose line can be slowed or cut. start=False: boot() starts the games later."""

    def __init__(self, tag, players=3, transport="udp", mods=(), options=None, seat_options=None, relay=(), start=True):
        players = players_of(players)
        if not 2 <= players <= 4:
            raise ValueError("a party has 2 to 4 players, not %d" % players)
        declared = getattr(sys.modules["__main__"], "GAMES", 2)
        if players > max(2, declared):
            raise ValueError("this file starts %d games: it needs the line GAMES = %d, the runners plan by it"
                             % (players, players))
        self.tag, self.players, self.transport, self.mods = tag, players, transport, tuple(mods)
        self.names, self.bases = NAMES[:players], BASES[:players]
        self.kind = None                # "shared", "separate" or "battle"
        self.teams = {}                 # {seat: "Alien"}: who does not play for X-COM
        self.key = None
        self.soldiers = {}              # {seat: [soldier ids]} of start_battle
        self._options = [dict(options or {}, **(seat_options or {}).get(n, {})) for n in range(players)]
        self._links = {n: SlowLink() for n in relay}
        self._games = [None] * players  # the live GameClient of each seat
        self._all_games = []            # every game this party ever started
        self._frozen = set()
        self._reports = {}
        if start:
            self.boot()

    # ---- who is there -----------------------------------------------------------------------------------------------

    @property
    def host(self):
        return self.seat(0)

    @property
    def clients(self):
        return [gc for gc in self._games[1:] if gc]

    @property
    def all(self):
        return [gc for gc in self._games if gc]

    def has_seat(self, n):
        return n < self.players and self._games[n] is not None

    def seat(self, n):
        if not self.has_seat(n):
            raise Gone("seat %d is empty (players %d, there: %s)" % (
                n, self.players, [i for i, gc in enumerate(self._games) if gc]))
        return self._games[n]

    def seat_of(self, gc):
        return self._games.index(gc)

    def dir(self, n):
        return self.seat(n).user_dir

    def seats(self, n=0):
        """session_seats of one machine. A build without the command holds two players."""
        r = self.seat(n).cmd({"cmd": "session_seats"})
        if not r.get("ok") and "unknown" in str(r.get("error", "")):
            c = self.seat(n).cmd({"cmd": "get_coop"})
            return {"ok": True, "maxPlayers": 2, "localSeat": c.get("localSeat"), "seats": [], "get_coop": c}
        return r

    # ---- start and end ----------------------------------------------------------------------------------------------

    def _new_game(self, n):
        name = "host" if n == 0 else "client" if self.players == 2 else "client%d" % n
        gc = GameClient(name, 0, make_user_dir("%s_%s" % (self.tag, DIRS[n]), mods=self.mods, options=self._options[n] or None))
        self._all_games.append(gc)
        gc.spawn()
        return gc

    def _to_menu(self, gc):
        slow = bool(self.mods)
        gc.connect(timeout=300 if slow else 60)
        gc.wait_for("the main menu", lambda: session.has_state(gc, "MainMenuState"), timeout=300 if slow else 60)

    def boot(self):
        """Start all games, each at its main menu."""
        games = [self._new_game(n) for n in range(self.players)]
        for n, gc in enumerate(games):
            self._to_menu(gc)
            self._games[n] = gc
            if n in self._links:
                self._links[n].attach(gc)
        room = self.seats()["maxPlayers"]
        if self.players > room:
            self.close()
            print("NEEDS %d GAMES: this build holds %d players" % (self.players, room), flush=True)
            sys.exit(1)

    def close(self):
        """End every game. Safe to call twice."""
        for n in sorted(self._frozen):
            self.thaw(n)
        try:
            shutdown_clients(*self._all_games)
        finally:
            for link in self._links.values():
                link.close()
            self._games = [None] * self.players

    def __enter__(self):
        return self

    def __exit__(self, kind, exc, tb):
        if exc is not None and not isinstance(exc, SystemExit):
            print("PARTY %s: %s" % (self.tag, self.describe()), flush=True)
        self.close()
        return False

    def describe(self):
        """One line about every player: the screens on its stack. Never raises."""
        out = []
        for n, gc in enumerate(self._games):
            if gc is None or n in self._frozen:
                out.append("seat %d %s" % (n, "frozen" if gc else "gone"))
                continue
            try:
                out.append("seat %d %s dialog=%s" % (n, session.states_stripped(gc), gc.cmd({"cmd": "get_coop"}).get("coopDialog")))
            except Exception as e:  # noqa: BLE001
                out.append("seat %d %s" % (n, type(e).__name__))
        try:
            seats = self.seats().get("seats")
        except Exception as e:  # noqa: BLE001
            seats = type(e).__name__
        return "; ".join(out) + "; session_seats of the host: %s" % seats

    # ---- the lobby --------------------------------------------------------------------------------------------------

    def _password(self):
        # one session key per harness lane: a UDP client also tries the ports next to its host's
        return "harness-lan-s%s" % os.environ.get("OXC_HARNESS_SLOT", "0")

    def _host_lobby(self, campaign):
        self.key = str(next(KEYS))
        if self.transport == "udp":
            self.host.ok({"cmd": "host_udp", "port": self.key, "player": self.names[0], "password": self._password(),
                          "campaign": campaign, "lobby": True})
        elif campaign:
            self.host.ok({"cmd": "host_tcp", "server": "TestSrv", "port": self.key, "player": self.names[0], "campaign": True})
        else:
            self.host.ok({"cmd": "host_menu_host", "visibility": 0, "server": "TestSrv", "port": self.key,
                          "player": self.names[0]})
        self.host.wait_for("the host's lobby", lambda: session.has_state(self.host, "LobbyMenu"))

    def lobby(self, kind, difficulty=0, teams=None):
        """Everybody in the lobby of a new "shared" or "separate" campaign or of a custom "battle", join windows closed.
        teams: {seat: "Alien"}."""
        self.kind = kind
        h = self.host
        if kind == "battle":
            for gc in self.all:
                gc.ok({"cmd": "open_new_battle"})
                gc.wait_for("the new battle screen", lambda gc=gc: session.has_state(gc, "NewBattleState"))
                gc.ok({"cmd": "newbattle_coop"})
                gc.wait_for("the server list", lambda gc=gc: session.has_state(gc, "ServerList"))
            h.ok({"cmd": "server_list_host"})
        else:
            h.ok({"cmd": "open_new_game", "mode": MODES[kind]})
            h.wait_for("the difficulty screen", lambda: session.has_state(h, "NewGameState"))
            h.ok({"cmd": "newgame_ok", "difficulty": difficulty})
        h.wait_for("the host window", lambda: session.has_state(h, "HostMenu"))
        self._host_lobby(kind != "battle")
        for n in range(1, self.players):
            self.join(n)
        self.set_teams(teams or {})

    def join_start(self, n, name=None):
        """Send the join of a player and return at once. name: another name than the player's own."""
        req = {"ip": "127.0.0.1", "port": self.key, "player": name or self.names[n], "campaign": self.kind != "battle"}
        if self.transport == "udp":
            req.update(cmd="join_udp", localport="0", password=self._password())
        else:
            req.update(cmd="join_tcp")
        self.seat(n).ok(req)

    def join(self, n):
        """One more player joins the open lobby. Returns when every machine shows the name and no join window is open."""
        self.join_start(n)
        self.wait_joined(n)

    def _close_join_windows(self):
        for gc in self.all:
            stack = session.states_stripped(gc)
            if "Profile" in stack and "LobbyMenu" in stack:  # the lobby comes behind the window some milliseconds later
                gc.cmd({"cmd": "profile_ok", "top": True})

    def wait_joined(self, n, timeout=BRING_UP_S):
        gc = self.seat(n)

        def there():
            stack = session.states_stripped(gc)
            if any(s in ("ModCheckMenu", "ErrorMessageState", "VersionCheckMenu") for s in stack):
                raise RuntimeError("the join of seat %d ended on %s" % (n, stack))
            self._close_join_windows()
            for m in self.all[:1] + [c for c in self.clients if self.seat_of(c) <= n]:
                ls = m.cmd({"cmd": "lobby_state"})
                if not ls.get("lobbyOpen") or not any(self.names[n] in str(r) for r in ls.get("players") or []):
                    return None
                if session.has_state(m, "Profile"):
                    return None
            return True
        self.host.wait_for("%s in every lobby" % self.names[n], there, timeout=timeout, interval=0.1)

    def ready(self, *seats):
        """Press READY for these players, without an argument for everybody whose lobby has the button. A game under test
        presses it by itself, unless the test switched that off with auto_ready {on: false}."""
        for n in seats or [self.seat_of(gc) for gc in self.clients]:
            gc = self.seat(n)
            if gc.cmd({"cmd": "press_ready", "on": True}).get("ok"):
                continue
            ls = gc.cmd({"cmd": "lobby_state"})
            if ls.get("buttonVisible") and "READY" in str(ls.get("buttonText")).upper():
                gc.ok({"cmd": "lobby_action"})
            elif seats:
                raise AssertionError("seat %d has no READY button: %s" % (n, ls))

    # ---- a campaign -------------------------------------------------------------------------------------------------

    def start_campaign(self, kind, difficulty=0, teams=None):
        """A new campaign: lobby, READY, START, first bases, BEGIN. Everybody ends on the globe with no window open.
        teams: {seat: "Alien"} for a PvP campaign."""
        self.lobby(kind, difficulty, teams)
        self.ready()
        self.press_start()
        self.place_bases(kind)
        self.begin()

    def press_start(self):
        """The host's START button. A campaign: its question too, ends before the first base. A custom battle: ends on the
        battle settings."""
        h = self.host
        h.wait_for("START is possible", lambda: (lambda ls: ls.get("startEligible") and ls.get("buttonVisible"))(
            h.cmd({"cmd": "lobby_state"})) or None)
        if self.kind == "battle":
            h.ok({"cmd": "lobby_action"})
            h.wait_for("the battle settings", lambda: (session.top_state(h) == "NewBattleState") or None)
        else:
            session.start_campaign_via_button(h)

    def _place(self, n):
        gc = self.seat(n)
        gc.wait_for("the first base of seat %d" % n, lambda: session.has_state(gc, "BuildNewBaseState"), timeout=BRING_UP_S)
        tried = []
        for lon, lat in PLACES[n:] + PLACES[:n]:
            r = gc.cmd({"cmd": "place_first_base", "lon": lon, "lat": lat, "name": self.bases[n]})
            if r.get("ok"):
                return
            tried.append(r)
        raise AssertionError("seat %d could not place its first base: %s" % (n, tried))

    def place_bases(self, kind=None):
        """The first base of the host, in a Separate campaign of everybody. An alien player has no base."""
        for n in range(self.players if (kind or self.kind) == "separate" else 1):
            if self.has_seat(n) and self.teams.get(n) != "Alien":
                self._place(n)

    def begin(self, codes=(WAIT_START, WAIT_RESUME)):
        """The host's BEGIN or RESUME when everybody has the world. Ends with everybody on the globe."""
        session.press_back_when_shown(self.host, "BEGIN on the host", codes=codes, timeout=BRING_UP_S)
        self.wait_globe(timeout=BRING_UP_S)

    def resume(self, save_file):
        """Load a co-op save that is in the host's folder, all players join its lobby, RESUME. Every game is at its main
        menu before. Ends on the globe or, for a save with a battle in it, on the battlescape."""
        self.open_save(save_file)
        for n in range(1, self.players):
            self.join(n)
        self.ready()
        self.press_resume()

    def open_save(self, save_file):
        """The host opens the lobby of a co-op save that is in its folder. Nobody has joined yet."""
        h = self.host
        h.ok({"cmd": "load_save_menu", "file": save_file})
        h.wait_for("the host window", lambda: session.has_state(h, "HostMenu"))
        self._host_lobby(True)

    def press_resume(self):
        """The host's RESUME button in the lobby of a save. Ends when everybody is on the globe or the battlescape."""
        h = self.host
        h.wait_for("RESUME is possible", lambda: h.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
        h.ok({"cmd": "lobby_action"})
        self._come_in(self.clients)

    def _come_in(self, waiting, timeout=BRING_UP_S):
        """Close the windows of a (re)join until `waiting` and the host stand on the globe or the battlescape."""
        def there():
            for gc in self.all:
                info = gc.cmd({"cmd": "coop_dialog_info"}) if session.has_state(gc, "CoopState") else {}
                if session.has_state(gc, "Profile"):
                    gc.cmd({"cmd": "profile_ok", "top": True})
                elif info.get("code") in (WAIT_START, WAIT_RESUME) and info.get("backVisible") is True:
                    gc.cmd({"cmd": "coop_dialog_back"})
            return all(session.top_state(gc) in ("GeoscapeState", "BattlescapeState") for gc in [self.host] + list(waiting)) or None
        try:
            self.host.wait_for("everybody is back in the game", there, timeout=timeout, interval=0.1)
        except TimeoutError as e:
            raise TimeoutError("%s: %s" % (e, self.describe())) from e

    # ---- a battle ---------------------------------------------------------------------------------------------------

    def start_battle(self, mission=None, seats=None, teams=None, seed=None, before_ok=None):
        """A custom battle, everybody on the battlescape at turn 1.
        seats: {seat: number of soldiers} or {seat: [places in the crew list]}, default two for every client, the rest is
        the host's. teams: {seat: "Alien"}. seed: the random numbers of the map. before_ok(party) runs just before OK."""
        self.lobby("battle", teams=teams)
        self.ready()
        self.press_start()
        h = self.host
        if mission:
            r = h.cmd({"cmd": "newbattle_mission", "type": mission})
            assert r.get("ok"), "no mission %r, there are %s" % (mission, r.get("missionTypes"))
        crew = 0
        self.soldiers = {}
        if seats is None:
            seats = {n: 2 for n in range(1, self.players) if self.teams.get(n) != "Alien"}
        for n, want in sorted(seats.items()):
            places = range(crew, crew + want) if isinstance(want, int) else want
            crew += len(places)
            self.soldiers[n] = [h.ok({"cmd": "newbattle_seat_soldier", "seat": n, "index": i})["soldierId"] for i in places]
        if seed is not None:
            h.ok({"cmd": "set_seed", "seed": seed})
        if before_ok:
            before_ok(self)
        h.ok({"cmd": "newbattle_ok"})
        self.enter_battle()

    def set_teams(self, teams):
        """{seat: "XCOM" or "Alien"}: the host clicks these rows of the lobby. Returns when every lobby shows it."""
        self.teams.update(teams)
        for n, team in teams.items():
            self.host.ok({"cmd": "lobby_set_team", "row": self.lobby_row(self.host, n), "team": team})
        if teams:
            self.wait_all("the teams in every lobby", lambda gc: all(
                (gc.cmd({"cmd": "lobby_state"}).get("playerTeams") or [""] * 4)[self.lobby_row(gc, n)] == team
                for n, team in teams.items()))

    def lobby_row(self, gc, seat):
        """The row of this player in the list of a lobby. The list is sorted by name."""
        names = gc.cmd({"cmd": "lobby_state"}).get("players") or []
        for row, name in enumerate(names):
            if self.names[seat] in name:
                return row
        raise AssertionError("%s is not in the lobby of %s: %s" % (self.names[seat], gc.name, names))

    def enter_battle(self):
        """Every game from the briefing through the equip screen to the battlescape, turn 1."""
        session.briefings_to_battlescape(self.host, self.clients)
        self.wait_battle_idle()

    def land(self, crew, seed=None, enter=True):
        """Shared campaign: soldiers of the first base get their owners, {seat: how many}, dealt to the seats in turn, and
        board the Skyranger, the others stay at home. It lands at a terror site next to the base. Everybody ends on the
        battlescape, turn 1.
        seed: the random numbers of the map. enter=False: ends when the host has said yes to the landing, the others get
        the battle. Returns {seat: [soldier numbers]}."""
        h = self.host

        def roster(gc):
            return [s for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]]
        base = h.ok({"cmd": "geo_state"})["bases"][0]
        craft = next(c for c in base["crafts"] if c["type"] == "STR_SKYRANGER")["id"]
        everybody = sorted(s["id"] for s in roster(h))
        assert sum(crew.values()) <= len(everybody), "%s of %d soldiers" % (crew, len(everybody))
        out, rest = {seat: [] for seat in crew}, list(everybody)
        for place in range(max(crew.values())):
            for seat in sorted(crew):
                if place < crew[seat]:
                    out[seat].append(rest.pop(0))
                    self.each({"cmd": "set_soldier_owner", "soldier_id": out[seat][-1], "owner": seat})
        aboard = sorted(n for numbers in out.values() for n in numbers)
        for on, numbers in ((False, everybody), (True, aboard)):
            for number in numbers:
                h.ok({"cmd": "craft_assign", "craft_id": craft, "soldier_id": number, "on": on})
        self.wait_all("the crew is aboard", lambda gc: sorted(s["id"] for s in roster(gc) if s["craftId"] == craft) == aboard)
        site = h.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                     "race": "STR_SECTOID", "hours": 240, "lon": base["lon"] + 0.35, "lat": base["lat"] + 0.10})["site_id"]
        self.wait_all("the site is on every globe", lambda gc: any(
            m["id"] == site for m in gc.ok({"cmd": "geo_state"})["missionSites"]))
        h.ok({"cmd": "craft_force", "craft_id": craft, "status": "STR_OUT", "dest": "site:%d" % site, "fuel": 999999,
              "lowFuel": False, "lon": base["lon"] + 0.34, "lat": base["lat"] + 0.10})

        def arrived():
            for gc in self.all:
                geo.drain_popups(gc, interest=geo.popup("ConfirmLandingState"))
            if session.has_state(h, "ConfirmLandingState"):
                return True
            self.each({"cmd": "geo_set_speed", "idx": 1})
        h.wait_for("the question whether to land", arrived, timeout=90, interval=0.3)
        if seed is not None:
            h.ok({"cmd": "set_seed", "seed": seed})
        h.ok({"cmd": "confirm_landing"})
        if not enter:
            return out
        self.wait_all("everybody is in the battle", lambda gc: gc.cmd({"cmd": "battle_state"}).get("inBattle"), timeout=180)
        self.enter_battle()
        return out

    def leave_battle(self):
        """End the battle by the abort vote with everybody's YES, and go back to the globe (campaign)."""
        session.coop_abort_battle(self.host, self.clients)

    # ---- everybody --------------------------------------------------------------------------------------------------

    def each(self, command, seats=None):
        """The same command to everybody or to some seats: {seat: answer}."""
        return {n: self.seat(n).cmd(dict(command)) for n in (seats if seats is not None else self._live())}

    def _live(self):
        return [n for n, gc in enumerate(self._games) if gc and n not in self._frozen]

    def wait_all(self, what, pred, seats=None, timeout=60, interval=0.1):
        """Wait until pred(game) is true for everybody, or for some seats, in one and the same pass."""
        end = time.monotonic() + timeout
        while True:
            missing = [n for n in (seats if seats is not None else self._live()) if not pred(self.seat(n))]
            if not missing:
                return
            if time.monotonic() >= end:
                raise TimeoutError("%s: not true for seat %s after %s s. %s" % (
                    what, ", ".join(map(str, missing)), timeout, self.describe()))
            time.sleep(interval)

    def wait_globe(self, timeout=90):
        """Everybody on the globe, session up, no window open."""
        try:
            geo.wait_both_ready(self.host, self.clients, timeout=timeout, interval=0.1)
        except TimeoutError as e:
            raise TimeoutError("%s: %s" % (e, self.describe())) from e

    def wait_battle_idle(self, timeout=60):
        """The host has no action open, nobody is still falling, and every client has applied the host's last event."""
        self.host.wait_for("nothing moves in the host's battle", lambda: not session.battle_state(self.host).get("isBusy") or None,
                           timeout=timeout, interval=0.05)
        session.wait_seq_barrier(self.host, self.clients, timeout=timeout)

    def slow_clock(self):
        geo.slow_clock(self.host, self.clients)

    def skip_minutes(self, minutes, interest=None, **kw):
        return geo.skip_ingame_time(self.host, self.clients, minutes, interest=interest, **kw)

    def skip_seconds(self, seconds, **kw):
        return geo.skip_realtime(self.host, self.clients, seconds, **kw)

    # ---- comparing --------------------------------------------------------------------------------------------------

    def assert_worlds_equal(self, tag="", timeout=45):
        """The host's world against the world of every client."""
        for c in self.clients:
            label = "%s, host and seat %d" % (tag or self.tag, self.seat_of(c))
            if self.kind == "separate":
                separate_campaign_fixture.assert_same_world(self.host, c, label, timeout)
            else:
                shared_fixture.assert_world_equal(self.host, c, label, timeout)

    def assert_battles_equal(self, tag="", full=True):
        """The battle of the host against the battle of every client, by the hash of every part of it. full=False: without
        the hash of the whole saved battle, for a moment in which a machine may still hold something of its own open."""
        if not self.clients:
            return                      # with two players and one of them gone there is nothing to compare
        self.wait_battle_idle()
        for c in self.clients:
            session.assert_hash_clean(self.host, c, full=full, what="%s, host and seat %d" % (tag or self.tag, self.seat_of(c)))
        print("PASS battles equal [%s]: %d machines" % (tag or self.tag, len(self.all)), flush=True)

    def desyncs(self):
        """{seat: what this machine knows about differences and repairs}, empty parts left out."""
        out = {}
        for n in self._live():
            gc, found = self.seat(n), {}
            if gc.cmd({"cmd": "event_state"}).get("desyncSeen"):
                found["battle"] = True
            stats = gc.cmd({"cmd": "shared_resync_stats"})     # the campaign's world: asked for by a client, served by the host
            found.update({"world " + k: stats[k] for k in ("requests", "gaveUp") if stats.get(k)})
            if found:
                out[n] = found
        return out

    def assert_no_desync(self, tag=""):
        """No machine saw a difference and no repair ran since the last call."""
        now = self.desyncs()
        new = {n: v for n, v in now.items() if v != self._reports.get(n)}
        self._reports = now
        assert not new, "%s: differences or repairs: %s" % (tag or self.tag, new)

    def repair_was_wanted(self):
        """A test that made a world differ on purpose calls this after the repair: finish() does not count it."""
        self.each({"cmd": "shared_reset_resync_stats"})

    def in_battle(self):
        return bool(self.host.cmd({"cmd": "battle_state"}).get("inBattle"))

    def finish(self):
        """The end of every test: all machines hold the same game, nothing had to be repaired, no client wrote a save."""
        if self.in_battle():
            self.assert_battles_equal("final state")
        else:
            self.assert_worlds_equal("final state")
        self.assert_no_desync("final state")
        for c in self.clients:
            session.assert_client_zero_disk(c.user_dir)

    # ---- slow, silent, gone, back -----------------------------------------------------------------------------------

    def _link(self, n):
        if n not in self._links:
            raise ValueError("seat %d has no relay: Party(..., relay=(%d,))" % (n, n))
        return self._links[n]

    def sent(self, n):
        """(bytes from the host to this player, bytes from this player to the host) over a line with a relay."""
        link = self._link(n)
        return link.to_client, link.to_host

    def slow(self, n, delay_ms=0, bytes_per_s=0):
        """Hold every packet of this player that long in each direction. slow(n) takes it back."""
        link = self._link(n)
        link.delay_ms, link.bytes_per_s = delay_ms, bytes_per_s

    def cut(self, n):
        """Nothing passes this player's line any more, both games run on."""
        self._link(n).cut = True

    def mend(self, n):
        self._link(n).cut = False

    def freeze(self, n):
        """The whole game of this player stands still, its network thread too. No command reaches it until thaw(n)."""
        _suspend(self.seat(n).proc, True)
        self._frozen.add(n)

    def thaw(self, n):
        self._frozen.discard(n)
        _suspend(self.seat(n).proc, False)

    def drop(self, n):
        """This player's game is killed."""
        gc = self.seat(n)
        self._games[n] = None
        self._frozen.discard(n)
        gc.kill()

    def leave(self, n):
        """This player presses DISCONNECT. The game stays at its main menu, rejoin(n) uses it again."""
        gc = self.seat(n)
        gc.ok({"cmd": "disconnect_to_menu"})
        gc.wait_for("the main menu", lambda: session.top_state(gc) == "MainMenuState" or None)
        self._games[n] = None
        self._left = getattr(self, "_left", {})
        self._left[n] = gc

    def rejoin(self, n, wait=True):
        """The player comes back under the same name, with a new game after drop(n), with the same one after leave(n), and
        is driven to the screen of the others. wait=False: only the join is sent."""
        gc = getattr(self, "_left", {}).pop(n, None)
        if gc is None:
            gc = self._new_game(n)
            self._to_menu(gc)
            if n in self._links:
                self._links[n].attach(gc)
        self._games[n] = gc
        self.join_start(n)
        if wait:
            self._come_in([gc])
        return gc


def main():
    players = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    kind = sys.argv[2] if len(sys.argv) > 2 else "shared"
    global GAMES
    GAMES = players
    t0 = time.time()
    with Party("party", players=players, transport=sys.argv[3] if len(sys.argv) > 3 else "udp") as p:
        print("games up after %.1f s" % (time.time() - t0), flush=True)
        if kind == "battle":
            p.start_battle()
        else:
            p.start_campaign(kind)
            p.slow_clock()
        print("in the game after %.1f s: %s" % (time.time() - t0, p.describe()), flush=True)
        p.finish()
    print("PASS party of %d, %s: %.1f s" % (players, kind, time.time() - t0), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
