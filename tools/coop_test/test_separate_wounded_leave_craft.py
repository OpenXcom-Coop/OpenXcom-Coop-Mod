"""Separate campaign: a soldier wounded in a battle leaves its craft on both machines when the host closes its debriefing.

The host's debriefing OK takes every wounded soldier of the mission's base off its craft. With "Alternate craft equipment
management" on (a synced option), the soldier's equipment goes from the craft back to the base stores with it. This runs
after the host has sent its post-battle campaign, so the second player must be told. Without that, the soldier keeps its
seat and its equipment stays in the craft on the second player's machine, the world checksum disagrees, both players get a
desync report and the host sends the whole campaign again.

Rows (one boot each). In every row one soldier of a Skyranger's crew carries GEAR, is wounded in a terror mission and the
mission is aborted with the crew still aboard:
  host_craft     the host player's own craft. The host presses OK after the second player has loaded the post-battle world.
  client_craft   the second player's own craft, so the command names a base the host player does not own.
  early_ok       as host_craft, but the host presses OK while the second player still holds the world it has received and not
                 loaded (hold_world_adopt). The change must land on the world it loads afterwards.
Checks after the host's OK, each read within APPLY_S: the soldier is off the craft, the base stores and the craft's items
are the host's. Then QUIET_S with the geoscape heartbeat running: equal world checksums, no resync request and no desync
report on either machine. "setup:" marks a row whose staging did not take (for example: the host's OK moved no gear).

  * PASS (exit 0): every row holds.
  * FAIL (exit 1/2): a row failed or a game process crashed.

Run:  python tools/coop_test/test_separate_wounded_leave_craft.py [host_craft] [client_craft] [early_ok]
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
import session  # noqa: E402

SKYRANGER = "STR_SKYRANGER"
GEAR = {"STR_GRENADE": 2, "STR_SMOKE_GRENADE": 1}   # one 1x1 belt place each, in every starting base's stores
WOUND_HP = 5
# "coopAutoReport" 2 (Never send): a report is still written, but its window does not stay open over the geoscape.
OPTIONS = {"oxceAlternateCraftEquipmentManagement": True, "coopAutoReport": 2,
           "battleXcomSpeed": 2, "battleAlienSpeed": 2}
BATTLE_S = 180      # both machines in the battle after the landing's YES
ADOPT_S = 30        # the second player has received / loaded the post-battle world
APPLY_S = 2.0       # below the 3 s a checksum mismatch must last, so a repair cannot pass as the command's own result
QUIET_S = 5.0       # above those 3 s
ROWS = {"host_craft": ("sep_wound_host", (49511, 49512, 48511), "HostBase", False),
        "client_craft": ("sep_wound_client", (49513, 49514, 48512), "ClientBase", False),
        "early_ok": ("sep_wound_early", (49515, 49516, 48513), "HostBase", True)}


def view(gc, base, craft_id, soldier):
    """What the wounded soldier's exit changes on one machine: its craft, the base stores, the craft's items."""
    r = gc.ok({"cmd": "base_report", "base": base})
    craft = next(c for c in r["crafts"] if c["id"] == craft_id and c["type"] == SKYRANGER)
    return {"seat": next(s["craftId"] for s in sep.soldiers_at(gc, base) if s["id"] == soldier),
            "stores": {k: v for k, v in r["storage"].items() if v}, "craft": {k: v for k, v in craft["items"].items() if v}}


def moved(before, after):
    """{item: change} of one item list."""
    d = {k: after.get(k, 0) - before.get(k, 0) for k in sorted(set(before) | set(after))}
    return {k: v for k, v in d.items() if v}


def checksum(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def reports(gc):
    return len(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip")))


def give_gear(host, client, owner, base, craft_id):
    """One crew soldier with GEAR in its equipment layout and aboard again, so its gear is in the craft on both
    machines. The owner seats it with the normal command. Returns the soldier's id."""
    crew = [s for s in sep.soldiers_at(host, base) if s.get("craft") == SKYRANGER and s["craftId"] == craft_id]
    names = [s["name"] for s in sep.soldiers_at(host, base)]
    soldier = next(s for s in crew if sum(s["name"] in n for n in names) == 1)
    sid = soldier["id"]

    def seat(on):
        owner.ok({"cmd": "craft_assign", "base": base, "craft_id": craft_id, "craft_type": SKYRANGER,
                  "soldier_id": sid, "on": on})
        want = craft_id if on else -1
        for gc in (host, client):
            gc.wait_for(f"soldier {sid} seat {want}", lambda gc=gc: view(gc, base, craft_id, sid)["seat"] == want or None,
                        timeout=30, interval=0.1)

    seat(False)
    before = view(host, base, craft_id, sid)["craft"]
    for gc in (client, host):
        for item, qty in GEAR.items():
            gc.ok({"cmd": "give_items", "base": base, "item": item, "count": qty})
            r = gc.ok({"cmd": "give_layout", "base": base, "item": item, "slot": "belt", "qty": qty,
                       "name": soldier["name"]})
            assert (r["given"], r["entries"]) == (1, qty), f"setup: give_layout {item} on {gc.name}: {r}"
    seat(True)
    views = [view(gc, base, craft_id, sid) for gc in (host, client)]
    assert views[0] == views[1], f"setup: the machines differ before the battle: {views}"
    assert moved(before, views[0]["craft"]) == GEAR, f"setup: the gear is not in the craft: {before} -> {views[0]['craft']}"
    return sid


