"""A co-op campaign loses its last base in a battle. The campaign without a base is written and sent on like any other
world, and the campaign ends as in single player: the debriefing, the windows after it, then the ending.

A Battleship reaches the only X-COM base, which has no defences. Every X-COM unit dies, so the base is lost. The host's
world then has no base, and three things need it written: the world the second player gets after the battle, a repair
of that player's world, and the host's autosave.

Three campaigns, one boot each:
  shared           the host presses its debriefing OK first, the client right after
  pvp_host_xcom    the client (the aliens) presses its OK first
  pvp_host_aliens  the host presses its OK first, the client waits 4 s (longer than the 3 s after which two different
                   worlds are reported as a desync)
Cells in each:
  no_save_box      no "Save failed (MEMORY), please try again." window (co-op dialog 995) on either machine
  no_base_left     both machines list no base, and the client does so while its debriefing is still open
  debriefing_first each debriefing stays up until its player's OK, and no end screen opens before that
  same_world       after the client's OK both machines have the same world checksum
  no_desync        no checksum mismatch that lasts and no desync window on either machine
  one_ending       the campaign is lost on both, with one ending on each machine
  autosave         the host's autosave is newer than the battle and holds the campaign without a base
The shared campaign also checks:
  repair           the client asks for the host's world again while it has no base, and gets it
  load_from_menu   the host loads that autosave from the menu: the host window opens on it and CANCEL goes back to the
                   main menu, so a co-op campaign is never played alone
  resume           the host resumes that autosave with the client: the client gets the world without a base, and the
                   campaign ends on both at the first step of the clock

A campaign that refuses to write a world without a base fails no_save_box, no_base_left and same_world in all three,
no_desync in pvp_host_aliens, and repair and resume in the shared one.

Run:  py -3 tools/coop_test/test_last_base_lost_in_battle.py
"""

import os
import sys
import time

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as battle_end
import geo
import pvp_fixture
import session
import shared_fixture
from harness import GameClient, make_user_dir, shutdown_clients
from test_separate_campaign_base_loss import base_names, drain, ending, pushed, top, wait_until

SILENT_SKIP = "a PvP campaign goes on while another X-COM player has a base"

AUTOSAVE = "_autogeo_.asav"
SAVE_BOX = 995          # "Save failed (MEMORY), please try again."
LOST = 2                # ending_state: the campaign is lost
HOLD_S = 1.0            # how long a debriefing must stay up after the other player's OK
SLOW_PLAYER_S = 4.0     # longer than the 3 s a checksum mismatch lasts before it is a desync
END_SCREENS = ("CutsceneState", "StatisticsState")
# campaign, lobby key(s), the machine that presses OK first, how long the other player then waits
ROWS = (("shared", (49804, 49805, 49806), "host", HOLD_S),
        ("pvp_host_xcom", (49807,), "client", HOLD_S),
        ("pvp_host_aliens", (49808,), "host", SLOW_PLAYER_S))
RESUME_KEY = 49809


def log_text(gc, cursor):
    with open(geo._log_path(gc), "r", encoding="utf-8", errors="replace", newline="") as f:
        f.seek(cursor)
        return f.read()


def save_box_open(gc):
    return top(gc) == "CoopState" and gc.cmd({"cmd": "coop_dialog_info"}).get("code") == SAVE_BOX


def close_save_box(gc):
    if save_box_open(gc):
        gc.cmd({"cmd": "coop_dialog_back"})


def checksum(gc):
    r = gc.ok({"cmd": "shared_checksum"})
    return {k: v for k, v in r.items() if k.startswith("chk")}


def different_terms(host, client):
    h, c = checksum(host), checksum(client)
    return {k: (h.get(k), c.get(k)) for k in sorted(set(h) | set(c)) if h.get(k) != c.get(k)}


def read_save(path):
    """The campaign half of a save file (the second YAML document)."""
    with open(path, "r", encoding="utf-8") as f:
        return list(yaml.load_all(f, Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader)))[1]


