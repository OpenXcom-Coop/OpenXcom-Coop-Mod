"""Which soldiers each soldier LIST view shows.

Covers the views with a harness `displayed` accessor: the base roster
(SoldiersState), the craft-crew assignment (CraftSoldiersState), and the crew-armor
screen (CraftArmorState). The first two show the soldiers of all players in the order
of the roster, and with MY SOLDIERS ONLY only the local player's own half of the
shared roster. The crew-armor screen always shows only that half. On both machines.

(Sell/Transfer/Memorial/Pilots/Transform use the identical one-line build-loop
`&& SharedEcon::ownsSoldier(...)` filter validated by the same pattern.)

Run:  python tools/coop_test/test_shared_soldier_views_visibility.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture
import session


def _roster(gc):
    for b in gc.ok({"cmd": "get_soldiers"})["bases"]:
        if not b.get("coopBaseFlag") and not b.get("coopIcon"):
            return b["soldiers"]
    raise AssertionError("no real base")


def _craft_id(gc):
    for b in gc.ok({"cmd": "geo_state"})["bases"]:
        if not b.get("coopBase") and not b.get("coopIcon"):
            return b["crafts"][0]["id"]
    raise AssertionError("no craft")


def _displayed(gc, screen, top, own_only, **kw):
    gc.ok({"cmd": "set_option", "name": "coopOwnSoldiersOnly", "value": own_only})
    r = gc.ok({"cmd": "open_screen", "screen": screen, **kw})
    assert r.get("ok"), f"open {screen}: {r}"
    gc.wait_for(f"{screen} up",
                lambda: (gc.cmd({"cmd": "screen_state"}).get("top") == top) or None,
                timeout=15, interval=0.3)
    ids = gc.cmd({"cmd": "screen_state"}).get("displayed", [])
    gc.ok({"cmd": "close_screens"})
    return ids


def main():
    js = shared_fixture.bring_up("jviews", (48880, 48881, 48180))
    host, client = js.host, js.client
    try:
        owner = {s["id"]: s["owner"] for s in _roster(host)}
        host_owned = sorted(sid for sid, o in owner.items() if o == 0)
        client_owned = sorted(sid for sid, o in owner.items() if o == 1)
        cid = _craft_id(host)
        assert host_owned and client_owned, f"not split: {owner}"
        print(f"setup: host owns {host_owned}, client owns {client_owned}; craft {cid}")

        views = [
            ("soldiers", "soldiers", {}),
            ("craft_soldiers", "craft_soldiers", {"craft_id": cid}),
            ("craft_armor", "craft_armor", {"craft_id": cid}),
        ]
        for screen, top, kw in views:
            if screen != "craft_armor":
                everybody = [s["id"] for s in _roster(host)]
                for gc in (host, client):
                    shown = _displayed(gc, screen, top, False, **kw)
                    assert shown == everybody, f"{screen}: {gc.name} sees {shown}, want {everybody}"
                print(f"PASS {screen}: both see everybody, in the order of the roster")
            h = sorted(_displayed(host, screen, top, screen != "craft_armor", **kw))
            c = sorted(_displayed(client, screen, top, screen != "craft_armor", **kw))
            assert h == host_owned, f"{screen}: host sees {h}, want {host_owned}"
            assert c == client_owned, f"{screen}: client sees {c}, want {client_owned}"
            print(f"PASS {screen}: host {h} / client {c} (each only its own)")

        print("ALL SHARED SOLDIER-VIEW VISIBILITY TESTS PASSED")
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