def fight(host, client, owner, sid, early):
    """The mission: land, wound the soldier on both machines, abort. Ends with both debriefings open, the host's OK not
    pressed."""
    sep.fly_to_new_site(host, client, owner)
    owner.ok({"cmd": "confirm_landing"})
    for gc in (host, client):
        gc.wait_for("in the battle", lambda gc=gc: session.battle_state(gc).get("inBattle") or None,
                    timeout=BATTLE_S, interval=0.25)
    assert session.drive_both_to_tactical(host, client), (
        f"setup: tactical not reached: {session.states(host)} {session.states(client)}")
    unit = next(u for u in session.battle_state(host)["units"] if u.get("soldierId") == sid)
    ending.both(host, client, {"cmd": "battle_set_unit_state", "unit": unit["id"], "health": unit["health"] - WOUND_HP})
    if early:
        client.ok({"cmd": "hold_world_adopt", "on": True})
    voters = session.abort_voters(host, client)
    host.ok({"cmd": "battle_action", "action": "abort"})
    host.wait_for("abort dialog", lambda: session.has_state(host, "AbortMissionState") or None, timeout=30, interval=0.1)
    host.ok({"cmd": "dismiss_popup"})
    session.abort_answers(host, voters, (client,))
    for gc in (host, client):
        gc.wait_for("debriefing", lambda gc=gc: ending.top(gc) == "DebriefingState" or None,
                    timeout=ending.DEBRIEF_S, interval=0.1)
    key = "worldHeld" if early else "worldAdopted"
    client.wait_for(f"post-battle world ({key})", lambda: ending.record(client).get(key) or None,
                    timeout=ADOPT_S, interval=0.1)


