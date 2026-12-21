"""PvP campaign: natural UFO spawning on the geoscape.

In PvP, alien missions should spawn naturally as the geoscape sim runs.
The alien-controlling machine should see UFOs (forced detection).
The XCOM player should see them via radar.

This test advances time and checks for UFOs in geo_state, WITHOUT
using spawn_ufo (which force-creates a UFO bypassing the sim).

Validates (both gm2 host=XCOM and gm3 host=alien):
  1. Natural UFOs appear as time advances (no spawn_ufo involved).
  2. Both machines observe UFOs as the geoscape sim runs.
  3. On a held host clock, the client holds exactly the host's real UFOs as replicas
     (coop false, the host's coop id and unique id): both modes play on the host's one
     world.
  4. At a held-host check where the host holds at least one UFO, every client UFO is a
     replica of a host UFO and the client holds none of its own (none is a precondition:
     the cell fails blocked when no check saw a host UFO).

Both machines load mods/Coop_GlobeRadar_Test: every base's access lift is also
a radar that covers the whole globe and always detects. The host then detects
each natural UFO at its first 30-minute check, wherever its mission sent it, and
the detection window holds the host's clock while that UFO is alive. With the
stock radar alone the set checks saw a live UFO only when one passed near the
base or happened to be up when a skip settled, which some boots never gave.

UFOs are transient, so detection runs at the MAX time step and gates on
the UNION of coop UFO ids each machine EVER sees across the window -- never
on an instantaneous count, which can sample the gap between two UFOs and
fail nondeterministically (the original flake: the peer saw UFOs while the
host's one-shot count read 0 a moment too early).

Run:  python tools/coop_test/test_pvp_campaign_ufo_spawn.py
Exit 0 = pass; 2 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, LAND_LON, LAND_LAT
import session
import geo

PORT = "48001"
MOD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_GlobeRadar_Test")


def _states(gc):
    return [s.replace("class OpenXcom::", "")
            for s in gc.cmd({"cmd": "get_state"})["states"]]


def _has(gc, name):
    return any(name in s for s in _states(gc))


def _geo(gc):
    return gc.ok({"cmd": "geo_state"})


def _fail(fails, msg):
    print(f"  FAIL {msg}")
    fails.append(msg)


def test_natural_ufo_spawn(fails, alien_player, expect_mode):
    tag = f"gm{expect_mode}_{alien_player}"
    print(f"\n--- natural UFO spawn {tag} ---")

    host = GameClient("host", 48984, make_user_dir(f"pvp_nufo_{tag}_host", mods=[MOD_DIR]))
    client = GameClient("client", 48985, make_user_dir(f"pvp_nufo_{tag}_client", mods=[MOD_DIR]))
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()

        # ---- campaign bringup ----
        host.ok({"cmd": "open_new_game", "mode": "coop"})
        host.wait_for("diff", lambda: _has(host, "NewGameState"))
        host.ok({"cmd": "newgame_ok"})
        host.wait_for("hostw", lambda: _has(host, "HostMenu"))
        host.ok({"cmd": "host_tcp", "server":"TestSrv","port":PORT,"player":"HostPlayer"})
        host.wait_for("lobby", lambda: _has(host, "LobbyMenu"))

        client.ok({"cmd":"join_tcp","ip":"127.0.0.1","port":PORT,"player":"ClientPlayer"})
        client.wait_for("lobby", lambda: _has(client, "LobbyMenu"), timeout=120)
        for gc in (host, client):
            gc.wait_for("popup", lambda g=gc: _has(g, "Profile"))
            gc.ok({"cmd":"profile_ok"})
        host.wait_for("eligible", lambda: host.cmd({"cmd":"lobby_state"}).get("startEligible") or None)
        host.wait_for("START CAMPAIGN shown",
                      lambda: host.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None, timeout=10)

        ls = host.cmd({"cmd": "lobby_state"})
        names = ls.get("players", [])
        want = "ClientPlayer" if alien_player == "client" else "HostPlayer"
        for i, n in enumerate(names):
            if want in n:
                r = host.ok({"cmd":"lobby_set_team","row":i,"team":"Alien"})
                gm = r["gamemode"]
                break
        if gm != expect_mode:
            _fail(fails, f"{tag}: expected {expect_mode}, got {gm}")
            return

        session.start_campaign_via_button(host)

        xcom_gc = host if alien_player == "client" else client
        xcom_gc.wait_for("XCOM base placement screen", lambda: _has(xcom_gc, "BuildNewBaseState") or None, timeout=60)
        if _has(xcom_gc, "BuildNewBaseState"):
            xcom_gc.ok({"cmd":"place_first_base","lon":LAND_LON,"lat":LAND_LAT,"name":"XcomBase"})
        time.sleep(2)
        session.press_back_when_shown(host, "host BEGIN", codes=(60, 62))  # once the wait dialog shows its button

        for gc, label in ((host,"host"),(client,"client")):
            gc.wait_for(f"{label} geoscape",
                lambda g=gc: _has(g, "GeoscapeState") and not _has(g, "CoopState"),
                timeout=120, interval=1.0)
            if not _has(gc, "GeoscapeState") or _has(gc, "CoopState"):
                _fail(fails, f"{tag}: {label} not on geoscape")
                return
        print(f"PASS {tag}: both on geoscape")

        # ---- baseline: no UFOs (game just started) ----
        h0 = _geo(host)
        c0 = _geo(client)
        hufos0 = len(h0.get("ufos", []))
        cufos0 = len(c0.get("ufos", []))
        print(f"    baseline UFOs: host={hufos0} client={cufos0}")

        # ---- advance time to let alien missions spawn ----
        # Roll the month first (triggers determineAlienMissions for month 1).
        # In gm3, no_bases blocked the initial month-0 mission generation.
        # After the month rolls with our fix, missions should appear.
        print("    rolling month to trigger mission generation...")
        mp0 = _geo(host).get("monthsPassed", -1)
        geo.slow_clock(host, client)
        host.ok({"cmd": "set_geo_day", "day": 28, "hour": 12})

        t0 = time.time()
        rolled = False
        while time.time() - t0 < 180:
            try:
                geo.skip_ingame_time(host, client, minutes=60 * 24 * 2,
                                     speed_idx=5, real_timeout=60)
            except Exception:
                break
            if _geo(host).get("monthsPassed", mp0) > mp0:
                rolled = True
                break
        if rolled:
            print(f"    month rolled: mp {mp0} -> {_geo(host)['monthsPassed']}")
            # Drain popups after month roll (a few passes is enough; the UFO
            # accumulation loop below also auto-drains every tick).
            for gc in (host, client):
                for _ in range(4):
                    geo.drain_popups(gc)
                    time.sleep(0.2)
                gc.cmd({"cmd": "dismiss_popup"})

        # ---- advance at MAX speed and ACCUMULATE natural-UFO sightings ----
        # Natural UFOs are transient: each spawns, flies, may land, then leaves.
        # At the max time step (speed 5 = one game-DAY per tick) a single
        # instantaneous count can fall in the gap between two UFOs and read 0 even
        # though the alien sim IS producing them - that was the flake (the peer saw
        # UFOs while the host's one-shot count sampled a moment too early, so the
        # gate failed nondeterministically). The detection must survive the MAX
        # step, so keep speed 5 and gate on the UNION of coop UFO ids each machine
        # has EVER seen across the window, not on a UFO being airborne at one exact
        # instant. hufos0/cufos0 are the (zero) baselines captured above.
        print("    advancing (max speed) + accumulating UFO sightings...")
        host_seen, client_seen = set(), set()

        def _harvest():
            for gc, seen in ((host, host_seen), (client, client_seen)):
                for u in _geo(gc).get("ufos", []):
                    seen.add(u["coopId"])

        # Each machine's own-sim UFO creation counter. research_probe's `ids` are SavedGame's id counters;
        # AlienMission::spawnUfo takes one STR_UFO_UNIQUE id per UFO it creates and a peer's mirror takes none, so
        # its rise is exact - a zero means no UFO was created, never a harvest that fell between two UFOs (one
        # max-speed skip spans ~5 game days).
        def _made(gc):
            return gc.ok({"cmd": "research_probe", "names": [], "tail": 0}).get("ids", {}).get("STR_UFO_UNIQUE", 1)

        made0 = {"host": _made(host), "client": _made(client)}

        # The set check runs after every skip, BEFORE the drain, while the host's sim is held: a kept
        # UfoDetectedState on its top, or speed 0 (skip_ingame_time's settle). Sampled after the drain, both clocks
        # run at speed 5 (settle cannot slow a machine under a popup) and the two reads land at different game
        # times. The host's sim makes the UFOs in both modes (gm2 X-COM host, gm3 alien host), so its real UFOs must
        # all be mirrored on the client; at least one check must see a live UFO (gm3's X-COM client creates none).
        # The globe radar (MOD_DIR) makes the host detect every UFO its sim creates while that UFO is alive, so the
        # first new UFO ends a skip on a held host with the UFO up, and that check is never empty.
        checked = {"nonempty": 0, "bad": None}
        # The client is a replica of the host's one world in both modes. At each held-host check where the host
        # holds a UFO: every client UFO is a replica (coop false) with a unique id the host holds, so the client
        # holds none of its own.
        owned = {"reads": 0, "bad": None, "last": None}

        def _client_set():
            # every client UFO, by (coop id, unique id); a display copy (coop true) gets unique id -1 so it never
            # matches.
            cu = _geo(client).get("ufos", [])
            return {(u["coopId"], u["uniqueId"] if not u["coop"] else -1) for u in cu}

        def _host_set():
            hu = [u for u in _geo(host).get("ufos", []) if not u["coop"]]
            return {(u["coopId"], u["uniqueId"]) for u in hu}

        def _own_check():
            host_unique = {u["uniqueId"] for u in _geo(host).get("ufos", [])}
            if not host_unique:
                return
            deadline = time.time() + 5.0   # the snapshot's transit; the held host does not change
            while True:
                cu = _geo(client).get("ufos", [])
                own = [(u["id"], u["uniqueId"], u["coop"]) for u in cu
                       if u["coop"] or u["uniqueId"] not in host_unique]
                if not own or time.time() > deadline:
                    break
                time.sleep(0.25)
            owned["reads"] += 1
            owned["last"] = {"host": sorted(host_unique), "client": sorted(u["uniqueId"] for u in cu)}
            if own and owned["bad"] is None:
                owned["bad"] = (sorted(host_unique), own)

        def _set_check():
            deadline = time.time() + 5.0   # the snapshot's transit; the held host does not change
            while True:
                hreal = _host_set()
                cmir = _client_set()
                if hreal == cmir or time.time() > deadline:
                    break
                time.sleep(0.25)
            if hreal != cmir:
                if checked["bad"] is None:
                    checked["bad"] = (hreal, cmir)
            elif hreal:
                checked["nonempty"] += 1
            print(f"    set check: host real {sorted(hreal)} client {sorted(cmir)}")
            _own_check()

        ufo_popup = geo.popup("UfoDetectedState")  # a detection holds the clock; harvest it
        _harvest()
        roll_mp = _geo(host).get("monthsPassed", 0)
        start_min = geo.game_minutes(host) or 0
        t0 = time.time()
        while time.time() - t0 < 240:
            try:
                r = geo.skip_ingame_time(host, client, minutes=60 * 6,
                                         speed_idx=5, real_timeout=30, interest=ufo_popup)
            except Exception:
                break
            _harvest()
            _set_check()
            if r.get("hit") or r["settled"]["hit"]:   # settle keeps a late popup
                # A UfoDetectedState held its machine's clock with the UFO (or its mirror) alive, so the harvest
                # above saw it; close it on both and go on.
                for gc in (host, client):
                    geo.drain_popups(gc)
            # Stop as soon as BOTH machines have a natural UFO: the host's own sim created one, and the client
            # observed one or its own sim created one.
            if _made(host) > made0["host"] and (client_seen or _made(client) > made0["client"]) and checked["nonempty"]:
                break
            now_min = geo.game_minutes(host) or start_min
            # Hard caps so an unlucky seed still terminates AND we never sit long
            # enough to cross the next month-end (avoids the month-end base-defense
            # UAF): stop after ~20 game-days or if a 2nd month rolls.
            if now_min - start_min > 20 * 24 * 60:
                break
            if _geo(host).get("monthsPassed", roll_mp) > roll_mp:
                break

        hseen, cseen = len(host_seen), len(client_seen)
        made = {"host": _made(host) - made0["host"], "client": _made(client) - made0["client"]}
        print(f"    UFO sightings accumulated: host={hseen} client={cseen}; created by each own sim "
              f"(STR_UFO_UNIQUE): host={made['host']} client={made['client']}")

        if made["host"] > 0:
            print(f"PASS {tag}: host's own sim created {made['host']} natural UFO(s) at max time step "
                  f"(seen ids={sorted(host_seen)})")
        else:
            _fail(fails, f"{tag}: the host's own sim created no natural UFO over the window "
                         f"(STR_UFO_UNIQUE {made0['host']} unchanged; seen ids={sorted(host_seen)})")

        if cseen > 0 or made["client"] > 0:
            print(f"PASS {tag}: client observed natural UFO(s) at max time step "
                  f"(seen {cseen}, its own sim created {made['client']})")
        else:
            _fail(fails, f"{tag}: no natural UFOs ever observed on client over the window "
                         f"(seen 0, its own sim created 0)")

        # (1) both modes: the client (the alien player in gm2, X-COM in gm3) is a replica of the host's one world
        # and generates no UFO of its own. Read at held-host checks where the host holds at least one UFO
        # (_own_check): every client UFO is coop false with a unique id the host holds. A unique id the host never
        # had marks a UFO of the client's own; coop true marks a display copy, which a replica never holds.
        if owned["bad"] is not None:
            hu, own = owned["bad"]
            _fail(fails, f"{tag}: client UFOs that are not replicas of a host UFO: {own} (host unique ids {hu})")
        elif not owned["reads"]:
            _fail(fails, f"{tag}: blocked: no held-host check saw the host hold a UFO, so the client's UFOs were "
                         f"never read against one")
        else:
            print(f"PASS {tag}: client has zero self-generated UFOs ({owned['reads']} check(s) with the host "
                  f"holding a UFO; last: host unique ids {owned['last']['host']}, client {owned['last']['client']})")

        # (2) both modes: every real UFO of the host's sim must be held on the client. Checked in the loop
        # above on a held host (_set_check); joined on coopId (gm2: and uniqueId), see _client_set.
        if checked["bad"] is not None:
            hreal, cmir = checked["bad"]
            _fail(fails, f"{tag}: UFO set mismatch on a held host: "
                         f"host_only={hreal - cmir}, client_only={cmir - hreal}")
        elif not checked["nonempty"]:
            _fail(fails, f"{tag}: no set check saw a live UFO (vacuous)")
        else:
            print(f"PASS {tag}: UFO sets match on a held host ({checked['nonempty']} non-empty check(s))")

        # Check that host is still on geoscape (dismiss any alerts)
        for gc, label in ((host, "host"), (client, "client")):
            for _ in range(10):
                st = _states(gc)
                if st and "GeoscapeState" in st[-1]:
                    break
                gc.cmd({"cmd": "dismiss_popup"})
                time.sleep(0.3)
            if st and "GeoscapeState" in st[-1]:
                print(f"PASS {tag}: {label} on geoscape after time advance")
            else:
                _fail(fails, f"{tag}: {label} not on geoscape: {st[-3:]}")

    except Exception as e:
        print(f"[ERROR] {tag}: {e}")
        _fail(fails, str(e))
    finally:
        host.shutdown()
        client.shutdown()


def main():
    fails = []
    test_natural_ufo_spawn(fails, "client", 2)
    test_natural_ufo_spawn(fails, "host", 3)

    print("\n==== PvP campaign natural UFO spawn summary ====")
    if fails:
        for f in fails:
            print(f"  FAIL {f}")
        sys.exit(2)
    print("  both gamemodes: natural UFOs appear after month roll")
    sys.exit(0)


if __name__ == "__main__":
    main()
