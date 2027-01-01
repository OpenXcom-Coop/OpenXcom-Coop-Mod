"""Regression: Cydonia must stream its Mars map to both campaign players.

ConfirmCydoniaState is a separate final-mission entry point; it does not pass
through ConfirmLandingState. Cover both campaign models so this path cannot
silently fall back to a host-only battle again.

ConfirmCydoniaState uses the battle-start handshake (CoopHandshake::offerBattle):
vanilla generates the battle exactly like SP, then offerBattle() ships it, for
both "coop" (SEPARATE) and "shared" campaigns (both are gamemode 0/1 "classic").

The host must click its briefing OK BEFORE waiting for the
client's battle entry. That click runs startFirstTurn() and emits the prepared
battle offer. The client reaches BattlescapeState only after the streamed blob
is verified and loaded, with a read-only entry briefing above it. Assertions mirror
test_handshake.py: phase-Active log lines on both machines + BattlescapeState
in the state stack on both machines. This test does not assert saveBlob
equality (test_handshake.py does), only that onReady() ran to completion and
phase reached Active.
The missionType/mapSizeXYZ/mapFingerprint equality checks are a read-only
query against SavedBattleGame/Tile that proves both machines loaded the SAME
streamed map.

Run:  python tools/coop_test/test_cydonia_coop_start.py
Exit 0 = pass; 2 = failure.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
from harness import shutdown_clients  # run_mode's clean-up
import session


def states(gc):
    return [s.replace("class OpenXcom::", "") for s in session.states(gc)]


def top_state(gc):
    st = states(gc)
    return st[-1] if st else None


def _has(gc, name):
    return session.has_state(gc, name)


def _base(gc):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"]
                if not b.get("coopBase") and not b.get("coopIcon"))


def _craft_and_soldiers(gc):
    base = _base(gc)
    craft = next(c for c in base["crafts"] if "SKYRANGER" in c["type"])
    roster = gc.ok({"cmd": "get_soldiers"})["bases"]
    soldiers = next(b["soldiers"] for b in roster
                    if not b.get("coopBaseFlag"))
    return craft["id"], [s["id"] for s in soldiers], base["name"]


def _seat(gc, craft_id, soldier_ids, base_name):
    # One Separate world holds both players' bases, and craft ids repeat per
    # base (both have Skyranger 1): name the base the craft belongs to.
    for sid in soldier_ids:
        gc.ok({"cmd": "craft_assign", "craft_id": craft_id, "base": base_name,
               "soldier_id": sid, "on": False})
    for sid in soldier_ids[:2]:
        gc.ok({"cmd": "craft_assign", "craft_id": craft_id, "base": base_name,
               "soldier_id": sid, "on": True})


def _aboard(gc, craft_id, base_name=None):
    return sorted(s["id"] for b in gc.ok({"cmd": "get_soldiers"})["bases"]
                  if base_name is None or b["name"] == base_name
                  for s in b["soldiers"] if s["craftId"] == craft_id)


def log_lines(user_dir):
    log = os.path.join(user_dir, "openxcom.log")
    if not os.path.exists(log):
        return []
    with open(log, encoding="utf-8", errors="replace") as f:
        return f.readlines()


def grep_lines(lines, needle):
    return [l.rstrip("\n") for l in lines if needle in l]


def run_mode(mode, test_ports, coop_port):
    print(f"\n===== Cydonia {mode.upper()} =====")
    host_dir = make_user_dir(f"cydonia_{mode}_host")
    client_dir = make_user_dir(f"cydonia_{mode}_client")
    host = GameClient("host", test_ports[0], host_dir)
    client = GameClient("client", test_ports[1], client_dir)
    try:
        host.spawn(); host.connect()
        client.spawn(); client.connect()
        session.new_campaign(host, client, port=str(coop_port), campaign_mode=mode)

        host_craft, host_roster, host_base = _craft_and_soldiers(host)
        _seat(host, host_craft, host_roster, host_base)
        if mode == "coop":
            client_craft, client_roster, client_base = _craft_and_soldiers(client)
            _seat(client, client_craft, client_roster, client_base)
            # Separate craft_assign is a host command: wait for the host world.
            for craft, roster, base in ((host_craft, host_roster, host_base),
                                        (client_craft, client_roster, client_base)):
                host.wait_for(f"{base} squad seated",
                              lambda c=craft, r=roster, b=base:
                              (_aboard(host, c, b) == sorted(r[:2])) or None,
                              timeout=30)
        else:
            # Give the shared squad one unit from each seat and wait until the
            # replicated ownership/assignment commands have settled.
            for gc in (host, client):
                gc.ok({"cmd": "set_soldier_owner", "soldier_id": host_roster[0], "owner": 0})
                gc.ok({"cmd": "set_soldier_owner", "soldier_id": host_roster[1], "owner": 1})
            host.wait_for("shared squad seated",
                          lambda: (_aboard(host, host_craft) == sorted(host_roster[:2])) or None,
                          timeout=30)

        host.ok({"cmd": "open_cydonia", "craft_id": host_craft})
        host.wait_for("Cydonia confirmation",
                      lambda: _has(host, "ConfirmCydoniaState") or None)
        session.confirm_final_mission(host, client)

        # The host pushes BriefingState unconditionally right after vanilla
        # generation (exactly like SP - offerBattle() is a pure network side
        # effect and never touches the state stack, see CoopHandshake.h).
        host.wait_for("host briefing", lambda: _has(host, "BriefingState"), timeout=60)
        print("PASS: host reached BriefingState (vanilla push, unconditional)")

        # Briefing OK runs startFirstTurn() before emitting the prepared offer.
        host.ok({"cmd": "click_widget", "match": "ok"})
        host.wait_for("host battlescape",
                      lambda: _has(host, "BattlescapeState"), timeout=60)
        assert _has(host, "BattlescapeState"), \
            f"host should reach BattlescapeState after OK, stack={states(host)}"

        client.wait_for("client battlescape",
                        lambda: _has(client, "BattlescapeState"), timeout=180)
        print("PASS: client reached BattlescapeState (offer/accept/"
              "stream/blobSha-verify/load all succeeded)")

        time.sleep(3)  # let both logs flush the handshake lines

        host_log = log_lines(host_dir)
        client_log = log_lines(client_dir)

        offer_lines = grep_lines(host_log, "[coop-handshake] battle_offer sent")
        accept_lines = grep_lines(host_log, "[coop-handshake] battle_accept received")
        client_active_lines = grep_lines(client_log, "[coop-handshake] CLIENT phase Active")
        host_active_lines = grep_lines(host_log, "[coop-handshake] HOST phase Active")
        equal_lines = grep_lines(host_log, "[coop-handshake] battle_ready saveBlob EQUAL")
        differ_lines = grep_lines(host_log, "[coop-handshake] battle_ready saveBlob differs")

        assert offer_lines, "host log missing 'battle_offer sent' line"
        assert accept_lines, "host log missing 'battle_accept received' line"
        assert client_active_lines, "client log missing 'CLIENT phase Active' line"
        # SOFT GATE: onReady() proceeds to phase Active whether
        # the raw saveBlob matched or differed on
        # machine-local FOV/discovered state - see test_handshake.py's
        # docstring for the full trace. Only require ONE of the two outcome
        # lines to prove onReady() ran to completion.
        assert host_active_lines, \
            "host did not reach phase Active - onReady()'s soft gate should " \
            "proceed regardless of the saveBlob comparison"
        assert equal_lines or differ_lines, \
            "battle_ready arrived but neither 'saveBlob EQUAL' nor 'saveBlob " \
            "differs' was logged - onReady() did not run to completion"
        print("PASS: handshake log lines present on both machines "
              "(offer/accept/ready, host+client phase Active)")

        print("PASS: BOTH machines in BattlescapeState, host+client phase Active")

        battles = [gc.ok({"cmd": "battle_state"}) for gc in (host, client)]
        assert battles[0]["missionType"] == battles[1]["missionType"], battles
        assert battles[0]["mapSizeXYZ"] == battles[1]["mapSizeXYZ"], battles
        assert battles[0]["mapFingerprint"] == battles[1]["mapFingerprint"], battles
        print(f"PASS {mode}: both players loaded {battles[0]['missionType']} "
              f"with identical Mars map fingerprint {battles[0]['mapFingerprint']}")
    finally:
        # main catches this raise and runs the next mode, so a failed host shutdown must not
        # leave the client running beside it (shutdown_clients shuts every peer down before it raises)
        shutdown_clients(host, client)


def main():
    failures = []
    for mode, ports, coop_port in (
            ("coop", (48930, 48931), 48130),
            ("shared", (48932, 48933), 48132)):
        try:
            run_mode(mode, ports, coop_port)
        except Exception as exc:
            print(f"[FAIL] {mode}: {exc}")
            failures.append(f"{mode}: {exc}")

    if failures:
        print("\nCydonia co-op regression failures:", failures)
        sys.exit(2)
    print("\nCydonia co-op start passed in SEPARATE and SHARED campaigns.")


if __name__ == "__main__":
    main()
