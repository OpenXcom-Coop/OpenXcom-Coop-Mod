"""test_final_mission_second_player.py: the second player starts the final mission and the campaign goes on after it.

The host answers the second player's request by opening the "Are you sure?" question on its own machine and pressing YES
there. That YES used to close two windows, the question and the destination picker under it. The host has no picker, so
the second window was its globe: the host played the whole mission without a globe under it, and its game crashed on the
empty list of screens after the debriefing (issue 493).

In each row the second player opens the destination picker for a transport, then the question, and presses YES; the host says
YES in the vote about it.
Boot shared: SHARED campaign, mods/Coop_FinalGoesOn_Test (the first part has no lose and no abort cutscene, so the
campaign goes on after it), a crew of one soldier of each player.
  shared_aborted  the second player's game dies in the battle and a new one joins; then the host aborts and the second
                  player votes YES.
  shared_lost     a second final mission in the same campaign: every X-COM soldier dies in the first part. The host has
                  its INTERCEPT list open when the second player starts; that window shows the transport, which is lost
                  in the mission, so it closes and the globe stays.
Boot separate: SEPARATE campaign, mods/Coop_FactionBases_Test, the host on Beginner and the second player on Veteran, so
the first final mission that is won does not end the campaign. The crew is the second player's.
  separate_won    both parts are won; the vote about going on opens on the globe and both vote YES.
  separate_briefing_lost  the second player's game dies while the host still reads the briefing and before it has said that
                  it has the battle: the battle is called off and the host waits on the globe. A new game joins and both are on the globe after RESUME.

Cells of a row (the host's list of screens, bottom first):
  briefing    [GeoscapeState, BriefingState] with the briefing up
  battle      [GeoscapeState, BattlescapeState] on the battle map
  rejoin      (shared_aborted) the same after the new game of the second player has loaded the battle and the host has
              pressed RESUME, with the same battle on both machines
  part2       (separate_won) both of the above for the second part
  debriefing  [GeoscapeState, DebriefingState]
  waiting     (separate_briefing_lost) [GeoscapeState, CoopState] while the host waits, no battle
  globe       after each player's OK (separate_briefing_lost: after RESUME) both machines have [GeoscapeState] alone,
              both games run, no crash file
  clock       (shared_lost, separate_won) the campaign's clock runs again on both machines

Every row runs after a failure while both games live. Exit 0 only when every cell passes, 2 otherwise.

Run:  py -3 tools/coop_test/test_final_mission_second_player.py
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, shutdown_clients
import drop_fixture
import geo
import session
import shared_fixture

SILENT_SKIP = "expects that the battle waits for its one client before it begins or goes on: with more players the first one who is ready lets it begin"

GLOBE, BRIEFING, MAP, DEBRIEFING = "GeoscapeState", "BriefingState", "BattlescapeState", "DebriefingState"
AFTER_BATTLE = ("CommendationLateState", "CommendationState", "PromotionsState", "CannotReequipState")
PART1, PART2 = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"
FAST = {"battleXcomSpeed": 200, "battleAlienSpeed": 200}
MODS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mods")
PLAYER, HOSTILE = 0, 1


class Boot:
    """One running campaign. `client` is the second player's game, a new one after a rejoin."""

    def __init__(self, tag, ports, mode, mods, difficulties=(None, None)):
        self.tag, self.port, self.mods = tag, ports[2], [os.path.join(MODS, m) for m in mods]
        self.js = shared_fixture.bring_up(tag, ports, campaign_mode=mode, host_base="HostBase", client_base="ClientBase",
                                          mods=self.mods, host_difficulty=difficulties[0], client_difficulty=difficulties[1],
                                          host_options=FAST, client_options=FAST)
        self.host, self.client = self.js.host, self.js.client

    def shutdown(self):
        shutdown_clients(self.host, self.client)


def alive(gc):
    return gc.proc is not None and gc.proc.poll() is None


def screens(gc):
    """the machine's list of screens, bottom first; a game that has ended is a value"""
    try:
        return session.states_stripped(gc)
    except Exception as e:
        return ["<no answer: %s, exit code %s>" % (type(e).__name__, gc.proc.poll() if gc.proc else None)]


