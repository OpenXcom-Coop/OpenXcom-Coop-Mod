"""Regression test: when an interrogation ends, the second player's copy of the
world gets exactly the host's result. The host's retainCorpses option decides
whether the alien's corpse goes back to the stores, and the second player's
stores equal the host's with no world restream.

The host's retainCorpses is a synced campaign option: the joiner takes the
host's value, so the second player's own boot value never reaches the apply.

Session 1, SHARED campaign (host retainCorpses on, second player booted on):
  shared_host_keeps     STR_SECTOID_SOLDIER interrogated at HostBase. The corpse
                        count rises by exactly 1 on both machines.
  shared_host_discards  the host turns retainCorpses off (the Advanced-screen
                        submit). STR_SECTOID_ENGINEER interrogated at HostBase
                        keeps no corpse on either machine.
Session 2, SEPARATE campaign with Shared Research (host retainCorpses on,
second player booted off):
  separate_removed_copy a second copy of STR_SECTOID_SOLDIER runs at ClientBase.
                        When HostBase finishes the topic, the host drops the ClientBase
                        copy and gives its live alien back. Both machines hold
                        the same ClientBase stores: one live alien more, no
                        corpse added.
  separate_host_keeps   STR_SECTOID_ENGINEER at HostBase, as shared_host_keeps.

Every interrogation row also checks the live alien was used up on both machines
(the project really ran) and that the second player requested no world resync.

  * PASS (exit 0): every row holds.
  * FAIL (exit 2): a row failed, a precondition never held or a game crashed.
"""
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import geo  # noqa: E402
import shared_fixture  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
from test_coop_research_sync import (DAY, Inconclusive, advance, base, converge,  # noqa: E402
                                     projects, requests)

SHARED_MOD = os.path.join(HERE, "mods", "Coop_ResearchFx_Test")
SEPARATE_MOD = os.path.join(HERE, "mods", "Coop_ResearchSync_Test")
PORTS = (49634, 49635, 48902)
CORPSE = "STR_SECTOID_CORPSE"
# interrogation topics; each row uses its own (a researched topic cannot start again)
SOLDIER, ENGINEER = "STR_SECTOID_SOLDIER", "STR_SECTOID_ENGINEER"
OPTION = "retainCorpses"


def count(gc, base_name, item):
    return base(gc, base_name)["items"].get(item, 0)


def stores(host, client, base_name, live):
    """(corpses, live aliens) at base_name on each machine."""
    return {gc.name: (count(gc, base_name, CORPSE), count(gc, base_name, live)) for gc in (host, client)}


def option(gc):
    return gc.ok({"cmd": "option_values", "ids": [OPTION]})["values"].get(OPTION)


def wait_until(pred, timeout, interval=0.2):
    deadline = time.time() + timeout
    while not pred():
        if time.time() > deadline:
            return False
        time.sleep(interval)
    return True


def interrogate(host, client, base_name, row, live):
    """Start the interrogation at base_name the game's own way (the host's
    research screen OK), with one live alien given to both machines, and run
    the host's clock until it ends. Returns (stores before, stores after the
    live alien was used up)."""
    for gc in (host, client):
        gc.ok({"cmd": "give_items", "item": live, "count": 1, "base": base_name})
    s0 = stores(host, client, base_name, live)
    host.ok({"cmd": "research_start", "topic": live, "scientists": 1, "base": base_name})
    started = wait_until(lambda: all(live in projects(gc, base_name) for gc in (host, client)), 10)
    s1 = stores(host, client, base_name, live)
    if not started or any(s1[n][1] != s0[n][1] - 1 for n in s1):
        raise Inconclusive(f"{row}: the interrogation never started on both machines: stores {s0} -> {s1}, "
                           f"projects host={projects(host, base_name)} client={projects(client, base_name)}")
    host.ok({"cmd": "set_research_cost", "topic": live, "cost": 1, "base": base_name})
    return s0, s1


def row_keeps(host, client, results, row, base_name, keep, live):
    """The interrogation at base_name: the corpse count moves by `keep` (1 or 0)
    on both machines, the live alien is used up on both, no resync."""
    r0 = requests(client)
    s0, s1 = interrogate(host, client, base_name, row, live)
    advance(host, client, DAY)
    if live in projects(host, base_name):
        raise Inconclusive(f"{row}: the interrogation never completed on the host")
    after = stores(host, client, base_name, live)
    h, c = converge(host, client, row, lambda gc: (count(gc, base_name, CORPSE), count(gc, base_name, live)))
    want = (s1[host.name][0] + keep, s1[host.name][1])
    ok = (h == c == want and after[client.name] == after[host.name]
          and s1[client.name] == s1[host.name] and requests(client) == r0)
    results[row] = (ok, f"{live} at {base_name} (corpses, live aliens) before={s0} started={s1} after={after} "
                        f"settled host={h} client={c} want={want} restreams={requests(client) - r0}")


