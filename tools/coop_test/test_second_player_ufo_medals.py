"""A pilot's shot down UFOs, and the medals they give, are the same on both machines.

When a craft shoots down a UFO, the game counts the UFO and its damage in the diary of the pilot. Only the host runs the
fight. Each machine gives the medals of the month's end from its own copy of the diary, when its player closes the
monthly report. So the second player's machine needs the two counts, also when the pilot gained no experience.

Two campaigns, Shared and Separate, with the test mod Coop_UfoMedal_Test: the Avenger has one pilot, a pilot gains no
experience, one medal needs one shot down UFO and one needs one point of UFO damage. Steps:
  host_pilot    an Avenger with a soldier of the host shoots down a UFO
  client_pilot  the same with a soldier of the second player (Separate: at its own base)
                within APPLY_S of the count on the host: both counts and the score points of the month are equal
  rejoin        separate only: the second player's game ends and a new one joins; the counts are still equal
  medals        the month ends, both players close the report: each pilot has both medals once on both machines, nobody
                else has one, and both machines showed the medals window
  late          shared only: a fight is minimized when the next month ends. The host closes its report and shoots the
                UFO down while the second player still reads its own report: when that is closed too, both machines have
                the UFO in the diary and neither has a medal for it
  late_medals   the month after: that pilot has both medals once on both machines
No resync may be requested and no desync report written.

One PASS or FAIL line per step. "setup:" marks a step whose staging did not take. Exit 0 only when every step passes.

Run:  python tools/coop_test/test_second_player_ufo_medals.py [shared] [separate]
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402
import test_second_player_month_scores as scores_test  # noqa: E402
from harness import shutdown_clients  # noqa: E402

AVENGER, WEAPON = "STR_AVENGER", "STR_PLASMA_BEAM_UC"      # its range keeps the fights short
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_UfoMedal_Test")
COUNT_MEDAL, DAMAGE_MEDAL = "STR_COOP_UFO_MEDAL_TEST", "STR_COOP_UFO_DAMAGE_MEDAL_TEST"
PORTS = {"shared": (0, 0, 48668), "separate": (0, 0, 48669)}
REPORT, MEDALS = "MonthlyReportState", "CommendationState"
FIGHT_S, CRASH_S = 60, 120
APPLY_S = 2.0


def diary(gc, soldier):
    """(UFOs shot down, their damage, [(medal, level)]) of a soldier."""
    d = gc.ok({"cmd": "soldier_record", "id": soldier})["records"][0]["diary"]
    return d["ufosShotDown"], d["ufosDamage"], sorted((c["type"], c["level"]) for c in d["commendations"])


def diaries(gc):
    return {s["id"]: diary(gc, s["id"]) for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


class Medals(scores_test.Run):
    """The month and rejoin steps come from the score test; this campaign has its own mod."""

    mod = MOD

    def __init__(self, mode):
        super().__init__(mode)
        self.port = str(PORTS[mode][2])
        self.tag = f"ufo_medals_{mode}"
        self.pilots = []

    def boot(self):
        js = shared_fixture.bring_up(self.tag, PORTS[self.mode], mods=(MOD,), host_options=scores_test.OPTIONS,
                                     client_options=scores_test.OPTIONS,
                                     campaign_mode="shared" if self.mode == "shared" else "coop")
        self.host, self.client = js.host, js.client
        geo.slow_clock(self.host, self.client)
        self.dirs = [self.host.user_dir, self.client.user_dir]

    def close_popups(self):
        for gc in self.both():
            geo.drain_popups(gc)
            gc.cmd({"cmd": "geo_set_speed", "idx": 0})

    def man_avenger(self, seat):
        """An armed Avenger with one soldier of this seat aboard, the same on both machines."""
        rosters = self.host.ok({"cmd": "get_soldiers"})["bases"]
        free = [(bool(s["craft"]), s["id"], b["name"]) for b in rosters for s in b["soldiers"]
                if s["owner"] == seat and s["id"] not in self.pilots]
        assert free, f"setup: seat {seat} has no soldier left: {rosters}"
        _, pilot, base = min(free)      # one without a craft if there is one
        ids = [gc.ok({"cmd": "spawn_craft", "type": AVENGER, "weapon": WEAPON, "base": base})["craft_id"]
               for gc in self.both()]
        assert ids[0] == ids[1], f"setup: craft ids {ids}"
        for gc in self.both():
            gc.ok({"cmd": "assign_crew", "soldier_id": pilot, "craft_id": ids[0], "craft_type": AVENGER})
        return base, ids[0], pilot

    def fight(self, seat):
        """The Avenger reaches a UFO that the next hit brings down. Returns (owner's machine, craft, ufo, pilot)."""
        base, craft, pilot = self.man_avenger(seat)
        owner = self.both()[seat]
        site = next(b for b in self.host.ok({"cmd": "geo_state"})["bases"] if b["name"] == base)
        ufo = self.host.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                            "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                            "speed": 1, "lon": site["lon"] + 0.03, "lat": site["lat"]})["ufo_id"]
        full = self.host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": 0})["damageMax"]
        self.host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": full // 2})

        def seen():
            self.close_popups()
            return any(u["id"] == ufo for u in self.client.ok({"cmd": "geo_state"})["ufos"]) or None
        self.client.wait_for("the UFO on the second player's machine", seen, timeout=30, interval=0.1)
        now = next(u for u in self.host.ok({"cmd": "geo_state"})["ufos"] if u["id"] == ufo)
        self.host.ok({"cmd": "craft_force", "base": base, "craft_id": craft, "craft_type": AVENGER, "status": "STR_OUT",
                      "lon": now["lon"], "lat": now["lat"], "dest": f"ufo:{ufo}"})

        def opened():
            self.close_popups()
            return any(d["visible"] and d["craftId"] == craft and d["craftType"] == AVENGER
                       for d in owner.ok({"cmd": "dogfight_state"})["dogfights"]) or None
        owner.wait_for("the dogfight window", opened, timeout=FIGHT_S, interval=0.1)
        return owner, craft, ufo, pilot

    def shoot(self, owner, craft, ufo, pilot, closing=True):
        had = diary(self.host, pilot)[0]

        def counted():
            owner.cmd({"cmd": "dogfight_action", "action": "aggressive", "craft_id": craft, "ufo_id": ufo})
            if closing:
                self.close_popups()
            return diary(self.host, pilot)[0] > had or None
        self.host.wait_for("the shot down UFO in the pilot's diary on the host", counted, timeout=CRASH_S, interval=0.1)

    def compare_diaries(self, step, holds, extra=()):
        """Both machines' diaries within APPLY_S; holds(host's) is what the host must show for the step to count."""
        t0 = time.time()
        while True:
            a, b = diaries(self.host), diaries(self.client)
            if a == b or time.time() - t0 > APPLY_S:
                break
            time.sleep(0.05)
        print(f"EVIDENCE {self.mode} {step}: "
              + json.dumps({"pilots": self.pilots, "host": {i: a.get(i) for i in self.pilots},
                            "second player": {i: b.get(i) for i in self.pilots}, "s": round(time.time() - t0, 2)}),
              flush=True)
        fails = [] if holds(a) else [f"setup: the host's diaries {({i: a.get(i) for i in self.pilots})}"]
        if a != b:
            fails.append(f"diaries differ {({i: (a.get(i), b.get(i)) for i in sorted(set(a) | set(b)) if a.get(i) != b.get(i)})}")
        self.verdict(step, fails + list(extra))

    def shot_down(self, step, seat):
        owner, craft, ufo, pilot = self.fight(seat)
        self.pilots.append(pilot)
        self.shoot(owner, craft, ufo, pilot)
        self.compare_diaries(step, lambda d: d[pilot][0] == 1 and d[pilot][1] > 0)
        self.compare(step + "_points")

    def windows(self, cursors):
        return [[t for op, t, _ in geo._read_coop_ui(gc, cursors[gc.name])[0] if op == "push" and t == MEDALS]
                for gc in self.both()]

    def medals(self, step):
        self.to_report()
        cursors = {gc.name: geo._log_cursor(gc) for gc in self.both()}
        geo.slow_clock(self.host, self.client)
        for gc in self.both():
            geo.drain_popups(gc)
        geo.wait_both_ready(self.host, self.client)
        shown = self.windows(cursors)
        both_medals = [(DAMAGE_MEDAL, 0), (COUNT_MEDAL, 0)]
        self.compare_diaries(
            step, lambda d: all(d[i][2] == (both_medals if i in self.pilots else []) for i in d),
            [] if shown == [[MEDALS], [MEDALS]] else [f"medal windows (host, second player): {shown}, want one each"])

    def late(self):
        owner, craft, ufo, pilot = self.fight(0)
        self.pilots.append(pilot)
        for gc in self.both():
            gc.cmd({"cmd": "dogfight_action", "action": "minimize", "craft_id": craft, "ufo_id": ufo})
        self.to_report()
        geo.slow_clock(self.host, self.client)
        geo.drain_popups(self.host)
        self.host.cmd({"cmd": "dogfight_action", "action": "restore", "craft_id": craft, "ufo_id": ufo})
        self.shoot(owner, craft, ufo, pilot, closing=False)
        reading = geo.top_state(self.client).split("::")[-1]
        time.sleep(1)

        def on_the_globe():
            # the craft stands at the fallen UFO, and a landing question that nobody answers comes back every 5 seconds
            self.close_popups()
            return geo.both_ready(self.host, self.client) or None
        self.host.wait_for("both players on the globe", on_the_globe, timeout=90, interval=0.1)
        self.compare_diaries("late", lambda d: d[pilot][0] == 1 and d[pilot][2] == [],
                             [] if reading == REPORT else [f"setup: the second player was on {reading}"])

    def play(self):
        self.shot_down("host_pilot", 0)
        self.shot_down("client_pilot", 1)
        if self.mode == "separate":
            self.rejoin()
            self.compare_diaries("rejoin_counts", lambda d: all(d[i][0] == 1 for i in self.pilots))
        self.medals("medals")
        if self.mode == "shared":
            self.late()
            self.medals("late_medals")
        self.no_desync()


def main(wanted):
    assert all(mode in PORTS for mode in wanted), f"unknown mode in {wanted}, known: {list(PORTS)}"
    failed = []
    for mode in wanted:
        t0, run = time.time(), Medals(mode)
        try:
            run.boot()
            run.play()
        except (AssertionError, TimeoutError, RuntimeError) as e:
            run.verdict("played to the end", [f"{type(e).__name__}: {str(e)[:900]}"])
        finally:
            if hasattr(run, "host"):
                shutdown_clients(run.host, run.client)
        print(f"{mode}: {round(time.time() - t0, 1)} s, failed steps {run.failed}", flush=True)
        failed += [f"{mode} {step}" for step in run.failed]
    if failed:
        print("FAIL: " + ", ".join(failed))
        return 1
    print("PASS: a pilot's shot down UFOs and medals are the same on both machines")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(PORTS)))
