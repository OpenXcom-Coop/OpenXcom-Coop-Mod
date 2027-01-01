"""test_crew_many_players.py: one craft with the soldiers of four players, or of three.

Four players in a Shared campaign, and three and four in a Separate one in which the others send soldiers to the host's
base. The host plays with traditional turns, so the players' turns follow each other by seat. Rows:

  owners       Shared: the soldiers at the start belong to the players in turn, the host first
  shares       Separate: 14 places are 5, 5 and 4, or 4, 4, 3 and 3, and the host refuses the soldier that is one too many
  lists        every machine shows every soldier of the base in one order, the other players' ones with their names
  default      Separate: the crew leaves in turn, by seat
  buttons      there is no ALTERNATE with three or more players, and SEQUENCE of the last player orders all machines
  move         the third player moves a soldier of the second one, the last player one of the host
  refused      none of the orders for a soldier works for another player: the third for the second one's, the last one
               for the third one's
  locked in    for a number of orders every machine names exactly the soldiers that a drawing of the deck finds locked in
  landing      the landing question names them
  battle       on every machine every soldier stands on the place the check has found, and obeys its own player

Three and four players in a custom battle with an Avenger of 15 places:

  custom3      EQUIP CRAFT offers 5 places to each, and all 15 soldiers are in the battle on every machine
  custom       the same with 4, 4, 4 and 3 places

Run:  python tools/coop_test/test_crew_many_players.py [shared] [separate] [separate4] [custom3] [custom]
Exit 0 = every row passed. Any other rc is a failure.
"""

import os
import random
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import session  # noqa: E402
import test_craft_seat_shares as shares  # noqa: E402
import test_crew_locked_in as locks  # noqa: E402
import test_everyones_soldiers as lists  # noqa: E402
import test_order_checks as orders  # noqa: E402
import test_shared_soldier_orders as soldier_orders  # noqa: E402
from test_everyones_soldiers import ALTERNATE, BASE, BASE_LIST, CRAFT_LIST, SEQUENCE, SKY, crew_first  # noqa: E402

GAMES = 4
PLAYERS = {"shared": 4, "separate": 3, "separate4": 4}
SHARES = {3: (5, 5, 4), 4: (4, 4, 3, 3)}    # of 14 places
PRACTICE = {"custom3": (5, 5, 5), "custom": (4, 4, 4, 3)}   # of 15 places
SENT = 5                                    # soldiers of each other player who move to the host's base
check = lists.check


class World(orders.World):
    """The reads and orders of the two-player tests, with every machine of the party."""

    def __init__(self, p, separate):
        self.host, self.client, self.separate = p.host, p.seat(1), separate
        self.both = tuple(p.all)


def assign(ls, seat, sid, on=True):
    return ls.w.order(ls.w.both[seat], "craft_assign", BASE, {"craftId": ls.craft, "craftType": SKY, "soldierId": sid,
                                                             "soldierOwner": seat, "onOff": on})


def one_crew(ls):
    assert orders.poll(lambda: len({tuple(sorted(ls.crew(gc))) for gc in ls.w.both}) == 1), "premise: one crew everywhere"


def set_up_shared(p, ls):
    owner = ls.owner()
    owners = [[s["owner"] for s in ls.roster(gc)] for gc in ls.w.both]
    check("shared, owners: in turn among the four players, on every machine",
          all(o == [n % 4 for n in range(len(o))] for o in owners) and len(owners[0]) >= 8, owners)
    for sid, seat in owner.items():
        if sid not in ls.crew(ls.host):
            assert assign(ls, seat, sid)[0], ("premise: everybody aboard", sid)
    spare = next(s for s in ls.roster(ls.host) if s["owner"] == 0)["id"]
    assert assign(ls, 0, spare, False)[0], "premise: one of the host stays in the base"
    one_crew(ls)


