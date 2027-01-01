"""test_lobby_random_actions.py: four players do random things in the lobby, and after every one of them all lists say the same.

The test holds its own picture of the lobby: who sits on which seat, on which side, and who has pressed READY. After every
action each machine has to show that picture: the same names, marks and teams in the list, the same seats, and no window on
the screen of a player whom the action does not concern. START (RESUME for a save) has to be there exactly when everybody
is here and READY.

  join, leave, lost      a player joins, presses DISCONNECT, or the game of the player is killed and a new one starts
  cut                    (udp) the line of a player breaks, and works again after both sides have noticed it
  refused                a name that is in the game already, or that is not in the save, tries to join
  ready                  a player presses READY or takes it back
  side                   the host clicks a player's team
  settings               (custom battle) the host opens the battle settings, changes one, or comes back to the lobby
  start                  (campaign, everybody READY) START or RESUME: everybody is in the same world. A new one is saved
  other                  the host leaves, and opens the lobby of another kind of game or of a save. The others lose the game
  two                    two of these at the same moment

With "two" the order in which the host hears them is open: the test takes over what the host shows, and the others have to
show the same.

usage: test_lobby_random_actions.py [tcp] [udp] [room] [--actions N] [--seed N] [-v]
Without a name a short run over TCP and in a public room (room_service_stub.py). The one over UDP is a file of its own,
test_lobby_random_actions_udp.py, because a run there takes longest: a player whose game is gone is noticed after 15 s.
A long run by hand: test_lobby_random_actions.py tcp udp room --actions 200 --seed 5
The numbers in the last line start the same run again. Exit 0 only when no check failed, else 1."""

import argparse
import collections
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
from harness import HARNESS_SLOT, TEST_ROOT  # noqa: E402
from repro_atom_kneel import skirmish_client_at_browser  # noqa: E402
from room_service_stub import RoomServiceStub  # noqa: E402
from test_join_checks_udp import listed, rows  # noqa: E402
from test_party_rooms import RoomParty  # noqa: E402

GAMES = 4
KINDS = ("battle", "shared", "separate")
CONNECTING = 15             # a player who still connects. Its button would end that
LEFT, LAST_LEFT = 572, 20   # the host's windows: one of several has left, the last one of a custom battle has left
WEIGHTS = {"ready": 30, "join": 16, "leave": 9, "side": 11, "settings": 8, "two": 12, "other": 3, "start": 5, "lost": 3,
           "refused": 4, "cut": 1}
START = {"battle": "BATTLE SETTINGS", "shared": "START CAMPAIGN", "separate": "START CAMPAIGN", "save": "RESUME CAMPAIGN"}
MISSIONS = ("STR_TERROR_MISSION", "STR_SMALL_SCOUT", "STR_MEDIUM_SCOUT", "STR_ALIEN_BASE_ASSAULT")
FINDS = 5                   # a run with so many finds ends


class Bad(Exception):
    """The lists are not what they should be."""


def mode_of(teams):
    """The game mode that the sides of all seats make."""
    aliens = [t == "Alien" for t in teams]
    return 1 if not any(aliens) else 4 if all(aliens) else 3 if aliens[0] else 2


def side_of(mode, seat):
    """The side that a game mode gives a new player on this seat."""
    return "Alien" if mode == 4 or (mode == 2 and seat) or (mode == 3 and not seat) else "XCOM"


class Lobby:
    """What the lobby should look like. Players are numbers, 0 is the host."""

    def __init__(self, kind, mode=1, saved=None, teams=None):
        self.kind, self.mode = kind, mode
        self.seats = list(saved) if saved else [0]      # a save keeps the places of all its players
        self.saved = bool(saved)
        self.here, self.ready = {0}, set()
        self.teams = dict(teams) if teams else {0: side_of(mode, 0)}
        self.settings = False       # the host is in the battle settings, without a list

    def join(self, n):
        if not self.saved:
            self.teams[n] = side_of(self.mode, len(self.seats))
            self.seats.append(n)
        self.here.add(n)

    def leave(self, n):
        self.here.discard(n)
        self.ready.discard(n)
        if self.saved:
            return
        self.seats.remove(n)
        del self.teams[n]
        if len(self.seats) > 1:
            self.new_mode(mode_of([self.teams[s] for s in self.seats]))
        else:
            self.teams[0] = side_of(self.mode, 0)       # the next one joins the same kind of game
            self.settings = False                       # a host in the battle settings comes back to the lobby

    def new_mode(self, mode):
        if mode != self.mode:
            self.mode = mode
            self.ready.clear()

    def side(self, n, team):
        """Returns whether the host may do that."""
        teams = dict(self.teams, **{})
        teams[n] = team
        mode = mode_of([teams[s] for s in self.seats])
        if mode == 4 and len(self.seats) == 1:
            mode = 3
        if self.kind == "shared" and "Alien" in [teams[s] for s in self.seats] or self.kind == "separate" and mode == 4:
            return False
        self.teams, self.mode = teams, mode
        self.ready.clear()          # also when the team is the same one: the host has clicked
        return True

    def rows(self, names):
        return {names[n]: ("MISSING" if n not in self.here else "READY" if n in self.ready else "NOT READY", self.teams[n])
                for n in self.seats}

    def can_start(self):
        if self.kind == "battle":
            return len(self.here) > 1                   # the button for the settings, their OK asks for READY
        return len(self.here) > 1 and len(self.here) == len(self.seats) and self.ready == self.here


