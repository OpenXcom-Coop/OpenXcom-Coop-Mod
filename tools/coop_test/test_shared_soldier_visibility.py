"""The soldier LIST (SoldiersState) of a SHARED campaign shows the soldiers of all
players, on both machines in the order of the one shared roster. With MY SOLDIERS
ONLY it shows exactly the soldiers the player owns (host = owner 0, client = owner 1).

A SHARED campaign holds ONE shared roster on both machines (the streamed world), so
`get_soldiers` (the raw base roster) returns every soldier on both. This test opens
the real SoldiersState on both machines and reads what it displays
(screen_state.displayed).

Run:  python tools/coop_test/test_shared_soldier_visibility.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import shared_fixture
import session
import geo


def _roster(gc):
    for b in gc.ok({"cmd": "get_soldiers"})["bases"]:
        if not b.get("coopBaseFlag") and not b.get("coopIcon"):
            return b["soldiers"]
    raise AssertionError("no real base in get_soldiers")


def _displayed(gc, own_only):
    """The soldier ids the SoldiersState screen actually shows on this machine."""
    gc.ok({"cmd": "set_option", "name": "coopOwnSoldiersOnly", "value": own_only})
    r = gc.ok({"cmd": "open_screen", "screen": "soldiers"})
    assert r.get("ok"), f"could not open soldiers screen: {r}"
    gc.wait_for("soldiers screen up",
                lambda: (gc.cmd({"cmd": "screen_state"}).get("top") == "soldiers") or None,
                timeout=15, interval=0.3)
    ss = gc.cmd({"cmd": "screen_state"})
    ids = ss.get("displayed", [])
    gc.ok({"cmd": "close_screens"})
    return ids


def main():
    js = shared_fixture.bring_up("jsvis", (48860, 48861, 48160))
    host, client = js.host, js.client
    try:
        # owners are split on the shared roster (both machines agree) - confirmed.
        owner = {s["id"]: s["owner"] for s in _roster(host)}
        assert owner == {s["id"]: s["owner"] for s in _roster(client)}, "owners differ"
        host_owned = sorted(sid for sid, o in owner.items() if o == 0)
        client_owned = sorted(sid for sid, o in owner.items() if o == 1)
        assert host_owned and client_owned, f"roster not split: {owner}"
        print(f"setup: {len(owner)} soldiers; host owns {host_owned}, client owns {client_owned}")

        # what each machine's soldier LIST actually shows.
        everybody = [s["id"] for s in _roster(host)]
        for gc in (host, client):
            shown = _displayed(gc, False)
            assert shown == everybody, f"{gc.name} soldier list shows {shown}, want the whole roster {everybody}"
        print("PASS: each player's soldier list shows everybody, in the order of the roster")

        host_sees = sorted(_displayed(host, True))
        client_sees = sorted(_displayed(client, True))
        print(f"host soldier list shows:   {host_sees}")
        print(f"client soldier list shows: {client_sees}")

        assert host_sees == host_owned, \
            f"host soldier list shows {host_sees}, should show only its own {host_owned}"
        assert client_sees == client_owned, \
            f"client soldier list shows {client_sees}, should show only its own {client_owned}"
        print("PASS: with MY SOLDIERS ONLY each player sees only their owned half of the roster")
    finally:
        js.shutdown()


if __name__ == "__main__":
    main()
