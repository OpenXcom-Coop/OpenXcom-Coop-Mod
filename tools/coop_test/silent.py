"""Silent players: one or two more games in every session that a test starts, which join and do nothing.

    OXC_SILENT_PLAYERS=1    players 3 and 4 are silent, the test's client is player 2 as always
    OXC_SILENT_PLAYERS=2    players 2 and 3 are silent, the test's client is player 4: harness.CLIENT_SEAT is 3
    OXC_SILENT_COUNT=1      one silent player instead of two: player 3 in way 1, player 2 in way 2 (the client is player 3)
    OXC_SILENT_COUNT=0      nobody joins, only the comparison at the end: whether the test itself leaves its two worlds equal
    python run_parallel.py --silent 1 [--silent-players 1] [tests]      # all files, one after the other
    python silent.py 1 test_buy_sell.py                 # one file

The test itself does not change. In way 2 the harness renames the seats in every command and answer, 1 and the
last one change places, so the test still reads and names its client as seat 1. In saves, logs and reports the client has
the last seat, there a test uses harness.CLIENT_SEAT. The harness lets the silent players in when the test's client joins, closes the join
windows that the test does not know, and at the end of the test compares their worlds, or their battles, with the host's.
A test that changes a unit, a world or an option with the same command on both of its machines has changed it on the
silent ones too: the harness passes such a command on (see NOT_MIRRORED). A silent game has the mods and the options of the
test's client. In the answers that a test reads the silent players, their bases and their results are left out of the lists
(without_silent), so a test that says "two players" or "two bases" runs as it is. A text that names them and a number that
counts them stay. The worlds are compared whole. A silent player closes every window that would hold up the others, places its first base in a Separate campaign after the players
of the test, presses READY and END TURN when the others wait for it, says NO to a landing, and votes YES when all of them have voted. It gives no
order.

A file that cannot run so says why at the start of a line, and is skipped (exit code 3):
    SILENT_SKIP = "counts the players in the lobby"         # both ways
    SILENT_SKIP = {2: "loads a save in which the client is player 2"}
    SILENT_SKIP = {"4 players": "one player's share of a small craft is too small for a tank"}      # both ways, four in all
A file that leaves its own two machines with different worlds, for example with a command for one of them alone, says so too.
It runs, and only the comparison at its end is left out. OXC_SILENT_COUNT=0 shows such a file:
    SILENT_NO_COMPARE = "moves the host's world alone at the end"
"""
import json
import os
import re
import shutil
import sys
import threading
import time
import traceback

WAY = int(os.environ.get("OXC_SILENT_PLAYERS") or 0)
COUNT = int(os.environ.get("OXC_SILENT_COUNT") or 2)
if COUNT == 0:
    WAY = min(WAY, 1)
CLIENT_SEAT = 1 + COUNT if WAY == 2 else 1
NAMES = ("Silent1", "Silent2")[:COUNT]
BASES = ("SilentBase1", "SilentBase2")[:COUNT]
PLACES = ((4.45, -0.70), (1.70, -0.60), (5.20, 0.45), (2.40, 0.55))     # apart from the bases of the tests
FASTEST = 5                 # the slowest speed counts, so the silent players leave the choice to the others
START_COMMANDS = ("lobby_action", "lobby_ready", "lobby_start_campaign", "lobby_resume_campaign")
WINDOW_COMMANDS = ("profile_ok", "dismiss_popup", "click_widget", "inject_input", "lobby_state")
JOIN_S = 90
# A command that the test gives to both its machines, word for word, goes to the silent ones too, except what only reads and
# what presses a button: the silent players close their own windows.
NOT_MIRRORED = re.compile(
    r"^(get_|get$|list_|find_|is_|can_|host_|join_|lobby|newgame_|newbattle_|vote_|open_|close_|click_|screen|coop_dialog|coop_sides|"
    r"server_list|inject_input|dismiss_|profile_ok|press_|disconnect_to_menu|quit|ping$|place_first_base|inventory_|battle_inventory|"
    r"battle_ui|battle_items$|battle_end_turn|battle_close_inventory|map_tile_click|confirm_landing|hold_|stall_|report_|hash_|event_log|"
    r"display_rules|equip_layouts|geo_clock|geo_run|geo_events|geo_set_speed|soldier_layouts|soldier_record|soldiers_inventory|items_arriving|"
    r"incoming_transfers|option_values|options_save|save_|month_report|base_report|research_check|craft_loadout|craft_seat_shares|"
    r"craft_error_messages|craft_assign|craft_equip|shared_cmd|pvp_funds_shown|dogfight_action|buy$)"
    r"|^(?!set_|battle_set_).*(_state|_view|_stats|_probe|_info|_dump|_checksum|_census|_counters|_ok|_pos)$")
