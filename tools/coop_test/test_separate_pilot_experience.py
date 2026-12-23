"""Separate campaign: the experience a pilot gains by shooting down a UFO is on both machines.

Only the host runs a dogfight. When the UFO goes down it raises the pilot's firing, reactions and bravery and counts the
gain in the soldier's daily dogfight experience. The second player must be told at once: soldier stats are part of the
world checksum, so a difference that lasts 3 seconds raises a desync report for both players and makes the host send the
whole campaign again. The next day step would carry the stats too, but that can be a whole day away.

One boot with the mod Coop_SoldierEffects_Test (the Avenger has one pilot seat, a pilot always gains experience). Each row
opens a real dogfight for an Avenger with one soldier aboard. Its owner attacks, and the first hit brings the UFO down:
  host_pilot    the host's Avenger and soldier at the host's base
  client_pilot  the second player's Avenger and soldier at the second player's base
Checks, read within APPLY_S of the gain on the host: every soldier of every base has the host's stats and daily dogfight
experience. Then QUIET_S with the geoscape heartbeat running: equal world checksums, no resync request and no desync
report on either machine. After the last row the whole worlds are compared. "setup:" marks a row whose staging did not
take, or in which the day changed (the day step would hide a missing result).

  * PASS (exit 0): every row holds.
  * FAIL (exit 1/2): a row failed or a game process crashed.

Run:  python tools/coop_test/test_separate_pilot_experience.py [host_pilot] [client_pilot]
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

AVENGER, CANNON = "STR_AVENGER", "STR_CANNON_UC"
MOD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_SoldierEffects_Test")
TAG, PORTS = "sep_pilot_xp", (49584, 49585, 48584)
# "coopAutoReport" 2 (Never send): a report is still written, but its window does not stay open over the geoscape.
OPTIONS = {"coopAutoReport": 2}
GAIN = {"firing": 1, "reactions": 1, "bravery": 10}     # one shot-down UFO at 100 % (DogfightState)
FIGHT_S = 60        # the dogfight window is open on the owner's machine
CRASH_S = 120       # the Avenger has closed in and hit the UFO
APPLY_S = 2.0       # below the 3 s a checksum mismatch must last, so a repair cannot pass as the command's own result
QUIET_S = 5.0       # above those 3 s
ROWS = {"host_pilot": "HostBase", "client_pilot": "ClientBase"}


def view(gc):
    """Every base soldier's training, recovery and dogfight state on one machine, by soldier id."""
    soldiers = gc.ok({"cmd": "soldier_carry"})["soldiers"]
    out = {s["id"]: s for s in soldiers}
    assert len(out) == len(soldiers), f"setup: a soldier id repeats on {gc.name}: {sorted(s['id'] for s in soldiers)}"
    return out


def differences(want, got):
    """The soldier fields that differ, as {id: {field: [host, client]}}."""
    out = {}
    for i in sorted(set(want) | set(got)):
        a, b = want.get(i, {}), got.get(i, {})
        if a != b:
            out[i] = {k: [a.get(k), b.get(k)] for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)}
    return out


def gained(before, after):
    """What a soldier gained: its stats, and the count in its daily dogfight experience."""
    return ({k: after["stats"][k] - before["stats"][k] for k in GAIN},
            {k: after["dogfight"][k] - before["dogfight"][k] for k in GAIN})


def checksum(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def resyncs(*gcs):
    return {gc.name: gc.ok({"cmd": "shared_resync_stats"})["requests"] for gc in gcs}


def reports(gc):
    return len(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))


def day(gc):
    t = sep.geo(gc)["time"]
    return [t["year"], t["month"], t["day"]]


def keep_running(*gcs):
    """Both clocks at the 5 second step, popups closed."""
    for gc in gcs:
        top = ending.top(gc) or ""
        if "CoopState" in top:
            gc.cmd({"cmd": "coop_dialog_back"})
        elif top != "GeoscapeState":
            gc.cmd({"cmd": "dismiss_popup"})
        gc.cmd({"cmd": "geo_set_speed", "idx": 0})


def man_avenger(host, client, base):
    """An armed Avenger at the base with one of its owner's soldiers aboard, the same on both machines."""
    ids = {gc.name: gc.ok({"cmd": "spawn_craft", "type": AVENGER, "weapon": CANNON, "base": base})["craft_id"]
           for gc in (client, host)}
    assert len(set(ids.values())) == 1, f"setup: craft ids {ids}"
    craft = ids[host.name]
    pilot = min(s["id"] for s in sep.soldiers_at(host, base) if not s["craft"])
    for gc in (client, host):
        gc.ok({"cmd": "assign_crew", "soldier_id": pilot, "craft_id": craft, "craft_type": AVENGER})
        crew = [s["id"] for s in sep.soldiers_at(gc, base) if s["craft"] == AVENGER and s["craftId"] == craft]
        assert crew == [pilot], f"setup: crew {crew} on {gc.name}, want {[pilot]}"
    return craft, pilot


