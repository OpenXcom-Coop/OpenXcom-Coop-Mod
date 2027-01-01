"""Shared bring-up + world-equality assertion for every SHARED test.

Two things every SHARED test needs, in one place:

  bring_up(tag, ports)          - "host creates a SHARED campaign, client joins,
                                  world streamed, both settled on the geoscape".
                                  Returns a SharedSession (host/client/dirs).
  assert_world_equal(h, c, tag) - the SHARED promise, asserted: ONE shared world.
                                  Deep-compares an introspection dump of both
                                  machines, modulo the known-volatile fields
                                  below. Wired into every SHARED test's final
                                  state, so any future test gets it for free.

Typical use (matches the existing suite's flat try/finally shape):

    js = shared_fixture.bring_up("jbuy", (48670, 48671, 47970))
    host, client = js.host, js.client
    try:
        ...
        js.finish()          # world equality + zero-disk + a PASS line
    finally:
        js.shutdown()

WHAT EQUALITY COVERS
--------------------
The SHARED guarantee is one host-authoritative ECONOMY world: funds, bases,
facilities, stores, transfers, research, manufacture, crafts and the soldier
roster (with ownership). All of that is compared exactly, base list IN INDEX
ORDER - the base index is the protocol's routing key, so an ordering
difference is itself a desync.

each soldier's gear too - armor, equipment layout,
personal layout and its armor; craft loads (the items on a craft) are not
compared.

Note this is deliberately WIDER than the world checksum. The
checksum sums funds + base / tech / item / soldier / transfer / production
COUNTS, so count drift now trips the auto-repair; but it is only counts, so a
CONTENT drift that preserves them (e.g. a rifle swapped for a pistol) is still
invisible to the checksum and visible only here. That is the point of the
helper.

KNOWN-VOLATILE (excluded, with the reason - each is a real, documented property
of the design, not a fudge):

  * clock (hour/minute)         - the replica's clock is host-driven and lands a
                                  tick later. monthsPassed and the income/
                                  expenditure tails ARE compared (the series are
                                  host-authoritative); maintenance is
                                  asserted by test_shared_sim / test_shared_month_run.
  * craft kinematics            - lon/lat/fuel/damage/lowFuel/inDogfight ride the
                                  position snapshot (async, lossy by design), and
                                  a craft's _dest label lags host-side AUTO-returns
                                  (a known gap). Craft IDENTITY and STATUS
                                  are compared.
  * research `spent`,           - progress rides day_tick, which is daily-granular
    production `timeSpent`,       by design; it drifts within a day and
    production `produced`         re-converges at the tick.
  * ufos + missionSites         - snapshot-replicated best-effort: replica despawn
                                  is hide-not-delete and secondsRemaining is forced
                                  to a sentinel (known limits). Shared
                                  UFO/site visibility is asserted by test_shared_sim
                                  and test_shared_craft directly.

Transfer `hours` ARE compared: a replica derives them from the host's clock, so
they are equal at rest (set_geo_day jumps that clock, and moves only the replica's).
The delivery itself stays with the transfer_arrived broadcast.

Equality is EVENTUAL: assert_world_equal polls, because a shared_apply in flight
is a legitimate transient skew (the same reason the desync detector
debounces for 3s).
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness
from harness import GameClient, make_user_dir, shutdown_clients
import session
import geo


# ---- the world dump -------------------------------------------------------

def world_dump(gc):
    """The comparable, volatility-normalised world of one machine.

    Sourced from geo_state (world + per-base economy) + get_soldiers (roster with
    ownerPlayerId). Bases stay in INDEX order on purpose - the index is the SHARED
    command routing key, so a reordering must fail the compare. Each soldier's gear
    comes from soldier_layouts (per base, by name).
    """
    g = gc.ok({"cmd": "geo_state"})
    roster = gc.ok({"cmd": "get_soldiers"})["bases"]
    # soldier_layouts reads a base by NAME, so a duplicate name would compare the wrong base.
    names = [b["name"] for b in g["bases"]]
    if len(set(names)) != len(names):
        raise AssertionError(f"world_dump: duplicate base names {names} on {gc.name} (soldier_layouts reads a base by name)")

    bases = []
    for i, b in enumerate(g["bases"]):
        soldiers = roster[i]["soldiers"] if i < len(roster) else []
        # each soldier's gear - armor (get_soldiers), equipment layout, personal layout and
        # its armor (soldier_layouts, items in stored order). Craft items are not compared.
        armor = {s["id"]: s.get("armor") for s in soldiers}
        gear = gc.ok({"cmd": "soldier_layouts", "base": b["name"]})["soldiers"]
        bases.append({
            "name": b["name"],
            "lon": b["lon"],
            "lat": b["lat"],
            "coopBaseId": b["coopBaseId"],
            "coopBase": b["coopBase"],
            "coopIcon": b["coopIcon"],
            "freeScientists": b["freeScientists"],
            "freeEngineers": b["freeEngineers"],
            "freeLab": b["freeLab"],
            "freeWorkshop": b["freeWorkshop"],
            "items": dict(sorted(b["items"].items())),
            "facilities": sorted(
                (f["type"], f["x"], f["y"], f["buildTime"]) for f in b["facilities"]),
            "transfers": sorted(
                (t["type"], t["rule"], t["qty"], t["hours"]) for t in b["transfers"]),
            # kinematics excluded (snapshot-driven); identity + status compared.
            "crafts": sorted(
                (c["id"], c["type"], c["status"], c["weapons"]) for c in b["crafts"]),
            # the tanks aboard, each with its player
            "vehicles": sorted((c["id"], c["type"], sorted(c["vehicles"])) for c in b["crafts"] if c.get("vehicles")),
            # `spent` excluded: progress is daily-granular via day_tick.
            "research": sorted(
                (r["name"], r["assigned"], r["cost"]) for r in b["research"]),
            # `timeSpent`/`produced` excluded: same reason.
            "productions": sorted(
                (p["item"], p["engineers"], p["amount"], p["infinite"], p["sell"])
                for p in b["productions"]),
            "soldiers": sorted(
                (s["id"], s["name"], s["owner"], s["craftId"], s["dead"])
                for s in soldiers),
            "gear": sorted(({"id": s["id"], "armor": armor.get(s["id"]), "layout": s["layout"],
                             "personal": s["personal"], "personalArmor": s["personalArmor"]} for s in gear),
                           key=lambda s: s["id"]),
        })

    return {
        "funds": g["funds"],
        # The current-month income/expenditure graph tails are now host-
        # authoritative (the shared_apply carries them; the replica adopts them
        # verbatim via setFundsRaw). They are equal at rest, so they are compared
        # here - the exclusion this helper used to carry has been removed.
        "incomeTail": g["incomeTail"],
        "expenditureTail": g["expenditureTail"],
        "campaignType": g["campaignType"],
        "monthsPassed": g["monthsPassed"],
        "discoveredResearch": sorted(g["discoveredResearch"]),
        "bases": bases,
    }


def _diff(a, b, path=""):
    """Readable deep diff: a list of 'path: host_value != client_value'."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append(f"{path}.{k}: <absent on host> != {b[k]!r}")
            elif k not in b:
                out.append(f"{path}.{k}: {a[k]!r} != <absent on client>")
            else:
                out.extend(_diff(a[k], b[k], f"{path}.{k}"))
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            out.append(f"{path}: {len(a)} entries != {len(b)} entries "
                       f"(host={a!r} client={b!r})")
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                out.extend(_diff(x, y, f"{path}[{i}]"))
    elif a != b:
        out.append(f"{path}: {a!r} != {b!r}")
    return out