MIRROR_S = 20
# These change one machine only, so a test gives the client its own version of the host's command: that one goes to the
# silent players, who have the same copy of the world as the client.
AS_THE_CLIENT = ("spawn_craft",)
# A unit that is put somewhere else on the host sends what it sees from there, with the state of the battle. The silent
# players get the command before the host does: after the two machines of the test it can be too late.
BEFORE_THE_HOST = ("battle_teleport_unit", "battle_teleport_all")

# Way 2: the fields of commands and answers that hold a seat, a list of seats, and a list with one entry for each seat.
SEAT_FIELDS = frozenset((
    "activeSeat", "afterOwner", "beforeOwner", "busyOwnerSeat", "coop", "coop_side", "coopActiveSeat", "currentOwner", "localPlayer",
    "localSeat", "newOwner", "owner", "ownerSeat", "previousOwner", "saveOwnerId", "seat", "selectedUnitCoop", "soldierOwner",
    "starterSeat", "unpublishedPlayer"))
SEAT_LISTS = frozenset(("marks", "ready", "recvSeats", "seats", "shownSeats", "soldierOwners", "vehicleOwners", "viewers", "voters"))
SEATS_BY_ROW = frozenset(("editors", "edits"))      # of a shared list: {row: seat} and {row: {seat: number}}
LISTS_BY_SEAT = frozenset(("playerNames", "sides", "table", "votes"))
PLAYERS = ("HostPlayer", "ClientPlayer") + tuple(NAMES)
SEATS_AS_KEYS = frozenset(("answers", "partners", "seats"))      # {seat: something}
SWAP = {1: CLIENT_SEAT, CLIENT_SEAT: 1}
SWAPPED = False             # as long as no silent player has come in the test's client has the seat that the test thinks
SILENT_SEATS = frozenset(range(2, 2 + COUNT))       # as the test reads them
RESULTS_BY_SEAT = frozenset(("perSeatVerdict", "seats", "voters"))
PLAYERS_BY_SEAT = frozenset(("ready", "recvSeats", "connected", "shownSeats"))
ENDS = ("DebriefingState", "SlideshowState", "CutsceneState", "StatisticsState")     # after the last battle
BASE_PLACES = ("base", "baseId", "toBaseId")
BASES_LEFT_OUT = []         # the places of the silent players' bases in the list, from the last answer that had it
SPEED_AGAIN_S = 1.0         # the game puts the clock back to 5 seconds after many events, without a window
FIRST_BASES_S = 20          # a silent player waits so long for the first bases of the others
DEFAULT_SEAT_1 = ("get_coop", "lobby_state", "newbattle_seat_soldier")      # these commands mean the client when they name no seat

# these faults need a seat as soon as the host has two other players, a test for two players means the client
HOST_FAULTS = ("force_send_failure", "send_peer_message", "throw_next_rx")


def renamed(value, field=None):
    """The same command or answer with seat 1 and the client's seat in each other's place."""
    if isinstance(value, dict):
        # the owner of an item in a battle is a unit, that of an option a part of the program
        unit_owner = "owner" in value and ("slot" in value or "category" in value)
        if field == "vehicleSeats":     # how many vehicles of one kind each player has, the host's first
            return {k: [(v + [0] * 4)[SWAP.get(seat, seat)] for seat in range(2)] for k, v in value.items()}
        if field in SEATS_BY_ROW:
            return {k: {str(renamed(int(s), "seat")): n for s, n in v.items()} if isinstance(v, dict) else renamed(v, "seat")
                    for k, v in value.items()}
        if set(value) == {"id", "name"} and str(value["name"]).strip() in PLAYERS:      # somebody who can get a soldier
            return {"id": SWAP.get(value["id"], value["id"]), "name": value["name"]}
        if field in SEATS_AS_KEYS and all(str(k).isdigit() for k in value):
            return {str(SWAP.get(int(k), int(k))): renamed(v) for k, v in value.items()}
        return {k: v if unit_owner and k == "owner" else renamed(v, k) for k, v in value.items()}
    if isinstance(value, list):
        # "ready" is a list of seats in some answers and has one truth value for each seat in others, as "counted" has
        if len(value) > CLIENT_SEAT and (field in LISTS_BY_SEAT
                                         or field in ("counted", "ready") and all(isinstance(v, bool) for v in value)):
            return [value[SWAP.get(seat, seat)] for seat in range(len(value))]
        return [renamed(v, "seat" if field in SEAT_LISTS else None) for v in value]
    if field in SEAT_FIELDS and isinstance(value, int) and not isinstance(value, bool):
        return SWAP.get(value, value)
    return value