def shoot_down(host, client, owner, base, craft, pilot):
    """The Avenger's dogfight, open on its owner's machine; the owner attacks until the UFO is down. Returns the host's
    view the moment the pilot has gained experience there."""
    site = next(b for b in sep.geo(host)["bases"] if b["name"] == base)
    ufo = host.ok({"cmd": "spawn_ufo", "type": "STR_MEDIUM_SCOUT", "mission": "STR_ALIEN_RESEARCH",
                   "region": "STR_NORTH_AMERICA", "race": "STR_SECTOID", "trajectory": "P0", "state": "flying",
                   "speed": 1, "lon": site["lon"] + 0.03, "lat": site["lat"]})["ufo_id"]
    # One more hit takes the UFO over the half of its damage at which it crashes.
    full = host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": 0})["damageMax"]
    host.ok({"cmd": "set_ufo_damage", "ufo_id": ufo, "damage": full // 2})

    def ufo_seen():
        keep_running(host, client)      # an open popup on the host holds back its position snapshot
        return any(u["id"] == ufo for u in sep.geo(client)["ufos"]) or None
    client.wait_for("the UFO on the second player's machine", ufo_seen, timeout=30, interval=0.1)
    now = next(u for u in sep.geo(host)["ufos"] if u["id"] == ufo)
    # spawn_craft filled the tank. Fuel above the maximum would go back to the host's stores as elerium.
    host.ok({"cmd": "craft_force", "base": base, "craft_id": craft, "craft_type": AVENGER, "status": "STR_OUT",
             "lon": now["lon"], "lat": now["lat"], "dest": f"ufo:{ufo}"})

    def fight_open():
        keep_running(host, client)
        return any(d["visible"] and d["base"] == base and d["craftId"] == craft and d["craftType"] == AVENGER
                   for d in owner.ok({"cmd": "dogfight_state"})["dogfights"]) or None
    owner.wait_for("dogfight window", fight_open, timeout=FIGHT_S, interval=0.1)
    before = view(host)[pilot]

    def pilot_gained():
        owner.cmd({"cmd": "dogfight_action", "action": "aggressive", "craft_id": craft, "ufo_id": ufo})
        keep_running(host, client)
        now = view(host)
        return now if now[pilot]["dogfight"] != before["dogfight"] else None
    return host.wait_for("the pilot's experience on the host", pilot_gained, timeout=CRASH_S, interval=0.05)


def run_row(host, client, name, base):
    owner = host if base == "HostBase" else client
    ev, fails = {"base": base}, []
    try:
        craft, pilot = man_avenger(host, client, base)
        start = view(host)
        assert start == view(client), f"setup: the machines differ before the fight: {differences(start, view(client))}"
        for gc in (host, client):
            gc.ok({"cmd": "shared_reset_resync_stats"})
            gc.ok({"cmd": "shared_reset_stats"})
        had = {gc.name: reports(gc) for gc in (host, client)}
        today = day(host)

        after = shoot_down(host, client, owner, base, craft, pilot)
        same, secs = ending.wait_until(lambda: view(client) == after, APPLY_S, 0.05)
        got, early = view(client), resyncs(host, client)
        ev.update({"craft": craft, "resync at the gain": early, "pilot": pilot, "owner": start[pilot]["owner"], "s": secs, "client equal": same,
                   "host [stats, daily experience]": gained(start[pilot], after[pilot]),
                   "client [stats, daily experience]": gained(start[pilot], got[pilot]),
                   "host last fail": host.ok({"cmd": "shared_stats"})["lastFail"]})
        assert gained(start[pilot], after[pilot]) == (GAIN, GAIN), f"setup: the host's pilot gained {ev}"
        assert not any(early.values()), f"setup: the worlds differed before the gain: resync requests {early}"
        if not same:
            fails.append("the second player's soldiers differ from the host's [host, client]: "
                         + json.dumps(differences(after, got)))

        end = time.time() + QUIET_S
        while time.time() < end:
            keep_running(host, client)
            time.sleep(0.25)
        ev["resync"] = resyncs(host, client)
        ev["reports"] = {gc.name: reports(gc) - had[gc.name] for gc in (host, client)}
        assert day(host) == today, f"setup: the day changed from {today} to {day(host)}"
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


def main():
    wanted = sys.argv[1:] or list(ROWS)
    assert all(name in ROWS for name in wanted), f"unknown name in {wanted}, known: {list(ROWS)}"
    js = sep.bring_up(TAG, PORTS, host_options=OPTIONS, client_options=OPTIONS, mods=(MOD,))
    host, client = js.host, js.client
    failed = []
    try:
        geo.slow_clock(host, client)
        for name in wanted:
            if not run_row(host, client, name, ROWS[name]):
                failed.append(name)
                # A repair replaces the second player's world: the next row starts after it.
                ending.wait_until(lambda: not client.ok({"cmd": "shared_resync_stats"})["pending"]
                                  and ending.geo_clean(client), 30, 0.25)
        if not failed:
            sep.assert_same_world(host, client, "after the last row")
    finally:
        js.shutdown()
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: a pilot's experience from a dogfight is the same on both machines")


if __name__ == "__main__":
    main()
