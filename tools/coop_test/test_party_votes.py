"""Three players in one Shared campaign: the clock, the landing, the final mission and ABORT ask every player.

Players 1, 2 and 3 are the seats 0 (the host), 1 and 2.
Boot "campaign", in this order:
  clock_slowest   the slowest chosen speed counts, whoever chose it.
  clock_screen    a screen of player 2 and then one of player 3 stops the clock.
  land_all_no     players 1 and 2 say NO: player 3 is still asked and the craft waits. Player 3's NO sends it home.
  land_away       players 1 and 3 say NO, then the game of player 2 dies before it has answered: the craft waits. Player 2
                  comes back and has the question again, the others have not. Its NO sends the craft home.
  final_no        player 3 wants the final mission. Player 1 says YES: nothing starts. Player 2 says NO: it does not start.
  final_away      the same question and player 1's YES, then the game of player 2 dies: nothing starts. The others' windows
                  say that the vote is over. Once player 2 is back, all three can be asked again.
  land_one_yes    players 1 and 2 say NO, player 3 says YES: the craft lands and all three are in the battle.
  abort_no        player 3 presses ABORT and all three have the window with the three names. Player 1 says YES: still open.
                  Player 2 says NO: the battle goes on.
  abort_dead      player 2 has no living soldier and presses ABORT: the other two are asked, player 2 has no window. YES and
                  NO: the battle goes on.
  abort_yes       player 1 presses ABORT, player 3 says YES: the battle ends for all three.
  final_yes       player 2 wants it, players 1 and 3 say YES: all three are in the battle.
  abort_away      player 3 presses ABORT and player 1 says YES, then the game of player 2 dies: the battle does not end
                  and the vote is over for the other two.
  abort_again     player 2 is back in the battle: all three are asked once more, and three YES end it.
Boot "separate" (each player has a base with a craft):
  land_owner_no   player 3's craft arrives: only player 3 is asked, and the NO sends the craft home.
  land_owner_yes  player 3's YES lands it, and all three are in the battle.
Boot "battle" (custom battle):
  wounds          the last alien dies and every player has a wounded soldier: all three are asked whether the battle ends.
                  Two YES: it does not end and the third player is the one who is waited for. The third YES ends it.

A row whose start needs an earlier one is not run when that one failed. Exit 0 only if every row passes, else 2.
Run:  python tools/coop_test/test_party_votes.py [campaign] [separate] [battle]
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402

GAMES = 3
QUIET_S = 1.5       # long enough for an answer to travel to every machine and have its effect
ASK, GLOBE, CRAFT, WOUNDED = "ConfirmLandingState", "GeoscapeState", "STR_SKYRANGER", "ConfirmEndMissionState"
SPEEDS = {0: 1, 1: 12, 2: 60}       # button -> steps of five seconds in one go
WATCH_S = 1.2
WOUND = [0, 1, 0, 0, 0, 0]          # one fatal wound
results = {}


ufo_windows = [0]


def tops(gc):
    """The open windows of this game. The running world can detect a UFO at any moment: its window stops the clock and is
    no part of any row, so it is closed first."""
    while True:
        names = [s.split("::")[-1] for s in session.states(gc)]
        if names[-1:] != ["UfoDetectedState"]:
            return names
        gc.cmd({"cmd": "dismiss_popup"})
        ufo_windows[0] += 1
        time.sleep(0.05)


def vote(gc, action=None):
    """This machine's open vote with its window, or None."""
    v = gc.cmd({"cmd": "vote_state"})
    return v if v.get("active") and not v.get("finished") and v.get("menuOpen") and action in (None, v.get("action")) else None


def show(p):
    return json.dumps({n: {"screens": tops(gc), "vote": {k: v for k, v in gc.cmd({"cmd": "vote_state"}).items()
                                                         if k in ("active", "finished", "passed", "action", "votes")}}
                       for n, gc in enumerate(p.all)})


def expect(p, ok, what):
    if not ok:
        raise AssertionError("%s. %s" % (what, show(p)))