def row_removed_copy(host, client, results, row, live=SOLDIER):
    """A second interrogation copy at ClientBase is dropped by the host when
    HostBase finishes the topic. ClientBase: the host's live alien comes back,
    no corpse appears, and the second player's stores equal the host's."""
    r0 = requests(client)
    interrogate(host, client, "HostBase", row, live)  # first: the research screen does not start a topic that already runs at another base
    for gc in (host, client):  # the copy, in the world and its replica
        gc.ok({"cmd": "start_research", "topic": live, "cost": 100000, "scientists": 1, "base": "ClientBase"})
    if not all(live in projects(gc, "ClientBase") for gc in (host, client)):
        raise Inconclusive(f"{row}: the ClientBase copy never started")
    k0 = stores(host, client, "ClientBase", live)
    advance(host, client, DAY)
    if live in projects(host, "HostBase") or live in projects(host, "ClientBase"):
        raise Inconclusive(f"{row}: the host kept a project: HostBase={projects(host, 'HostBase')} "
                           f"ClientBase={projects(host, 'ClientBase')}")
    after = stores(host, client, "ClientBase", live)
    h, c = converge(host, client, row, lambda gc: (count(gc, "ClientBase", CORPSE), count(gc, "ClientBase", live),
                                                   projects(gc, "ClientBase")))
    want = (k0[host.name][0], k0[host.name][1] + 1, [])
    ok = (h == c == want and after[client.name] == after[host.name]
          and k0[client.name] == k0[host.name] and requests(client) == r0)
    results[row] = (ok, f"ClientBase (corpses, live aliens) before={k0} after={after} "
                        f"settled host={h} client={c} want={want} restreams={requests(client) - r0}")


def run_session(results, notes, name, bring_up, rows):
    js = bring_up()
    host, client = js.host, js.client
    try:
        geo.slow_clock(host, client)
        for gc in (host, client):
            geo.drain_popups(gc)
        for row in rows:
            row(host, client, results)
    except Inconclusive as e:
        notes.append(f"{name} INCONCLUSIVE: {e}")
    except Exception as e:  # a dropped socket mid-command == a crash
        notes.append(f"{name} ERROR {type(e).__name__}: {e}")
    finally:
        alive = {gc.name: gc.proc.poll() is None for gc in (host, client)}
        js.shutdown()
    if not all(alive.values()):
        notes.append(f"{name} crashed: {alive}")


def shared_discards(host, client, results):
    host.ok({"cmd": "synced_option_request", "id": OPTION, "value": False})
    if not wait_until(lambda: option(host) is False and option(client) is False, 10):
        raise Inconclusive(f"shared_host_discards: the option never reached both machines: "
                           f"host={option(host)} client={option(client)}")
    row_keeps(host, client, results, "shared_host_discards", "HostBase", 0, ENGINEER)


def main():
    t0 = time.time()
    results, notes = {}, []
    on = {OPTION: True}
    run_session(results, notes, "shared",
                lambda: shared_fixture.bring_up("kept_corpse_shared", PORTS, mods=(SHARED_MOD,),
                                                host_options=on, client_options=on),
                [lambda h, c, r: row_keeps(h, c, r, "shared_host_keeps", "HostBase", 1, SOLDIER), shared_discards])
    sync = {"EnableResearchSync": True}
    run_session(results, notes, "separate",
                lambda: sep.bring_up("kept_corpse_separate", PORTS, mods=[SEPARATE_MOD],
                                     host_options=dict(sync, **on), client_options=dict(sync, **{OPTION: False})),
                [lambda h, c, r: row_removed_copy(h, c, r, "separate_removed_copy", SOLDIER),
                 lambda h, c, r: row_keeps(h, c, r, "separate_host_keeps", "HostBase", 1, ENGINEER)])

    print("==== RESULT ====")
    for row, (ok, detail) in results.items():
        print(("PASS " if ok else "FAIL ") + row + ": " + detail)
    print(f"notes: {notes} | {time.time() - t0:.1f}s")
    if notes or len(results) != 4 or not all(ok for ok, _ in results.values()):
        sys.exit(2)
    print("PASS: the second player's stores follow the host's interrogation result")
    sys.exit(0)


if __name__ == "__main__":
    main()