OWN_FIELDS = ("name", "player", "playerName", "owner", "ownerName", "ownerPlayerName", "base", "baseName")


def without_silent(value, field=None):
    """The same answer without the silent players: their entries in lists, and what stands under their names."""
    if isinstance(value, dict):
        names, teams = value.get("players"), value.get("playerTeams")
        if isinstance(names, list) and isinstance(teams, list) and len(names) == len(teams):      # one team for each name
            value = dict(value, playerTeams=[t for n, t in zip(names, teams) if not _silent_entry(n, "players")])
        return {k: without_silent(v, k) for k, v in value.items() if k not in NAMES}
    if isinstance(value, list):
        return [without_silent(v) for v in value if not _silent_entry(v, field)]
    return value


def _silent_entry(v, field):
    if isinstance(v, str):
        return v.strip() in NAMES + BASES
    if isinstance(v, dict):
        return any(isinstance(v.get(k), str) and v[k].strip() in NAMES + BASES for k in OWN_FIELDS) or \
            (field in RESULTS_BY_SEAT and v.get("seat") in SILENT_SEATS)
    if isinstance(v, list):
        return any(isinstance(x, str) and x.strip() in NAMES + BASES for x in v)
    return field in PLAYERS_BY_SEAT and isinstance(v, int) and not isinstance(v, bool) and v in SILENT_SEATS


def read_by_the_test(answer):
    global BASES_LEFT_OUT
    bases = answer.get("bases") if isinstance(answer, dict) else None
    if isinstance(bases, list) and len(bases) > 2 and all(isinstance(b, dict) and "name" in b for b in bases):
        BASES_LEFT_OUT = [i for i, b in enumerate(bases) if str(b["name"]).strip() in BASES]
    return without_silent(renamed(answer) if SWAPPED else answer)


def _real_places(value):
    """A command that names a base by its place in the list: the test has counted without the silent players' bases."""
    if isinstance(value, list):
        return [_real_places(v) for v in value]
    if not isinstance(value, dict):
        return value
    out = {}
    for k, v in value.items():
        if k in BASE_PLACES and type(v) is int and 0 <= v < 8:
            for left_out in BASES_LEFT_OUT:
                v += v >= left_out
        out[k] = _real_places(v)
    return out


def renamed_command(obj, to_host=False):
    if BASES_LEFT_OUT:
        obj = _real_places(obj)
    if to_host and obj.get("cmd") in HOST_FAULTS:
        obj = dict({"seat": 1}, **obj)
    if not SWAPPED:
        return obj
    if obj.get("cmd") in DEFAULT_SEAT_1:
        obj = dict({"seat": 1}, **obj)
    return renamed(obj)


def states(gc):
    return [s.split("::")[-1].strip() for s in gc._cmd({"cmd": "get_state"}).get("states") or []]