def top(gc):
    return (screens(gc) or [""])[-1]


class Row:
    def __init__(self, name, cells):
        self.name, self.cells, self.done, self.failed = name, cells, [], []
        self.t0, self.crashes = time.time(), session._crash_log_snapshot()

    def cell(self, cell, ok, seen):
        self.done.append(cell)
        if not ok:
            self.failed.append(cell)
        print("%s %s-%s: %s" % ("PASS" if ok else "FAIL", self.name, cell, seen), flush=True)

    def host_screens(self, cell, host, want, what=""):
        """the globe has to be under `want` on the host"""
        seen = screens(host)
        self.cell(cell, seen == want, "the host's screens%s are %s (want %s)" % (what, seen, want))

    def end(self, why=None):
        for cell in self.cells:
            if cell not in self.done:
                self.cell(cell, False, "not reached (%s)" % (why or "?"))
        print("%s %s in %.1f s%s" % ("FAIL" if self.failed else "PASS", self.name, time.time() - self.t0,
                                     ": " + " ".join(self.failed) if self.failed else ""), flush=True)
        return not self.failed


# ----- the steps of a mission -----


def transport(b, base_name):
    base = next(x for x in b.host.ok({"cmd": "geo_state"})["bases"] if x["name"] == base_name)
    return next(c for c in base["crafts"] if c["type"] == "STR_SKYRANGER")


def crew(gc, base_name, craft_id):
    return sorted(s["id"] for x in gc.ok({"cmd": "get_soldiers"})["bases"] if x["name"] == base_name
                  for s in x["soldiers"] if s.get("craft") == "STR_SKYRANGER" and s["craftId"] == craft_id)


def board(b, base_name, count, owners=None):
    """`count` soldiers of the base board its transport, each by its owner's hand, and the others leave it; `owners` first
    gives each of them an owner (SHARED). Returns the transport."""
    def soldiers():
        return {s["id"]: s["owner"] for x in b.host.ok({"cmd": "get_soldiers"})["bases"] if x["name"] == base_name
                for s in x["soldiers"]}

    craft = transport(b, base_name)
    squad = sorted(soldiers())[:count]
    for sid, owner in zip(squad, owners or ()):
        for gc in (b.host, b.client):
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": owner})
    for sid, owner in sorted(soldiers().items()):   # the host refuses an order for another player's soldier
        (b.client if owner == 1 else b.host).ok({"cmd": "craft_assign", "craft_id": craft["id"], "craft_type": craft["type"],
                                                 "base": base_name, "soldier_id": sid, "on": sid in squad})
    for gc in (b.host, b.client):
        gc.wait_for("the crew aboard on " + gc.name, lambda gc=gc: crew(gc, base_name, craft["id"]) == squad or None,
                    timeout=30, interval=0.2)
    return craft


def second_player_starts(b, craft, intercept=False):
    """INTERCEPT's destination picker for the transport, the final mission's question over it, YES. With `intercept` the
    host has its own INTERCEPT list open in that moment."""
    ref = {"craft_id": craft["id"], "craft_type": craft["type"]}
    b.client.ok(dict(ref, cmd="open_select_destination"))
    b.client.ok(dict(ref, cmd="open_cydonia"))
    b.client.wait_for("the question over the destination picker", lambda: screens(b.client) == [
        GLOBE, "SelectDestinationState", "ConfirmCydoniaState"] or None, timeout=10)
    if intercept:
        session.click_widget_ready(b.host, "INTERCEPT")
        b.host.wait_for("the host's INTERCEPT list", lambda: screens(b.host) == [GLOBE, "InterceptState"] or None, timeout=10)
    session.confirm_final_mission(b.client, b.host)
    b.host.wait_for("the host's briefing", lambda: BRIEFING in top(b.host) or None, timeout=60, interval=0.1)


def to_the_map(b, part):
    if not session.drive_both_to_tactical(b.host, b.client, timeout=90):
        raise TimeoutError("the battle map did not open: host %s, second player %s" % (screens(b.host), screens(b.client)))
    b.host.wait_for("both machines in turn 1 of " + part, lambda: all(
        (s.get("missionType"), s.get("turn"), s.get("side")) == (part, 1, PLAYER)
        for s in (session.battle_state(gc) for gc in (b.host, b.client))) or None, timeout=30, interval=0.2)