def world_diff(host, client):
    """[] when the two machines hold the same shared world (see module docstring
    for what is compared). Otherwise the list of differing field paths."""
    return _diff(world_dump(host), world_dump(client))


def world_equal(host, client):
    return not world_diff(host, client)


def assert_missions(host, label):
    """Every UFO of the host's world has a mission that is in the list, and no two missions have one number. Otherwise the
    game crashes half an hour later, or the next load gives a UFO a strange mission."""
    faults = host.ok({"cmd": "mission_links"})["faults"]
    if faults:
        raise AssertionError(f"{label}: the host's alien missions are broken: {faults}")


def assert_world_equal(host, client, tag="", timeout=45, interval=1.0):
    """THE SHARED invariant: host and replica hold one identical shared world.

    Polls until equal (an in-flight shared_apply is a legitimate transient skew -
    the same reason the desync detector debounces) and raises with the field
    paths that never converged.
    """
    label = f"world equality [{tag}]" if tag else "world equality"
    deadline = time.time() + timeout
    diff = None
    while time.time() < deadline:
        diff = world_diff(host, client)
        if not diff:
            assert_missions(host, label)
            print(f"PASS {label}: host and client hold ONE identical shared world")
            return True
        time.sleep(interval)
    shown = "\n  ".join(diff[:25])
    more = f"\n  ... and {len(diff) - 25} more" if len(diff) > 25 else ""
    raise AssertionError(
        f"{label}: worlds DIVERGED after {timeout}s ({len(diff)} field(s)):\n"
        f"  {shown}{more}")


# ---- bring-up -------------------------------------------------------------