class Autopilot:
    """Drives games that nobody plays: each step looks at the top window and does the one thing that lets the others go
    on. `take` hands it a game, `run` starts its thread, `with pilot.lock:` keeps it still for as long as the block takes.
    A test may go on asking a game that it has handed over, one command at a time."""

    def __init__(self, names=NAMES, bases=BASES, places=PLACES):
        self.names, self.bases, self.places = names, bases, places
        self.games = []
        self.lock = threading.RLock()
        self.done = []              # (seconds, game, what)
        self.error = None
        self._stop = threading.Event()
        self._thread = None
        self._speed_set = {}
        self._pressed = {}
        self.may_place = lambda i: True     # a first base: when it is the turn of silent player i
        self.stays = False          # does not leave the page after a custom battle
        self._t0 = time.monotonic()

    def take(self, gc):
        send = gc._send

        def one_at_a_time(obj):
            with self.lock:
                return send(obj)
        gc._send = one_at_a_time
        self.games.append(gc)

    def run(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=30)

    def _loop(self):
        while not self._stop.wait(0.1):
            with self.lock:
                for i, gc in enumerate(self.games):
                    if gc.sock is None:
                        continue
                    try:
                        self.step(i, gc)
                    except (OSError, ValueError) as e:      # the game has ended
                        self.error = "%s: %s: %s" % (gc.name, type(e).__name__, e)
                        gc.sock = None
                    except Exception:  # noqa: BLE001
                        self.error = traceback.format_exc()
                        gc.sock = None

    def _did(self, gc, what):
        if self.done and self.done[-1][1:] == (gc.name, what):
            return          # a window that the game keeps open for now
        self.done.append((round(time.monotonic() - self._t0, 1), gc.name, what))

    def step(self, i, gc):
        """One look at one game. Returns what it did, or None."""
        stack = states(gc)
        top = stack[-1] if stack else ""
        what = None
        if top != "GeoscapeState":
            self._speed_set.pop(gc.name, None)
        if top in ("", "MainMenuState", "StartState", "ServerList", "NewBattleState", "HostMenu"):
            return None
        if top == "GeoscapeState":
            last = self._speed_set.get(gc.name)
            if last is None or time.monotonic() - last > SPEED_AGAIN_S:
                gc._cmd({"cmd": "geo_set_speed", "idx": FASTEST})
                self._speed_set[gc.name] = time.monotonic()
                what = None if last else "speed"
        elif top == "Profile":
            # A custom battle: the lobby comes under this window with the host's next message. An OK before that leads to the
            # main menu, and the main menu ends the connection.
            if stack[-2:-1] == ["MainMenuState"]:
                return None
            gc._cmd({"cmd": "profile_ok", "top": True})
            what = "join window closed"
        elif top == "LobbyMenu":
            ls = gc._cmd({"cmd": "lobby_state"})
            if ls.get("buttonVisible") and str(ls.get("buttonText")).strip().upper() == "READY":
                gc._cmd({"cmd": "lobby_action"})
                what = "READY"
        elif top == "NewGameState":
            gc._cmd({"cmd": "newgame_ok"})
            what = "difficulty"
        elif "BuildNewBaseState" in stack:
            what = self._place_base(i, gc) if self.may_place(i) else None
        elif top == "BriefingState":
            gc._cmd({"cmd": "close_briefing"})
            what = "briefing closed"
        elif top == "InventoryState":
            gc._cmd({"cmd": "battle_inventory", "action": "ok"})
            what = "equip OK"
        elif top == "BattlescapeState":
            what = self._end_turn(gc)
        elif top == "VoteMenu":
            v = gc._cmd({"cmd": "vote_state"})
            votes = v.get("votes") or []
            voters = v.get("voters") or range(len(votes))       # the others are not asked and never answer
            waiting = [seat for seat in voters if votes[seat:][:1] == [-1]]
            # last, when the players who decide have answered
            if v.get("active") and v.get("localSeat") in waiting and len(waiting) <= max(1, len(self.games)):
                gc._cmd({"cmd": "vote_cast", "id": v["id"], "yes": True})
                what = "YES to " + str(v.get("action"))
            elif (v.get("finished") or v.get("menuFinished")) and gc._cmd({"cmd": "vote_close"}).get("ok"):
                what = "the result of a vote closed"
        elif top == "ConfirmLandingState":
            # its answer: one YES of the others lands the craft all the same, and it goes home when all have said NO
            if gc._cmd({"cmd": "decline_landing"}).get("ok"):
                what = "NO to a landing"
        elif top in ENDS and self.stays and not self._in_campaign(gc):
            return None         # the OK after a custom battle leaves the game, and the others would get a window about it
        elif top == "CoopState":
            d = gc._cmd({"cmd": "coop_dialog_info"})
            # only an OK: the same button also reads DISCONNECT, RESUME or ABANDON GAME
            if d.get("backVisible") is True and str(d.get("backText")).strip().upper() == "OK" \
                    and gc._cmd({"cmd": "coop_dialog_back"}).get("ok"):
                what = "message %s closed" % d.get("code")
        elif top == "BaseDefenseState":
            # dismiss_popup only takes the window away, and everybody would wait for this player's OK
            if (gc._cmd({"cmd": "base_defense_view"}).get("buttons") or {}).get("OK") is True \
                    and gc._cmd({"cmd": "click_widget", "match": "OK"}).get("ok"):
                what = "OK to a base defence"
        else:
            r = gc._cmd({"cmd": "dismiss_popup"})
            if r.get("ok"):
                what = "closed " + top
        if what:
            self._did(gc, what)
        return what

    def _in_campaign(self, gc):
        coop = gc._cmd({"cmd": "get_coop"})         # a battle that was loaded from a campaign has only the second one
        return bool(coop.get("coopCampaign") or coop.get("campaignReplica"))

    def _place_base(self, i, gc):
        for lon, lat in self.places[i:] + self.places[:i]:
            if gc._cmd({"cmd": "place_first_base", "lon": lon, "lat": lat, "name": self.bases[i]}).get("ok"):
                return "first base placed"
        return None

    def _end_turn(self, gc):
        """END TURN when it is this player's turn alone, or when somebody else has pressed it. Once per turn."""
        e = gc._cmd({"cmd": "event_state"})
        tally, seat, turn = e.get("coopEndTurnTally") or {}, e.get("localSeat"), e.get("coopEndTurnPhaseCounter")
        ready = tally.get("ready") or []
        mine = e.get("coopActiveSeat") == seat or (e.get("coopActiveSeat") == -1 and ready and seat not in ready
                                                   and (tally.get("needed") or 0) > len(ready))
        if not mine or self._pressed.get(gc.name) == (e.get("battleId"), turn):
            return None
        self._pressed[gc.name] = (e.get("battleId"), turn)
        gc._cmd({"cmd": "battle_action", "action": "end_turn_button"})
        return "END TURN"


