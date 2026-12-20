"""Regression test: a soldier's stat string must not raise a battle desync alarm at battle start.

Player report (issue #251, a SHARED campaign, parallel turns): right after the briefing the second player's machine
reported "synced diverged at action 2: reveal", the automatic repair re-sent the whole battle, the copy was equal, and
the same alarm came back at the same event with the same hashes, again and again, until the players quit.

With a stat-string mod (the XcomUtil stat strings), a soldier's name in battle is its name plus a stat string
("Name/xyz"). Each machine builds that name itself from its own soldier record: the battle data the host sends does
not carry it. The stat string is display text: it depends on the player's own psiStrengthEval option, on whether the
psi research is done, and on when the soldier's record last worked it out (loading a game does; finishing the psi
research does not). So the two machines can show different stat strings for the same soldier, and the `synced` hash,
which mixed the battle name in, called that a desync that no repair could clear.

This test stages it with the Coop_StatString_Test mod (every soldier whose psi strength is shown gets "/x") and the
psiStrengthEval option (a per-player option, never synced) off on the host and on on the client: a skirmish has the
psi research done, so the client's soldiers whose psi skill is 0 get "/x" and the host's do not. The client's soldiers
get psi skill 0 on the host before the battle starts (a soldier with psi skill shows psi letters to every player).
One boot, the mod on both machines: a two-player co-op skirmish (map seed 1, the client commands two soldiers).
Checks:
  staged      the mod is active on both machines and at least one soldier's battle name is "<raw name>" on the host
              and "<raw name>/x" on the client, with the same raw name (else the test proves nothing).
  no_alarm    once the client has applied every event of the battle start: the client saw no desync, the host got no
              bt_desync report and offered no repair.
  turn_one    after both equip screens: turn 1 on both, every hash bucket (and the whole saved battle) equal, still no
              alarm.

PASS (exit 0) / FAIL (exit 2: a check failed or a step timed out). ONE run is the result.

Run:  python tools/coop_test/test_coop_statstring_names.py
"""
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from harness import GameClient, make_user_dir  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state, has_state  # noqa: E402
from test_host_combat import bring_up_lobby_roster_pinned  # noqa: E402

MOD_NAME = "Coop_StatString_Test"
MOD = os.path.join(HERE, "mods", MOD_NAME)
MOD_ACTIVE_LINE = "- Coop_StatString_Test v1.0"
HOST_OPTIONS = {"psiStrengthEval": False}    # each player's own display option
CLIENT_OPTIONS = {"psiStrengthEval": True}
KEY = "49317"                         # this file's lobby key
SEED_MAP = 1
SEAT_COUNT = 2
STAT = "/x"                           # the mod's stat string, after the raw name
FACTION_PLAYER = 0
APPLY_S = 15                          # bound for the client to apply the battle start's events
LOG_S = 10
ALARM_LINES = ("peer bt_desync", "automatic repair offered")


