"""PvP campaign: the alien player's UFO window keeps the hyper-wave details (issue #183) and stops the host's clock.

In game mode 2 the host plays X-COM and the client the aliens, on the host's one world: the alien
client holds a replica of every host UFO (the same coop id and unique id, not a display copy). The
host's radar detects the host's UFO, the UfoDetectedState ctor broadcasts ufo_popup, and the alien
client raises its own window for its replica of that UFO. The aliens know their own UFOs completely,
so the alien player's window must show craft type, race, mission and zone even when X-COM saw the
UFO on conventional radar only.

  ALERT  the X-COM host raises a CONVENTIONAL alert for a UFO the alien client holds
         -> the client's window for that UFO (by coop id) is the hyper-wave one.
  CLOCK  the same alert again while the clock runs at 1 Min -> the host's clock changes at most once from its last read
         before the client's window to the end of the hold (test_popup_clock's popup_hold), and runs again after the
         client closes it.

The UFO is spawned on the X-COM host only, beside its base (inside its radar cover, so the host's
radar sweep keeps it tracked), and reaches the alien client through the host's world snapshot,
as the PvP campaign tests do. Game mode 3 (alien host, X-COM client) is not covered: there the
alien host's own sim detects its UFOs, so the alien player's window is never built from a peer's
alert.

Run:  python tools/coop_test/test_pvp_campaign_hyperwave_ufo_alert.py
"""

import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
import geo
import pvp_fixture
import test_popup_clock as popup_clock
import ufo_alert_helpers as UA

KEY = "48392"   # lobby rendezvous key (an in-process label, see harness.py)


def main():
    host = GameClient("host", 48390, make_user_dir("pvp_hyperwave_alert_host"))
    client = GameClient("client", 48391, make_user_dir("pvp_hyperwave_alert_client"))
    try:
        host.spawn()
        host.connect()
        client.spawn()
        client.connect()
        gm = pvp_fixture.start_pvp_campaign(host, client, KEY, alien_player="client")
        roles = {gc.name: gc.ok({"cmd": "get_coop"}) for gc in (host, client)}
        assert gm == 2 and all(r.get("gamemode") == 2 for r in roles.values()), (gm, roles)
        sides = {gc.name: gc.ok({"cmd": "coop_sides"}) for gc in (host, client)}
        assert sides["host"].get("playsAliens") is False and sides["client"].get("playsAliens") is True             and all(s.get("oneWorld") is True for s in sides.values()), sides
        print("PASS setup: game mode 2 on one world, X-COM host, alien client", flush=True)
        geo.slow_clock(host, client)

        base = next(b for b in host.ok({"cmd": "geo_state"})["bases"]
                    if b["name"] == "XcomBase" and not b["coopBase"])
        spawned = host.ok({"cmd": "spawn_ufo", **UA.UFO,
                           "lon": base["lon"] + 0.03, "lat": base["lat"] + 0.02})
        real = UA.find_ufo(host, id=spawned["ufo_id"], coop=False)
        assert real and real["detected"] is True, (spawned, real)
        replica = UA.wait_ufo(client, "the alien client's replica of the host's UFO", timeout=UA.WAIT_S,
                              coop=False, coopId=real["coopId"], uniqueId=real["uniqueId"], detected=True)
        print(f"EVIDENCE host UFO {json.dumps(real)} / alien client replica {json.dumps(replica)}", flush=True)
        assert UA.ufo_window(client) is None, f"client already shows a UFO window: {UA.ufo_window(client)}"

        # ---- ALERT: X-COM detected it on conventional radar ------------------------
        UA.alert(host, spawned["ufo_id"], False)
        window = UA.wait_ufo_window(client, "the alien client's UFO window", ufoCoopId=real["coopId"])
        assert window["hyperwave"] is True, \
            f"the alien player's window lost the hyper-wave details for a conventional X-COM detection: {window}"
        print("PASS alert: the alien client's window for a conventionally detected UFO is the hyper-wave one",
              flush=True)

        client.ok({"cmd": "dismiss_popup"})

        # ---- CLOCK: the alien player's window holds the host's clock at once -------
        rows = {}
        popup_clock.run_popup(SimpleNamespace(host=host, client=client), "pvp_ufo",
                              popup_clock.ufo_trigger(spawned["ufo_id"]), "UfoDetectedState", rows, speed=1, step=1.0)
        assert rows.get("pvp_ufo_popup_hold") and rows.get("pvp_ufo_after_pop"), f"the alien player's window and the clock: {rows}"
        print("ALL PVP HYPER-WAVE UFO ALERT TESTS PASSED", flush=True)
    finally:
        shutdown_clients(host, client)


if __name__ == "__main__":
    main()