def stays(p, pred, what, seconds=QUIET_S):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        expect(p, pred(), what)
        time.sleep(0.05)


def answer(gc, text):
    """A real click, once the window has opened and the button can be pressed."""
    gc.wait_for("the button " + text, lambda: any(
        w.get("text") == text and w.get("visible") and not w.get("hidden")
        for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []) or None, timeout=15, interval=0.05)
    gc.ok({"cmd": "click_widget", "match": text})


def asked(p, action, seats, asker):
    """Exactly the players in `seats` have the window of this vote, it lists them and nobody else, and only the asker's YES
    is in it (when the asker is one of them)."""
    p.wait_all("the vote window", lambda gc: vote(gc, action), seats=seats, timeout=15)
    for n in set(range(GAMES)) - set(seats):
        stays(p, lambda: "VoteMenu" not in tops(p.seat(n)), "player %d has the window too" % (n + 1), 0.5)
    for n in seats:
        v = vote(p.seat(n), action) or {}
        named = [name for name in p.names if name in (v.get("menuRows") or "")]
        expect(p, named == [p.names[s] for s in seats], "the window of player %d lists %s" % (n + 1, named))
        expect(p, v.get("requiredYes") == len(seats), "votes needed: %s" % v.get("requiredYes"))
        cast = [1 if s == asker else -1 for s in seats]
        expect(p, [v["votes"][s] for s in seats] == cast, "the votes are %s" % v["votes"])


def failed(p, seats):
    """The vote has failed on the machines that had it, and CLOSE leaves it."""
    for n in seats:
        gc = p.seat(n)
        gc.wait_for("the vote has failed", lambda: (lambda v: v.get("finished") and v.get("passed") is False)(
            gc.cmd({"cmd": "vote_state"})) or None, timeout=10, interval=0.05)
        answer(gc, "CLOSE")
    p.wait_all("the vote windows are closed", lambda gc: "VoteMenu" not in tops(gc), timeout=10)


# ----- the clock -----


def set_speeds(p, buttons):
    for gc, button in zip(p.all, buttons):
        gc.ok({"cmd": "geo_set_speed", "idx": button})
    time.sleep(0.4)     # a heartbeat of every player, and the step that began before


def steps(p):
    """How far the clock went at each change of it, in steps of five seconds. Measured again when a UFO was detected meanwhile."""
    for _ in range(5):
        out, last, end, windows = set(), p.host.ok({"cmd": "geo_clock"})["stepped"], time.monotonic() + WATCH_S, ufo_windows[0]
        while time.monotonic() < end:
            now = p.host.ok({"cmd": "geo_clock"})["stepped"]
            if now != last:
                out.add(now - last)
                last = now
        for gc in p.all:
            tops(gc)
        if ufo_windows[0] == windows:
            break
        time.sleep(0.4)     # the heartbeat that says the window is closed
    return sorted(out)


def clock_slowest(p):
    for buttons in ((1, 2, 2), (2, 1, 2), (2, 2, 1), (2, 2, 0), (2, 2, 2)):
        set_speeds(p, buttons)
        seen = steps(p)
        expect(p, seen == [SPEEDS[min(buttons)]], "the buttons %s move the clock by %s steps" % (buttons, seen))


def clock_screen(p):
    for n in (1, 2):
        set_speeds(p, (1, 1, 1))
        for gc in p.all:
            tops(gc)
        session.click_widget_ready(p.seat(n), "GRAPHS")
        time.sleep(0.5)
        seen = steps(p)
        p.seat(n).ok({"cmd": "close_screens"})
        expect(p, not seen, "a screen of player %d is open and the clock moves by %s steps" % (n + 1, seen))
        p.wait_all("the globe", lambda gc: tops(gc) == [GLOBE], timeout=10)
        set_speeds(p, (1, 1, 1))
        seen = steps(p)
        expect(p, seen == [SPEEDS[1]], "the screen of player %d is closed and the clock moves by %s steps" % (n + 1, seen))


