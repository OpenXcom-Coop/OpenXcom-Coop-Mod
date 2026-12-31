"""A silent player (silent.py) never holds up a player who plays.

The client is driven by the autopilot of the silent runs, the test touches the host only:

  separate   the client places its first base, closes its windows and leaves the speed to the host: three days pass on
             the globe, and both worlds are equal
  battle     the client gets through briefing and equip screen, ends its turns, and says YES to the abort. Traditional
             and parallel turns

Run:  python tools/coop_test/test_silent_player.py
"""
import sys

import geo
import party
import session
import silent

GAMES = 2
SEED_MAP = 5            # a battle in which both sides still stand after three turns


def autopilot(p, seat):
    pilot = silent.Autopilot(names=p.names[seat:], bases=p.bases[seat:], places=party.PLACES[seat:])
    pilot.take(p.seat(seat))
    pilot.run()
    return pilot


def report(pilot):
    done = [what for _t, _name, what in pilot.done]
    pilot.stop()
    assert not pilot.error, "the silent game stopped answering: %s" % pilot.error
    return done


def separate():
    with party.Party("silsep", players=GAMES) as p:
        p.lobby("separate")
        p.ready()
        pilot = autopilot(p, 1)
        p.press_start()
        p._place(0)
        p.begin()
        r = geo.skip_ingame_time(p.host, [], 3 * 24 * 60)
        assert not r["timed_out"], "the host's clock did not run beside a silent player: %s" % r
        geo.slow_clock(p.host, [])
        with pilot.lock:
            p.assert_worlds_equal("three days")
        done = report(pilot)
        assert "first base placed" in done and "speed" in done, done
    print("PASS separate: %d game minutes, the silent player: %s" % (r["game_minutes"], ", ".join(done)), flush=True)


def battle(mode):
    with party.Party("silbat", players=GAMES, options={"CoopTurnMode": mode}) as p:
        h = p.host
        p.lobby("battle")
        pilot = autopilot(p, 1)
        p.press_start()
        for i in range(2):
            h.ok({"cmd": "newbattle_seat_soldier", "seat": 1, "index": i})
        h.ok({"cmd": "set_seed", "seed": SEED_MAP})
        h.ok({"cmd": "newbattle_ok"})
        assert session.drive_both_to_tactical(h, []), "the host's battle did not begin: %s" % p.describe()
        for turn in (2, 3):
            h.ok({"cmd": "battle_action", "action": "end_turn_button"})
            h.wait_for("turn %d" % turn, lambda: close_windows(h).get("turn") == turn or None, timeout=120, interval=0.2)
        p.wait_battle_idle()
        with pilot.lock:
            p.assert_battles_equal("turn 3")
        h.ok({"cmd": "battle_action", "action": "abort"})
        h.wait_for("the question about the abort", lambda: session.has_state(h, "AbortMissionState"))
        h.ok({"cmd": "dismiss_popup"})
        h.wait_for("the end of the battle", lambda: (not close_windows(h).get("inBattle")) or None, timeout=60, interval=0.2)
        done = report(pilot)
        assert done.count("END TURN") >= 2 and "YES to abandon_mission" in done, done
    print("PASS battle, %s turns: the silent player: %s" % (mode, ", ".join(done)), flush=True)


def close_windows(gc):
    """Close the turn screen of the player who plays. Returns battle_state."""
    if session.top_state(gc) == "NextTurnState":
        gc.cmd({"cmd": "dismiss_popup"})
    return gc.cmd({"cmd": "battle_state"})


def main():
    only = sys.argv[1:]
    if not only or "separate" in only:
        separate()
    for mode in ("traditional", "parallel"):
        if not only or mode in only:
            battle(mode)
    print("PASS test_silent_player", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
