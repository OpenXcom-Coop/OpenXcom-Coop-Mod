"""test_crosshair_accuracy_synced_live.py: the crosshair's accuracy display follows a synced battleUFOExtenderAccuracy
change at once on both machines, with no battle screen rebuild.

battleUFOExtenderAccuracy is a synced battle rule (one value per session, the host's). With the per-player
oxceShowAccuracyOnCrosshair at its default 1, the crosshair shows the accuracy value only while that rule is on. The map
used to read the pair once, when the battle screen was built, so a change made during the battle never reached the
crosshair until that machine rebuilt its battle screen (its own options OK, or the next battle).

ONE boot: test_client_shoot's classic terror boot (lobby key KEY), default options on both machines (the rule off,
oxceShowAccuracyOnCrosshair 1). Steps:
  1. host: synced_option_request battleUFOExtenderAccuracy true (the Advanced screen's own submit)
  2. client: synced_option_request battleUFOExtenderAccuracy false (the request goes through the host)
Cells:
  start        precondition: before 1, the rule false and battle_state.showInfoOnCursor false on both
  on-applied   precondition: after 1, the rule true on both within APPLY_S
  on-live      after 1, showInfoOnCursor true on both                                    (fails without the fix)
  off-applied  precondition: after 2, the rule false on both within APPLY_S
  off-live     after 2, showInfoOnCursor false on both
  no-rebuild   neither machine's state stack changed (no battle screen rebuild)
  common       every hash bucket equal, desyncSeen false on both
One EVIDENCE line, one PASS/FAIL line per cell. No skip path; exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_crosshair_accuracy_synced_live.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import test_client_shoot as CS  # noqa: E402
import test_pvp_gm3 as G3F  # noqa: E402

KEY = "47285"
RULE = "battleUFOExtenderAccuracy"
APPLY_S = 5.0                # a synced change lands on both machines
POLL_S = 0.05


def wait_until(pred, timeout, interval=POLL_S):
    t0 = time.time()
    while True:
        try:
            v = pred()
        except Exception:
            v = None
        if v:
            return True, round(time.time() - t0, 2)
        if time.time() - t0 >= timeout:
            return False, round(time.time() - t0, 2)
        time.sleep(interval)


def rule(gc):
    return (gc.cmd({"cmd": "option_values", "ids": [RULE]}).get("values") or {}).get(RULE)


def view(host, client):
    return {gc.name: {"rule": rule(gc), "showInfoOnCursor": battle_state(gc).get("showInfoOnCursor"),
                      "stack": session.states_stripped(gc)} for gc in (host, client)}


def both(v, key, want):
    return all(v[n][key] == want for n in ("host", "client"))


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("crosshair_live_host"))
    client = GameClient("client", None, make_user_dir("crosshair_live_client"))
    cells = {}
    ev = {}
    try:
        CS.PORT = KEY
        CS.boot(host, client)
        session.wait_host_idle(host, client, timeout=10)
        v0 = ev["0_start"] = view(host, client)
        cells["start"] = both(v0, "rule", False) and both(v0, "showInfoOnCursor", False)

        # 1. the host turns the rule on
        ev["1_request"] = host.cmd({"cmd": "synced_option_request", "id": RULE, "value": True})
        ev["1_applied"] = wait_until(lambda: rule(host) is True and rule(client) is True, APPLY_S)
        v1 = ev["1_after"] = view(host, client)
        cells["on-applied"] = bool(ev["1_applied"][0])
        cells["on-live"] = both(v1, "showInfoOnCursor", True)

        # 2. the client turns it off (through the host)
        ev["2_request"] = client.cmd({"cmd": "synced_option_request", "id": RULE, "value": False})
        ev["2_applied"] = wait_until(lambda: rule(host) is False and rule(client) is False, APPLY_S)
        v2 = ev["2_after"] = view(host, client)
        cells["off-applied"] = bool(ev["2_applied"][0])
        cells["off-live"] = both(v2, "showInfoOnCursor", False)
        cells["no-rebuild"] = all(v[n]["stack"] == v0[n]["stack"] for v in (v1, v2) for n in ("host", "client"))

        try:
            session.assert_hash_clean(host, client, full=True, what="crosshair_live")
            cells["common"] = (not event_state(host).get("desyncSeen")) and not event_state(client).get("desyncSeen")
        except AssertionError as e:
            cells["common"] = False
            ev["common"] = str(e)[:400]
    except Exception as e:
        G3F.capture("boot", f"{type(e).__name__}: {str(e)[:600]}", (host, client))
        cells["boot"] = False
    finally:
        print(f"EVIDENCE crosshair_accuracy_synced_live: {json.dumps(ev, default=str)}", flush=True)
        G3F.shut(host, client)
    for k, ok in cells.items():
        print(f"{'PASS' if ok else 'FAIL'} {k}", flush=True)
    fails = sum(1 for ok in cells.values() if not ok)
    print(f"test_crosshair_accuracy_synced_live: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s",
          flush=True)
    sys.exit(0 if not fails else 2)


if __name__ == "__main__":
    main()