class SilentPlayers:
    """The two games of one test, and when they come in."""

    def __init__(self):
        self.pilot = Autopilot()
        self.pilot.stays = True
        self.host = None
        self.waiting = None         # (the test's client, its join command) of way 1
        self.busy = False
        self.joined = 0             # how often the silent players came into a session
        self.compared = 0
        self.client_name = ""
        self.no_compare = None      # why the worlds of this test are not compared
        self.errors = []            # what the silent players found, apart from the test's own result
        self.mods = None            # the mods of the silent games
        self.clocks_seen = False    # the host knows the speed of the silent players
        self.given = {}             # {(machine, command): when}, for the commands that both machines get
        self.mirrored = {}          # {command name: how often}
        self.bases = 0              # how many bases the host has, while the first ones are placed
        self.bases_asked = self.first_base_at = 0.0
        self.pilot.may_place = self._may_place

    # ---- called by the harness for every command and every end of a game -------------------------------------------

    def before(self, gc, obj):
        """A test is about to give this command."""
        if self.busy or gc in self.pilot.games:
            return
        name = obj.get("cmd")
        if self.waiting and name in START_COMMANDS and gc is self._host_of(self.waiting[1]):
            self._come_in()
        if name == "newbattle_ok" and WAY == 2 and self.joined and gc is self.host:
            self._crew_for_the_client()
        if name in BEFORE_THE_HOST and self.joined and not self.waiting and gc is self.host:
            self._pass_on(obj)
        if name == "geo_set_speed" and not self.clocks_seen and self.joined and not self.waiting and self.host.sock:
            self._see_clocks()

    def _see_clocks(self):
        """The clock takes the slowest player. So before a test sets its speeds for the first time the host has to know that
        the silent players have pressed the fastest one. They may still be somewhere else than on the globe: then no wait."""
        end = time.monotonic() + 5
        seats = range(3 - WAY, 3 - WAY + COUNT)
        with _Busy(self):
            while time.monotonic() < end:
                if any(gc.sock is None or states(gc)[-1:] != ["GeoscapeState"] for gc in self.pilot.games):
                    return
                shown = {r.get("seat"): r.get("speed") for r in self.host._cmd({"cmd": "session_seats"}).get("seats") or []}
                if all(shown.get(seat) == "_btn1Day" for seat in seats):
                    break
                time.sleep(0.05)
        self.clocks_seen = True

    def _crew_for_the_client(self):
        """The host plays the aliens: the soldiers that nobody has chosen go to the first X-COM player. That is the client
        of a test for two players, and here it would be a silent one."""
        if self.host._cmd({"cmd": "battle_state"}).get("coopGamemode") == 3:
            for index in range(26):
                if not self.host._cmd({"cmd": "newbattle_seat_soldier", "seat": CLIENT_SEAT, "index": index}).get("ok"):
                    break

    def before_join(self, gc, obj):
        """The test's client is about to join. obj is its command with the real port."""
        if self.busy or gc in self.pilot.games:
            return
        if self._host_of(obj) is None:
            return          # nobody hosts there, the test wants the join to fail
        if self._comes_back(obj):
            self.client = gc
            return
        if WAY == 2:
            self.waiting = (gc, dict(obj))
            self._come_in()
        else:
            self.waiting = (gc, dict(obj))

    def _comes_back(self, join):
        """The test's client was gone and joins the game that the silent players are still in."""
        if not self.joined or not self.pilot.games or self._host_of(join) is not self.host or not self.host.sock:
            return False
        with _Busy(self):
            return states(self.host)[-1:] != ["LobbyMenu"] and all(
                gc.sock and gc._cmd({"cmd": "get_coop"}).get("coopStatic") for gc in self.pilot.games)

    def after(self, gc, obj):
        """A command for both machines goes to the silent ones too. Way 1: the silent players come in as soon as the test
        has closed the join windows of the host and of its own client."""
        if self.joined and not self.busy and not self.waiting:
            self._mirror(gc, obj)
            if self.first_base_at and time.monotonic() - self.bases_asked > 0.2 and self.host.sock:
                with _Busy(self):
                    self.bases = len(self.host._cmd({"cmd": "geo_state"}).get("bases") or [])
                self.bases_asked = time.monotonic()
        if self.busy or not self.waiting or WAY != 1 or obj.get("cmd") not in WINDOW_COMMANDS:
            return
        host, client = self._host_of(self.waiting[1]), self.waiting[0]
        if host is None or gc not in (host, client):
            return
        with _Busy(self):
            ready = all(states(m)[-1:] == ["LobbyMenu"] and self._in_lobby(m) for m in (host, client))
        if ready:
            self._come_in()

    def _may_place(self, i):
        """The bases of the test's own players come first, in the host's list too, then those of the silent ones in order."""
        if not self.first_base_at:
            self.first_base_at, self.bases = time.monotonic(), 0
        if self.bases < 2 + i and time.monotonic() - self.first_base_at < FIRST_BASES_S:
            return False
        if i == len(self.pilot.games) - 1:
            self.first_base_at = 0.0
        return True

    def _mirror(self, gc, obj):
        name = str(obj.get("cmd"))
        pair = (self.host, self.client)
        if gc not in pair or name in BEFORE_THE_HOST or NOT_MIRRORED.search(name):
            return
        text, now = json.dumps(obj, sort_keys=True), time.monotonic()
        other = pair[1] if gc is pair[0] else pair[0]
        if name in AS_THE_CLIENT:
            if gc is self.host:
                return
        elif now - self.given.pop((other.name, text), -MIRROR_S) >= MIRROR_S:
            self.given[gc.name, text] = now
            return
        self._pass_on(obj)

    def _pass_on(self, obj):
        name, text = str(obj.get("cmd")), json.dumps(obj, sort_keys=True)
        for m in self.pilot.games:
            if m.sock is None:
                continue
            with _Busy(self), self.pilot.lock:
                answer = m._cmd(renamed_command(obj))
            if not answer.get("ok"):
                print("[silent] %s refused %s: %s" % (m.name, text[:200], str(answer.get("error"))[:200]), flush=True)
        self.mirrored[name] = self.mirrored.get(name, 0) + 1

    def answer(self, gc, obj, answer):
        """What the test reads. "Is the other player there?" means its own client: while the silent ones are still there the
        host's session goes on."""
        if obj.get("cmd") == "get_coop" and gc is self.host and answer.get("coopSession") and self.joined and not self.busy:
            with _Busy(self):
                seats = gc._cmd({"cmd": "session_seats"}).get("seats") or []
            # by name: in a lobby the next player takes the place that is free
            if seats and not any(str(row.get("name")).strip() == self.client_name and row.get("connected") for row in seats):
                answer = dict(answer, coopSession=False)
        for field in ("clientName", "clientRowName"):       # the first client, for the test that is its own one
            if str(answer.get(field)).strip() in NAMES and self.joined and not self.busy:
                with _Busy(self):
                    players = gc._cmd({"cmd": "lobby_state"}).get("players") or []
                if self.client_name in (str(p).strip() for p in players):
                    answer = dict(answer, **{field: self.client_name})
        return read_by_the_test(answer)

    def before_end(self, gc):
        """The test ends one of its games. (A game that it kills in the middle of something is not compared.)"""
        if self.busy or gc in self.pilot.games or not self.joined or self.no_compare:
            return
        for one in (self.host, self.client):    # the test has killed one of them
            if one.sock is None or one.proc is None or one.proc.poll() is not None:
                return
        if gc is self.host or gc is getattr(self, "client", None):
            if sys.exc_info()[0] is None:
                try:
                    self.compare()
                except Exception as e:  # noqa: BLE001
                    self.errors.append("%s: %s" % (type(e).__name__, str(e)[:1500]))

    # ---- coming in --------------------------------------------------------------------------------------------------

    def _host_of(self, join):
        import harness
        for key, (gc, port, _wire) in harness._COOP_HOSTS.items():
            if str(join.get("port")) == str(port):
                return gc
        return None

    def _mods_of(self, gc):
        folder = os.path.join(gc.user_dir or "", "mods")
        return sorted(os.listdir(folder)) if gc.user_dir and os.path.isdir(folder) else []

    def _end_games(self):
        """The next pair of the test has other mods: new silent games for it."""
        with self.pilot.lock:
            games, self.pilot.games[:] = list(self.pilot.games), []
        for gc in games:
            gc.shutdown()

    def _in_lobby(self, gc):
        ls = gc._cmd({"cmd": "lobby_state"})
        return ls.get("lobbyOpen") and len([p for p in ls.get("players") or [] if str(p).strip()]) >= 2

    def _spawn(self):
        from harness import GameClient, make_user_dir
        for i in range(COUNT):
            folder = make_user_dir("silent_%d" % (i + 1))
            like = self.client.user_dir
            if like and os.path.isdir(os.path.join(like, "mods")):
                shutil.copytree(os.path.join(like, "mods"), os.path.join(folder, "mods"), dirs_exist_ok=True)
            if like and os.path.isfile(os.path.join(like, "options.cfg")):
                shutil.copy2(os.path.join(like, "options.cfg"), os.path.join(folder, "options.cfg"))
            gc = GameClient("silent%d" % (i + 1), 0, folder)
            gc.silent = True
            gc.spawn()
            self.pilot.take(gc)
        for gc in self.pilot.games:
            gc.connect(timeout=120)
            gc.wait_for("the main menu", lambda gc=gc: "MainMenuState" in states(gc) or None, timeout=120)
        if self.joined == 0 and COUNT:
            self.pilot.run()

    def _come_in(self):
        global SWAPPED
        client, join = self.waiting
        self.waiting, self.clocks_seen = None, False
        self.client, self.client_name = client, str(join.get("player") or "ClientPlayer").strip()
        self.host = self._host_of(join)
        if self.host is None:
            raise RuntimeError("silent players: the host of %s is not known" % join)
        with _Busy(self):
            mods = self._mods_of(client)
            if self.pilot.games and mods != self.mods:
                self._end_games()
            if not self.pilot.games:
                self.mods = mods
                self._spawn()
            self.host.wait_for("the lobby for the silent players", lambda: "LobbyMenu" in states(self.host) or None, timeout=60)
            for i, gc in enumerate(self.pilot.games):
                self._join(i, gc, join, [self.host] + ([client] if WAY == 1 else []))
            self.joined += 1
            SWAPPED = CLIENT_SEAT != 1
            print("[silent] way %d: %s in the lobby" % (WAY, " and ".join(NAMES) or "nobody"), flush=True)

    def _join(self, i, gc, join, others):
        with self.pilot.lock:
            stack = states(gc)
            if stack[-1:] != ["MainMenuState"]:
                gc._cmd({"cmd": "disconnect_to_menu"})
        gc.wait_for("the main menu", lambda: states(gc)[-1:] == ["MainMenuState"] or None, timeout=60)
        with self.pilot.lock:
            gc._wait_menu_init()
            if join.get("cmd") == "direct_connect_join":        # its window is not open here
                join = {"cmd": "join_" + str(join.get("network") or "tcp"), "ip": join["ip"], "port": join["port"]}
            gc._cmd(dict(join, player=NAMES[i]))

        def there():
            for m in others:
                if states(m)[-1:] == ["Profile"]:
                    m._cmd({"cmd": "profile_ok", "top": True})
            for m in others + [gc]:
                ls = m._cmd({"cmd": "lobby_state"})
                if not any(NAMES[i] in str(p) for p in ls.get("players") or []) or "Profile" in states(m):
                    return None
            return True
        try:
            self.host.wait_for("%s in every lobby" % NAMES[i], there, timeout=JOIN_S, interval=0.1)
        except TimeoutError as e:
            raise TimeoutError("%s; %s: %s" % (e, gc.name, states(gc))) from e

    # ---- the end ----------------------------------------------------------------------------------------------------

    def compare(self, timeout=45):
        """All worlds, or all battles, are equal. Only when the session still runs: a test may have ended it."""
        import session
        import shared_fixture
        import separate_campaign_fixture as separate
        with _Busy(self):
            c = self.host._cmd({"cmd": "get_coop"})
            in_session = c.get("coopStatic") and c.get("hasSave") and c.get("lobbyClosed")
            clients = [gc for gc in [self.client] + self.pilot.games if gc.sock and gc._cmd({"cmd": "get_coop"}).get("coopStatic")]
            stack = states(self.host)
            in_battle = c.get("inBattle") and "BattlescapeState" in stack       # not the inventory of a base
            # after a custom battle there is no world, and while the host places a base the others do not have it yet
            if not in_session or not (in_battle or "GeoscapeState" in stack) or "BuildNewBaseState" in stack or not all(gc in clients for gc in self.pilot.games):
                print("[silent] nothing to compare: the session has ended (host %s)" % states(self.host), flush=True)
                return
            if in_battle:
                self.host.wait_for("nothing moves in the host's battle",
                                   lambda: not session.battle_state(self.host).get("isBusy") or None, timeout=timeout)
                session.wait_seq_barrier(self.host, clients, timeout=timeout)
                with self.pilot.lock:
                    for gc in clients:
                        session.assert_hash_clean(self.host, gc, full=True, what="silent run, " + gc.name)
            else:
                same = shared_fixture.assert_world_equal if c.get("shared") else \
                    lambda h, m, tag, timeout: separate.assert_same_world(h, m, tag, timeout)
                for gc in clients:
                    same(self.host, gc, "silent run, " + gc.name, timeout)
            self.compared += 1
            print("[silent] %d games are equal: %s" % (len(clients) + 1, "battle" if in_battle else "world"), flush=True)

    def close(self):
        self.pilot.stop()
        errors = list(self.errors)
        with _Busy(self):
            for gc in self.pilot.games:
                try:
                    gc.shutdown()
                except Exception as e:  # noqa: BLE001
                    errors.append(str(e))
        for line in self.pilot.done:
            print("[silent] %6.1f s %s: %s" % line)
        if self.mirrored:
            print("[silent] passed on: %s" % ", ".join("%s %d" % x for x in sorted(self.mirrored.items())))
        if self.pilot.error:
            print("[silent] a silent game stopped answering: %s" % self.pilot.error)
        return errors