class Row:
    def __init__(self, name, host, client):
        self.name, self.host, self.client = name, host, client
        self.failed = []

    def cell(self, cell, bad, good):
        bad = [b for b in bad if b]
        if bad:
            self.failed.append(f"{self.name} {cell}")
            print(f"FAIL {self.name} {cell}: " + "; ".join(bad), flush=True)
        else:
            print(f"PASS {self.name} {cell}: {good}", flush=True)

    def mark(self):
        return {gc.name: geo._log_cursor(gc) for gc in (self.host, self.client)}

    def both(self):
        return (self.host, self.client)

    def no_box(self, marks):
        """One text per machine that opened the refused-save window since the marks."""
        out = []
        for gc in self.both():
            n = log_text(gc, marks[gc.name]).count(f"[coop-dialog] open code={SAVE_BOX} ")
            if n:
                out.append(f"the {gc.name} got the 'Save failed (MEMORY)' window {n} time(s)")
        return out

    def run_to_ending(self, marks, timeout):
        """Close the plain windows on both globes until each machine opened its statistics screen. The host's saving
        screen is left alone: it writes the autosave and closes itself."""
        deadline = time.time() + timeout
        while time.time() < deadline:
            if all("StatisticsState" in pushed(gc, marks[gc.name]) for gc in self.both()):
                break
            for gc in self.both():
                if save_box_open(gc):
                    close_save_box(gc)
                elif top(gc) not in END_SCREENS + ("SlideshowState", "DebriefingState", "SaveGameState"):
                    drain(gc, "SaveGameState")
            time.sleep(0.1)
        time.sleep(HOLD_S)  # a second ending would open now

    def ending_faults(self, marks):
        bad = []
        for gc in self.both():
            opened = pushed(gc, marks[gc.name])
            counts = {s: opened.count(s) for s in END_SCREENS}
            if ending(gc) != LOST or set(counts.values()) != {1}:
                bad.append(f"{gc.name}: ending {ending(gc)} (want {LOST}), end screens opened {counts} (want one each), "
                           f"screens in order {opened}")
        return bad

    # ----- the battle -----

    def lose_the_base(self):
        """The Battleship lands and every X-COM unit dies, which ends X-COM's turn. Returns the lost base's name."""
        host, client = self.both()
        geo.slow_clock(host, client)
        bases = base_names(host)
        assert len(bases) == 1 and base_names(client) == bases, f"one base on both: {bases} {base_names(client)}"
        base = next(iter(bases))
        host.ok({"cmd": "spawn_base_assault", "base": base, "type": "STR_BATTLESHIP"})
        for gc in self.both():
            gc.ok({"cmd": "geo_set_speed", "idx": 1})
        session.briefings_to_battlescape(host, client)
        battle = session.battle_state(host)
        assert battle["missionType"] == "STR_BASE_DEFENSE", battle["missionType"]
        xcom = [u["id"] for u in battle["units"] if u["faction"] == 0 and not u["isOut"]]
        host.ok({"cmd": "battle_action", "action": "kill_units_real", "units": xcom})
        battle_end.close_host_nextturn(host)
        for gc in self.both():
            assert wait_until(lambda gc=gc: "DebriefingState" in session.states_stripped(gc), 60), (
                f"no debriefing on the {gc.name}: {session.states_stripped(gc)}")
        assert not base_names(host), f"the host still lists {base_names(host)}: the base was not lost"
        return base

    # ----- the cells of every campaign -----

    def run(self, first, wait_s, extra=None):
        host, client = self.both()
        started = time.time()
        marks = self.mark()
        base = self.lose_the_base()
        wait_until(lambda: not base_names(client), 5)
        under_debriefing = (top(client), base_names(client))
        wait_until(lambda: save_box_open(host), 0.5)
        close_save_box(host)
        if extra:
            extra()

        bad = []
        order = (host, client) if first == "host" else (client, host)
        for i, gc in enumerate(order):
            if i:
                time.sleep(wait_s)
            early = [s for s in pushed(gc, marks[gc.name]) if s in END_SCREENS]
            if top(gc) != "DebriefingState" or early:
                bad.append(f"the {gc.name} before its OK: {session.states_stripped(gc)}, end screens {early}")
            pressed = battle_end.press_ok(gc)
            if not (pressed.get("resp") or {}).get("ok"):
                bad.append(f"the {gc.name}'s OK: {pressed}")
        self.cell("debriefing_first", bad, f"the {first} pressed OK first, the other debriefing stayed up {wait_s:.0f} s "
                                           f"until its own OK")

        wait_until(lambda: not different_terms(host, client), 5)
        different = different_terms(host, client)
        left = base_names(client)
        self.run_to_ending(marks, 30)

        self.cell("no_save_box", self.no_box(marks), "no 'Save failed (MEMORY)' window on either machine")
        self.cell("no_base_left",
                  [f"the client still lists {left} after its OK (the host none)" if left else "",
                   f"the client under its debriefing: top {under_debriefing[0]}, bases {under_debriefing[1]}"
                   if under_debriefing != ("DebriefingState", set()) else ""],
                  f"{base} is gone on both, on the client under its open debriefing")
        self.cell("same_world", [f"different checksum terms (host, client): {different}" if different else ""],
                  f"equal checksums {checksum(host)}")
        reports = {gc.name: pushed(gc, marks[gc.name]).count("CoopReportState") for gc in self.both()}
        mismatch = [ln for ln in log_text(client, marks["client"]).splitlines() if "world checksum mismatch" in ln]
        self.cell("no_desync", [f"desync windows {reports}" if any(reports.values()) else "", *mismatch[:1]],
                  "no desync notice")
        self.cell("one_ending", self.ending_faults(marks), "lost on both, one ending on each")
        self.autosave_cell(started)

    def autosave_path(self):
        return os.path.join(self.host.user_dir, "xcom1", AUTOSAVE)

    def autosave_cell(self, started):
        path = self.autosave_path()
        fresh = os.path.exists(path) and os.path.getmtime(path) > started
        body = read_save(path) if fresh else {}
        names = [b.get("name") for b in body.get("bases") or []]
        self.cell("autosave", ["" if fresh else f"{AUTOSAVE} is missing or older than the battle",
                               f"it lists the bases {names}" if names else "",
                               f"monthsPassed {body.get('monthsPassed')}" if fresh and body.get("monthsPassed") != 0 else ""],
                  "written after the battle, with no base")

    # ----- the cells of the shared campaign -----

    def repair(self):
        """The client asks for the host's world again under its open debriefing."""
        host, client = self.both()
        marks = self.mark()
        before = battle_end.record(client).get("worldAdopted")
        client.ok({"cmd": "force_resync"})
        wait_until(lambda: (battle_end.record(client).get("worldAdopted") or 0) > (before or 0) or save_box_open(host), 10)
        after = battle_end.record(client).get("worldAdopted")
        self.cell("repair", [*self.no_box(marks),
                             "" if after == (before or 0) + 1 else f"worlds the client took over: {before} -> {after}",
                             f"the client lists {base_names(client)}" if base_names(client) else ""],
                  "the host sent its world without a base again and the client took it over")
        close_save_box(host)

    def to_main_menu(self):
        for gc in (self.client, self.host):
            gc.ok({"cmd": "disconnect_to_menu"})
            gc.wait_for(f"{gc.name} main menu", lambda gc=gc: top(gc) == "MainMenuState" or None, timeout=60, interval=0.1)

    def load_from_menu(self):
        host = self.host
        host.ok({"cmd": "load_save_menu", "file": AUTOSAVE})
        opened = wait_until(lambda: top(host) == "HostMenu", 30)
        time.sleep(HOLD_S)
        stack, bases, end = session.states_stripped(host), base_names(host), ending(host)
        session.click_widget_ready(host, "CANCEL")
        back = wait_until(lambda: top(host) == "MainMenuState", 10)
        self.cell("load_from_menu", ["" if opened and stack[-1] == "HostMenu" else f"no host window: {stack}",
                                     f"bases {bases}" if bases else "", f"ending {end}" if end else "",
                                     "" if back else f"CANCEL led to {session.states_stripped(host)}"],
                  "the host window opens over the campaign without a base, CANCEL goes to the main menu")

    def resume(self):
        host, client = self.both()
        marks = self.mark()
        bad = []
        try:
            session.resume_campaign(host, client, AUTOSAVE, port=str(RESUME_KEY), wait_up=False)
            self.run_to_ending(marks, 30)
            bad = self.ending_faults(marks)
            if base_names(client) or base_names(host):
                bad.append(f"bases: host {base_names(host)}, client {base_names(client)}")
        except TimeoutError as exc:
            bad.append(str(exc))
        self.cell("resume", self.no_box(marks) + bad,
                  "the client got the campaign without a base, and it ended once on both at the clock's first step")