class Run:
    def __init__(self, p, rng, verbose):
        self.p, self.rng, self.verbose = p, rng, verbose
        self.games = {n: p.seat(n) for n in range(p.players)}
        self.saves = []                 # (file, seats, teams, mode)
        self.lobby = None
        self.untold = set()             # who has left the lobby, and the host has not read it yet
        self.log = collections.deque(maxlen=12)
        self.count, self.finds, self.worst = collections.Counter(), [], (0.0, "")
        for gc in self.games.values():
            gc.ok({"cmd": "auto_ready", "on": False})

    # ---- what the machines show -------------------------------------------------------------------------------------

    def machines(self):
        return sorted(self.lobby.here)

    def windows(self, n):
        """Closes the windows over the lobby. Returns what they were."""
        gc, found = self.games[n], []
        for _ in range(6):
            stack = session.states_stripped(gc)
            top = stack[-1] if stack else ""
            if top == "Profile":
                found.append("Profile %r" % " / ".join(w["text"] for w in gc.cmd({"cmd": "list_widgets"}).get("widgets", []) if len(w.get("text") or "") > 3))
                gc.cmd({"cmd": "profile_ok", "top": True})
            elif top == "CoopState":
                info = gc.cmd({"cmd": "coop_dialog_info"})
                if not info.get("present"):
                    continue        # it has just closed by itself
                found.append("%s %r" % (info.get("code"), info.get("title")))
                if info.get("code") == CONNECTING:
                    break
                if n or info.get("code") not in (LEFT, LAST_LEFT):
                    raise Bad("%s has the window %s" % (self.p.names[n], found[-1]))
                self.untold = {name for name in self.untold if name not in info["title"]}
                gc.cmd({"cmd": "coop_dialog_back"})
            elif top == "CampaignTeamRefusedState":
                found.append(top)
                gc.cmd({"cmd": "dismiss_popup"})
            else:
                break
            time.sleep(0.02)
        return found

    def shown(self, n):
        ls = self.games[n].cmd({"cmd": "lobby_state"})
        rows = {r[0].strip(): (r[1], r[2]) for r in ls.get("rows") or []} if ls.get("lobbyOpen") else None
        return rows, bool(ls.get("startEligible") and ls.get("buttonVisible")), ls

    def seat_names(self, n):
        r = self.p.seats_of(self.games[n])
        return [s["name"] for s in r["seats"] if s.get("name")], r.get("localSeat")

    def wrong(self):
        """What the machines show differently, as text. Empty = all is well."""
        lob, names, out = self.lobby, self.p.names, []
        want, order = lob.rows(names), [names[n] for n in lob.seats]
        for n in self.machines():
            rows, start, ls = self.shown(n)
            if n == 0 and lob.settings:
                if rows is not None:
                    out.append("the host has the lobby open over the battle settings")
            elif rows != want:
                out.append("%s shows %s" % (names[n], rows))
            if n == 0 and not lob.settings:
                can = lob.can_start()
                shows = bool(ls.get("buttonVisible")) if lob.kind == "battle" else start
                if shows != can or can and ls.get("buttonText") != START["save" if lob.saved else lob.kind]:
                    out.append("%s is %s, right is %s" % (ls.get("buttonText"), "there" if shows else "not there", "there" if can else "not there"))
            seats, mine = self.seat_names(n)
            if seats != order or mine != lob.seats.index(n):
                out.append("%s has the seats %s and is on %s" % (names[n], seats, mine))
        return "; ".join(out) and "%s; right is %s on the seats %s" % ("; ".join(out), want, order)

    def settle(self, concerned=(), timeout=8.0):
        """Waits until every machine shows the picture, and looks again a moment later."""
        t0, odd = time.time(), []

        def look():
            quiet = True
            for n in self.machines():
                for window in self.windows(n):
                    quiet = False
                    if n != 0 and n not in concerned:
                        odd.append("%s gets the window %s" % (self.p.names[n], window))
            return self.wrong() or ("" if quiet else "a window was open") or (
                "the host got no window about %s, who left" % " and ".join(sorted(self.untold)) if self.untold else "")

        while True:
            bad = look()
            if not bad:
                time.sleep(0.25)
                bad = look()
                if not bad:
                    break
            if time.time() - t0 > timeout:
                raise Bad("after %.0f s: %s" % (timeout, bad))
            time.sleep(0.05)
        if odd:
            raise Bad("; ".join(odd))
        return time.time() - t0

    def adopt(self):
        """Two actions at once: the host's order counts."""
        end, before = time.time() + 30, None
        while time.time() < end:
            for n in self.machines():
                self.windows(n)
            if self.lobby.settings:
                if len(self.lobby.here) < 2:
                    return
                rows = next(filter(None, (self.shown(n)[0] for n in self.machines() if n)), None)  # one of them can still be joining
            else:
                rows = self.shown(0)[0]
            seats, _ = self.seat_names(0)
            now = (rows, seats)
            number = {name: n for n, name in enumerate(self.p.names)}
            if rows and now == before and set(rows) == set(seats) and "JOINING" not in str(rows) and {
                    number[s] for s in seats if rows[s][0] != "MISSING"} == self.lobby.here:
                self.lobby.seats = [number[s] for s in seats]
                self.lobby.teams = {number[s]: rows[s][1] for s in seats}
                self.lobby.ready = {number[s] for s in seats if rows[s][0] == "READY"}
                if len(seats) > 1 and not self.lobby.saved:
                    self.lobby.mode = mode_of([self.lobby.teams[n] for n in self.lobby.seats])
                return
            before = now
            time.sleep(0.3)
        raise Bad("the host's list does not come to rest: %s, right are the players %s" % (before, [self.p.names[n] for n in sorted(self.lobby.here)]))

    # ---- the players' games -----------------------------------------------------------------------------------------

    def out(self):
        return [n for n in self.games if n not in self.lobby.here]

    def sit(self, n, here):
        self.p._games[n] = self.games[n] if here else None

    def to_menu(self, n):
        gc = self.games[n]
        gc.ok({"cmd": "disconnect_to_menu"})
        gc.wait_for("the main menu", lambda: session.states_stripped(gc) == ["MainMenuState"] or None, timeout=60)

    def knock(self, n, name=None):
        """The player goes to the place from which one joins, and joins. Returns at once."""
        self.to_menu(n)
        self.sit(n, True)
        self.p.seat(n).ok({"cmd": "auto_ready", "on": False})
        if self.p.transport == "room":
            return self.p.join_start(n) if name is None else self.p.join_named(n, name)
        if self.lobby.kind == "battle":
            skirmish_client_at_browser(self.games[n])
        self.p.join_start(n, name)

    # ---- the actions: each returns (the players it concerns, how long it may take, a text), or None = not possible now ---

    def do_ready(self, rng):
        n = rng.choice(self.machines())
        on = rng.random() < 0.8
        self.games[n].ok({"cmd": "press_ready", "on": on})
        (self.lobby.ready.add if on else self.lobby.ready.discard)(n)
        return (n,), 8, "%s presses READY %s" % (self.p.names[n], "on" if on else "off")

    def do_join(self, rng):
        free = [n for n in self.out() if not self.lobby.saved or n in self.lobby.seats]
        if not free:
            return None
        n = rng.choice(free)
        self.knock(n)
        self.lobby.join(n)
        return (n,), 40, "%s joins" % self.p.names[n]

    def do_leave(self, rng):
        if len(self.lobby.here) < 2:
            return None
        n = rng.choice(self.machines()[1:])
        if rng.random() < 0.5 and session.top_state(self.games[n]) == "LobbyMenu":
            how = "with DISCONNECT"
            self.games[n].ok({"cmd": "lobby_disconnect"})
        else:
            how = "for the main menu"
            self.games[n].ok({"cmd": "disconnect_to_menu"})
        self.gone(n)
        return (n,), 20, "%s leaves %s" % (self.p.names[n], how)

    def gone(self, n):
        self.untold.add(self.p.names[n])
        self.sit(n, False)
        self.lobby.leave(n)

    def do_lost(self, rng):
        if len(self.lobby.here) < 2:
            return None
        n = rng.choice(self.machines()[1:])
        self.p.drop(n)
        self.gone(n)
        gc = self.games[n] = self.p._new_game(n)
        self.p._to_menu(gc)
        if n in self.p._links:
            self.p._links[n].attach(gc)
        return (n,), 40, "the game of %s is killed" % self.p.names[n]

    def do_cut(self, rng):
        if len(self.lobby.here) < 2 or not self.p._links:
            return None
        n = rng.choice(self.machines()[1:])
        gc = self.games[n]
        self.p.cut(n)
        try:        # the window about the lost connection, over the lobby of a custom battle or over the main menu
            gc.wait_for("the player notices the broken line", lambda: session.has_state(gc, "CoopState") or not gc.cmd(
                {"cmd": "lobby_state"}).get("lobbyOpen") or None, timeout=60)
        finally:
            self.p._links[n].cut = False
        self.gone(n)
        return (n,), 40, "the line of %s breaks" % self.p.names[n]

    def do_refused(self, rng):
        names, lob = self.p.names, self.lobby
        out = self.out()
        if not out or lob.settings:
            return None
        n = rng.choice(out)
        if lob.saved and rng.random() < 0.5:
            name = "Stranger"
        else:
            name = names[rng.choice(self.machines())]
        gc = self.games[n]
        self.knock(n, name)

        def told():
            stack = session.states_stripped(gc)
            if "LobbyMenu" in stack:
                raise Bad("%s comes in as %s" % (names[n], name))
            info = gc.cmd({"cmd": "coop_dialog_info"})
            return bool(info.get("present") and info.get("backVisible") or stack[-1] == "ErrorMessageState") or None
        gc.wait_for("the refusal", told, timeout=30)
        self.sit(n, False)
        self.to_menu(n)
        return (n,), 10, "%s tries as %s and is refused" % (names[n], name)

    def do_side(self, rng):
        lob = self.lobby
        if lob.settings or lob.saved:
            return None
        shown = self.shown(0)[0]            # one who has only just asked to join is not in the host's list yet
        if not shown:
            return None                     # the host is on the way back from the battle settings
        n, team = rng.choice([n for n in lob.seats if self.p.names[n] in shown] or [0]), rng.choice(("XCOM", "Alien"))
        row = self.p.lobby_row(self.games[0], n)
        self.games[0].ok({"cmd": "lobby_set_team", "row": row, "team": team})
        allowed = lob.side(n, team)
        return (0,), 8, "the host puts %s to %s%s" % (self.p.names[n], team, "" if allowed else ", refused")

    def do_settings(self, rng):
        lob, h = self.lobby, self.games[0]
        if lob.kind != "battle" or lob.saved:
            return None
        if not lob.settings:
            if len(lob.here) < 2:
                return None
            h.ok({"cmd": "lobby_action"})
            h.wait_for("the battle settings", lambda: not session.has_state(h, "LobbyMenu") or None)   # a window can lie on top
            lob.settings = True
            return (0,), 8, "the host opens the battle settings"
        if rng.random() < 0.5:
            if not h.cmd({"cmd": "newbattle_coop", "top": True}).get("ok"):
                return None                 # the window about a player who has just left is over the button
            h.wait_for("the lobby", lambda: session.has_state(h, "LobbyMenu") or None)
            lob.settings = False
            return (0,), 8, "the host comes back to the lobby"
        waiting = [self.p.names[n] for n in lob.seats if n not in lob.ready]
        if waiting and len(lob.here) > 1:
            h.ok({"cmd": "newbattle_ok"})
            info = h.wait_for("the window about READY", lambda: (lambda d: d if d.get("present") else None)(h.cmd({"cmd": "coop_dialog_info"})))
            if [n for n in self.p.names if n in info["title"]] != sorted(waiting, key=self.p.names.index):
                raise Bad("OK says %r, not ready are %s" % (info["title"], waiting))
            h.cmd({"cmd": "coop_dialog_back"})
        mission = rng.choice(MISSIONS)
        before = h.ok({"cmd": "newbattle_mission", "type": mission})["before"]
        if h.ok({"cmd": "newbattle_mission"})["before"] != before:      # the screen can have had this mission already
            lob.ready.clear()
        return (0,), 8, "the host sets the mission %s" % mission

    def do_start(self, rng):
        lob, p = self.lobby, self.p
        if lob.kind == "battle":
            return None
        if not lob.saved and len(self.saves) >= 3 and rng.random() < 0.7:
            return None
        for n in self.machines():
            self.games[n].ok({"cmd": "press_ready", "on": True})
            lob.ready.add(n)
        self.settle()
        if not lob.can_start():
            return None
        p.teams = {n: t for n, t in lob.teams.items()}
        if lob.saved:
            p.press_resume()
            p.wait_globe()
            text = "RESUME with %s" % [p.names[n] for n in lob.seats]
        else:
            p.press_start()
            for n in range(1 if lob.kind == "shared" else p.players):
                if p.has_seat(n) and lob.teams[n] != "Alien":
                    p._place(n)
            p.begin()
            text = "START with %s" % [p.names[n] for n in lob.seats]
        for n in self.machines():
            seats, mine = self.seat_names(n)
            if seats != [p.names[s] for s in lob.seats] or mine != lob.seats.index(n):
                raise Bad("%s, and %s has the seats %s and is on %s" % (text, p.names[n], seats, mine))
        p.assert_worlds_equal("after the start")
        if not lob.saved:
            name = "random%d.sav" % len(self.saves)
            self.games[0].ok({"cmd": "save_game", "file": name})
            self.saves.append((name, lob.kind, list(lob.seats), dict(lob.teams), lob.mode))
        self.open_other(rng)
        return tuple(self.games), 20, text + ", then " + self.what

    def do_other(self, rng):
        self.open_other(rng)
        return tuple(self.games), 20, self.what

    def open_other(self, rng):
        """The host ends its game and opens another lobby. The others see that, and go to their main menu."""
        h, p = self.games[0], self.p
        self.untold.clear()
        if self.lobby:
            self.to_menu(0)
            for n in self.machines()[1:]:
                gc = self.games[n]
                gc.wait_for("the lobby or the world of %s ends with the host's" % p.names[n], lambda: (
                    gc.cmd({"cmd": "session_seats"}).get("localSeat", -1) < 0 or session.has_state(gc, "CoopState")) or None, timeout=60)
                self.to_menu(n)
                self.sit(n, False)
        else:
            for n in range(1, p.players):
                self.sit(n, False)
        pick = rng.choice(KINDS + tuple(self.saves) * 2)
        if isinstance(pick, tuple):
            file, p.kind, seats, teams, mode = pick
            self.lobby = Lobby(p.kind, mode, seats, teams)
            self.what = "the host opens the save of %s (%s)" % ([p.names[n] for n in seats], p.kind)
            p.open_save(file)
            return
        self.what = "the host opens a new game: %s" % pick
        self.lobby, p.kind = Lobby(pick), pick
        if pick == "battle":
            skirmish_client_at_browser(h)
            h.ok({"cmd": "server_list_host"})
        else:
            h.ok({"cmd": "open_new_game", "mode": party.MODES[pick]})
            h.wait_for("the difficulty screen", lambda: session.has_state(h, "NewGameState"))
            h.ok({"cmd": "newgame_ok", "difficulty": 0})
        h.wait_for("the host window", lambda: session.has_state(h, "HostMenu"))
        p._host_lobby(pick != "battle")

    def do_two(self, rng):
        """The second one starts before anybody has seen the first one."""
        pairs = ("ready", "join"), ("ready", "leave"), ("ready", "side"), ("join", "leave"), ("join", "join"), ("leave", "leave"), \
            ("side", "leave"), ("side", "join"), ("ready", "settings"), ("leave", "settings"), ("ready", "ready")
        said, concerned = [], set()
        for name in rng.sample(rng.choice(pairs), 2):
            done = getattr(self, "do_" + name)(rng)
            if done:
                concerned |= set(done[0])
                said.append(done[2])
        if not said:
            return None
        for n in self.games:
            if any(t.startswith(self.p.names[n] + " joins") for t in said):
                self.untold.discard(self.p.names[n])        # left again, perhaps before the host let the player in
        self.adopt()
        return tuple(concerned | set(self.out())), 30, "AT ONCE " + " + ".join(said)

    # ---- the run ----------------------------------------------------------------------------------------------------

    def one(self):
        names = list(WEIGHTS)
        while True:
            name = self.rng.choices(names, [WEIGHTS[n] for n in names])[0]
            done = getattr(self, "do_" + name)(self.rng)
            if done:
                break
        concerned, seconds, text = done
        self.log.append(text)
        took = self.settle(concerned, seconds)
        self.count[name] += 1
        self.worst = max(self.worst, (took, text))
        if self.verbose:
            print("  %.1f s %s -> %s" % (took, text, self.lobby.rows(self.p.names)), flush=True)

    def go(self, actions):
        self.open_other(self.rng)
        for i in range(actions):
            try:
                self.one()
            except Exception as e:  # noqa: BLE001 - a find, the run goes on with a new lobby
                text = str(e) if isinstance(e, Bad) else "%s: %s" % (type(e).__name__, e)
                self.finds.append(text)
                print("FIND %d, action %d: %s\n  before it: %s\n  %s" % (
                    len(self.finds), i + 1, text[:1500], " | ".join(list(self.log)[-6:]), self.stacks()), flush=True)
                if len(self.finds) >= FINDS:
                    break
                self.start_again()

    def stacks(self):
        out = []
        for n, gc in self.games.items():
            try:
                out.append("%s %s" % (self.p.names[n], session.states_stripped(gc)))
            except Exception as e:  # noqa: BLE001
                out.append("%s %s" % (self.p.names[n], type(e).__name__))
        return "; ".join(out)

    def start_again(self):
        """Every game goes to its main menu, one that does not answer gets a new process."""
        for n in list(self.games):
            try:
                self.to_menu(n)
            except Exception:  # noqa: BLE001
                self.games[n].kill()
                self.games[n] = self.p._new_game(n)
                self.p._to_menu(self.games[n])
                if n in self.p._links:
                    self.p._links[n].attach(self.games[n])
            self.sit(n, n == 0)
            self.games[n].ok({"cmd": "auto_ready", "on": False})
        self.lobby = None
        self.open_other(self.rng)