def in_battle(gc):
    return gc.cmd({"cmd": "battle_state"}).get("inBattle")


# ----- the landing -----


def crew(p):
    """Everybody aboard the transport, the soldiers dealt to the players in turn."""
    ids = sorted(s["id"] for s in p.host.ok({"cmd": "get_soldiers"})["bases"][0]["soldiers"])
    craft = transport(p)
    for i, number in enumerate(ids):
        p.each({"cmd": "set_soldier_owner", "soldier_id": number, "owner": i % GAMES})
        p.host.ok({"cmd": "craft_assign", "craft_id": craft["id"], "craft_type": CRAFT, "soldier_id": number, "on": True})
    p.wait_all("the crew is aboard", lambda gc: {s["id"] for s in gc.ok({"cmd": "get_soldiers"})["bases"][0]["soldiers"]
                                                if s["craftId"] == craft["id"]} >= set(ids))


def base_of(p, seat):
    """The place in the list of this player's base in a Separate campaign: the bases stand in the order in which they came."""
    return [b["name"] for b in p.host.ok({"cmd": "geo_state"})["bases"]].index(p.bases[seat])


def transport(p, base=0):
    return next(c for c in p.host.ok({"cmd": "geo_state"})["bases"][base]["crafts"] if c["type"] == CRAFT)


def fly(p, base_index=0, seats=tuple(range(GAMES))):
    """The transport of this base arrives at a new terror site and the players in `seats` are asked."""
    base, craft = p.host.ok({"cmd": "geo_state"})["bases"][base_index], transport(p, base_index)
    lon, lat = base["lon"] + 0.35, base["lat"] + 0.10
    site = p.host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                      "race": "STR_SECTOID", "hours": 240, "lon": lon, "lat": lat})["site_id"]
    p.wait_all("the site", lambda gc: any(m["id"] == site for m in gc.ok({"cmd": "geo_state"})["missionSites"]))
    p.host.ok({"cmd": "craft_force", "base": base["name"], "craft_id": craft["id"], "craft_type": CRAFT, "status": "STR_OUT",
               "dest": "site:%d" % site, "fuel": 999999, "lowFuel": False, "lon": lon - 0.01, "lat": lat})

    def asked_all():
        for gc in p.all:
            if tops(gc)[-1] == GLOBE:
                gc.cmd({"cmd": "geo_set_speed", "idx": 1})
        return all(ASK in tops(p.seat(n)) for n in seats) or None
    p.host.wait_for("the question about the landing at %s" % (seats,), asked_all, timeout=60, interval=0.2)
    p.slow_clock()


def flies_home(p, base=0):
    return transport(p, base)["destKind"] == "base"


def two_say_no(p):
    for n in (0, 1):
        p.seat(n).ok({"cmd": "decline_landing"})
    stays(p, lambda: ASK in tops(p.seat(2)) and not flies_home(p), "after two NO the third player is not asked any more")
    expect(p, all(ASK not in tops(p.seat(n)) for n in (0, 1)), "a NO did not close the own window")


def away(p, n, still):
    """Player n's game is gone. The host waits, `still` holds, and player n comes back to the globe or the battle."""
    p.drop(n)
    p.host.wait_for("the host waits for player %d" % (n + 1), lambda: "CoopState" in tops(p.host) or None, timeout=40)
    stays(p, still, "the game went on without player %d" % (n + 1), 2.0)


def land_away(p):
    fly(p)
    p.seat(0).ok({"cmd": "decline_landing"})
    p.seat(2).ok({"cmd": "decline_landing"})
    away(p, 1, lambda: not flies_home(p))
    p.rejoin(1, wait=False)
    p._come_in([])      # player 2 does not end on the globe but in front of the question
    p.seat(1).wait_for("player 2 is asked again after the return", lambda: ASK in tops(p.seat(1)) or None, timeout=90)
    stays(p, lambda: all(ASK not in tops(p.seat(n)) for n in (0, 2)), "a player who has answered is asked again", 1.0)
    p.seat(1).ok({"cmd": "decline_landing"})
    p.host.wait_for("the craft flies home", lambda: flies_home(p) or None, timeout=10)
    p.wait_globe()
    p.host.ok({"cmd": "craft_force", "craft_id": transport(p)["id"], "craft_type": CRAFT, "status": "STR_READY"})


