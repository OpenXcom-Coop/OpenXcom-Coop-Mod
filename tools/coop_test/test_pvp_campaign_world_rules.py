"""PvP campaign world rules.

PvP campaigns are stored with campaign type Separate. Both game modes play on
the host's one world, the client holding a replica of it:

  gm3 (host = aliens, client = X-COM):
    - the X-COM client is a replica of the host's world;
    - the starting soldiers are owned by the X-COM player (the client's seat)
      on both machines, not the unowned PvP id;
    - the client's starting craft crew is not trimmed to a per-player quota;
    - no single-world profile/wallet is applied to the PvP world;
    - research the X-COM player starts at its base runs in the host's world
      and makes progress: the start is a command to the host, read once the
      host has applied it.
  gm2 (host = X-COM, client = aliens):
    - the alien client's copy of the X-COM base is the real base with X-COM's
      facilities, its finished radar among them, so the alien side's radar
      circle for that base is X-COM's (drawn once the base is shown to it).

Run:  py -3 tools/coop_test/test_pvp_campaign_world_rules.py
Exit 0 = pass, 2 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import geo
import pvp_fixture as PVP

PORT_GM3 = "52190"
PORT_GM2 = "52191"
RADARS = ("STR_SMALL_RADAR_SYSTEM", "STR_LARGE_RADAR_SYSTEM", "STR_HYPERWAVE_DECODER")  # stock radar facilities


def _fail(fails, msg):
    print(f"  FAIL {msg}")
    fails.append(msg)


def _base(gc, name):
    for base in gc.ok({"cmd": "geo_state"})["bases"]:
        if base["name"] == name:
            return base
    return None


def _soldiers(gc, base_name):
    for base in gc.ok({"cmd": "get_soldiers"})["bases"]:
        if base["name"] == base_name:
            return base["soldiers"]
    return []


def check_gm3_client_world(fails):
    print("\n--- gm3: host = aliens, client = X-COM ---")
    host = GameClient("host", 52890, make_user_dir("pvp_rules3_host"))
    client = GameClient("client", 52891, make_user_dir("pvp_rules3_client"))
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        gm = PVP.start_pvp_campaign(host, client, PORT_GM3, alien_player="host")
        if gm != 3:
            _fail(fails, f"expected gamemode 3, got {gm}")
            return

        coop = client.ok({"cmd": "get_coop"})
        print(f"    client get_coop: serverOwner={coop.get('serverOwner')} "
              f"gamemode={coop.get('gamemode')} "
              f"campaignReplica={coop.get('campaignReplica')} "
              f"separateWorld={coop.get('separateWorld')} "
              f"localSeat={coop.get('localSeat')}")
        if coop.get("campaignReplica") is not True:
            _fail(fails, f"gm3 client is not a replica of the host's world: "
                         f"campaignReplica {coop.get('campaignReplica')!r}")
        else:
            print("PASS gm3 replica: the X-COM client is a replica of the host's world")
        xcom_seat = coop.get("localSeat")

        # ---- starting crew is the template crew, not a per-player quota ----
        roster = _soldiers(client, "XcomBase")
        on_craft = [s for s in roster if s.get("craft")]
        off_craft = [s for s in roster if not s.get("craft")]
        print(f"    client XcomBase soldiers={len(roster)} on craft={len(on_craft)} "
              f"owners={sorted({s['owner'] for s in roster})} "
              f"coop={sorted({s['coop'] for s in roster})}")
        if not on_craft:
            _fail(fails, "no starting soldier is on a craft; crew check is vacuous")
        elif off_craft:
            _fail(fails, f"gm3 client starting crew was trimmed: {len(off_craft)} "
                         f"of {len(roster)} soldiers lost their craft seat")
        else:
            print("PASS gm3 crew: every starting soldier keeps its craft seat")
        host_roster = _soldiers(host, "XcomBase")
        owners = {label: sorted({s["owner"] for s in r}) for label, r in (("host", host_roster), ("client", roster))}
        print(f"    soldier owners {owners} (the X-COM player's seat {xcom_seat})")
        if not isinstance(xcom_seat, int) or xcom_seat == 999 or not host_roster \
                or any(o != [xcom_seat] for o in owners.values()):
            _fail(fails, f"gm3 starting soldiers are not owned by the X-COM player (seat {xcom_seat!r}): "
                         f"owners {owners}, host soldiers {len(host_roster)}")
        else:
            print(f"PASS gm3 soldiers: the starting soldiers are owned by the X-COM player (seat {xcom_seat}) "
                  f"on both machines ({len(host_roster)} on the host, {len(roster)} on the client)")

        # ---- no single-world player wallet in PvP ---------------------------
        for gc, label in ((host, "host"), (client, "client")):
            report = gc.ok({"cmd": "month_report"})
            print(f"    {label} month_report playerFunds={report.get('playerFunds')} "
                  f"funds={report.get('funds')}")
            if report.get("playerFunds"):
                _fail(fails, f"gm3 {label} has Separate player wallets in PvP: "
                             f"{report.get('playerFunds')}")

        # ---- X-COM research runs in the host's world -----------------------
        topics = client.ok({"cmd": "available_research", "base": "XcomBase"})["topics"]
        if not topics:
            _fail(fails, "gm3 client has no available research topic")
            return
        topic = topics[0]
        r = client.cmd({"cmd": "research_start", "topic": topic,
                        "scientists": 10, "base": "XcomBase"})
        print(f"    client research_start {topic}: {r}")

        # The start is a command to the host: read once the host's world runs the
        # project and the client's replica shows it.
        def _research(gc):
            return {p["name"]: p["spent"] for p in (_base(gc, "XcomBase") or {}).get("research", [])}
        try:
            host.wait_for(f"host applies research {topic}",
                          lambda: topic in _research(host) or None, timeout=10, interval=0.1)
            client.wait_for(f"client replica shows research {topic}",
                            lambda: topic in _research(client) or None, timeout=10, interval=0.1)
        except Exception as e:
            _fail(fails, f"research {topic} did not start in the host's world and on the gm3 client: "
                         f"host {_research(host)}, client {_research(client)} ({e})")
            return
        before = _research(client)
        geo.skip_ingame_time(host, client, minutes=60 * 24 * 3,
                             speed_idx=5, real_timeout=120)
        geo.slow_clock(host, client)
        after = _research(client)
        # A project's cost is rolled at 50-150 % of the rule's (STR_LASER_WEAPONS:
        # 50), so 10 scientists can finish it inside the 3 days. A finished project
        # leaves the list; its discovery is progress too.
        done = client.ok({"cmd": "is_researched", "topic": topic})["researched"]
        host_done = host.ok({"cmd": "is_researched", "topic": topic})["researched"]
        print(f"    client research spent: {before.get(topic)} -> {after.get(topic)} "
              f"(completed={done}; host {_research(host).get(topic)}, completed={host_done})")
        if not done and after.get(topic, 0) <= before.get(topic, 0):
            _fail(fails, "gm3 X-COM research made no progress over 3 in-game days "
                         f"({before} -> {after})")
        else:
            print("PASS gm3 research: X-COM research progressed in the host's world, shown on the client")

        # The alien host holds the X-COM client's real base in its one world, so no mirror radar is left to read.
        # The alien player owns no base in the one world, so the X-COM client's base list holds no alien copy to hide.
    except Exception as e:
        print(f"[ERROR] gm3: {e!r}")
        _fail(fails, repr(e))
    finally:
        host.shutdown()
        client.shutdown()


def check_gm2_alien_radar(fails):
    print("\n--- gm2: host = X-COM, client = aliens ---")
    host = GameClient("host", 52892, make_user_dir("pvp_rules2_host"))
    client = GameClient("client", 52893, make_user_dir("pvp_rules2_client"))
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        gm = PVP.start_pvp_campaign(host, client, PORT_GM2, alien_player="client")
        if gm != 2:
            _fail(fails, f"expected gamemode 2, got {gm}")
            return

        def facilities(base):
            return sorted((f["type"], f["x"], f["y"], f["buildTime"]) for f in (base or {}).get("facilities", []))
        real = _base(host, "XcomBase")
        radars = [f for f in facilities(real) if f[0] in RADARS and f[3] == 0]
        if not radars:
            _fail(fails, f"gm2 premise: the host's XcomBase has no finished radar ({facilities(real)})")
            return
        copy = client.wait_for(
            "X-COM base on the alien client",
            lambda: _base(client, "XcomBase"), timeout=60, interval=0.5)
        # The base arrives whole with the host's world.
        deadline = time.time() + 30
        while time.time() < deadline and facilities(copy) != facilities(real):
            time.sleep(1.0)
            copy = _base(client, "XcomBase")
        print(f"    client copy: coopBase={copy.get('coopBase')} "
              f"coopIcon={copy.get('coopIcon')} coopBaseId={copy.get('coopBaseId')} "
              f"facilities={facilities(copy)}; host coopBaseId={real.get('coopBaseId')} radars={radars}")
        if copy.get("coopIcon") or copy.get("coopBaseId") != real.get("coopBaseId")                 or facilities(copy) != facilities(real):
            _fail(fails, "gm2 alien client's copy of the X-COM base is not the real base with X-COM's radar: "
                         f"coopIcon {copy.get('coopIcon')} coopBaseId {copy.get('coopBaseId')} (host "
                         f"{real.get('coopBaseId')}) facilities {facilities(copy)} (host {facilities(real)})")
        else:
            print("PASS gm2 radar: the alien side's copy of the X-COM base holds X-COM's radar")
    except Exception as e:
        print(f"[ERROR] gm2: {e!r}")
        _fail(fails, repr(e))
    finally:
        host.shutdown()
        client.shutdown()


def main():
    fails = []
    check_gm3_client_world(fails)
    check_gm2_alien_radar(fails)
    print("\n==== PvP world rules summary ====")
    if fails:
        for f in fails:
            print(f"  FAIL {f}")
        sys.exit(2)
    print("  PvP world rules hold in both game modes")
    sys.exit(0)


if __name__ == "__main__":
    main()
