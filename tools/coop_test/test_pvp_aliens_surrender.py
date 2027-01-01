"""test_pvp_aliens_surrender.py: in a PvP battle the alien player's ABORT is a surrender. No vote asks X-COM, X-COM wins,
and the living aliens are captured.

The alien player presses ABORT on its own turn, so X-COM's END TURN comes first: the battle buttons are locked during the
other side's turn. The battles are custom battles, except in the row campaign.

  host_surrenders    the host plays the aliens (game mode 3): five sectoids of a medium scout.
  client_surrenders  the joined player plays the aliens (game mode 2), and its alien holds one of X-COM's soldiers by
                     mind control: that soldier is X-COM's again (test_mc_seat_tally's staging, one alien).
  next_stage         the host plays the aliens on the Cydonia landing: X-COM goes on to the second part with everybody,
                     as after a win. X-COM's own ABORT there would leave the soldiers behind who are not at the exit.
  campaign           a PvP campaign, the joined player plays the aliens: a landing at a research site, with an alien
                     containment in X-COM's base.

Cells of the first two rows:
  -asked     the window behind ABORT asks for the surrender and shows no number of X-COM's units.
  -ended     no vote opens, the battle ends, X-COM's player reads "The aliens have surrendered." and the alien player
             reads no such message.
  -record    both machines hold the same end: reason surrender, not aborted, X-COM wins, the aliens lose, every soldier
             on his feet counted.
  -captured  both debriefings count every living alien as captured or, in a base without containment, recovered.
  -menu      the joined player's OK, then the host's: both reach the main menu.
  -common    equal hashes right before the ABORT, no difference seen, no new crash file.
next_stage has -ended (no vote, the second part's briefing on both), -squad (all soldiers on turn 1 of the second part,
on both) and -common. campaign has the cells of the first two rows, and instead of -menu:
  -prisoners both machines are on the globe again, and X-COM's base holds one more live alien for each one that gave up.

Run:  python tools/coop_test/test_pvp_aliens_surrender.py [row ...]
Exit 0 = every cell of every row passes; 2 = failure.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir  # noqa: E402
import geo  # noqa: E402
import session  # noqa: E402
from session import battle_state, event_state  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import test_battle_end_rules as BER  # noqa: E402
import test_campaign_battle_gm2 as GM2  # noqa: E402
import test_mc_seat_tally as MC  # noqa: E402
from repro_atom_side_begin import drive_side_change  # noqa: E402
from test_pvp_gm3 import hash_now, reactions_zero, record_view, top, units  # noqa: E402

HOSTILE = 1
STEP_S = 30
ASK = "Surrender? X-COM wins the battle and captures your living aliens."
CAPTURED = ("ENEMIES SURRENDERED", "ALIEN CORPSES RECOVERED")
LANDING, FINAL = "STR_MARS_CYDONIA_LANDING", "STR_MARS_THE_FINAL_ASSAULT"
CELLS = {"host_surrenders": ("asked", "ended", "record", "captured", "menu", "common"),
         "client_surrenders": ("held", "asked", "ended", "record", "captured", "menu", "common"),
         "next_stage": ("ended", "squad", "common"),
         "campaign": ("asked", "ended", "record", "captured", "prisoners", "common")}


def texts(gc):
    return [w["text"] for w in gc.cmd({"cmd": "list_widgets"}).get("widgets", []) if w.get("visible") and w.get("text")]


def standing(gc, faction):
    return sorted(i for i, u in units(gc).items() if u.get("originalFaction") == faction and not u.get("isOut"))


def boot_alien_host(host, client, key, mission):
    """The host on the aliens, `mission` on seed 1, up to the aliens' first turn."""
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    host.ok({"cmd": "set_seed", "seed": 1})
    PF.start_pvp_skirmish_lobby(host, client, key, alien_player="host")
    host.ok({"cmd": "lobby_action"})
    host.wait_for("the battle settings", lambda: top(host) == "NewBattleState" or None, timeout=STEP_S)
    host.ok({"cmd": "newbattle_mission", "type": mission})
    host.ok({"cmd": "set_seed", "seed": 1})
    host.ok({"cmd": "newbattle_ok"})
    session.briefings_to_battlescape(host, client)
    session.pin_ai_neutral(host, client, tag="aliens_surrender")
    reactions_zero(host, client)
    session.wait_host_idle(host, client, timeout=STEP_S)
    client.ok({"cmd": "battle_action", "action": "end_turn_button"})
    drive_side_change(host, client, HOSTILE, timeout=STEP_S)
    session.wait_host_idle(host, client, timeout=STEP_S)


