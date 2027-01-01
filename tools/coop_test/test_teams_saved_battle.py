"""test_teams_saved_battle.py: a custom battle of three players on two sides that is saved goes on with the same sides.

  XAX  the host and seat 2 play X-COM against seat 1.
  AXA  the host and seat 2 play the aliens against seat 1.

In both the game mode alone would put seat 2 on the other side. One unit changes hands between the allies, the host saves,
everybody leaves. Then the host loads the battle, the same players join and CONTINUE BATTLE.

  lobby   every machine names the same three sides, and a click on a team changes nothing
  sides   the same in the battle
  units   every unit has the side and the player it had
  turns   one whole round, each side as a whole
  chat    a line to the own side stays there
  equal   equal battles on all machines
  end     the last seat gives up: its ally is asked, its side loses

Run:  python tools/coop_test/test_teams_saved_battle.py [XAX AXA]
Exit 0 = every row passes; 1 = failure.
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
import team_battle as TB  # noqa: E402

GAMES = 3
SAVE = "teams_battle.sav"


def owners(gc):
    return {i: (u["faction"], u["coop"], u["isOut"]) for i, u in TB.units(gc).items()}


def save_and_leave(p):
    p.wait_battle_idle()
    p.host.ok({"cmd": "save_game", "file": SAVE})
    games = p.clients + [p.host]
    for gc in games:
        gc.ok({"cmd": "disconnect_to_menu"})
    for gc in games:
        gc.wait_for("the main menu", lambda gc=gc: (session.top_state(gc) == "MainMenuState" and not gc.cmd(
            {"cmd": "get_state"}).get("mainMenuInitPending")) or None)


def lobby_again(p):
    h = p.host
    h.ok({"cmd": "load_save_menu", "file": SAVE})
    h.wait_for("the loaded battle", lambda: session.top_state(h) == "BattlescapeState" or None)
    h.ok({"cmd": "open_pause_coop"})
    h.wait_for("the host window", lambda: session.has_state(h, "HostMenu") or None)
    p._host_lobby(False)
    for n, gc in enumerate(p.clients, 1):
        gc.ok({"cmd": "open_new_battle"})
        gc.wait_for("the new battle screen", lambda gc=gc: session.has_state(gc, "NewBattleState") or None)
        gc.ok({"cmd": "newbattle_coop"})
        gc.wait_for("the server list", lambda gc=gc: session.has_state(gc, "ServerList") or None)
        p.join(n)


def check_lobby(p, split):
    names = [TB.SIDE[c] for c in split]
    p.wait_all(f"the sides {names}", lambda gc: gc.ok({"cmd": "coop_sides"})["sides"][:GAMES] == names, timeout=10)
    p.host.cmd({"cmd": "lobby_set_team", "row": p.lobby_row(p.host, 2), "team": "XCOM" if split[2] == "A" else "Alien"})
    p.wait_all("the sides after a click", lambda gc: gc.ok({"cmd": "coop_sides"})["sides"][:GAMES] == names, timeout=10)


def go_on(p):
    p.ready()
    p.host.wait_for("CONTINUE BATTLE", lambda: p.host.cmd({"cmd": "lobby_state"}).get("startEligible") or None)
    p.host.ok({"cmd": "lobby_action"})
    p._come_in(p.clients)
    p.wait_battle_idle()


def check_units(p, before):
    for n, gc in enumerate(p.all):
        now = owners(gc)
        wrong = {i: (now.get(i), before.get(i)) for i in set(now) | set(before) if now.get(i) != before.get(i)}
        TB.want(not wrong, f"seat {n}: units with another side or player (now, before): {wrong}")


def play(split):
    bad = []

    def step(name, run):
        try:
            run()
            print(f"PASS {split}-{name}", flush=True)
            return True
        except Exception as e:
            bad.append(f"{split}-{name}")
            print(f"FAIL {split}-{name}: {type(e).__name__}: {str(e)[:900]}", flush=True)
            return False

    with party.Party(f"teamsaved_{split}", players=GAMES, transport="tcp") as p:
        TB.start(p, split)
        gift = TB.alive(p.host, 0)[0]
        p.host.ok({"cmd": "battle_gift", "unit_id": gift, "owner": 2})
        p.wait_all("the gift", lambda gc: TB.units(gc)[gift]["coop"] == 2, timeout=10)
        before = owners(p.host)
        save_and_leave(p)
        lobby_again(p)
        step("lobby", lambda: check_lobby(p, split))
        if not step("continue", lambda: go_on(p)):
            return bad
        step("sides", lambda: TB.check_sides(p, split))
        step("units", lambda: check_units(p, before))
        step("turns", lambda: TB.check_turns(p, split))
        step("chat", lambda: TB.check_chat(p, split))
        step("equal", lambda: p.assert_battles_equal(split))

        def give_up():
            if split[2] == "A":
                TB.aliens_turn(p, split)
            TB.check_giving_up(p, split, 2)
        step("end", give_up)
    return bad


def main():
    bad = []
    for split in sys.argv[1:] or ("XAX", "AXA"):
        bad += play(split)
    print("PASS" if not bad else f"FAIL {bad}", flush=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