def land_all_no(p):
    fly(p)
    two_say_no(p)
    p.seat(2).ok({"cmd": "decline_landing"})
    p.host.wait_for("the craft flies home", lambda: flies_home(p) or None, timeout=10)
    p.wait_all("the globe", lambda gc: tops(gc) == [GLOBE], timeout=10)
    p.host.ok({"cmd": "craft_force", "craft_id": transport(p)["id"], "craft_type": CRAFT, "status": "STR_READY"})


def land_one_yes(p):
    fly(p)
    two_say_no(p)
    p.seat(2).ok({"cmd": "confirm_landing"})
    p.wait_all("everybody is in the battle", in_battle, timeout=90)
    p.enter_battle()
    p.assert_battles_equal("after the landing")


def land_owner_no(p):
    base = base_of(p, 2)
    fly(p, base, (2,))
    stays(p, lambda: all(ASK not in tops(p.seat(n)) for n in (0, 1)), "somebody else is asked about player 3's craft", 1.0)
    p.seat(2).ok({"cmd": "decline_landing"})
    p.host.wait_for("player 3's craft flies home", lambda: flies_home(p, base) or None, timeout=10)
    p.wait_all("the globe", lambda gc: tops(gc) == [GLOBE], timeout=10)
    p.host.ok({"cmd": "craft_force", "base": p.bases[2], "craft_id": transport(p, base)["id"],
               "craft_type": CRAFT, "status": "STR_READY"})


def land_owner_yes(p):
    fly(p, base_of(p, 2), (2,))
    p.seat(2).ok({"cmd": "confirm_landing"})
    p.wait_all("everybody is in the battle", in_battle, timeout=90)
    p.enter_battle()
    p.assert_battles_equal("after the landing of player 3's craft")


# ----- ABORT -----


def press_abort(p, n):
    gc = p.seat(n)
    gc.ok({"cmd": "battle_ui_press", "control": "abort"})
    gc.wait_for("the abort window", lambda: tops(gc)[-1] == "AbortMissionState" or None, timeout=10, interval=0.05)
    gc.ok({"cmd": "dismiss_popup"})


def fights_on(p):
    return not (session.event_state(p.host).get("battleEnd") or {}).get("emitted")


def abort_no(p):
    press_abort(p, 2)
    asked(p, "abandon_mission", (0, 1, 2), 2)
    answer(p.host, "YES")
    stays(p, lambda: fights_on(p) and vote(p.seat(1)), "two YES of three ended the vote")
    answer(p.seat(1), "NO")
    failed(p, (0, 1, 2))
    stays(p, lambda: fights_on(p), "the battle has ended after a NO", 0.5)


def abort_dead(p):
    ids = [u["id"] for u in session.seat_units(p.host, 1) if not u.get("isOut")]
    expect(p, ids, "setup: player 2 has no soldier in the battle")
    p.host.ok({"cmd": "battle_action", "action": "kill_units_real", "units": ids})
    p.wait_all("player 2's soldiers are dead", lambda gc: all(
        u.get("isOut") for u in session.battle_state(gc)["units"] if u["id"] in ids), timeout=30)
    p.wait_battle_idle()
    press_abort(p, 1)
    asked(p, "abandon_mission", (0, 2), 1)
    answer(p.host, "YES")
    stays(p, lambda: fights_on(p) and vote(p.seat(2)), "one YES of two ended the vote")
    answer(p.seat(2), "NO")
    failed(p, (0, 2))


def abort_yes(p):
    p.leave_battle()
    p.wait_globe()
    p.assert_worlds_equal("after the battle")


# ----- the final mission -----


