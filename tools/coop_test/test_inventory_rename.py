"""A soldier can also get a new name in the inventory screen of a base (Base > Soldiers > inventory, a click on the name). The
other player has to see that name too, and it has to stay: a name that only one game knows is gone with the next copy of the
world from the host.

Two campaigns, two games each. In each the client and then the host open the inventory of their base, pick a soldier, write
a new name in the name field and press OK. After that both games show the new name for that soldier, every other soldier
has the name it had, and both worlds are equal.

Run:  python tools/coop_test/test_inventory_rename.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import separate_campaign_fixture
import shared_fixture
from test_coop_peer_equip_screens import close_base_inventory, open_base_inventory
from test_soldier_rename_after_hire import listed_ids, names_by_id

SHOWN_S = 15
FAILS = []


def row(label, host, client, gc, base):
    before = names_by_id(host, label)
    soldier = listed_ids(gc, base)[1]
    new_name = "Renamed by %s" % gc.name
    open_base_inventory(gc, base)
    answer = gc.ok({"cmd": "base_screen_op", "op": "rename", "name": before[soldier], "text": new_name})
    assert (answer["id"], answer["soldierName"]) == (soldier, new_name), (label, "the name field", answer)
    close_base_inventory(gc)
    gc.cmd({"cmd": "close_screens"})
    want = {**before, soldier: new_name}
    wrong = []
    for reader in (host, client):
        try:
            reader.wait_for("the new name", lambda reader=reader: names_by_id(reader, label) == want or None, timeout=SHOWN_S,
                            interval=0.2)
        except TimeoutError:
            now = names_by_id(reader, label)
            wrong.append("%s shows %s" % (reader.name, {i: now.get(i) for i in want if now.get(i) != want[i]}))
    print("%s %s: soldier %d is %r in both games%s" % ("FAIL" if wrong else "PASS", label, soldier, new_name,
                                                    ": " + ", ".join(wrong) if wrong else ""), flush=True)
    if wrong:
        FAILS.append(label)


def main():
    for kind, ports, options in (
            ("separate", (48964, 48965, 48264), {"campaign_mode": "coop", "host_base": "HostBase", "client_base": "ClientBase"}),
            ("shared", (48966, 48967, 48266), {})):
        js = shared_fixture.bring_up("inv_rename_" + kind, ports, transport="udp", **options)
        try:
            bases = {"host": "HostBase", "client": "ClientBase"} if options else dict.fromkeys(
                ("host", "client"), js.host.ok({"cmd": "get_soldiers"})["bases"][0]["name"])
            for gc in (js.client, js.host):
                row("%s, %s" % (kind, gc.name), js.host, js.client, gc, bases[gc.name])
            if not FAILS:
                compare = separate_campaign_fixture.assert_same_world if options else shared_fixture.assert_world_equal
                compare(js.host, js.client, "after the new names")
        finally:
            js.shutdown()
    print("FAILED: %s" % FAILS if FAILS else "PASS test_inventory_rename", flush=True)
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
