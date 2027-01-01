"""The page after a battle with three players, and one of them goes while the others still read it.

  left, killed, host   a custom battle each: player 2 presses DISCONNECT, the game of player 3 dies, the host presses
                       DISCONNECT. The others keep their page on top, no window comes over it. Each closes the own page and is
                       at the main menu, again without a window.
  campaign             a SHARED campaign, the base was defended: player 2 presses DISCONNECT. Nobody who stays loses the page,
                       a window that says for whom the game waits may lie over it. Player 3 closes its page while player 2 is
                       away when it can. Player 2 joins again: the page is on top again for who still has it. Everybody
                       closes it and is on the globe, and all worlds are equal.

Run:  python tools/coop_test/test_party_battle_page.py [names of the parts]
Exit 0 = pass, 1 = fail.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402
import shared_players as SP  # noqa: E402

GAMES = 3
NOTICED_S = 18      # a game that dies is missed after about 13 s
UFO = {"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
       "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"}


def pages(p):
    """The last alien falls, everybody presses END TURN, and every player has the page."""
    PB.win(p)
    for seat in PB.seats_of(p):
        PB.press_end_turn(p.seat(seat))

    def there():
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(session.top_state(gc) == "DebriefingState" for gc in p.all) or None
    p.host.wait_for("the page after the battle on every machine", there, timeout=90, interval=0.2)


def tops_for(games, seconds):
    """Every window or screen that was on top of these games in that time"""
    seen = {s: set() for s in games}
    end = time.time() + seconds
    while time.time() < end:
        for s, gc in games.items():
            seen[s].add(session.top_state(gc))
        time.sleep(0.2)
    return {s: sorted(map(str, tops)) for s, tops in seen.items()}


def close(gc):
    gc.ok({"cmd": "dismiss_popup"})


def custom(p, c, who, go):
    PB.begin(p, {1: 2, 2: 2})
    pages(p)
    left = {s: p.seat(s) for s in PB.seats_of(p) if s != who}
    go(p, who)
    c.want("on top while the others read", tops_for(left, NOTICED_S), {s: ["DebriefingState"] for s in left})
    for s, gc in left.items():
        close(gc)
        reading = {r: g for r, g in left.items() if r > s}
        c.want(f"seat {s} has closed its page, on top for who still reads", tops_for(reading, 3),
               {r: ["DebriefingState"] for r in reading})
        c.want(f"seat {s} is then at", SP.stack(gc), ["MainMenuState"])


def campaign(p, c):
    p.start_campaign("shared")
    p.slow_clock()
    ufo = p.host.ok(UFO)
    p.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
    p.wait_all("the defence of the base", SP.in_battle, timeout=90)
    p.enter_battle()
    PB.pin_aliens(p)
    pages(p)
    left = {s: p.seat(s) for s in (0, 2)}
    p.leave(1)
    lost = set()
    end = time.time() + 6
    while time.time() < end:
        lost |= {s for s, gc in left.items() if not PB.page_open(gc)}
        time.sleep(0.2)
    c.want("players who lost their page when player 2 left", sorted(lost), [])
    if session.top_state(left[2]) == "DebriefingState":
        close(left.pop(2))
        time.sleep(3)
        c.want("the host's page after player 3 has closed its own", PB.page_open(p.host), True)
    p.rejoin(1, wait=False)

    def page_again():
        for gc in p.all:
            info = gc.cmd({"cmd": "coop_dialog_info"}) if session.has_state(gc, "CoopState") else {}
            if session.has_state(gc, "Profile"):
                gc.cmd({"cmd": "profile_ok", "top": True})
            elif info.get("code") == party.WAIT_RESUME and info.get("backVisible") is True:
                gc.cmd({"cmd": "coop_dialog_back"})
        return all(session.top_state(gc) == "DebriefingState" for gc in left.values()) or None
    p.host.wait_for("the page is on top again for who still has it", page_again, timeout=60, interval=0.3)
    for gc in left.values():
        close(gc)
    SP.answer_reports(p)
    p.wait_globe()
    c.want("bases on every machine", [len(gc.ok({"cmd": "geo_state"})["bases"]) for gc in p.all], [1] * GAMES)
    p.assert_worlds_equal("everybody is back after the defence")


PARTS = {"left": lambda p, c: custom(p, c, 1, lambda q, s: q.leave(s)),
         "killed": lambda p, c: custom(p, c, 2, lambda q, s: q.drop(s)),
         "host": lambda p, c: custom(p, c, 0, lambda q, s: q.leave(s)),
         "campaign": campaign}


def main(parts):
    c = PB.Checks("test_party_battle_page")
    for name in parts:
        print(f"----- {name}", flush=True)
        with party.Party("pbpage" + name[:2], players=GAMES, options={"battleAutoEnd": False}) as p:
            c.step(name, PARTS[name], p, c)
    return c.done()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or list(PARTS)))