def ask_final(p, n, seats=(0, 1, 2)):
    ref, gc = {"craft_id": transport(p)["id"], "craft_type": CRAFT}, p.seat(n)
    for g in p.all:
        tops(g)
    p.host.ok(dict(ref, cmd="craft_force", status="STR_READY"))
    p.wait_all("the craft is ready", lambda g: next(
        c for c in g.ok({"cmd": "geo_state"})["bases"][0]["crafts"] if c["type"] == CRAFT)["status"] == "STR_READY", timeout=15)
    gc.ok(dict(ref, cmd="open_select_destination"))
    gc.ok(dict(ref, cmd="open_cydonia"))
    gc.ok({"cmd": "confirm_cydonia"})
    asked(p, "final_mission", seats, n)


def final_no(p):
    ask_final(p, 2)
    answer(p.host, "YES")
    stays(p, lambda: not in_battle(p.host) and vote(p.seat(1)), "two YES of three started the final mission")
    answer(p.seat(1), "NO")
    failed(p, (0, 1, 2))
    stays(p, lambda: not in_battle(p.host), "the final mission started after a NO", 0.5)
    for gc in p.all:
        gc.cmd({"cmd": "close_screens"})
    p.wait_globe()


def cancelled(p, number, seats):
    """The vote with this number is over without a result on these machines, and its window says so."""
    for n in seats:
        v = p.seat(n).ok({"cmd": "vote_state"})
        menu = p.seat(n).ok({"cmd": "vote_menu_state", "id": number})
        expect(p, not v["active"] and not v["passed"], "the vote of player %d goes on: %s" % (n + 1, v))
        expect(p, menu.get("menuStatus") == "CONNECTION LOST - VOTE CANCELLED", "the window of player %d says %s" % (n + 1, menu))


def back(p, n):
    """Player n comes back, and the others close the window of the vote that is over."""
    p.rejoin(n, wait=False)

    def there():
        for gc in p.all:
            if tops(gc)[-1] == "VoteMenu":
                gc.cmd({"cmd": "click_widget", "match": "CLOSE"})
        try:
            p._come_in([p.seat(n)], timeout=0.5)
            return True
        except TimeoutError:
            return None
    try:
        p.host.wait_for("everybody is back", there, timeout=60)
    except TimeoutError as e:
        raise TimeoutError("%s: %s" % (e, p.describe())) from e


def final_away(p):
    ask_final(p, 2)
    answer(p.host, "YES")
    number = vote(p.host)["id"]
    away(p, 1, lambda: not in_battle(p.host))
    cancelled(p, number, (0, 2))
    back(p, 1)
    for gc in p.all:
        gc.cmd({"cmd": "close_screens"})
    p.wait_globe()
    ask_final(p, 2)
    answer(p.host, "NO")
    failed(p, (0, 1, 2))
    for gc in p.all:
        gc.cmd({"cmd": "close_screens"})
    p.wait_globe()


def final_yes(p):
    # player 2's soldiers died in the first battle: the highest number left is player 2's now
    left = p.host.ok({"cmd": "get_soldiers"})["bases"][0]["soldiers"]
    p.each({"cmd": "set_soldier_owner", "soldier_id": max(s["id"] for s in left), "owner": 1})
    ask_final(p, 1)
    answer(p.host, "YES")
    answer(p.seat(2), "YES")
    p.wait_all("everybody is in the final mission", in_battle, timeout=90)
    p.enter_battle()
    p.assert_battles_equal("in the final mission")


def abort_away(p):
    alive = {n: len([u for u in session.seat_units(p.host, n) if not u.get("isOut")]) for n in range(GAMES)}
    expect(p, all(alive.values()), "setup: living soldiers in the final mission: %s" % alive)
    press_abort(p, 2)
    asked(p, "abandon_mission", (0, 1, 2), 2)
    answer(p.host, "YES")
    number = vote(p.host)["id"]
    away(p, 1, lambda: fights_on(p) and in_battle(p.host))
    cancelled(p, number, (0, 2))