def set_up_separate(p, ls):
    w, guests = ls.w, range(1, p.players)
    for seat in guests:
        gc, home = w.both[seat], p.bases[seat]
        rows = w.soldiers(gc, home)[:SENT]
        for s in rows:
            if s["craftId"] >= 0:
                w.order(gc, "craft_assign", home, {"craftId": s["craftId"], "craftType": s["craft"], "soldierId": s["id"],
                                                   "soldierOwner": seat, "onOff": False})
        ok, why = w.order(gc, "transfer", home, {"to": BASE, "soldiers": [s["id"] for s in rows]})
        assert ok, ("premise: the soldiers move to the host's base", seat, why)
    orders.poll(lambda: w.host.ok({"cmd": "incoming_transfers", "base": BASE})["soldiers"] == SENT * len(guests))
    w.host.ok({"cmd": "force_transfer_arrivals", "base": BASE})
    assert orders.poll(lambda: all(sum(s["owner"] in guests for s in ls.roster(gc)) == SENT * len(guests) for gc in w.both)), \
        "premise: arrived"
    for gc in w.both:
        session.drain_host_coop_notice_staged(gc)
    for s in ls.roster(w.host):
        if s["craftId"] >= 0:
            assert assign(ls, s["owner"], s["id"], False)[0], "premise: an empty craft"
    for seat, share in enumerate(SHARES[p.players]):
        own = [s["id"] for s in ls.roster(w.host) if s["owner"] == seat]
        answers = [assign(ls, seat, sid) for sid in own[:share + 1]]
        want = [(True, "")] * share + [(False, "STR_NOT_ENOUGH_CRAFT_SPACE")] * (len(answers) - share)
        check(f"{ls.mode}, shares: player {seat + 1} has {share} places", answers == want and len(answers) >= share, answers)
    one_crew(ls)
    owner = ls.owner()
    check(f"{ls.mode}, default: the crew leaves in turn, by seat",
          all([owner[i] for i in ls.crew_order(gc)] == [n % p.players for n in range(14)] for gc in w.both),
          [[owner[i] for i in ls.crew_order(gc)] for gc in w.both])


def clear(ls):
    """Closes the window about soldiers who are locked in on every machine where it is open."""
    for gc in ls.w.both:
        ls.window(gc, 0.5)
        ls.close_window(gc)


def rows_lists(p, ls):
    owner, mode = ls.owner(), ls.mode
    for which in (CRAFT_LIST, BASE_LIST):
        ls.reopen(which)
        got = [ls.shown(gc) for gc in ls.w.both]
        check(f"{mode}, lists, {which}: every machine shows everybody, in one order",
              all(g == got[0] for g in got) and sorted(got[0]) == sorted(owner), got)
        for seat, gc in enumerate(ls.w.both):
            rows = gc.ok({"cmd": "crew_rows"})["rows"]
            wrong = [r for r in rows if (owner[r["id"]] != seat) != (r["cells"][1] == p.names[owner[r["id"]]])]
            check(f"{mode}, lists, {which}: player {seat + 1} reads whose soldiers the others are", rows and not wrong, wrong)
    last = ls.w.both[-1]
    ls.reopen(CRAFT_LIST)
    check(f"{mode}, buttons: no ALTERNATE", all(ls.press(gc, ALTERNATE).get("error") for gc in ls.w.both))
    # out of the order of the seats, then SEQUENCE
    crew = ls.crew_order()
    ls.put(sorted(crew, key=lambda i: -owner[i]))
    want = sorted(ls.crew_order(), key=lambda i: owner[i])
    clear(ls)
    ls.press(last, SEQUENCE)
    check(f"{mode}, buttons: SEQUENCE of player {len(ls.w.both)} orders the crew on every machine",
          orders.poll(lambda: all(ls.crew_order(gc) == want for gc in ls.w.both), 6), (want, [ls.crew_order(gc) for gc in ls.w.both]))
    for seat, other in ((2, 1), (len(ls.w.both) - 1, 0)):
        gc = ls.w.both[seat]
        clear(ls)
        order = ls.shown(gc)
        row = next(n for n in range(1, len(order)) if owner[order[n]] == other)
        ls.move(gc, CRAFT_LIST, row, up=True)
        want = lists.moved(order, row, row - 1)
        orders.poll(lambda: ls.crew_order(ls.host) == crew_first(want, ls.crew(ls.host)), 6)
        clear(ls)
        check(f"{mode}, move: player {seat + 1} moves a soldier of player {other + 1}, every machine shows it",
              orders.poll(lambda: all(ls.shown(m) == want for m in ls.w.both), 6), (want, [ls.shown(m) for m in ls.w.both]))