def lose_connection(b):
    """the second player's game dies; the host's list of screens once it waits for the second player"""
    b.client.proc.kill()
    b.client.proc.wait(timeout=10)
    b.host.wait_for("the host waits for the second player", lambda: (
        drop_fixture.dlg(b.host).get("code") == 62) or None, timeout=60, interval=0.1)
    return screens(b.host)


def join_again(b):
    """a new game of the second player joins and the host presses RESUME"""
    b.client = GameClient("client", 3, make_user_dir(b.tag + "_client2", mods=b.mods, options=FAST))
    joined = drop_fixture.rejoin(b.host, b.client, str(b.port), "ClientPlayer", join_s=0, ack_s=60)
    if joined["ack"] is None:
        raise TimeoutError("the new game did not get into the campaign: %s" % json.dumps(joined["trail"][-3:]))
    session.press_back_when_shown(b.host, "RESUME", codes=(62,))


def rejoin(b, row):
    battle = session.battle_state(b.host)["authority"]["battleId"]
    waiting = lose_connection(b)
    join_again(b)
    b.host.wait_for("both machines back on the battle map", lambda: (
        top(b.host) == MAP and top(b.client) == MAP) or None, timeout=60, interval=0.2)
    session.wait_host_idle(b.host, b.client)
    session.assert_hash_clean(b.host, b.client, full=True, what="after the rejoin")
    same = [session.battle_state(gc)["authority"]["battleId"] for gc in (b.host, b.client)]
    seen = screens(b.host)
    row.cell("rejoin", waiting == [GLOBE, MAP, "CoopState"] and seen == [GLOBE, MAP] and same == [battle, battle],
             "the host's screens are %s while it waits and %s after RESUME, battle %s then %s" % (waiting, seen, battle, same))


def kill_all(b, faction):
    killed = b.host.ok({"cmd": "battle_action", "action": "kill_unit_real", "faction": faction})["killed"]
    assert killed, "nobody of faction %d died" % faction
    b.host.wait_for("the deaths have played", lambda: (lambda s: not s.get("isBusy") and s.get("pendingStates") == 0)(
        session.battle_state(b.host)) or None, timeout=60, interval=0.2)
    session.wait_host_idle(b.host, b.client)


def end_turn(b):
    """END TURN of the second player and then of the host, whose press is not needed when the host has no soldier in the
    battle; then the host closes the window about the next turn, which a destroyed objective skips"""
    b.client.ok({"cmd": "battle_action", "action": "end_turn_button"})
    b.host.wait_for("the host's button counts the second player, or the turn ends", lambda: (
        top(b.host) != MAP or session.battle_state(b.host).get("coopEndTurnText") == "END TURN 1/2") or None,
        timeout=20, interval=0.1)
    if top(b.host) == MAP:
        b.host.ok({"cmd": "battle_action", "action": "end_turn_button"})
    close_next_turn(b)


def close_next_turn(b):
    b.host.wait_for("the end of the turn", lambda: top(b.host) in ("NextTurnState", DEBRIEFING) or None, timeout=30,
                    interval=0.1)
    if top(b.host) == "NextTurnState":
        b.host.ok({"cmd": "dismiss_popup"})


def abort(b):
    b.host.ok({"cmd": "battle_action", "action": "abort"})
    b.host.wait_for("the abort question", lambda: top(b.host) == "AbortMissionState" or None, timeout=30)
    b.host.ok({"cmd": "dismiss_popup"})
    session.abort_vote_yes(b.host, b.client)


def lose(b):
    kill_all(b, PLAYER)
    close_next_turn(b)  # the turn of a side without a living soldier ends by itself


