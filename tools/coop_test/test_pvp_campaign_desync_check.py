"""PvP campaign: a real desync is still reported and repaired, and a battle's wounded soldier makes none, in both layouts.

The second player's machine compares its world with the checksum on the host's heartbeat. It holds that check back while
a new campaign is on its way to it and, after a battle, until the world the host sends then has arrived. Both waits must
end in a PvP campaign, or no desync would be noticed for the rest of it.

The battle also checks a change the host makes after it has sent that world: its debriefing OK takes the wounded soldiers
off their craft, and with "Alternate craft equipment management" on (set here) their equipment goes back to the base
stores. One soldier of the landing craft carries equipment and is wounded in the battle.

Layouts (one boot each):
  host_xcom    the host plays X-COM, the client plays the aliens (game mode 2)
  host_aliens  the host plays the aliens, the client plays X-COM (game mode 3)

Points, in this order; at each one the client's copy of the X-COM funds is changed:
  start   the new campaign is up
  battle  X-COM won a battle and both machines are back on the globe
  rejoin  the client's process died, a new one joined the running campaign and the host pressed RESUME
  resume  the host saved, both left to the main menu, the host loaded that save and the client joined
Cells per point:
  <point>-quiet     no desync was reported or repaired since the point before
  <point>-noticed   the client compares the worlds and counts the mismatch
  <point>-repaired  the client asked once, the host sent its world once, both worlds are equal and both players are on
                    the globe again
  <point>-reports   each machine wrote exactly one report
Cell of the battle, before its other cells:
  battle-wounded    after the host's debriefing OK the wounded soldier is off the craft and its equipment is in the base
                    stores on the host, and the client has the same without a repair. host_xcom: the client has loaded the
                    world after the battle before that OK. host_aliens: it has received that world and not loaded it.
A PvP save is never a hotseat campaign:
  hotseat-window    the window the loaded save opens hosts online and offers no hotseat
  hotseat-pause     in the resumed campaign the host's pause menu has CO-OP and no HOTSEAT button

Run:  py -3 tools/coop_test/test_pvp_campaign_desync_check.py [layout ...]
Exit 0 = every cell passes; 2 = failure.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as BES  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import test_campaign_battle_gm2 as GM2  # noqa: E402
from harness import GameClient, make_user_dir  # noqa: E402
from test_pvp_host_aliens_battle_saves import both_to_globe, kill_aliens  # noqa: E402
from test_separate_world_checksum import NO_REPORT_WINDOW, STREAM_LINE, checksum, released, resync  # noqa: E402
from test_separate_wounded_leave_craft import GEAR, SKYRANGER, WOUND_HP, give_gear, moved, view  # noqa: E402
from test_slow_link_no_false_desync import log_times, reports  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

# layout: (game mode, the player on the aliens, lobby key, reload key)
LAYOUTS = {"host_xcom": (2, "client", "53431", "53432"),
           "host_aliens": (3, "host", "53433", "53434")}
POINT = (0.35, 0.10)        # the landing site, from the X-COM base
SEED = 1
BOGUS_FUNDS = 12345
SAVE = "pvp_desync_check.sav"
OPTIONS = dict(NO_REPORT_WINDOW, oxceAlternateCraftEquipmentManagement=True)
BASE = "XcomBase"
WAIT_PLAYERS = 62           # the host's "waiting for players" dialog
NOTICE_S, REPAIR_S, REPORT_S, GLOBE_S, APPLY_S = 15, 30, 10, 60, 10
CELLS = [f"{p}-{c}" for p in ("start", "battle", "rejoin", "resume") for c in ("quiet", "noticed", "repaired", "reports")]
CELLS += ["battle-wounded", "hotseat-window", "hotseat-pause"]


class Layout:
    def __init__(self, name):
        self.name = name
        self.gamemode, self.alien, self.key, self.reload_key = LAYOUTS[name]
        self.done = {}
        self.host = self.boot("host")
        self.client = self.boot("client")

    def boot(self, who):
        # Never send: a report is still written, but its window does not stay open over the globe.
        name = who.split("_")[0]
        return GameClient(name, None, make_user_dir(f"pvp_desync_{self.name}_{who}", options=OPTIONS))

    def cell(self, name, ok, detail):
        self.done[name] = bool(ok)
        print(f"{'PASS' if ok else 'FAIL'} {self.name} {name}: {detail}", flush=True)
        return ok

    def sent(self):
        return len(log_times(self.host, STREAM_LINE))

    def mark(self):
        """Count from here: the reports and repairs up to the next point must be the ones it makes."""
        for gc in (self.host, self.client):
            gc.ok({"cmd": "shared_reset_resync_stats"})
        self.seen = reports(self.host), reports(self.client)

    def globe(self, what):
        ok, secs, screens = both_to_globe(self.host, self.client, GLOBE_S)
        if not ok:
            raise RuntimeError(f"{what}: not both on the globe within {GLOBE_S} s (host {session.states(self.host)}, "
                               f"client {session.states(self.client)}, closed {screens})")

    # ------------------------------------------------------------ the check
    def desync(self, point):
        host, client = self.host, self.client
        geo.slow_clock(host, client)
        new = reports(host) - self.seen[0], reports(client) - self.seen[1]
        asked = resync(host)["requests"], resync(client)["requests"]
        same, _ = BES.wait_until(lambda: checksum(host) == checksum(client), 10)
        self.cell(f"{point}-quiet", same and new == (0, 0) and asked == (0, 0),
                  f"new reports (host, client) {new}, repairs {asked}, worlds equal {same}")
        self.mark()
        sent, funds = self.sent(), checksum(host)["chkFunds"]
        client.ok({"cmd": "set_funds", "value": BOGUS_FUNDS})
        got = checksum(client)["chkFunds"]
        if got != BOGUS_FUNDS or funds == BOGUS_FUNDS:
            raise RuntimeError(f"{point}: the client's funds are {got}, the host's {funds}: no desync was made")
        noticed, secs = BES.wait_until(lambda: resync(client)["mismatches"] >= 1, NOTICE_S, 0.1)
        self.cell(f"{point}-noticed", noticed, f"mismatches {resync(client)['mismatches']} after {secs} s "
                  f"(client funds {got}, host funds {funds})")

        def repaired():
            return (checksum(client) == checksum(host) and released(client)
                    and "GeoscapeState" in session.states(client)[-1] and "GeoscapeState" in session.states(host)[-1])
        ok, secs = BES.wait_until(repaired, REPAIR_S, 0.2)
        h, c, worlds = resync(host), resync(client), self.sent() - sent
        self.cell(f"{point}-repaired", ok and (h["requests"], c["requests"], worlds) == (1, 1, 1)
                  and not c["pending"] and not c["gaveUp"],
                  f"repaired {ok} after {secs} s, requests host {h['requests']} client {c['requests']}, worlds sent {worlds}, "
                  f"client funds {checksum(client)['chkFunds']}")

        def written():
            return reports(host) - self.seen[0], reports(client) - self.seen[1]
        BES.wait_until(lambda: written() == (1, 1), REPORT_S, 0.2)
        self.cell(f"{point}-reports", written() == (1, 1), f"new reports (host, client) {written()} (want one each)")
        self.mark()

    # ------------------------------------------------------------ the points
    def start(self):
        for gc in (self.host, self.client):
            gc.spawn()
            gc.connect()
        gm = PF.start_pvp_campaign(self.host, self.client, self.key, alien_player=self.alien)
        sides = [gc.ok({"cmd": "coop_sides"}) for gc in (self.host, self.client)]
        want = [self.alien == "host", self.alien == "client"]
        if gm != self.gamemode or [s.get("playsAliens") for s in sides] != want or not all(s.get("oneWorld") for s in sides):
            raise RuntimeError(f"start: game mode {gm}, sides {sides}")
        self.seen = 0, 0

    def battle(self):
        """X-COM lands with two soldiers, one is wounded, every alien dies, X-COM ends its turn; both debriefings closed,
        the host's first."""
        host, client = self.host, self.client
        xcom = host if self.alien == "client" else client
        x = next(b for b in xcom.ok({"cmd": "geo_state"})["bases"] if b.get("name") == BASE)
        craft = next(c["id"] for c in x["crafts"] if c["type"] == SKYRANGER)
        self.land_two(xcom, craft)
        sid = give_gear(host, client, xcom, BASE, craft)
        if xcom is host:
            GM2.to_battle(host, client, POINT[0], SEED, {}, boot=False)
        else:
            PF.stage_landing_host(host, client, x, POINT)
            client.ok({"cmd": "set_seed", "seed": SEED})
            client.ok({"cmd": "confirm_landing"})
            for gc in (host, client):
                gc.wait_for("in battle", lambda gc=gc: session.battle_state(gc).get("inBattle") or None, timeout=60,
                            interval=0.1)
        session.briefings_to_battlescape(host, client)
        unit = next((u for u in session.battle_state(host)["units"] if u.get("soldierId") == sid), None)
        if not unit:
            raise RuntimeError(f"battle: soldier {sid}, who carries the equipment, did not land")
        BES.both(host, client, {"cmd": "battle_set_unit_state", "unit": unit["id"], "health": unit["health"] - WOUND_HP})
        early = xcom is client      # the host presses its OK while the client still holds the world it has received
        if early:
            client.ok({"cmd": "hold_world_adopt", "on": True})
        killed = kill_aliens(host, client)
        xcom.ok({"cmd": "battle_action", "action": "end_turn_button"})
        BES.close_host_nextturn(host)
        if not BES.wait_until(lambda: "DebriefingState" in BES.stack(host), BES.DEBRIEF_S)[0]:
            raise RuntimeError(f"battle: no debriefing on the host (stack {BES.stack(host)}, {killed})")
        if not BES.wait_until(lambda: BES.record(client).get("worldHeld" if early else "worldAdopted"), 60, 0.1)[0]:
            raise RuntimeError(f"battle: the client never got the world after the battle ({BES.record(client)})")
        self.host_ok_wounded(craft, sid, early)
        BES.wait_until(lambda: BES.press_ok(client)["pressed"], 20)
        self.globe("battle")

    def land_two(self, xcom, craft):
        """Only the two soldiers with the lowest ids stay aboard, on both machines."""
        def aboard(gc):
            return sorted(s["id"] for s in sep.soldiers_at(gc, BASE) if s.get("craft") == SKYRANGER and s["craftId"] == craft)
        crew = aboard(xcom)
        for sid in crew[2:]:
            xcom.ok({"cmd": "craft_assign", "base": BASE, "craft_id": craft, "craft_type": SKYRANGER, "soldier_id": sid,
                     "on": False})
        for gc in (self.host, self.client):
            gc.wait_for("two soldiers aboard", lambda gc=gc: aboard(gc) == crew[:2] or None, timeout=30, interval=0.1)

    def host_ok_wounded(self, craft, sid, early):
        """The host's debriefing OK, and what it changes for the wounded soldier on both machines."""
        host, client = self.host, self.client
        before = view(host, BASE, craft, sid)
        pressed = BES.wait_until(lambda: BES.press_ok(host)["pressed"], 20)[0]
        after = view(host, BASE, craft, sid)
        if early:
            time.sleep(1.0)     # the host's message reaches the client while the world still waits there
            if BES.record(client).get("worldAdopted"):
                raise RuntimeError("battle: the client loaded the world during the hold")
            client.ok({"cmd": "hold_world_adopt", "on": False})
        same, secs = BES.wait_until(lambda: BES.record(client).get("worldAdopted")
                                    and view(client, BASE, craft, sid) == after, APPLY_S, 0.05)
        got, asked = view(client, BASE, craft, sid), resync(client)["requests"]
        put = moved(before["stores"], after["stores"])
        self.cell("battle-wounded", pressed and before["seat"] == craft and after["seat"] == -1 and put == GEAR
                  and same and asked == 0,
                  f"soldier {sid} on the host: craft {before['seat']} -> {after['seat']}, stores {put}; on the client after "
                  f"{secs} s: craft {got['seat']}, stores vs host {moved(after['stores'], got['stores'])}, craft items vs host "
                  f"{moved(after['craft'], got['craft'])}, repairs {asked}")

    def rejoin(self):
        self.client.kill()
        self.host.wait_for("the host's wait dialog after the client died", lambda: (
            self.host.ok({"cmd": "coop_dialog_info"}).get("code") == WAIT_PLAYERS) or None, timeout=60, interval=0.2)
        c = self.client = self.boot("client_rejoin")
        c.spawn()
        c.connect()
        session.keep_waiting(self.host)
        c.ok({"cmd": "join_tcp", "ip": "127.0.0.1", "port": self.key, "player": "ClientPlayer"})

        def held():
            for gc in (self.host, c):  # the "player joined" popup on both, closed as a player would
                if session.has_state(gc, "Profile"):
                    # top: a press while the world loads would close the LoadGameState over the client's Profile
                    gc.cmd({"cmd": "profile_ok", "top": True})
            return (session.has_state(c, "CoopState") and not session.has_state(self.host, "Profile")
                    and self.host.ok({"cmd": "get_coop"}).get("resumeAck")) or None
        PF.wait_joined(self.host, c, "the new client loaded the world and waits for the host", held)
        session.press_back_when_shown(self.host, "host RESUME", codes=(60, WAIT_PLAYERS))
        self.globe("rejoin")
        self.seen = self.seen[0], 0

    def resume(self):
        host, client = self.host, self.client
        host.ok({"cmd": "save_game", "file": SAVE})
        for gc in (client, host):
            gc.ok({"cmd": "disconnect_to_menu"})
            gc.wait_for("main menu", lambda gc=gc: "MainMenuState" in session.states(gc)[-1] or None, timeout=60,
                        interval=0.2)
        host.ok({"cmd": "load_save_menu", "file": SAVE})
        host.wait_for("the loaded save's window", lambda: "HostMenu" in session.states(host)[-1] or None, timeout=60,
                      interval=0.2)
        session.wait_widget_ready(host, "cancel")
        hm, shown = host.ok({"cmd": "host_menu_state"}), self.texts()
        self.cell("hotseat-window", hm["controlsVisible"] and hm["visibilityOptions"]
                  and not any("HOTSEAT" in t for t in shown + hm["visibilityOptions"]),
                  f"online controls {hm['controlsVisible']}, options {hm['visibilityOptions']}, shown {shown}")
        session.click_widget_ready(host, "cancel")
        host.wait_for("main menu", lambda: "MainMenuState" in session.states(host)[-1] or None, timeout=60, interval=0.2)
        session.resume_campaign(host, client, SAVE, port=self.reload_key)
        self.globe("resume")

    def texts(self):
        return [w["text"] for w in self.host.ok({"cmd": "list_widgets"})["widgets"] if w.get("visible") and w.get("text")]

    def pause_menu(self):
        session.click_widget_ready(self.host, "options")
        self.host.wait_for("pause menu", lambda: "PauseState" in session.states(self.host)[-1] or None, timeout=10)
        session.wait_widget_ready(self.host, "cancel")
        shown = self.texts()
        self.cell("hotseat-pause", "CO-OP" in shown and "HOTSEAT" not in shown, f"shown {shown}")
        session.click_widget_ready(self.host, "cancel")

    def run(self):
        t0 = time.time()
        try:
            for point in ("start", "battle", "rejoin", "resume"):
                getattr(self, point)()
                self.desync(point)
                print(f"  ({self.name} {point}: {time.time() - t0:.1f} s since the start)", flush=True)
            self.pause_menu()
        except Exception as e:  # noqa: BLE001 - every cell not reached fails below
            print(f"[ERROR] {self.name}: {type(e).__name__}: {e}", flush=True)
        finally:
            alive = all(gc.proc and gc.proc.poll() is None for gc in (self.host, self.client))
            for gc in (self.host, self.client):
                gc.shutdown()
        if not alive:
            print(f"FAIL {self.name}: a game process died", flush=True)
        return [f"{self.name} {c}" for c in CELLS if not self.done.get(c)] + ([] if alive else [f"{self.name} process"])


def main():
    names = sys.argv[1:] or list(LAYOUTS)
    t0, failed = time.time(), []
    for name in names:
        failed += Layout(name).run()
    print(f"\n==== PvP campaign desync check ({time.time() - t0:.1f} s) ====")
    if failed:
        print("FAIL: " + ", ".join(failed))
        sys.exit(2)
    print("PASS: in both layouts a real desync is reported and repaired at every point, a wounded soldier leaves its craft on "
          "both machines, and a PvP save is no hotseat campaign")


if __name__ == "__main__":
    main()