def rows_refused(ls):
    """Only Shared: there are no two bases of one player in the Separate campaign of this test."""
    w = ls.w
    orders.add_far(w, "")
    for seat, other in ((2, 1), (3, 2)):
        theirs = [s["id"] for s in ls.roster(ls.host) if s["owner"] == other]
        for name, cmd, payload, aboard in soldier_orders.requests(theirs[0], other, ls.craft):
            if aboard is not None and (theirs[0] in ls.crew(ls.host)) != aboard:
                ok, why = assign(ls, other, theirs[0], aboard)
                assert ok, ("premise: the owner seats the soldier", why)
                one_crew(ls)
            before = [soldier_orders.soldier(gc, theirs[0]) for gc in w.both]
            ok, why = w.order(w.both[seat], cmd, BASE, payload)
            time.sleep(0.2)
            after = [soldier_orders.soldier(gc, theirs[0]) for gc in w.both]
            check(f"shared, refused, {name}: player {seat + 1} for a soldier of player {other + 1}",
                  ok is False and why == soldier_orders.REFUSED and before == after, (ok, why, before, after))
        if theirs[0] not in ls.crew(ls.host):
            assert assign(ls, other, theirs[0])[0], "premise: aboard again"
            one_crew(ls)


def rows_locked_in(ls):
    """The last order of the crew locks somebody in."""
    owner, rng = ls.owner(), random.Random(7)
    crew, sizes = ls.crew_order(), set()
    shuffled = []
    for _ in range(6):
        rng.shuffle(crew)
        shuffled.append(list(crew))
    for crew in shuffled + [sorted(crew, key=lambda i: -owner[i])]:
        ls.put(crew)
        want = locks.locked_in(crew, owner, locks.DECK)
        sizes.add(len(want))
        for seat, gc in enumerate(ls.w.both):
            ls.window(gc, 0.4)
            ls.close_window(gc)
            orders.poll(lambda: locks.line_names(ls.text(gc), ls.names(want)), 2)
            check(f"{ls.mode}, locked in, player {seat + 1}: {''.join(str(owner[i]) for i in crew)} locks {len(want)} in",
                  locks.line_names(ls.text(gc), ls.names(want)) and ls.places(gc)[1] == want,
                  f"the text names {ls.text(gc)}, the game finds {ls.places(gc)[1]}, the drawing {want}")
    assert len(sizes) > 2 and want, ("premise: orders with more and with fewer of them", sizes)


def rows_landing_and_battle(p, ls):
    w, host, owner = ls.w, ls.host, ls.owner()
    promised = [ls.places(gc)[0] for gc in w.both]
    want = ls.names(ls.places(host)[1])
    check(f"{ls.mode}: every machine finds the same places", all(q == promised[0] for q in promised) and want, promised)
    for gc in w.both:
        gc.ok({"cmd": "close_screens"})
    here = w.base(host, BASE)
    site = host.ok({"cmd": "spawn_mission_site", "mission": "STR_ALIEN_TERROR", "deployment": "STR_TERROR_MISSION",
                    "race": "STR_SECTOID", "hours": 240, "lon": here["lon"] + 0.35, "lat": here["lat"] + 0.10})["site_id"]
    p.wait_all("the site is on every globe", lambda gc: any(
        m["id"] == site for m in gc.ok({"cmd": "geo_state"})["missionSites"]))
    host.ok({"cmd": "craft_force", "craft_id": ls.craft, "status": "STR_OUT", "dest": f"site:{site}", "fuel": 999999,
             "lowFuel": False, "lon": here["lon"] + 0.34, "lat": here["lat"] + 0.10})

    def landing():
        if session.has_state(host, locks.LANDING):
            return True
        p.each({"cmd": "geo_set_speed", "idx": 1})
        return None

    host.wait_for("the landing question", landing, timeout=90, interval=0.3)
    for seat in range(len(w.both) if ls.mode == "shared" else 1):
        gc = w.both[seat]
        gc.wait_for("the landing question", lambda: ls.top(gc) == locks.LANDING or None, timeout=20, interval=0.1)
        check(f"{ls.mode}, landing, player {seat + 1}: the question names the soldiers", locks.line_names(ls.text(gc), want),
              (want, [t for t in locks.texts(gc) if t]))
    host.ok({"cmd": "confirm_landing" if ls.mode == "shared" else "coop_mission_start"})
    p.wait_all("everybody is in the battle", lambda gc: gc.cmd({"cmd": "battle_state"}).get("inBattle"), timeout=180)
    p.enter_battle()
    for seat, gc in enumerate(w.both):
        mine = [u for u in session.battle_state(gc)["units"] if u["faction"] == 0 and u["soldierId"] in promised[0]]
        away = {tuple(a - b for a, b in zip((u["x"], u["y"], u["z"]), promised[0][u["soldierId"]])) for u in mine}
        check(f"{ls.mode}, battle, player {seat + 1}: every soldier stands where the check has put them",
              len(mine) == len(promised[0]) and len(away) == 1, (away, mine and mine[0], promised[0]))
        wrong = {u["soldierId"]: u["coop"] for u in mine if u["coop"] != owner[u["soldierId"]]}
        check(f"{ls.mode}, battle, player {seat + 1}: every soldier obeys its own player", not wrong, wrong)
    p.assert_battles_equal(f"{ls.mode}: at the start of the battle")