def log_text(gc):
    try:
        with open(os.path.join(gc.user_dir, "openxcom.log"), "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def mod_active(gc):
    deadline = time.time() + LOG_S
    while time.time() < deadline:
        if MOD_ACTIVE_LINE in log_text(gc):
            return True
        time.sleep(0.25)
    return False


def alarms(host, client):
    """The alarm signals on both machines: client desyncSeen and the host's report / repair log lines."""
    text = log_text(host)
    return {"clientDesyncSeen": bool(event_state(client).get("desyncSeen")),
            "hostDesyncSeen": bool(event_state(host).get("desyncSeen")),
            "hostLog": {k: text.count(k) for k in ALARM_LINES}}


def no_alarm(a):
    return not a["clientDesyncSeen"] and not a["hostDesyncSeen"] and not any(a["hostLog"].values())


def names(gc):
    """{unit id: (battle name, raw name)} for every player-faction soldier on this machine."""
    player = {u["id"] for u in battle_state(gc).get("units", []) if u.get("faction") == FACTION_PLAYER}
    cen = gc.cmd({"cmd": "synced_census"})
    return {u["id"]: (u.get("name"), u.get("rawName")) for u in cen.get("units", []) if u["id"] in player}


def drive_to_briefings(host, client):
    """drive_to_battlescape's steps up to the host's briefing OK and the client's briefing dismissal (its equip
    screens come later, so an alarm at the battle start is read before anything else runs)."""
    host.ok({"cmd": "lobby_action"})
    host.wait_for("host at battle settings", lambda: (not has_state(host, "LobbyMenu")) or None)
    staged = []
    for i in range(SEAT_COUNT):
        r = host.cmd({"cmd": "newbattle_seat_soldier", "seat": session.COOP_SEAT_1, "index": i})
        assert r.get("ok"), f"newbattle_seat_soldier {i}: {r}"
        t = host.cmd({"cmd": "set_soldier_training", "soldierId": r["soldierId"], "psiSkill": 0})
        assert t.get("ok"), f"set_soldier_training {r['soldierId']}: {t}"
        staged.append(r["soldierId"])
    print("EVIDENCE psi_skill_zero %s" % json.dumps(staged), flush=True)
    host.ok({"cmd": "set_seed", "seed": SEED_MAP})
    host.ok({"cmd": "newbattle_ok"})
    host.wait_for("host briefing", lambda: has_state(host, "BriefingState"), timeout=60)
    client.wait_for("client briefing", lambda: has_state(client, "BriefingState") or None, timeout=90)
    host.ok({"cmd": "click_widget", "match": "ok"})
    session.dismiss_client_briefing(client)


def wait_applied(host, client):
    """Until the client has applied every event the host sent (at least two), or an alarm shows. Returns the reads."""
    t0, last = time.time(), {}
    while time.time() - t0 < APPLY_S:
        c, h = event_state(client), event_state(host)
        last = {"t": round(time.time() - t0, 2), "hostEmitted": h.get("lastSeqEmitted"),
                "clientApplied": c.get("lastSeqApplied"), "clientQueue": c.get("queueDepth"),
                "hostPhase": h.get("phase"), "desyncSeen": [h.get("desyncSeen"), c.get("desyncSeen")]}
        if any(last["desyncSeen"]):
            return False, last
        if ((h.get("lastSeqEmitted") or 0) >= 2 and c.get("lastSeqApplied") == h.get("lastSeqEmitted")
                and c.get("queueDepth") == 0):
            return True, last
        time.sleep(0.1)
    return False, last


def main():
    t0 = time.time()
    host = GameClient("host", None, make_user_dir("statstring_host", mods=[MOD], options=HOST_OPTIONS))
    client = GameClient("client", None, make_user_dir("statstring_client", mods=[MOD], options=CLIENT_OPTIONS))
    fails = []
    try:
        bring_up_lobby_roster_pinned(host, client, KEY)
        drive_to_briefings(host, client)
        applied, reads = wait_applied(host, client)

        # staged: the two machines show different stat strings for the same soldier
        active = [mod_active(host), mod_active(client)]
        nh, nc = names(host), names(client)
        split = {i: [nh[i][0], nc[i][0]] for i in sorted(nh) if i in nc
                 and nh[i][1] == nc[i][1] and nh[i][0] == nh[i][1] and nc[i][0] == nc[i][1] + STAT}
        print("EVIDENCE staged %s" % json.dumps({"modActive": active, "host": nh, "client": nc, "split": split},
                                                 default=str), flush=True)
        if active != [True, True] or not split:
            fails.append(f"staged: mod active host/client {active}; soldiers named '<raw>' on the host and "
                         f"'<raw>{STAT}' on the client: {split} (want at least one)")

        # no_alarm: the battle start's events applied with no desync and no repair
        a = alarms(host, client)
        print("EVIDENCE no_alarm %s" % json.dumps({"applied": applied, "reads": reads, "alarms": a}), flush=True)
        if not (applied and no_alarm(a)):
            fails.append(f"no_alarm: applied {applied} {reads}; alarms {a}")

        # turn_one: both equip screens, then the whole hash at turn 1
        if not fails:
            session.equip_both_ready(host, client)
            session.dismiss_battle_start_overlays(host)
            session.dismiss_battle_start_overlays(client)
            session.wait_seq_barrier(host, client, timeout=30)
            turns = [battle_state(host).get("turn"), battle_state(client).get("turn")]
            try:
                session.assert_hash_clean(host, client, full=True, what="turn 1")
                hashed = "all buckets EQUAL"
            except AssertionError as e:
                hashed = str(e)[:600]
            a = alarms(host, client)
            print("EVIDENCE turn_one %s" % json.dumps({"turn": turns, "hash": hashed, "alarms": a}), flush=True)
            if turns != [1, 1] or hashed != "all buckets EQUAL" or not no_alarm(a):
                fails.append(f"turn_one: turn host/client {turns}; hash {hashed}; alarms {a}")
    except Exception as e:
        fails.append(f"step failed: {type(e).__name__}: {str(e)[:800]}")
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception:
                pass

    print("==== RESULT ====")
    for f in fails:
        print("FAIL " + f)
    print(f"test_coop_statstring_names: {'PASS' if not fails else 'FAIL'} in {time.time() - t0:.1f}s", flush=True)
    sys.exit(2 if fails else 0)


if __name__ == "__main__":
    main()