def run_row(name, keys, first, wait_s):
    if name == "shared":
        js = shared_fixture.bring_up("last_base_battle_shared", keys)
        host, client = js.host, js.client
    else:
        host = GameClient("host", None, make_user_dir(f"last_base_battle_{name}_host"))
        client = GameClient("client", None, make_user_dir(f"last_base_battle_{name}_client"))
    row = Row(name, host, client)
    try:
        if name != "shared":
            for gc in (host, client):
                gc.spawn()
                gc.connect()
            pvp_fixture.start_pvp_campaign(host, client, str(keys[0]),
                                           alien_player="host" if name == "pvp_host_aliens" else "client")
        row.run(first, wait_s, extra=row.repair if name == "shared" else None)
        if name == "shared":
            row.to_main_menu()
            row.load_from_menu()
            row.resume()
    except Exception as exc:  # noqa: BLE001 - a lost machine or a missed step fails this campaign, the others still run
        row.failed.append(f"{name} stopped")
        print(f"FAIL {name} stopped: {type(exc).__name__}: {exc}", flush=True)
    finally:
        shutdown_clients(host, client)
    return row.failed


def main():
    wanted = sys.argv[1:] or [row[0] for row in ROWS]
    failed = []
    for name, keys, first, wait_s in ROWS:
        if name in wanted:
            t0 = time.time()
            failed += run_row(name, keys, first, wait_s)
            print(f"{name}: {time.time() - t0:.1f} s", flush=True)
    print(f"FAILED: {failed}" if failed else "PASS: a campaign that lost its last base in a battle is saved and sent on")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