def abort_again(p):
    back(p, 1)
    p.wait_battle_idle()
    press_abort(p, 2)
    asked(p, "abandon_mission", (0, 1, 2), 2)
    answer(p.host, "YES")
    answer(p.seat(1), "YES")
    p.host.wait_for("the battle has ended", lambda: not fights_on(p) or None, timeout=60)


# ----- wounded soldiers at the end -----


def wounds(p):
    p.host.ok({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    for n in range(GAMES):
        uid = session.seat_units(p.host, n)[0]["id"]
        for gc in p.all:
            expect(p, gc.cmd({"cmd": "battle_set_unit_state", "unit": uid, "fatalWounds": WOUND}).get("fatalWounds") == WOUND,
                   "setup: a wound")
    p.wait_battle_idle()
    p.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "faction": 1})
    p.wait_all("the question about the wounded", lambda gc: tops(gc)[-1] == WOUNDED, timeout=60)

    def state():
        v = session.event_state(p.host)["fatalVote"]
        return v["state"], sorted(v["voters"]), sorted(int(seat) for seat in v["answers"])
    expect(p, state() == ("Open", [0, 1, 2], []), "the vote of the wounded: %s" % (state(),))
    for n in (0, 1):
        answer(p.seat(n), "OK")
    p.host.wait_for("the two answers", lambda: state()[2] == [0, 1] or None, timeout=10)
    stays(p, lambda: state()[0] == "Open" and fights_on(p) and tops(p.seat(2))[-1] == WOUNDED, "two YES of three ended the battle")
    answer(p.seat(2), "OK")
    p.host.wait_for("the next turn's window", lambda: tops(p.host)[-1] == "NextTurnState" or None, timeout=30)
    p.host.ok({"cmd": "dismiss_popup"})
    p.host.wait_for("the battle has ended", lambda: not fights_on(p) or None, timeout=60)


def run(p, rows, needs):
    for fn in rows:
        name, why = fn.__name__, ""
        if results.get(needs.get(name), True) is False:
            why = "not reached, %s failed" % needs[name]
        else:
            try:
                fn(p)
            except Exception as e:      # noqa: BLE001 - the later rows still run
                why = "%s: %s" % (type(e).__name__, str(e)[:1500])
        results[name] = not why
        print("PASS " + name if not why else "FAIL %s: %s" % (name, why), flush=True)


def custom_battle():
    with party.Party("partywounds", players=GAMES, transport="tcp") as p:
        p.start_battle(mission="STR_TERROR_MISSION", seats={1: 2, 2: 2}, seed=1)
        run(p, (wounds,), {})


def campaign():
    rows = (clock_slowest, clock_screen, land_all_no, land_away, final_no, final_away, land_one_yes, abort_no, abort_dead,
            abort_yes, final_yes, abort_away, abort_again)
    needs = {"abort_no": "land_one_yes", "abort_dead": "abort_no", "abort_yes": "land_one_yes", "final_yes": "abort_yes",
             "abort_away": "final_yes", "abort_again": "abort_away"}
    with party.Party("partyvotes", players=GAMES, transport="tcp") as p:
        p.start_campaign("shared")
        p.slow_clock()
        crew(p)
        run(p, rows, needs)


def separate():
    with party.Party("partyowner", players=GAMES, transport="tcp") as p:
        p.start_campaign("separate")
        p.slow_clock()
        run(p, (land_owner_no, land_owner_yes), {})


def main():
    boots = {"campaign": campaign, "separate": separate, "battle": custom_battle}
    t0 = time.time()
    for name in [a for a in sys.argv[1:] if a in boots] or list(boots):
        boots[name]()
    bad = [name for name, ok in results.items() if not ok]
    print("test_party_votes: %d of %d rows passed %s in %.1f s" % (len(results) - len(bad), len(results), bad or "", time.time() - t0))
    return 2 if bad or not results else 0


if __name__ == "__main__":
    sys.exit(main())