def run(mode):
    players = PLAYERS[mode]
    options = {seat: (locks.TRADITIONAL if seat == 0 else locks.PARALLEL) for seat in range(players)}
    with party.Party(f"crew_{mode}", players=players, seat_options=options) as p:
        p.start_campaign(mode.rstrip("4"))
        p.slow_clock()
        ls = locks.Locks(mode, World(p, mode != "shared"))
        orders.slow(ls.w)
        (set_up_shared if mode == "shared" else set_up_separate)(p, ls)
        rows_lists(p, ls)
        if mode == "shared":
            rows_refused(ls)
        p.assert_worlds_equal(f"{mode}: after the orders")
        ls.reopen(CRAFT_LIST)
        rows_locked_in(ls)
        rows_landing_and_battle(p, ls)


def run_custom(mode):
    root = tempfile.mkdtemp(prefix="crew_custom_")
    want = PRACTICE[mode]
    try:
        with party.Party(f"crew_{mode}", players=len(want), mods=[shares.make_mod(root)]) as p:
            p.lobby("battle")
            p.ready()
            p.press_start()
            host = p.host
            host.ok({"cmd": "newbattle_craft", "type": shares.AVENGER})
            host.ok({"cmd": "newbattle_equip"})
            host.wait_for("the question before EQUIP CRAFT", lambda: (
                host.cmd({"cmd": "coop_dialog_info"}).get("code") == shares.CONFIRM_EQUIP_CRAFT) or None, timeout=20)
            host.ok({"cmd": "coop_dialog_yes"})
            for seat, gc in enumerate(p.all):
                if seat:
                    gc.wait_for("EQUIP CRAFT", lambda: gc.cmd({"cmd": "lobby_state"}).get("buttonVisible") or None, timeout=30)
                    gc.ok({"cmd": "lobby_action"})
                gc.wait_for("the craft's screen", lambda: session.has_state(gc, "CraftInfoState") or None, timeout=20)
                base, aboard = shares.practice_crew(gc)
                free = shares.practice_free(gc)
                check(f"{mode}: EQUIP CRAFT of player {seat + 1} has {want[seat]} places",
                      len(aboard) + (free or 0) == want[seat], f"aboard {len(aboard)}, free {free}")
                for s in gc.ok({"cmd": "get_soldiers"})["bases"][0]["soldiers"]:
                    gc.cmd({"cmd": "craft_assign", "soldier_id": s["id"], "craft_id": 1, "craft_type": shares.AVENGER,
                            "base": base, "on": True})
                check(f"{mode}: {want[seat]} soldiers of player {seat + 1} go aboard, not one more",
                      len(shares.practice_crew(gc)[1]) == want[seat], len(shares.practice_crew(gc)[1]))
                gc.ok({"cmd": "dismiss_popup"})
            time.sleep(1.5)  # the other players' squads go out every 500 ms
            host.ok({"cmd": "newbattle_ok"})
            p.enter_battle()
            for seat, gc in enumerate(p.all):
                units = [u for u in session.battle_state(gc)["units"] if u["faction"] == 0]
                seats = tuple(sum(u["coop"] == n for u in units) for n in range(len(want)))
                check(f"{mode}, battle, player {seat + 1}: {want} soldiers by seat", seats == want and len(units) == 15,
                      f"by seat {seats}, all {len(units)}")
            p.assert_battles_equal(f"{mode}: at the start of the battle")
    finally:
        shutil.rmtree(root, ignore_errors=True)


def main():
    t0 = time.time()
    for mode in sys.argv[1:] or [*PLAYERS, *PRACTICE]:
        if mode in PRACTICE:
            run_custom(mode)
        else:
            run(mode)
    print(f"test_crew_many_players: {'PASS' if not lists.failures else 'FAIL ' + str(lists.failures)} "
          f"in {time.time() - t0:.1f}s", flush=True)
    return 0 if not lists.failures else 1


if __name__ == "__main__":
    sys.exit(main())