def press_abort(alien):
    """The alien player's ABORT and the OK in its window. Returns the window's texts."""
    alien.ok({"cmd": "battle_action", "action": "abort"})
    alien.wait_for("the ABORT window", lambda: top(alien) == "AbortMissionState" or None, timeout=STEP_S, interval=0.1)
    asked = texts(alien)
    d = alien.ok({"cmd": "dismiss_popup"})
    assert d.get("handled") == "AbortMissionState", d
    return asked


def to_main_menus(host, client, cells):
    menus = {}
    for gc in (client, host):
        menus[gc.name] = (gc.cmd({"cmd": "dismiss_popup"}).get("handled"),
                          BER.wait_until(lambda: top(gc) == "MainMenuState", 10, 0.1)[0])
    cells["menu"] = (all(m == ("DebriefingState", True) for m in menus.values()), f"{menus}")


def surrender(host, client, alien, crash0, cells, leave=to_main_menus):
    """Everything from the ABORT to the screens after the debriefing, which `leave` closes."""
    xcom, both = (client if alien is host else host), (host, client)
    soldiers, aliens = standing(host, 0), standing(host, HOSTILE)
    hashed = hash_now(host, client)
    asked = press_abort(alien)
    numbers = [t for t in asked if "UNITS" in t.upper()]
    cells["asked"] = (ASK in [" ".join(t.split()) for t in asked] and not numbers, f"the window shows {asked}")
    try:
        told = session.pvp_surrender(host, xcom)
        up = [BER.wait_until(lambda gc=gc: top(gc) == "DebriefingState", STEP_S, 0.1)[0] for gc in both]
        cells["ended"] = (all(up), f"X-COM's player was told {told}; tops host/client {[top(gc) for gc in both]} (want both "
                                   f"on the debriefing, the alien player without a message)")
    except (AssertionError, TimeoutError) as e:
        cells["ended"] = (False, f"{type(e).__name__}: {str(e)[:400]}")
        return
    ends = {gc.name: event_state(gc).get("battleEnd") or {} for gc in both}
    seen = {n: dict({k: v for k, v in record_view(e).items() if k in ("reason", "aborted", "inExitArea", "verdicts")},
                    surrender=e.get("surrender")) for n, e in ends.items()}
    seats = {alien: "lose", xcom: "win"}
    want = {"reason": "surrender", "aborted": False, "inExitArea": len(soldiers), "surrender": True,
            "verdicts": [(0, seats[host]), (1, seats[client])]}
    cells["record"] = (seen == {"host": want, "client": want}, f"{seen} (want {want} on both)")
    rows = {gc.name: {r["item"]: r["qty"] for r in gc.cmd({"cmd": "debrief_state"}).get("rows", []) if not r["recovery"]}
            for gc in both}
    got = [max(r.get(c) or 0 for c in CAPTURED) for r in rows.values()]
    lost = [k for r in rows.values() for k in r if "OPERATIVES" in k]
    cells["captured"] = (got == [len(aliens)] * 2 and rows["host"] == rows["client"] and not lost,
                         f"{rows} (want {len(aliens)} of {CAPTURED[0]!r} or {CAPTURED[1]!r}, equal, no operative lost)")
    differ = [event_state(gc).get("desyncSeen") for gc in both]
    leave(host, client, cells)
    crash = sorted(session._crash_log_snapshot() - crash0)
    cells["common"] = (hashed == "all buckets EQUAL" and differ == [False, False] and not crash,
                       f"{hashed}; differences seen {differ}; new crash files {crash}")


def host_surrenders(host, client, crash0, cells):
    boot_alien_host(host, client, "49712", "STR_MEDIUM_SCOUT")
    surrender(host, client, host, crash0, cells)


def client_surrenders(host, client, crash0, cells):
    rec = {}
    BER.boot_pvp(host, client, "49713")
    reactions_zero(host, client)
    MC.staging_alien_mc(host, client, rec)
    held, _ = MC.row_alien_takes_soldier(host, client, crash0, rec, only_held=True)
    cells["held"] = held["alien_takes_soldier-held"]
    surrender(host, client, client, crash0, cells)


