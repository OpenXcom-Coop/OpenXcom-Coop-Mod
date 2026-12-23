"""Separate campaign: a craft shot down in a dogfight is gone on both machines, with its crew.

Only the host removes a destroyed craft. Its crew escapes to the base as soldier transfers or dies with it, as the rules
say. The second player must be told: a craft is not part of the world checksum, so a lost interceptor would stay in the
second player's base for good, and a lost transport would raise a desync report for both players and make the host send
the whole campaign again.

Boots (one game pair each) and their rows. Each row opens a real dogfight for one craft and gives the craft fatal damage
on the host, as the UFO's fire does:
  escaped   stock rules, the whole crew escapes: host_interceptor, client_interceptor (no crew), host_transport,
            client_transport (a Skyranger with its starting crew).
  killed    mod Coop_CraftLost_Test, nobody escapes: host_crew_killed, client_crew_killed (the Skyrangers).
"host" and "client" name the player who owns the craft and its base.
Checks, read within APPLY_S of the craft's removal on the host: every base's crafts, the base's soldiers with their seats,
its soldier transfers with their hours, the dead soldiers and the count of crafts lost in dogfights are the host's. Then
QUIET_S with the geoscape heartbeat running: equal world checksums, no resync request and no desync report on either
machine. After a boot's last row the whole worlds are compared. "setup:" marks a row whose staging did not take.

  * PASS (exit 0): every row holds.
  * FAIL (exit 1/2): a row failed or a game process crashed.

Run:  python tools/coop_test/test_separate_craft_lost.py [escaped] [killed] [a row's name]
A row that fails can leave its craft on the second player's machine, which fails the later rows of its boot at "setup:".
Name one row to run it alone.
"""
import glob
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import geo  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402

INTERCEPTOR, SKYRANGER = "STR_INTERCEPTOR", "STR_SKYRANGER"
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_CraftLost_Test")
# "coopAutoReport" 2 (Never send): a report is still written, but its window does not stay open over the geoscape.
OPTIONS = {"coopAutoReport": 2}
FATAL = 100000      # craft damage above every craft's maximum
FIGHT_S = 30        # the dogfight window is open on the owner's machine
LOST_S = 30         # the host has closed the dogfight and removed the craft
APPLY_S = 2.0       # below the 3 s a checksum mismatch must last, so a repair cannot pass as the command's own result
QUIET_S = 5.0       # above those 3 s
BOOTS = {
    "escaped": ("sep_craft_lost", (49596, 49597, 48593), (),
                (("host_interceptor", "HostBase", INTERCEPTOR), ("client_interceptor", "ClientBase", INTERCEPTOR),
                 ("host_transport", "HostBase", SKYRANGER), ("client_transport", "ClientBase", SKYRANGER))),
    "killed": ("sep_crew_killed", (49598, 49599, 48594), (MOD,),
               (("host_crew_killed", "HostBase", SKYRANGER), ("client_crew_killed", "ClientBase", SKYRANGER)))}


def view(gc, base):
    """What a lost craft changes on one machine."""
    g = sep.geo(gc)
    p = gc.ok({"cmd": "transform_probe", "base": base})
    return {"crafts": {b["name"]: sorted([c["type"], c["id"]] for c in b["crafts"]) for b in g["bases"]},
            "soldiers": {s["id"]: [s["where"], s["craftId"]] for s in p["soldiers"]},
            "transfers": sorted([t["soldierId"], t["hours"]] for t in p["transfers"] if t["kind"] == "soldier"),
            "lost in dogfights": g["craftLostDogfight"]}


def differences(want, got):
    """The parts of two views that differ, as {part: {"host": ..., "client": ...}}; soldiers by id."""
    out = {k: {"host": want[k], "client": got[k]} for k in want if k != "soldiers" and want[k] != got[k]}
    ids = [i for i in sorted(set(want["soldiers"]) | set(got["soldiers"]))
           if want["soldiers"].get(i) != got["soldiers"].get(i)]
    if ids:
        out["soldiers"] = {"ids": ids, "host": [want["soldiers"].get(i) for i in ids],
                           "client": [got["soldiers"].get(i) for i in ids]}
    return out


def checksum(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def reports(gc):
    return len(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))


def keep_running(*gcs):
    """Both clocks at the 5 second step, popups closed."""
    for gc in gcs:
        top = ending.top(gc) or ""
        if "CoopState" in top:
            gc.cmd({"cmd": "coop_dialog_back"})
        elif top != "GeoscapeState":
            gc.cmd({"cmd": "dismiss_popup"})
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})


def shoot_down(host, client, owner, base, craft):
    """A dogfight for the craft (an Interceptor reaches its UFO, a UFO hunts down a transport), open on its owner's
    machine, then the fatal hit on the host. Returns the view of the host the moment the craft is gone there."""
    site = next(b for b in sep.geo(host)["bases"] if b["name"] == base)
    ufo = host.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                   "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                   "speed": 1, "lon": site["lon"] + 0.03, "lat": site["lat"]})["ufo_id"]

    def ufo_seen():
        keep_running(host, client)      # an open popup on the host holds back its position snapshot
        return any(u["id"] == ufo for u in sep.geo(client)["ufos"]) or None
    client.wait_for("the UFO on the second player's machine", ufo_seen, timeout=30, interval=0.1)
    now = next(u for u in sep.geo(host)["ufos"] if u["id"] == ufo)
    host.ok({"cmd": "craft_force", "base": base, "craft_id": craft["id"], "craft_type": craft["type"],
             "status": "STR_OUT", "fuel": 999999, "lowFuel": False, "lon": now["lon"], "lat": now["lat"],
             "dest": f"ufo:{ufo}" if craft["type"] == INTERCEPTOR else "base"})
    if craft["type"] != INTERCEPTOR:
        host.ok({"cmd": "set_ufo_hunt", "ufo_id": ufo, "craft_id": craft["id"], "craft_type": craft["type"]})

    def fight_open():
        keep_running(host, client)
        return any(d["visible"] and d["base"] == base and d["craftId"] == craft["id"] and d["craftType"] == craft["type"]
                   for d in owner.ok({"cmd": "dogfight_state"})["dogfights"]) or None
    owner.wait_for("dogfight window", fight_open, timeout=FIGHT_S, interval=0.1)
    host.ok({"cmd": "craft_force", "base": base, "craft_id": craft["id"], "craft_type": craft["type"], "damage": FATAL})

    def gone():
        keep_running(host, client)
        now = view(host, base)
        return now if [craft["type"], craft["id"]] not in now["crafts"][base] else None
    return host.wait_for("the craft's removal on the host", gone, timeout=LOST_S, interval=0.05)