class SharedSession:
    """A live SHARED campaign: host + client, world streamed, both on geoscape."""

    def __init__(self, tag, ports, mods=(), transport="tcp",
                 host_options=None, client_options=None, campaign_mode="shared"):
        self.tag = tag
        self.host_port, self.client_port, self.coop_port = ports
        self.transport = transport
        self.campaign_mode = campaign_mode
        self.has_extra_mods = bool(mods)
        # Both machines get the SAME mods, or their rulesets diverge.
        # `host_options`: boot-time options.cfg overrides
        # for the HOST instance only (e.g. {"battleXcomSpeed": 200}, which
        # paces the LOCAL machine only). Default None, nothing changes.
        # `client_options`: the CLIENT twin of host_options.
        self.host_dir = make_user_dir(f"{tag}_host", mods=mods, options=host_options)
        self.client_dir = make_user_dir(f"{tag}_client", mods=mods, options=client_options)
        self.host = GameClient("host", self.host_port, self.host_dir)
        self.client = GameClient("client", self.client_port, self.client_dir)

    def _start(self, wait_ready, host_base, client_base,
               host_difficulty=None, client_difficulty=None,
               host_name="HostPlayer", client_name="ClientPlayer"):
        self.host.spawn()
        self.client.spawn()
        self.host.connect(timeout=300 if self.has_extra_mods else 60)
        self.client.connect(timeout=300 if self.has_extra_mods else 60)
        # A mod-heavy instance exposes the TestServer socket while rulesets and
        # resources are still loading. Do not send UI commands until both main
        # menus exist (stock campaigns satisfy this immediately).
        for gc in (self.host, self.client):
            gc.wait_for("mod load reached main menu",
                        lambda gc=gc: session.has_state(gc, "MainMenuState"),
                        timeout=300, interval=1.0)
        session.new_campaign(self.host, self.client, port=str(self.coop_port),
                             campaign_mode=self.campaign_mode,
                             host_base=host_base, client_base=client_base,
                             transport=self.transport,
                             host_difficulty=host_difficulty,
                             client_difficulty=client_difficulty,
                             host_name=host_name, client_name=client_name,
                             host_settle_seconds=2)
        if wait_ready:
            geo.wait_both_ready(self.host, self.client)

    def assert_world_equal(self, tag="", timeout=45):
        return assert_world_equal(self.host, self.client, tag or self.tag, timeout)

    def finish(self, timeout=45):
        """Standard SHARED end-of-test assertions: the two worlds are one, and the
        replica never touched the disk. Call at the end of every SHARED test."""
        self.assert_world_equal("final state", timeout)
        session.assert_client_zero_disk(self.client_dir)
        print("PASS zero-disk: client (replica) user dir clean")

    def shutdown(self):
        shutdown_clients(self.host, self.client)

    # context-manager form, for tests that prefer it
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.shutdown()
        return False


# The seats of everybody in the session: 0 and 1, and more in a run with silent players.
SEATS = tuple(range(2 + (len(harness.SILENT.pilot.names) if harness.SILENT else 0)))


def soldiers_of_two(host, client):
    """All soldiers belong to the host (even numbers) and the client (odd ones), as in a game of two. For a test that needs
    several soldiers of each of its two players. It changes nothing when nobody else is in the session."""
    rows = [s for b in host.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]]
    if len(SEATS) == 2 or all(s["owner"] == s["id"] % 2 for s in rows):
        return
    for s in rows:
        for gc in (host, client):       # the silent players get a command that both have
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": s["id"], "owner": s["id"] % 2})


def bring_up(tag, ports, wait_ready=True,
             host_base="HostBase", client_base="ClientBase", mods=(),
             transport="tcp", host_options=None, client_options=None,
             campaign_mode="shared", host_difficulty=None,
             client_difficulty=None, host_name="HostPlayer",
             client_name="ClientPlayer"):
    """Stand up a SHARED campaign: host creates it, client joins, the host streams
    the authoritative world, both settle on the geoscape.

    tag   - short prefix for the two isolated user dirs ("jbuy" -> jbuy_host/...).
    ports - (host_test_port, client_test_port, coop_session_port).
    transport - "tcp" (default) or "udp". UDP runs the real direct-LAN
                connectionUDP transport on 127.0.0.1 (host binds coop_port, client
                binds coop_port+1); opt in only for a repro that needs it.
    host_options / client_options - boot-time options.cfg overrides for the
                HOST / CLIENT instance only; see SharedSession.__init__. Default
                None, nothing changes.

    Cleans up its own processes if bring-up fails, so the caller's try/finally
    only has to cover the body.
    """
    js = SharedSession(tag, ports, mods=mods, transport=transport,
                       host_options=host_options, client_options=client_options,
                       campaign_mode=campaign_mode)
    try:
        js._start(wait_ready, host_base, client_base,
                  host_difficulty, client_difficulty,
                  host_name, client_name)
    except BaseException:
        js.shutdown()
        raise
    return js