def next_stage(host, client, crash0, cells):
    boot_alien_host(host, client, "49714", LANDING)
    soldiers = standing(host, 0)
    press_abort(host)
    votes, up, t0 = [], False, time.time()
    while time.time() - t0 < 60 and not up:
        votes += [gc.name for gc in (host, client) if gc.cmd({"cmd": "vote_state"}).get("active")]
        up = all(session.has_state(gc, "BriefingState") for gc in (host, client))
        time.sleep(0.1)
    cells["ended"] = (up and not votes, f"votes {votes} (want none), the second part's briefing on both {up}")
    if not up:
        return
    session.briefings_to_battlescape(host, client)
    seen = {gc.name: (battle_state(gc).get("missionType"), battle_state(gc).get("turn"), standing(gc, 0))
            for gc in (host, client)}
    want = (FINAL, 1, soldiers)
    cells["squad"] = (seen == {"host": want, "client": want}, f"{seen} (want {want} on both)")
    differ = [event_state(gc).get("desyncSeen") for gc in (host, client)]
    crash = sorted(session._crash_log_snapshot() - crash0)
    hashed = hash_now(host, client)
    cells["common"] = (hashed == "all buckets EQUAL" and differ == [False, False] and not crash,
                       f"{hashed}; differences seen {differ}; new crash files {crash}")


def build_containment(host, client):
    kind, x, y = "STR_ALIEN_CONTAINMENT", 0, 3
    host.ok({"cmd": "fac_build", "facility": kind, "x": x, "y": y, "base": GM2.BASE})
    for gc in (client, host):
        index = gc.wait_for("the containment", lambda: PF._facility_index(gc, GM2.BASE, kind, x, y), timeout=STEP_S)
        gc.ok({"cmd": "set_facility_build_time", "baseId": PF._base_index(gc, GM2.BASE), "index": index, "time": 0})


def prisoners(gc, types):
    base = next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == GM2.BASE)
    return sum((base.get("items") or {}).get(t, 0) for t in types)


def campaign(host, client, crash0, cells):
    for gc in (host, client):
        gc.spawn()
        gc.connect()
    PF.start_pvp_campaign(host, client, "49715", alien_player="client")
    geo.slow_clock(host, client)
    build_containment(host, client)
    GM2.to_battle(host, client, 0.35, GM2.SEED_WIN, {}, boot=False)
    session.briefings_to_battlescape(host, client)
    reactions_zero(host, client)
    session.wait_host_idle(host, client, timeout=STEP_S)
    host.ok({"cmd": "battle_action", "action": "end_turn_button"})
    drive_side_change(host, client, HOSTILE, timeout=STEP_S)
    session.wait_host_idle(host, client, timeout=STEP_S)
    gave_up = [units(host)[i]["type"] for i in standing(host, HOSTILE)]
    held = {gc.name: prisoners(gc, set(gave_up)) for gc in (host, client)}

    def to_globe(host, client, cells):
        ok, t0 = False, time.time()
        while time.time() - t0 < 60 and not ok:
            for gc in (client, host):
                if top(gc) != "GeoscapeState":
                    gc.cmd({"cmd": "dismiss_popup"})
            time.sleep(0.5)
            ok = all(top(gc) == "GeoscapeState" for gc in (host, client))
        more = {gc.name: prisoners(gc, set(gave_up)) - held[gc.name] for gc in (host, client)}
        cells["prisoners"] = (ok and more == {"host": len(gave_up), "client": len(gave_up)} and len(gave_up) > 0,
                              f"on the globe {ok}, new live aliens {more} (want {len(gave_up)}: {sorted(gave_up)})")

    surrender(host, client, client, crash0, cells, leave=to_globe)


def main():
    rows, bad = sys.argv[1:] or list(CELLS), []
    for row in rows:
        host = GameClient("host", None, make_user_dir(f"aliens_surrender_{row}_host"))
        client = GameClient("client", None, make_user_dir(f"aliens_surrender_{row}_client"))
        cells, error, crash0 = {}, "not reached", session._crash_log_snapshot()
        try:
            globals()[row](host, client, crash0, cells)
        except Exception as e:
            error = f"not reached: {type(e).__name__}: {str(e)[:600]}"
        finally:
            for gc in (host, client):
                gc.shutdown()
        for c in CELLS[row]:
            ok, detail = cells.get(c, (False, error))
            print(f"{'PASS' if ok else 'FAIL'} {row}-{c}: {json.dumps(detail, default=str)}", flush=True)
            if not ok:
                bad.append(f"{row}-{c}")
    print(f"test_pvp_aliens_surrender: {'PASS' if not bad else 'FAIL ' + str(bad)}", flush=True)
    return 2 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