def run_row(host, client, name, base, craft_type, escapes):
    owner = host if base == "HostBase" else client
    ev, fails = {"base": base}, []
    try:
        craft = next(c for b in sep.geo(host)["bases"] if b["name"] == base for c in b["crafts"]
                     if c["type"] == craft_type)
        start = view(host, base)
        assert start == view(client, base), f"setup: the machines differ before the loss: {differences(start, view(client, base))}"
        crew = sorted(s["id"] for s in sep.soldiers_at(host, base)
                      if s["craft"] == craft_type and s["craftId"] == craft["id"])
        assert bool(crew) == (craft_type == SKYRANGER), f"setup: crew {crew} aboard {craft}"
        for gc in (host, client):
            gc.ok({"cmd": "shared_reset_resync_stats"})
            gc.ok({"cmd": "shared_reset_stats"})
        had = {gc.name: reports(gc) for gc in (host, client)}

        after = shoot_down(host, client, owner, base, craft)
        same, secs = ending.wait_until(lambda: view(client, base) == after, APPLY_S, 0.05)
        got = view(client, base)
        fate = "transfer" if escapes else "dead"
        ev.update({"craft": [craft_type, craft["id"]], "crew": crew,
                   "host crew": sorted({after["soldiers"].get(i, ["absent"])[0] for i in crew}),
                   "client equal": same, "s": secs, "host last fail": host.ok({"cmd": "shared_stats"})["lastFail"]})
        assert all(after["soldiers"].get(i, [None])[0] == fate for i in crew) \
            and [t[0] for t in after["transfers"]] == sorted([t[0] for t in start["transfers"]] + (crew if escapes else [])) \
            and after["lost in dogfights"] == start["lost in dogfights"] + 1, f"setup: the host's crew is not '{fate}': {after}"
        if not same:
            fails.append(f"the second player's world differs from the host's: {json.dumps(differences(after, got))}")

        end = time.time() + QUIET_S
        while time.time() < end:
            keep_running(host, client)
            time.sleep(0.25)
        ev["resync"] = {gc.name: gc.ok({"cmd": "shared_resync_stats"})["requests"] for gc in (host, client)}
        ev["reports"] = {gc.name: reports(gc) - had[gc.name] for gc in (host, client)}
        ev["craft on the client after the quiet time"] = [craft_type, craft["id"]] in view(client, base)["crafts"][base]
        sums = [checksum(gc) for gc in (host, client)]
        if sums[0] != sums[1]:
            fails.append("checksum: " + json.dumps({k: [sums[0][k], sums[1].get(k)] for k in sums[0]
                                                    if sums[0][k] != sums[1].get(k)}))
        if any(ev["resync"].values()) or any(ev["reports"].values()):
            fails.append(f"desync: resync requests {ev['resync']}, reports {ev['reports']} (want none)")
    except (AssertionError, TimeoutError, RuntimeError) as e:
        fails.append(f"{type(e).__name__}: {e}")
    if any(gc.proc.poll() is not None for gc in (host, client)):
        fails.append("a game process died")
    print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    print(f"FAIL {name}: " + " | ".join(fails) if fails else f"PASS {name}", flush=True)
    return not fails


def run_boot(boot, wanted):
    """The boot's failed rows. wanted: the names given on the command line, all rows without any or with the boot's."""
    tag, ports, mods, rows = BOOTS[boot]
    if wanted and boot not in wanted:
        rows = [row for row in rows if row[0] in wanted]
    js = sep.bring_up(tag, ports, host_options=OPTIONS, client_options=OPTIONS, mods=mods)
    host, client = js.host, js.client
    failed = []
    try:
        geo.slow_clock(host, client)
        for name, base, craft_type in rows:
            if not run_row(host, client, name, base, craft_type, not mods):
                failed.append(name)
                # A repair replaces the second player's world: the next row starts after it.
                ending.wait_until(lambda: not client.ok({"cmd": "shared_resync_stats"})["pending"]
                                  and ending.geo_clean(client), 30, 0.25)
        if not failed:
            sep.assert_same_world(host, client, boot)
    finally:
        js.shutdown()
    return failed


def main():
    failed, wanted = [], sys.argv[1:]
    known = [name for boot in BOOTS for name in [boot] + [row[0] for row in BOOTS[boot][3]]]
    assert all(name in known for name in wanted), f"unknown name in {wanted}, known: {known}"
    for boot in BOOTS:
        if wanted and not {boot, *(row[0] for row in BOOTS[boot][3])} & set(wanted):
            continue
        t0 = time.time()
        failed += run_boot(boot, wanted)
        print(f"  ({boot}: {time.time() - t0:.1f} s)", flush=True)
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: a craft that is shot down is gone on both machines, with its crew")


if __name__ == "__main__":
    main()