def run_row(name):
    tag, ports, base, early = ROWS[name]
    js = sep.bring_up(tag, ports, host_options=OPTIONS, client_options=OPTIONS)
    host, client = js.host, js.client
    owner = host if base == "HostBase" else client
    ev, fails = {"base": base}, []
    try:
        geo.slow_clock(host, client)
        craft_id = next(c["id"] for b in sep.geo(host)["bases"] if b["name"] == base
                        for c in b["crafts"] if c["type"] == SKYRANGER)
        sid = ev["soldier"] = give_gear(host, client, owner, base, craft_id)
        fight(host, client, owner, sid, early)
        before = view(host, base, craft_id, sid)
        assert before["seat"] == craft_id, f"setup: the soldier is off the craft before the host's OK: {before}"
        for gc in (host, client):
            gc.ok({"cmd": "shared_reset_resync_stats"})
            gc.ok({"cmd": "shared_reset_stats"})

        pressed = ending.press_ok(host)
        reached, screens = ending.drain(host, interval=0.05)
        assert reached, f"setup: the host did not reach its geoscape: {pressed} {screens} {ending.stack(host)}"
        after = view(host, base, craft_id, sid)
        ev["host"] = {"seat": after["seat"], "stores": moved(before["stores"], after["stores"]),
                      "craft": moved(before["craft"], after["craft"])}
        assert after["seat"] == -1 and ev["host"]["stores"] == GEAR, f"setup: the host's OK moved no gear: {ev['host']}"
        if early:
            time.sleep(1.0)     # the host's command reaches the second player while the world still waits there
            assert not ending.record(client).get("worldAdopted"), "setup: the world was loaded during the hold"
            client.ok({"cmd": "hold_world_adopt", "on": False})
            client.wait_for("post-battle world", lambda: ending.record(client).get("worldAdopted") or None,
                            timeout=ADOPT_S, interval=0.02)

        same, secs = ending.wait_until(lambda: view(client, base, craft_id, sid) == after, APPLY_S, 0.05)
        got = view(client, base, craft_id, sid)
        ev["client"] = {"seat": got["seat"], "s": secs, "stores vs host": moved(after["stores"], got["stores"]),
                        "craft vs host": moved(after["craft"], got["craft"])}
        ev["sent"] = ending.record(host).get("unassignWoundedIds")
        ev["host last fail"] = host.ok({"cmd": "shared_stats"})["lastFail"]
        if got["seat"] != -1:
            fails.append(f"seat: the wounded soldier {sid} is still on craft {got['seat']} on the second player's machine")
        if got["stores"] != after["stores"]:
            fails.append(f"stores: the second player's differ from the host's by {ev['client']['stores vs host']}")
        if got["craft"] != after["craft"]:
            fails.append(f"craft items: the second player's differ from the host's by {ev['client']['craft vs host']}")

        ctx = {}
        ok1, left, _ = ending.client_ok_through_followups(client, ctx, "clientOk")
        if not left:
            fails.append(f"the second player did not reach its geoscape: {ok1} {ending.stack(client)}")
        time.sleep(QUIET_S)
        ev["resync"] = {gc.name: gc.ok({"cmd": "shared_resync_stats"})["requests"] for gc in (host, client)}
        ev["reports"] = {gc.name: reports(gc) for gc in (host, client)}
        sums = [checksum(gc) for gc in (host, client)]
        if sums[0] != sums[1]:
            fails.append(f"checksum: host {sums[0]} client {sums[1]}")
        if any(ev["resync"].values()) or any(ev["reports"].values()):
            fails.append(f"desync: resync requests {ev['resync']}, reports {ev['reports']} (want none)")
        if not fails:
            sep.assert_same_world(host, client, name)
    except (AssertionError, TimeoutError, RuntimeError) as e:
        fails.append(f"{type(e).__name__}: {e}")
    finally:
        if any(gc.proc.poll() is not None for gc in (host, client)):
            fails.append("a game process died")
        js.shutdown()
    print(f"EVIDENCE {name}: {json.dumps(ev, sort_keys=True, default=str)}", flush=True)
    print(f"FAIL {name}: " + " | ".join(fails) if fails else f"PASS {name}", flush=True)
    return not fails


def main():
    names = sys.argv[1:] or list(ROWS)
    failed = []
    for name in names:
        t0 = time.time()
        if not run_row(name):
            failed.append(name)
        print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    if failed:
        print("FAIL rows: " + ", ".join(failed))
        sys.exit(1)
    print("PASS: a wounded soldier leaves its craft on both machines")


if __name__ == "__main__":
    main()
