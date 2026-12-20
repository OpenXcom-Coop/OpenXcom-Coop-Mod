"""test_site_marker_ids.py: two mission sites with different markers share one id, and both machines keep both.

SavedGame::getId counts a mission site's id per marker name (the site gets getId(deployment->getMarkerName())), so
the first site of every marker gets id 1. X-Piratez has many site markers. The co-op replica matched sites by id
alone: the client kept ONE site for the two (each snapshot rewrote it from both in turn), the world checksum read
sites host=2 replica=1 and kept asking for resyncs, the client's alert for the second site showed the first one,
and a craft order for the second site resolved to the first.

ONE boot, SHARED campaign, the Coop_SiteMarker_Test mod on both machines (a site deployment with its own marker):

  SITES     the host places a detected terror site (marker STR_TERROR_SITE) and an undetected outpost site
            (marker STR_COOP_TEST_OUTPOST_SITE). Premise: both get id 1.
            PASS: the client holds both, each at the host's position.
  ALERT     both clocks run until the host's hourly scan detects the outpost and raises its alert.
            PASS: the client's alert shows the outpost (id 1, its marker).
  CRAFT     the client orders the Skyranger to the outpost.
            PASS: on both machines the craft's destination is the outpost.
  CHECKSUM  PASS: the client logged no "world checksum mismatch" after the sites were placed.

Prints ONE "EVIDENCE" line per scenario before its pass condition is checked.
One run is the result. Exit 0 when every scenario passes, 2 otherwise.

Run:  python tools/coop_test/test_site_marker_ids.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture
import geo

MOD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_SiteMarker_Test")
PORTS = (49276, 49277, 48474)

TERROR = {"mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION", "marker": "STR_TERROR_SITE"}
OUTPOST = {"mission": "STR_ALIEN_TERROR", "deployment": "STR_COOP_TEST_OUTPOST",
           "marker": "STR_COOP_TEST_OUTPOST_SITE"}
SPEED = 3                 # geo_set_speed idx 3 (30 minutes a step): the hourly scan comes within a few steps
MISMATCH = "world checksum mismatch"


def _geo(gc):
    return gc.ok({"cmd": "geo_state"})


def _base0(gc):
    for b in _geo(gc)["bases"]:
        if not b.get("coopBase") and not b.get("coopIcon"):
            return b
    raise AssertionError("no real base in geo_state")


def _skyranger(gc):
    for c in _base0(gc)["crafts"]:
        if "SKYRANGER" in c["type"]:
            return c
    raise AssertionError("no skyranger")


def _craft(gc, cid):
    for c in _base0(gc)["crafts"]:
        if c["id"] == cid:
            return c
    raise AssertionError(f"craft {cid} gone")


def _sites(gc):
    """{(marker, id): (lon, lat)} of every mission site on this machine."""
    return {(s["type"], s["id"]): (round(s["lon"], 6), round(s["lat"], 6)) for s in _geo(gc)["missionSites"]}


def _mismatch_lines(js):
    try:
        with open(os.path.join(js.client_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace") as f:
            return [ln.strip() for ln in f if MISMATCH in ln]
    except OSError:
        return []


def _alert(gc):
    """(siteType, siteId) of a mission alert on top of this machine, else None. Any other popup is closed, and a
    bare geoscape gets the run speed again (the coop clock runs only while both machines pick the same speed)."""
    top = geo.top_state(gc)
    if "MissionDetectedState" in top:
        r = gc.cmd({"cmd": "dismiss_popup", "keep": ["MissionDetectedState"]})
        return (r.get("siteType"), r.get("siteId"))
    if top.endswith("GeoscapeState"):
        gc.cmd({"cmd": "geo_set_speed", "idx": SPEED})
    else:
        gc.cmd({"cmd": "dismiss_popup"})
    return None


def run_sites(js, host, client, ctx):
    hb = _base0(host)
    ctx["mismatch0"] = len(_mismatch_lines(js))
    a = host.ok({"cmd": "spawn_mission_site", "mission": TERROR["mission"], "deployment": TERROR["deployment"],
                 "race": "STR_SECTOID", "lon": hb["lon"] + 0.40, "lat": hb["lat"] + 0.10, "hours": 240})
    b = host.ok({"cmd": "spawn_mission_site", "mission": OUTPOST["mission"], "deployment": OUTPOST["deployment"],
                 "race": "STR_SECTOID", "lon": hb["lon"] + 0.60, "lat": hb["lat"] + 0.20, "hours": 240,
                 "detected": False})
    ctx["outpost_id"] = b["site_id"]
    assert a["site_id"] == b["site_id"] == 1, f"premise: both first sites of their markers get id 1 (a={a}, b={b})"
    want = (TERROR["marker"], 1), (OUTPOST["marker"], 1)
    host.wait_for("host holds both sites", lambda: set(want) <= set(_sites(host)) or None, timeout=30, interval=0.3)
    hs = _sites(host)
    try:
        client.wait_for("client holds both sites at the host's positions",
                        lambda: all(_sites(client).get(k) == hs[k] for k in want) or None, timeout=30, interval=0.3)
    finally:
        print(f"EVIDENCE sites: host={hs} client={_sites(client)}", flush=True)


def run_alert(js, host, client, ctx):
    hits = {}

    def both_alerted():
        for gc in (host, client):
            if gc.name not in hits:
                hit = _alert(gc)
                if hit:
                    hits[gc.name] = hit
        return len(hits) == 2 or None

    try:
        host.wait_for("both machines show the outpost's alert", both_alerted, timeout=120, interval=0.3)
    finally:
        print(f"EVIDENCE alert: host={hits.get('host')} client={hits.get('client')}", flush=True)
        geo.slow_clock(host, client)
        for gc in (host, client):
            geo.drain_popups(gc)
    want = (OUTPOST["marker"], ctx["outpost_id"])
    assert hits["host"] == want, f"premise: the host's alert is the outpost's {want} (got {hits['host']})"
    assert hits["client"] == want, f"client alert shows site {hits['client']} (want the outpost {want})"


def run_craft(js, host, client, ctx):
    cid = _skyranger(client)["id"]
    r = client.ok({"cmd": "craft_order", "order": "target", "craft_id": cid,
                   "craft_type": _skyranger(client)["type"], "site_id": ctx["outpost_id"],
                   "site_type": OUTPOST["marker"]})
    assert r.get("ok") or r.get("sent"), f"client craft_order not sent: {r}"

    def dest(gc):
        c = _craft(gc, cid)
        return (c["destKind"], c.get("destType"), c["destId"])

    want = ("site", OUTPOST["marker"], ctx["outpost_id"])
    try:
        for gc in (client, host):
            gc.wait_for(f"{gc.name} craft {cid} heads for the outpost", lambda gc=gc: dest(gc) == want or None,
                        timeout=30, interval=0.3)
    finally:
        print(f"EVIDENCE craft: craft {cid} host={dest(host)} client={dest(client)} (want {want})", flush=True)


def run_checksum(js, host, client, ctx):
    lines = _mismatch_lines(js)[ctx["mismatch0"]:]
    print(f"EVIDENCE checksum: client mismatch lines since the sites were placed={lines}", flush=True)
    assert not lines, f"client logged {len(lines)} world checksum mismatch line(s): {lines[:2]}"


SCENARIOS = (("sites", run_sites), ("alert", run_alert), ("craft", run_craft), ("checksum", run_checksum))


def main():
    t0 = time.time()
    try:
        js = shared_fixture.bring_up("jsitemk", PORTS, mods=(MOD_DIR,))
    except Exception as e:  # a bring-up failure fails the whole run
        print(f"FAIL boot: {type(e).__name__}: {e}", flush=True)
        return 2
    host, client = js.host, js.client
    ctx, results = {}, {}
    try:
        geo.slow_clock(host, client)
        for name, fn in SCENARIOS:
            try:
                fn(js, host, client, ctx)
                results[name] = True
                print(f"PASS {name}", flush=True)
            except Exception as e:
                results[name] = False
                kind = "" if isinstance(e, AssertionError) else f"{type(e).__name__}: "
                print(f"FAIL {name}: {kind}{e}", flush=True)
                if name == "sites" and "outpost_id" not in ctx:
                    break  # the later scenarios need both sites
    finally:
        js.shutdown()
    passed = [n for n, _ in SCENARIOS if results.get(n)]
    failed = [n for n, _ in SCENARIOS if not results.get(n)]
    print(f"\ntest_site_marker_ids: {len(passed)}/{len(SCENARIOS)} passed (pass={passed} fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
