"""A SHARED campaign's world check also compares whose soldier each soldier is.

Every soldier of the one shared roster belongs to a player. When one machine has another owner for a soldier than the
host, that player sees a soldier it cannot use, or misses one of its own. The check that rides the host's clock messages
compares the owners, so the second player's machine notices the difference and gets the host's world again.

One SHARED boot, clock on the slowest speed.
  at_rest          both machines compute the same check values, and owner changes that both machines make (a hired
                   soldier, a gift) ask for no repair.
  wrong_owner      on the client only, a soldier of the host gets the client as its owner. The two check values differ
                   at once, one repair follows, and both machines have the host's owner again.
  wrong_in_transit the same for a hired soldier that is still on its way to the base.
  unowned          a soldier without an owner on both machines (an older save can hold one). The client loads the
                   host's world again, which gives the soldier to a player there. The host then has the same owner.

Every row makes a difference on purpose, so the report window is switched off (coopAutoReport 2).
EVIDENCE line per row, then PASS / FAIL. ONE run; exit 0 iff every row passes, else 1.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture  # noqa: E402

TAG, PORTS = "shared_owner_check", (49781, 49782, 47781)
NO_REPORT_WINDOW = {"coopAutoReport": 2}
UNOWNED, HOST, CLIENT = 999, 0, 1
COOP_DLG_CLIENT_RESUME_HOLD = 68
DEBOUNCE_S = 3.0  # SharedEcon RESYNC_DEBOUNCE_MS: a difference must survive this
REPAIR_S = 20.0   # several times the debounce and a restream of this small world
ORDER = ["at_rest", "wrong_owner", "wrong_in_transit", "unowned"]


def checksum(gc):
    return {k: v for k, v in gc.ok({"cmd": "shared_checksum"}).items() if k.startswith("chk")}


def resync(gc):
    r = gc.ok({"cmd": "shared_resync_stats"})
    return {k: r.get(k) for k in ("mismatches", "requests", "pending", "gaveUp")}


def owners(gc):
    """{soldier id: owner} of every soldier at a base."""
    return {s["id"]: s["owner"] for b in gc.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]}


def transit(gc):
    """{soldier id: owner} of every soldier on its way."""
    r = gc.ok({"cmd": "incoming_transfers"})
    return {s["id"]: s["owner"] for s in r["soldierRows"]}


def wait_until(pred, timeout):
    t0 = time.time()
    while not pred():
        if time.time() - t0 >= timeout:
            return False
        time.sleep(0.1)
    return True


def released(gc):
    return gc.ok({"cmd": "get_coop"})["coopDialog"] != COOP_DLG_CLIENT_RESUME_HOLD


class Rows:
    def __init__(self, js):
        self.host, self.client, self.js = js.host, js.client, js

    def reset(self):
        for gc in (self.host, self.client):
            gc.ok({"cmd": "shared_reset_resync_stats"})

    def settled(self):
        """The two machines agree and nothing is left of a repair."""
        assert wait_until(lambda: checksum(self.host) == checksum(self.client) and not resync(self.client)["pending"]
                          and released(self.client), REPAIR_S), (
            "no agreement", checksum(self.host), checksum(self.client), resync(self.client))

    def difference(self, read, sid):
        """A wrong owner on the client: seen by the check at once, repaired by one restream."""
        host_owner, wrong = read(self.host)[sid], read(self.client)[sid]
        assert host_owner != wrong, "fixture: no difference was made"
        h, c = checksum(self.host), checksum(self.client)
        ev = {"soldier": sid, "owner host / client": [host_owner, wrong],
              "check terms that differ": sorted(k for k in h if h[k] != c.get(k))}
        repaired = wait_until(lambda: read(self.client).get(sid) == host_owner, REPAIR_S)
        ev.update({"owner after": [read(self.host).get(sid), read(self.client).get(sid)],
                   "client": resync(self.client), "host": resync(self.host)})
        print(f"EVIDENCE difference: {json.dumps(ev)}", flush=True)
        assert ev["check terms that differ"], (
            f"the check values are equal although soldier {sid} belongs to seat {host_owner} on the host and to seat "
            f"{wrong} on the client; after {REPAIR_S:.0f} s: {ev}")
        assert repaired, ("the client keeps the wrong owner", ev)
        self.settled()
        time.sleep(2 * DEBOUNCE_S)  # a second repair needs a difference that lasts
        rc, rh = resync(self.client), resync(self.host)
        assert rc["requests"] == 1 and rh["requests"] == 1 and not rc["gaveUp"], ("want one repair", rc, rh)
        self.js.assert_world_equal("repaired")

    def at_rest(self):
        self.reset()
        h, c = checksum(self.host), checksum(self.client)
        assert h == c, ("the check values differ at rest", h, c)
        self.client.ok({"cmd": "buy", "item": "STR_SOLDIER", "count": 1, "kind": "soldier"})
        assert wait_until(lambda: len(transit(self.client)) == 1, 10), ("no hire", transit(self.client))
        self.hire = next(iter(transit(self.client)))
        gift = next(s for b in self.host.ok({"cmd": "get_soldiers"})["bases"] for s in b["soldiers"]
                    if s["owner"] == HOST)
        self.host.ok({"cmd": "gift", "name": gift["name"], "owner": CLIENT})
        assert wait_until(lambda: owners(self.client)[gift["id"]] == CLIENT, 10), ("no gift", owners(self.client))
        time.sleep(2 * DEBOUNCE_S)
        rs = resync(self.client)
        print(f"EVIDENCE at_rest: {json.dumps({'hire': transit(self.host), 'gift': gift['id'], 'client': rs})}",
              flush=True)
        assert rs["requests"] == 0, ("a repair was asked for although both machines made every change", rs)
        self.js.assert_world_equal("hire and gift")

    def wrong_owner(self):
        self.reset()
        sid = next(i for i, o in owners(self.host).items() if o == HOST)
        self.client.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": CLIENT})
        self.difference(owners, sid)

    def wrong_in_transit(self):
        self.reset()
        assert transit(self.host).get(self.hire) == CLIENT, ("fixture: the hire is on its way", transit(self.host))
        self.client.ok({"cmd": "set_soldier_owner", "soldier_id": self.hire, "owner": HOST, "transit": True})
        self.difference(transit, self.hire)

    def unowned(self):
        self.reset()
        sid = next(i for i, o in owners(self.host).items() if o == CLIENT)
        for gc in (self.host, self.client):
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": UNOWNED})
        self.client.ok({"cmd": "force_resync"})
        adopted = wait_until(lambda: owners(self.client).get(sid) not in (None, UNOWNED), REPAIR_S)
        assert adopted, ("fixture: the client did not load the host's world", owners(self.client), resync(self.client))
        same = wait_until(lambda: owners(self.host)[sid] == owners(self.client).get(sid), REPAIR_S)
        ev = {"soldier": sid, "owner host / client": [owners(self.host)[sid], owners(self.client).get(sid)],
              "client": resync(self.client)}
        print(f"EVIDENCE unowned: {json.dumps(ev)}", flush=True)
        assert same, ("the soldier has no player on the host and one on the client", ev)
        self.settled()
        time.sleep(2 * DEBOUNCE_S)
        rs = resync(self.client)
        assert not rs["gaveUp"] and not rs["pending"], ("the repair did not hold", rs)
        self.js.assert_world_equal("unowned soldier")


def main():
    results = {}
    js = shared_fixture.bring_up(TAG, PORTS, host_options=NO_REPORT_WINDOW, client_options=NO_REPORT_WINDOW)
    try:
        rows = Rows(js)
        rows.settled()
        for name in ORDER:
            try:
                getattr(rows, name)()
                results[name] = True
                print(f"PASS {name}", flush=True)
            except Exception as e:  # the next rows still run
                results[name] = False
                print(f"FAIL {name}: {type(e).__name__}: {e}", flush=True)
        if all(results.values()):
            js.finish()
    finally:
        js.shutdown()
    failed = [n for n in ORDER if not results.get(n)]
    print(f"test_shared_owner_check: {len(ORDER) - len(failed)}/{len(ORDER)} passed (fail={failed})", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