class _Busy:
    """The commands of the silent players themselves are not the test's."""

    def __init__(self, players):
        self.players = players

    def __enter__(self):
        self.before = self.players.busy
        self.players.busy = True

    def __exit__(self, *exc):
        self.players.busy = self.before
        return False


def skip_reason(path, way=None, mark="SILENT_SKIP", count=None):
    """Why this file does not run in a silent way (or, with the other mark, why it is not compared), None when it does."""
    import ast
    way = way or WAY
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.startswith(mark):
                reason = ast.literal_eval(line.split("=", 1)[1].split("  #")[0].strip())
                return reason.get(way) or reason.get("%d players" % (2 + (count or COUNT))) if isinstance(reason, dict) else reason
    return None


def main():
    """silent.py <way> <test file>: runs the file with the silent players. Exit code 3 = the file does not run so."""
    import runpy
    way, path = int(sys.argv[1]), os.path.abspath(sys.argv[2])
    reason = skip_reason(path, way) if COUNT else None
    if reason:
        print("SKIP in silent way %d: %s" % (way, reason))
        return 3
    os.environ["OXC_SILENT_PLAYERS"] = str(way)
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    import harness
    sys.argv = sys.argv[2:]
    harness.SILENT.no_compare = skip_reason(path, way, "SILENT_NO_COMPARE") if COUNT else None
    if harness.SILENT.no_compare:
        print("[silent] the worlds are not compared at the end: %s" % harness.SILENT.no_compare, flush=True)
    code = 0
    try:
        runpy.run_path(path, run_name="__main__")
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 0 if e.code is None else 1
        if code and not isinstance(e.code, int):
            print(e.code, file=sys.stderr)
    except BaseException:  # noqa: BLE001
        traceback.print_exc()
        code = 1
    players = harness.SILENT
    errors = players.close()
    for e in errors:
        print("[silent] FAIL: %s" % e)
    print("[silent] way %d: joined %d session(s), %d comparison(s) at the end" % (way, players.joined, players.compared), flush=True)
    return code or (1 if errors else 0)


if __name__ == "__main__":
    # the harness imports this file as "silent": the WAY of that copy counts
    os.environ["OXC_SILENT_PLAYERS"] = sys.argv[1]
    sys.exit(main())