def win(b, row):
    kill_all(b, HOSTILE)
    end_turn(b)
    b.host.wait_for("the briefing of the second part", lambda: top(b.host) == BRIEFING or None, timeout=60, interval=0.1)
    briefing = screens(b.host)
    to_the_map(b, PART2)
    seen = screens(b.host)
    row.cell("part2", briefing == [GLOBE, BRIEFING] and seen == [GLOBE, MAP],
             "the host's screens in the second part are %s, then %s" % (briefing, seen))
    kill_all(b, HOSTILE)
    for gc in (b.client, b.host):  # the alien brain is gone too
        gc.ok({"cmd": "field_poke", "class": "battle", "field": "objectivesDestroyed", "restore": False, "value": 1})
    end_turn(b)


def debriefing(b, row, vote=False):
    """both players' debriefing up to the globe -> the cells debriefing and globe"""
    host, client = b.host, b.client
    host.wait_for("both debriefings", lambda: (top(host) == DEBRIEFING and top(client) == DEBRIEFING) or None,
                  timeout=60, interval=0.2)
    row.host_screens("debriefing", host, [GLOBE, DEBRIEFING])
    voted, quiet, end = set(), None, time.time() + 60
    while time.time() < end and alive(host) and alive(client):
        seen = {gc: screens(gc) for gc in (client, host)}
        if all(s == [GLOBE] for s in seen.values()) and (not vote or len(voted) == 2):
            quiet = quiet or time.time()
            if time.time() - quiet > 1.5:
                break
            time.sleep(0.2)
            continue
        quiet = None
        try:
            for gc, s in seen.items():
                if s[-1:] == [DEBRIEFING] or s[-1:] and s[-1] in AFTER_BATTLE:
                    gc.cmd({"cmd": "dismiss_popup"})
                elif s[-1:] == ["VoteMenu"]:
                    v = gc.cmd({"cmd": "vote_state"})
                    if v.get("active") and v.get("action", "").startswith("continue_faction_campaign|") and gc not in voted:
                        if gc.cmd({"cmd": "vote_cast", "id": v["id"], "yes": True}).get("accepted"):
                            voted.add(gc)
                    elif v.get("finished"):
                        gc.cmd({"cmd": "vote_close"})
        except Exception as e:
            print("     a game stopped answering: %s: %s" % (type(e).__name__, str(e)[:160]), flush=True)
            time.sleep(1.0)  # its process ends
        time.sleep(0.2)
    crashed = sorted(os.path.basename(f) for f in session._crash_log_snapshot() - row.crashes)
    now, codes = (screens(host), screens(client)), [gc.proc.poll() for gc in (host, client)]
    ok = now == ([GLOBE], [GLOBE]) and codes == [None, None] and not crashed and (not vote or len(voted) == 2)
    row.cell("globe", ok, "after the debriefing the host has %s and the second player %s, exit codes %s, crash files %s%s"
             % (now[0], now[1], codes, crashed, ", votes for going on: %d" % len(voted) if vote else ""))


def clock_runs(b, row):
    before = [geo.game_minutes(gc) for gc in (b.host, b.client)]

    def later():
        for gc in (b.host, b.client):
            if geo.on_geoscape(gc):
                gc.cmd({"cmd": "geo_set_speed", "idx": 1})
        return all(geo.game_minutes(gc) >= t + 5 for gc, t in zip((b.host, b.client), before)) or None
    try:
        b.host.wait_for("five minutes on the globe", later, timeout=30, interval=0.2)
    except TimeoutError:
        pass
    now = [geo.game_minutes(gc) for gc in (b.host, b.client)]
    row.cell("clock", all(n >= t + 5 for n, t in zip(now, before)), "the clock went on by %s minutes"
             % [n - t for n, t in zip(now, before)])


