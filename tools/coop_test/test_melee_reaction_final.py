"""test_melee_reaction_final.py: an alien's melee attack draws the second player's melee reaction, and the alien
keeps hitting before the reaction runs. Every machine ends with the same unit stats.

With extendedMeleeReactions on (X-Piratez sets 2), the alien's MeleeAttackBState checks reactions after each hit.
A reaction is queued behind the alien's state (statePushBack), and the host opens the reactor's `reaction` context
at once (coopBeginReaction). The alien's next hit then runs, and is emitted, inside that context. The context's
bt_action_end carries the REACTOR's final TU / energy. The client used to resolve a bt_action_end's unit from the
first unit-naming ev of that action, which here is the alien's hit, so it wrote the reactor's TU and energy onto
the alien and froze on DESYNC bucket=unitsStats at that end.

One scenario, ONE boot:

  melee_reaction  (cycle 1, battle turn 1 -> 2). The terror map of test_zombie (snakeman race, SEED_MAP), with the
      Coop_MeleeReact_Test mod (extendedMeleeReactions 2, a harmless chryssalid claw) on both machines. C (client
      seat soldier) on C_TILE facing Ch, stripped, a stun rod in the right hand, reactions C_REACTIONS, full TU (BOTH);
      Ch (the chryssalid) adjacent on CH_TILE facing C, base tu CH_TU (BOTH, recovered at its side start). Both
      machines press END TURN; host set_seed SEED_PRESS right before its press. Ch attacks C several times and C
      reacts.
      PASS: at least one host `reaction` context with actorId C holds a `melee` ev whose payload actor is Ch (the
      interleave this test exists for); hash_now full EQUAL on all buckets; desyncSeen false on both; C's and Ch's
      tu / energy / health / stun equal on both.

Prints ONE "EVIDENCE melee_reaction:" line with both machines' fields before its pass conditions are checked.
One run is the result. Exit 0 when the scenario passes, 2 otherwise (a bring-up failure is also 2).

Run:  python tools/coop_test/test_melee_reaction_final.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir
import session
from session import battle_state, event_state, pin_ai_neutral, assert_hash_clean
from test_delta_core import short, both, tele_both, common_fails, finish
from test_ai_origins import ctx_view, sv, bring_up_lobby_roster_pinned
from test_turn_cues import begin, end, cycle, rec_evidence, payload

MOD_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods", "Coop_MeleeReact_Test")

# ----- bring-up (test_zombie's map) -----
SEED_MAP = 1                     # set_seed in pre_ok right before newbattle_ok
MISSION, RACE = "STR_TERROR_MISSION", "STR_SNAKEMAN"
SEATED = [8, 9]                  # the client seat's soldiers
PORT = "48641"
FACTION_PLAYER = 0

# ----- melee_reaction -----
C_ID = 8                         # client seat soldier, the reactor
CH_ID = 1000009                  # the chryssalid, the attacker
CH_TYPE = "STR_CHRYSSALID_TERRORIST"
C_TILE, C_DIR = (24, 24, 0), 2   # open street, faces Ch
CH_TILE, CH_DIR = (25, 24, 0), 6  # adjacent, faces C
C_REACTIONS = 100
CH_TU = 110                      # set_stat tu (no refill): several 15-TU hits at the hostile side
TU_MAX = 255                     # battle_set_unit_state tu: clamped to the unit's max TU
SEED_PRESS = 2                   # host set_seed right before its END TURN press
UNIT_KEYS = ("tu", "energy", "health", "stun", "status", "isOut", "x", "y", "z", "direction")


def units(gc):
    return session.units_by_id(battle_state(gc))


def uview(u):
    return {k: u.get(k) for k in UNIT_KEYS} if u else None


def run_melee_reaction(host, client, ctx):
    rec = begin(host, client)
    tele_both(host, client, C_ID, C_TILE, C_DIR)
    tele_both(host, client, CH_ID, CH_TILE, CH_DIR)
    for gc in (client, host):  # client first
        r = gc.cmd({"cmd": "battle_strip_unit", "unit": C_ID})
        assert r.get("ok"), f"battle_strip_unit C on {gc.name}: {r}"
    session.wait_seq_barrier(host, client)
    gr = both(host, client, {"cmd": "battle_give", "unit": C_ID, "item": "STR_STUN_ROD", "slot": "STR_RIGHT_HAND"},
              ("weaponId",))
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": C_ID, "stat": "reactions",
                        "value": C_REACTIONS}, ("tu",))
    both(host, client, {"cmd": "battle_set_unit_state", "unit": C_ID, "tu": TU_MAX}, ("tu",))
    both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": CH_ID, "stat": "tu",
                        "value": CH_TU}, ("tu",))
    uh0, uc0 = units(host), units(client)
    staged = {"C": {"host": uview(uh0.get(C_ID)), "client": uview(uc0.get(C_ID))},
              "Ch": {"host": uview(uh0.get(CH_ID)), "client": uview(uc0.get(CH_ID))}}
    cycle(host, client, SEED_PRESS, rec, "cycle 1")
    end(host, client, rec)
    hev = rec["hev"]
    closed = rec["closed"]
    reactions = [c for c in closed if c.get("origin") == "reaction" and c.get("actorId") == C_ID]
    react_ids = {c.get("actionId") for c in reactions}
    melee = [(e["seq"], e["actionId"], payload(rec, e)) for e in hev if e["kind"] == "melee"]
    interleaved = [m for m in melee if m[1] in react_ids and (m[2] or {}).get("actor") == CH_ID]
    uh, uc = rec["uh"], rec["uc"]
    final = {"C": {"host": uview(uh.get(C_ID)), "client": uview(uc.get(C_ID))},
             "Ch": {"host": uview(uh.get(CH_ID)), "client": uview(uc.get(CH_ID))}}
    print(f"EVIDENCE melee_reaction: give={gr.get('weaponId')} staged={staged}; seed {SEED_PRESS}; contexts="
          f"{[ctx_view(c) for c in closed]}; melee (seq, actionId, payload)={melee}; interleaved={interleaved}; "
          f"final units={final}; diff={rec['diff']} desync={rec['desync']}; {rec_evidence(rec)}", flush=True)
    fails = list(rec["notes"])
    if not interleaved:
        fails.append(f"no `melee` ev by Ch inside a `reaction` context of C (reaction contexts "
                     f"{[ctx_view(c) for c in reactions]}, melee evs {melee}): the scenario did not exercise the "
                     f"interleave")
    for who in ("C", "Ch"):
        h, c = final[who]["host"], final[who]["client"]
        if h != c:
            fails.append(f"{who} host={h} client={c} (want equal)")
    fails += common_fails(host, client, rec["before"], {}, "melee_reaction")
    finish(fails)


SCENARIOS = (("melee_reaction", run_melee_reaction),)


def boot(host, client):
    bring_up_lobby_roster_pinned(host, client, PORT)
    seated = {}

    def pre_seat(h):
        r = h.cmd({"cmd": "newbattle_race", "race": RACE})
        assert r.get("ok"), f"newbattle_race {RACE} refused: {r}"

    session.drive_to_battlescape(host, client, seated, mission=MISSION, seat_count=2, pre_seat=pre_seat,
                                 pre_ok=lambda h: h.ok({"cmd": "set_seed", "seed": SEED_MAP}))
    hs, cs = battle_state(host), battle_state(client)
    assert seated.get("soldierIds") == SEATED, f"seated {seated.get('soldierIds')} (want {SEATED})"
    pinned = pin_ai_neutral(host, client, tag="test_melee_reaction_final")
    assert CH_ID in pinned, f"pin_ai_neutral pinned {pinned} (want {CH_ID} among them)"
    uh, uc = session.units_by_id(hs), session.units_by_id(cs)
    ch = ((uh.get(CH_ID) or {}).get("type"), (uc.get(CH_ID) or {}).get("type"))
    assert ch == (CH_TYPE, CH_TYPE), f"Ch {CH_ID} type host, client={ch} (want {CH_TYPE})"
    for uid, u in sorted(uh.items()):
        if u.get("faction") == FACTION_PLAYER and not u.get("isOut"):
            both(host, client, {"cmd": "battle_action", "action": "set_stat", "unit": uid, "stat": "reactions",
                                "value": 0}, ("tu",))
    session.wait_host_idle(host, client, timeout=30)
    assert_hash_clean(host, client, full=True, what="bring-up")
    print(f"[test_melee_reaction_final] boot ok: {MISSION} + {RACE} SEED_MAP={SEED_MAP} mapFingerprint="
          f"{hs.get('mapFingerprint')!r} seated={SEATED} pinned={len(pinned)}", flush=True)
    return {}


def main():
    t0 = time.time()
    host = GameClient("host", 49980, make_user_dir("melee_reaction_final_host", mods=[MOD_DIR]))
    client = GameClient("client", 49981, make_user_dir("melee_reaction_final_client", mods=[MOD_DIR]))
    results = {}
    try:
        try:
            ctx = boot(host, client)
        except Exception as e:  # a bring-up failure fails the whole run
            print(f"FAIL boot: {type(e).__name__}: {e}", flush=True)
            return 2
        for name, fn in SCENARIOS:
            try:
                fn(host, client, ctx)
                results[name] = True
                print(f"PASS {name}", flush=True)
            except Exception as e:
                results[name] = False
                kind = "" if isinstance(e, AssertionError) else f"{type(e).__name__}: "
                print(f"FAIL {name}: {kind}{e}", flush=True)
    finally:
        for gc in (host, client):
            try:
                gc.shutdown()
            except Exception as e:
                print(f"[test_melee_reaction_final] shutdown {gc.name}: {short(e)}", flush=True)
    passed = [n for n, _ in SCENARIOS if results.get(n)]
    failed = [n for n, _ in SCENARIOS if not results.get(n)]
    print(f"\ntest_melee_reaction_final: {len(passed)}/{len(SCENARIOS)} passed (pass={passed} fail={failed}) in "
          f"{time.time() - t0:.1f}s", flush=True)
    return 0 if not failed else 2


if __name__ == "__main__":
    sys.exit(main())
