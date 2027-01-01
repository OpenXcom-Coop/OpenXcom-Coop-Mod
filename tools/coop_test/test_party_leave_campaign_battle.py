"""Three players in a battle of a campaign: one leaves and comes back from the landing to the globe after the battle.

The same rows in a SHARED campaign, where player 3 leaves, and in a SEPARATE campaign, where player 2 leaves and the craft is
its own, with two soldiers of every player aboard. "The others" are the host and the player who stays.

  landing      (separate) the owner of the craft leaves with the question whether it lands. It comes back, is asked again,
               nobody else is, and its YES lands the craft.
  briefing     everybody has the battle and reads the briefing. The player leaves. The others keep their briefing, and who
               comes back is at the equip screen. Turn 1 begins for all.
  own_turn     the player leaves in the players' turn and comes back to its soldiers. Only its game loads the battle.
  world_after  the battle is won, the other player has closed the page and is on the globe, the host still reads. The world is
               on its way to the player who leaves. The others keep their screens. It comes back, everybody closes what is open
               and is on the globe with one world, and the clock runs.
  defence      the aliens attack the base of all (shared) or the host's (separate, the others have no soldiers there). The
               player has the battle and has not said so when its game is gone. The others keep the battle, turn 1 does not
               begin. It comes back, turn 1 begins for all, the base is won and everybody is on the globe with one world.

The rows of one campaign build on each other. A row that breaks off ends its campaign.
Run:  python tools/coop_test/test_party_leave_campaign_battle.py [shared|separate]
Exit 0 = pass, 1 = fail.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import party_leave as L  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 3
LEAVES = {"shared": 2, "separate": 1}        # the seat of the player who leaves
SEED = 1
GLOBE, MAP, BRIEFING, EQUIP, LANDING = "GeoscapeState", "BattlescapeState", "BriefingState", "InventoryState", "ConfirmLandingState"
UFO = {"cmd": "spawn_ufo", "type": "STR_SMALL_SCOUT", "mission": "STR_ALIEN_RESEARCH", "region": "STR_NORTH_AMERICA",
       "race": "STR_SECTOID", "trajectory": "P0", "state": "flying"}


def squads(gc):
    return {n: PB.soldiers(gc, n) for n in range(GAMES)}


def settle(p):
    """everybody closes what the end of a battle opens over the globe"""
    for gc in p.all:
        top = session.top_state(gc)
        if top == "Profile":
            gc.cmd({"cmd": "profile_ok", "top": True})
        elif top == "CoopReportState":
            gc.cmd({"cmd": "click_widget", "match": "DON'T SEND"})
        elif top not in (GLOBE, L.WAIT):
            gc.cmd({"cmd": "dismiss_popup"})


def turn_1(r, row, p):
    """the players who stayed close their briefing, everybody equips"""
    p.host.ok({"cmd": "click_widget", "match": "ok"})
    for n in p.stay[1:]:
        session.dismiss_client_briefing(p.seat(n))
    session.equip_both_ready(p.host, p.clients)
    for gc in p.all:
        session.dismiss_battle_start_overlays(gc)
    r.cell(row + "-turn_1_begins_for_all", all(L.stack(gc)[-1:] == [MAP] for gc in p.all)
           and {session.battle_state(gc).get("turn") for gc in p.all} == {1}, L.screens(p))


def wins(r, row, p):
    """the last alien falls, everybody presses END TURN and reads the page"""
    PB.win(p)
    for n in range(GAMES):
        PB.press_end_turn(p.seat(n))

    def pages():
        for gc in p.all:
            if session.top_state(gc) == "NextTurnState":
                gc.cmd({"cmd": "close_nextturn"})
        return all(PB.page_open(gc) for gc in p.all)
    r.cell(row + "-everybody_reads_the_page", L.wait(pages, 90.0, 0.2), L.screens(p))


def on_the_globe(r, row, p):
    def globe():
        settle(p)
        return all(L.stack(gc) == [GLOBE] for gc in p.all)
    r.cell(row + "-everybody_is_on_the_globe", L.wait(globe, 90.0, 0.3), L.screens(p))
    L.world_equal(r, row, p)
    L.clock_runs(r, row, p)


def row_landing(r, row, p):
    sep.fly_to_site(p, p.gone)
    sep.wait_landing_question(p, p.gone)
    before, had = L.screens(p), L.loaded(p)
    p.drop(p.gone)
    L.missing(r, row, p, before, p.gone)
    L.stands_still(r, row, p, lambda: L.clocks(p))
    p.rejoin(p.gone, wait=False)
    L.back(r, row, p, {n: before[n] for n in p.stay})

    def asked():
        for gc in p.all:
            if session.top_state(gc) == GLOBE:
                gc.cmd({"cmd": "geo_set_speed", "idx": 1})
        return L.stack(p.seat(p.gone))[-1:] == [LANDING]
    r.cell(row + "-the_owner_is_asked_again", L.wait(asked, 60.0, 0.2), L.screens(p))
    r.cell(row + "-nobody_else_is_asked", all(LANDING not in L.stack(p.seat(n)) for n in p.stay), L.screens(p))
    L.seat_is_kept(r, row, p, p.gone)
    L.only_loads(r, row, p, had, p.gone)
    L.world_equal(r, row, p)


def row_briefing(r, row, p):
    """the craft lands: everybody is in the briefing, and the host knows that everybody has the battle"""
    if p.kind == "shared":
        p.land({n: 2 for n in range(GAMES)}, seed=SEED, enter=False)
    else:
        p.host.ok({"cmd": "set_seed", "seed": SEED})
        p.seat(p.gone).ok({"cmd": "confirm_landing"})
    there = L.wait(lambda: all(L.stack(gc)[-1:] == [BRIEFING] for gc in p.all) and set(L.states(p).values()) == {"playing"}
                   and session.battle_state(p.host).get("phase") == "Active", 120.0)
    r.cell(row + "-everybody_has_the_battle", there, {"screens": L.screens(p), "states": L.states(p)})
    before, had = L.screens(p), L.loaded(p)
    p.drop(p.gone)
    L.missing(r, row, p, before, p.gone)
    p.rejoin(p.gone, wait=False)
    L.back(r, row, p, {n: before[n] for n in p.stay})
    equips = L.wait(lambda: L.stack(p.seat(p.gone))[-1:] == [EQUIP], 30.0)
    r.cell(row + "-who_comes_back_equips", equips, L.screens(p))
    turn_1(r, row, p)
    L.seat_is_kept(r, row, p, p.gone)
    L.only_loads(r, row, p, had, p.gone)
    L.battle_equal(r, row, p)


def row_own_turn(r, row, p):
    L.pin_aliens(p)
    mine = squads(p.host)
    r.cell(row + "-everybody_has_soldiers", all(len(ids) == 2 for ids in mine.values()), mine)
    before, had = L.screens(p), L.loaded(p)
    p.drop(p.gone)
    L.missing(r, row, p, before, p.gone)
    p.rejoin(p.gone, wait=False)
    L.back(r, row, p, {n: before[n] for n in p.stay})
    L.wait(lambda: L.stack(p.seat(p.gone))[-1:] == [MAP], 20.0)
    L.seat_is_kept(r, row, p, p.gone)
    L.only_loads(r, row, p, had, p.gone)
    seen = {p.seat_of(gc): squads(gc) for gc in p.all}
    r.cell(row + "-same_soldiers", all(v == mine for v in seen.values()), seen)
    r.cell(row + "-everybody_walks", all([bool(PB.step(p, n)) for n in range(GAMES)]), L.screens(p))
    L.battle_equal(r, row, p)


def row_world_after(r, row, p):
    p.seat(p.gone).ok({"cmd": "hold_world_adopt", "on": True})
    wins(r, row, p)
    two = p.seat(p.stay[1])
    two.ok({"cmd": "dismiss_popup"})
    r.cell(row + "-the_other_is_on_the_globe", L.wait(lambda: L.stack(two) == [GLOBE], 60.0), L.screens(p))
    before = L.screens(p)
    p.drop(p.gone)
    L.missing(r, row, p, before, p.gone)
    L.stands_still(r, row, p, lambda: L.clocks(p))
    had = L.loaded(p)
    p.rejoin(p.gone, wait=False)
    on_the_globe(r, row, p)
    L.seat_is_kept(r, row, p, p.gone)
    L.only_loads(r, row, p, had, p.gone)


def row_defence(r, row, p):
    base = p.bases[0]
    p.seat(p.gone).ok({"cmd": "hold_battle_ready", "on": True})
    ufo = p.host.ok(UFO)
    p.host.ok({"cmd": "trigger_base_defense", "ufo_id": ufo["ufo_id"]})
    held = L.wait(lambda: p.seat(p.gone).cmd({"cmd": "hold_battle_ready"}).get("held") is True
                  and all(L.stack(p.seat(n))[-1:] == [BRIEFING] for n in p.stay), 90.0)
    r.cell(row + "-everybody_has_the_battle", held, L.screens(p))
    before, had = {n: s for n, s in L.screens(p).items() if n != p.gone}, L.loaded(p)
    p.drop(p.gone)
    L.missing(r, row, p, before, p.gone)
    r.cell(row + "-the_battle_is_kept", all(session.battle_state(gc).get("inBattle") for gc in p.all), L.screens(p))
    p.rejoin(p.gone, wait=False)
    L.back(r, row, p, before)
    there = [EQUIP] if PB.soldiers(p.host, p.gone) else ["NextTurnState"]     # without a soldier it waits for turn 1
    r.cell(row + "-who_comes_back_is_in_it", L.wait(lambda: L.stack(p.seat(p.gone))[-1:] == there, 30.0), L.screens(p))
    turn_1(r, row, p)
    L.only_loads(r, row, p, had, p.gone)
    L.battle_equal(r, row, p)
    L.pin_aliens(p)
    wins(r, row, p)
    on_the_globe(r, row, p)
    r.cell(row + "-the_base_stands", all(base in [b["name"] for b in gc.ok({"cmd": "geo_state"})["bases"]] for gc in p.all), base)


ROWS = {"shared": {"briefing": row_briefing, "own_turn": row_own_turn, "world_after": row_world_after,
                   "defence": row_defence},
        "separate": {"landing": row_landing, "briefing": row_briefing, "own_turn": row_own_turn, "world_after": row_world_after,
                     "defence": row_defence}}


def campaign(r, kind):
    with party.Party("leave_cb_" + kind, players=GAMES, transport="tcp", options={"battleAutoEnd": False}) as p:
        p.gone = LEAVES[kind]
        p.stay = [n for n in range(GAMES) if n != p.gone]
        p.start_campaign(kind)
        p.slow_clock()
        if kind == "separate":
            sep.seat_guests(p, p.gone, {n: 2 for n in p.stay})
        for name, row in ROWS[kind].items():
            row(r, kind + "-" + name, p)


def main():
    r = L.Rows("test_party_leave_campaign_battle")
    for kind in [k for k in ROWS if k in sys.argv[1:]] or list(ROWS):
        r.run(kind, campaign, r, kind)
    return r.end()


if __name__ == "__main__":
    sys.exit(main())
