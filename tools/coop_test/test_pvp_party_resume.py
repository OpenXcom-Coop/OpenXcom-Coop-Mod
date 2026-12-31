"""PvP campaign with two X-COM players and one alien player: the save keeps every player's side, wallet and research.

Seats 0 and 2 play X-COM, seat 1 plays the aliens. Seat 2 buys and starts a research project, the host saves, everybody
leaves to the main menu, the host loads the save and all three come back.

Red before the change: the save holds one wallet and one research list, and the side of one player besides the host.

Cells, each compares a machine after the resume with the same machine before the save:
  sides     who plays the aliens, by every machine's own list, and which side the machine itself plays
  bases     the bases and their owners
  wallets   a wallet for each X-COM player and for nobody else, and the balance each player is shown
  research  each X-COM player's own list, and the running project in seat 2's base
  refused   a purchase of the alien player is still refused and costs nobody anything
  equal     every world equal to the host's
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_resume.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pvp_party as PP  # noqa: E402
import session  # noqa: E402

GAMES = 3
ALIENS = (1,)
SAVE = "pvp_party_resume.sav"
CELLS = ("sides", "bases", "wallets", "research", "refused", "equal")
RESULTS = {}


def cell(name, bad, good):
    print(f"{'FAIL' if bad else 'PASS'} {name}: {'; '.join(bad) if bad else good}", flush=True)
    RESULTS[name] = not bad


def snapshot(p, gc):
    sides = gc.ok({"cmd": "coop_sides"})
    lists = gc.ok({"cmd": "separate_profile_state"})["players"]
    return {"sides": [sorted((s["name"], s["playsAliens"]) for s in sides["seats"]), sides["playsAliens"]],
            "bases": sorted((b["name"], b["ownerPlayerName"]) for b in PP.bases(gc)),
            "wallets": [PP.wallets(gc), PP.shown_funds(gc)],
            "research": [{e["name"]: sorted(e.get("completedResearch") or []) for e in lists},
                         sorted((b["name"], r["name"]) for b in PP.bases(gc) for r in b["research"])]}


def play(p):
    xcom = PP.start(p, ALIENS)
    actor = xcom[-1]
    gc, base = p.seat(actor), p.bases[actor]
    gc.ok({"cmd": "buy", "item": PP.RIFLE, "count": PP.RIFLES, "base": base})
    topic = gc.ok({"cmd": "available_research", "base": base})["topics"][0]
    gc.ok({"cmd": "research_start", "topic": topic, "scientists": 1, "base": base})
    p.wait_all("the project on every machine",
               lambda m: any(r["name"] == topic for b in PP.bases(m) if b["name"] == base for r in b["research"]), timeout=30)
    p.wait_all("the purchase on every machine", lambda m: any(b["transfers"] for b in PP.bases(m)), timeout=30)
    before = {s: snapshot(p, p.seat(s)) for s in PP.seats(p)}
    print(f"EVIDENCE before: {json.dumps(before, sort_keys=True, default=str)[:3000]}", flush=True)
    p.host.ok({"cmd": "save_game", "file": SAVE})
    for m in list(p.clients) + [p.host]:
        m.ok({"cmd": "disconnect_to_menu"})
        m.wait_for("main menu", lambda m=m: PP.top(m) == "MainMenuState", timeout=60)
    p.resume(SAVE)
    p.slow_clock()
    after = {s: snapshot(p, p.seat(s)) for s in PP.seats(p)}
    names, aliens = {p.names[s] for s in xcom}, {p.names[s] for s in ALIENS if p.has_seat(s)}
    own = {"sides": lambda s, v: {n for n, a in v[0] if a} == aliens and v[1] == (p.names[s] in aliens),
           "bases": lambda s, v: {o for _, o in v} == names,
           "wallets": lambda s, v: set(v[0]) == names and v[1] == (PP.SHOWN if p.names[s] in aliens else v[0][p.names[s]]),
           "research": lambda s, v: set(v[0]) == names and v[1] == [(base, topic)]}
    for key, right in own.items():
        bad = [f"control: seat {s} before the save {before[s][key]}" for s in before if not right(s, before[s][key])]
        bad += [f"seat {s}: {after[s][key]}, before {before[s][key]}" for s in before if after[s][key] != before[s][key]]
        cell(key, bad, "as before the save on every machine")
    wallets, answers = PP.wallets(p.host), {}
    for s in ALIENS:
        if not p.has_seat(s):
            continue
        fails = p.seat(s).ok({"cmd": "shared_stats"})["failCount"]
        p.seat(s).ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": 0, "payload": {"items": [{"id": PP.RIFLE, "qty": 1}]}})
        PP.wait(lambda: p.seat(s).ok({"cmd": "shared_stats"})["failCount"] > fails, PP.APPLY_S)
        answers[s] = p.seat(s).ok({"cmd": "shared_stats"})["failCount"] - fails
    time.sleep(PP.QUIET_S)
    cell("refused", [] if all(a == 1 for a in answers.values()) and PP.wallets(p.host) == wallets
         else [f"refusals {answers}, wallets {wallets} -> {PP.wallets(p.host)}"], f"refusals {answers}, wallets unchanged")
    for m in p.all:
        PP.close_windows(m)
    p.assert_worlds_equal("after the resume")
    cell("equal", [], "every world equal to the host's")


def main():
    import party
    t0, error = time.time(), None
    with party.Party("pvp_resume", players=GAMES) as p:
        try:
            play(p)
        except Exception as e:  # noqa: BLE001 - every cell that was not reached is reported below
            error = f"{type(e).__name__}: {str(e)[:500]}"
            print(f"CAPTURE {error}; {[(s, session.states_stripped(p.seat(s))) for s in PP.seats(p)]}", flush=True)
    for name in CELLS:
        if name not in RESULTS:
            cell(name, [f"blocked: {error or 'not reached'}"], "")
    passed = sum(RESULTS.values())
    print(f"\n==== resume of a campaign with two X-COM players: {passed}/{len(CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====")
    sys.exit(0 if passed == len(CELLS) else 1)


if __name__ == "__main__":
    main()