def mission(b, name, base_name, ending, squad=2, owners=None, drop=False, clock=False, intercept=False):
    """one final mission of the second player; ending: "abort", "lose" or "win" -> True when every cell passed"""
    cells = (["briefing", "battle"] + (["rejoin"] if drop else []) + (["part2"] if ending == "win" else [])
             + ["debriefing", "globe"] + (["clock"] if clock else []))
    row = Row(name, cells)
    print("\n===== %s =====" % name, flush=True)
    try:
        if not alive(b.host) or not alive(b.client):
            raise RuntimeError("a game has ended before the row")
        geo.slow_clock(b.host, b.client)
        second_player_starts(b, board(b, base_name, squad, owners), intercept)
        row.host_screens("briefing", b.host, [GLOBE, BRIEFING])
        to_the_map(b, PART1)
        row.host_screens("battle", b.host, [GLOBE, MAP])
        if drop:
            rejoin(b, row)
        if ending == "abort":
            abort(b)
        elif ending == "lose":
            lose(b)
        else:
            win(b, row)
        debriefing(b, row, vote=ending == "win")
        if clock:
            clock_runs(b, row)
    except Exception as e:
        print("     host %s, second player %s" % (screens(b.host), screens(b.client)), flush=True)
        return row.end("%s: %s" % (type(e).__name__, str(e)[:400]))
    return row.end()


def briefing_lost(b, name, base_name):
    """the second player starts the final mission and loses the connection before the host has closed the briefing"""
    row = Row(name, ["briefing", "waiting", "globe"])
    print("\n===== %s =====" % name, flush=True)
    try:
        geo.slow_clock(b.host, b.client)
        # a fast machine is in the battle before the host has read its briefing, and then the battle is kept
        b.client.ok({"cmd": "hold_battle_ready", "on": True})
        second_player_starts(b, board(b, base_name, 2))
        row.host_screens("briefing", b.host, [GLOBE, BRIEFING])
        b.client.wait_for("the battle has arrived", lambda: b.client.cmd({"cmd": "hold_battle_ready"}).get("held") or None, timeout=60)
        waiting, battle = lose_connection(b), b.host.ok({"cmd": "get_coop"}).get("inBattle")
        row.cell("waiting", waiting == [GLOBE, "CoopState"] and battle is False,
                 "the host's screens are %s while it waits, in battle: %s" % (waiting, battle))
        join_again(b)
        try:
            b.host.wait_for("both on the globe", lambda: screens(b.host) == screens(b.client) == [GLOBE] or None, timeout=30)
        except TimeoutError:
            pass
        now = screens(b.host), screens(b.client)
        crashed = sorted(os.path.basename(f) for f in session._crash_log_snapshot() - row.crashes)
        row.cell("globe", now == ([GLOBE], [GLOBE]) and not crashed,
                 "after RESUME the host has %s and the second player %s, crash files %s" % (now[0], now[1], crashed))
    except Exception as e:
        print("     host %s, second player %s" % (screens(b.host), screens(b.client)), flush=True)
        return row.end("%s: %s" % (type(e).__name__, str(e)[:400]))
    return row.end()


# ----- the boots -----


def shared(results):
    b = Boot("finalshared", (1, 2, 48976), "shared", ("Coop_FinalGoesOn_Test",))
    try:
        results["shared_aborted"] = mission(b, "shared_aborted", "HostBase", "abort", owners=(0, 1), drop=True)
        results["shared_lost"] = mission(b, "shared_lost", "HostBase", "lose", owners=(0, 1), clock=True,
                                         intercept=True)
    finally:
        b.shutdown()


def separate(results):
    b = Boot("finalseparate", (1, 2, 48977), "coop", ("Coop_FactionBases_Test",), difficulties=(0, 2))
    try:
        results["separate_won"] = mission(b, "separate_won", "ClientBase", "win", clock=True)
        results["separate_briefing_lost"] = briefing_lost(b, "separate_briefing_lost", "ClientBase")
    finally:
        b.shutdown()


def main():
    results, t0 = {}, time.time()
    for boot, rows in ((shared, ("shared_aborted", "shared_lost")), (separate, ("separate_won", "separate_briefing_lost"))):
        try:
            boot(results)
        except Exception as e:
            print("FAIL %s boot: %s: %s" % (boot.__name__, type(e).__name__, str(e)[:400]), flush=True)
            results[boot.__name__ + " boot"] = False
        for row in rows:
            results.setdefault(row, False)
    failed = [r for r, ok in results.items() if not ok]
    print("\ntest_final_mission_second_player: %d of %d passed in %.1f s%s" % (
        len(results) - len(failed), len(results), time.time() - t0, ", failed: " + ", ".join(failed) if failed else ""))
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
