"""PvP campaign with two X-COM players and one alien player: the save keeps every player's side, wallet and research.

Seats 0 and 2 play X-COM, seat 1 plays the aliens. Seat 2 buys and starts a research project, the host saves, everybody
leaves to the main menu, the host loads the save and all three come back.

Red before the change: the save holds one wallet and one research list, and the side of one player besides the host.

Cells, each compares a machine after the resume with the same machine before the save:
  sides     who plays the aliens, by every machine's own list, and which side the machine itself plays
  bases     the bases and their owners
  wallets   a wallet for each X-COM player and for nobody else, and the balance each player is shown
  research  each X-COM player's own list, and the running project in seat 2's base
  refused   a purchase of the alien player in every base is still refused and costs nobody anything
  equal     every world equal to the host's
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_resume.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pvp_party as PP  # noqa: E402
import session  # noqa: E402
from pvp_party import RESULTS, cell, evidence  # noqa: E402

GAMES = 3
ALIENS = (1,)
ROW = "resume"
SAVE = "pvp_party_resume.sav"
CELLS = ("sides", "bases", "wallets", "research", "refused", "equal")


def snapshot(gc):
    sides = gc.ok({"cmd": "coop_sides"})
    lists = gc.ok({"cmd": "separate_profile_state"})["players"]
    return {"sides": [sorted((s["name"], s["playsAliens"]) for s in sides["seats"]), sides["playsAliens"]],
            "bases": sorted((b["name"], b["ownerPlayerName"]) for b in PP.bases(gc)),
            "wallets": [PP.wallets(gc), PP.shown_funds(gc)],
            "research": [{e["name"]: sorted(e.get("completedResearch") or []) for e in lists},
                         sorted((b["name"], r["name"]) for b in PP.bases(gc) for r in b["research"])]}


def quit_and_resume(p, file):
    """The host saves, everybody goes to the main menu, and everybody comes back into the loaded save."""
    p.host.ok({"cmd": "save_game", "file": file})
    for m in list(p.clients) + [p.host]:
        m.ok({"cmd": "disconnect_to_menu"})
        m.wait_for("main menu", lambda m=m: PP.top(m) == "MainMenuState", timeout=60)
    p.resume(file)
    p.slow_clock()


def refused(p, row):
    """A purchase of every alien player in every base."""
    wallets, count, answers = PP.wallets(p.host), len(PP.bases(p.host)), {}
    for s in p.aliens:
        fails = p.seat(s).ok({"cmd": "shared_stats"})["failCount"]
        for index in range(count):
            p.seat(s).ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": index,
                          "payload": {"items": [{"id": PP.RIFLE, "qty": 1}]}})
        PP.wait(lambda: p.seat(s).ok({"cmd": "shared_stats"})["failCount"] >= fails + count, PP.APPLY_S)
        answers[s] = p.seat(s).ok({"cmd": "shared_stats"})["failCount"] - fails
    time.sleep(PP.QUIET_S)
    cell(row, "refused", [] if all(a == count for a in answers.values()) and PP.wallets(p.host) == wallets
         else [f"refusals {answers}, wallets {wallets} -> {PP.wallets(p.host)}"], f"refusals {answers}, wallets unchanged")
    for m in p.all:
        PP.close_windows(m)


def expected(p, projects):
    """What a snapshot has to say by itself: {part: is it right at seat s}. projects: the running ones, [(base, topic)]."""
    names = {p.names[s] for s in PP.seats(p) if s not in p.aliens}
    aliens = {p.names[s] for s in p.aliens}
    return {"sides": lambda s, v: {n for n, a in v[0] if a} == aliens and v[1] == (p.names[s] in aliens),
            "bases": lambda s, v: {o for _, o in v} == names,
            "wallets": lambda s, v: set(v[0]) == names and v[1] == (PP.SHOWN if p.names[s] in aliens else v[0][p.names[s]]),
            "research": lambda s, v: set(v[0]) == names and v[1] == projects}


def compare(p, row, before, after, own):
    """One cell per entry of own, {part of snapshot(): is it right at seat s}. before and after: {seat: snapshot()}."""
    for key, right in own.items():
        bad = [f"control: seat {s} before it {before[s][key]}" for s in before if not right(s, before[s][key])]
        bad += [f"seat {s}: {after[s][key]}, before {before[s][key]}" for s in before if after[s][key] != before[s][key]]
        cell(row, key, bad, "as before on every machine")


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
    before = {s: snapshot(p.seat(s)) for s in PP.seats(p)}
    evidence("before", seats=before)
    quit_and_resume(p, SAVE)
    after = {s: snapshot(p.seat(s)) for s in PP.seats(p)}
    compare(p, ROW, before, after, expected(p, [(base, topic)]))
    refused(p, ROW)
    p.assert_worlds_equal("after the resume")
    cell(ROW, "equal", [], "every world equal to the host's")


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
        if f"{ROW}.{name}" not in RESULTS:
            cell(ROW, name, [f"blocked: {error or 'not reached'}"], "")
    passed = sum(RESULTS.values())
    print(f"\n==== resume of a campaign with two X-COM players: {passed}/{len(CELLS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s ====")
    sys.exit(0 if passed == len(CELLS) else 1)


if __name__ == "__main__":
    main()