class Party(party.Party):
    def seats_of(self, gc):
        return gc.ok({"cmd": "session_seats"})


class Rooms(RoomParty):
    seats_of = Party.seats_of

    def join_start(self, n):
        self.join_named(n, self.names[n])

    def join_named(self, n, name):
        gc = self.seat(n)
        if not session.has_state(gc, "ServerList"):
            skirmish_client_at_browser(gc)
        if not listed(gc, self.rooms[-1], 20.0):
            raise AssertionError("the room %s is not in the list of %s, which shows %s. Open are %s" % (
                self.rooms, self.names[n], [(r.get("id"), r.get("name")) for r in rows(gc)], self.stub.open_rooms()))
        gc.ok({"cmd": "server_list_join", "room": self.rooms[-1], "player": name})


def run(transport, actions, seed, verbose):
    t0, stub = time.time(), None
    if transport == "room":
        stub = RoomServiceStub()
        stub.start()
        folder = os.path.join(TEST_ROOT, "s%d_lobby_random" % HARNESS_SLOT)
        os.makedirs(folder, exist_ok=True)
        os.environ["OXC_RENDEZVOUS_CONFIG"] = stub.write_config(os.path.join(folder, "stub.json"))
    try:
        made = Rooms("lobbyrnd", stub, players=GAMES) if stub else Party(
            "lobbyrnd", players=GAMES, transport=transport, relay=tuple(range(1, party.players_of(GAMES))) if transport == "udp" else ())
        with made as p:
            r = Run(p, random.Random("%s %d" % (transport, seed)), verbose)
            r.go(actions)
    finally:
        if stub:
            os.environ.pop("OXC_RENDEZVOUS_CONFIG", None)
            stub.stop()
    print("%s %s: %d actions in %.0f s, %d find(s), %s, slowest %.1f s (%s). Again: %s --actions %d --seed %d" % (
        "FAIL" if r.finds else "PASS", transport, sum(r.count.values()), time.time() - t0, len(r.finds), dict(sorted(r.count.items())),
        r.worst[0], r.worst[1], transport, actions, seed), flush=True)
    return not r.finds


def main(transports=("tcp", "room"), actions=70):
    args = argparse.ArgumentParser()
    args.add_argument("transport", nargs="*", choices=("tcp", "udp", "room", []))
    args.add_argument("--actions", type=int, default=actions)
    args.add_argument("--seed", type=int, default=1)
    args.add_argument("-v", action="store_true")
    a = args.parse_args()
    good = [run(t, a.actions, a.seed, a.v) for t in a.transport or transports]
    print("RESULT: %s" % ("PASS" if all(good) else "FAIL"), flush=True)
    return 0 if all(good) else 1


if __name__ == "__main__":
    sys.exit(main())
