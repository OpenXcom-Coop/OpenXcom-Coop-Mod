"""The sale after a battle of a Separate campaign, with every player's soldiers or with those of some.

The host's Skyranger flies to a mission with one soldier of each player in the crew, besides the host's own.

  everybody    each player changes the one list: every screen shows the same amounts, a plus sign for each player, the
               value, the smallest share and the names of the others. The last player's OK sells everything. Each wallet
               rises by an equal share, and the dollars that are left over go one each to the first players, the host first.
               A later sale at the base pays the host alone.
  one without  (three or four players) the second player has no soldier in the battle: no SELL on that player's page, and
               the others share without that player.

  * PASS (exit 0) or FAIL (exit 1) with what each machine shows.

Run:  python tools/coop_test/test_separate_sale_of_all_players.py [everybody] [without]    (OXC_PARTY_PLAYERS=2 for two)
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as ending  # noqa: E402
import party  # noqa: E402
import separate_campaign_fixture as sep  # noqa: E402
import session  # noqa: E402
import test_separate_debrief_sale_split as split  # noqa: E402
import test_shared_list_marks as marks  # noqa: E402
import test_shared_page3 as p3  # noqa: E402

GAMES = 3

BASE, CORPSE = "HostBase", split.CORPSE
fails = []


def check(what, problems):
    print(("PASS " if not problems else "FAIL ") + what + ("" if not problems else ": " + " | ".join(map(str, problems))),
          flush=True)
    fails.extend([what] if problems else [])


def skyranger(gc):
    return next(c for b in sep.geo(gc)["bases"] if b["name"] == BASE for c in b["crafts"] if c["type"] == "STR_SKYRANGER")


def board(p, guests):
    """One soldier of the host's crew becomes each guest's."""
    crew = split.crew_of(p.host, BASE, skyranger(p.host)["id"])
    assert len(crew) > len(guests), f"setup: the crew is {crew}"
    for soldier, seat in zip(crew, guests):
        for gc in p.all:
            gc.ok({"cmd": "set_soldier_owner", "soldier_id": soldier["id"], "owner": seat})


def fly(p):
    """The host's craft arrives at a new mission site and the host answers the landing question with yes."""
    craft = sep.fly_to_new_site(p.host, p.seat(1), p.host, wait=False)
    sent = next(c for c in sep.geo(p.host)["bases"][0]["crafts"] if c["id"] == craft["id"])
    site = max(s["id"] for s in sep.geo(p.host)["missionSites"])
    for gc in p.clients[1:]:
        gc.ok({"cmd": "craft_force", "base": BASE, "craft_id": craft["id"], "craft_type": craft["type"], "status": "STR_OUT",
               "fuel": 999999, "lowFuel": False, "lon": sent["lon"], "lat": sent["lat"], "dest": f"site:{site}"})

    def asked():
        if session.has_state(p.host, "ConfirmLandingState"):
            return True
        for gc in p.all:
            if ending.top(gc) not in ("GeoscapeState", "ConfirmLandingState"):
                gc.cmd({"cmd": "coop_dialog_back"} if ending.top(gc) == "CoopState" else {"cmd": "dismiss_popup"})
            gc.cmd({"cmd": "geo_set_speed", "idx": 2})
        return None
    p.host.wait_for("the landing question", asked, timeout=120, interval=0.5)
    p.host.ok({"cmd": "confirm_landing"})


def fight(p):
    """The aliens fall at once. Ends with the recovered items' page on every machine. Returns the crew's seats."""
    p.wait_all("in the battle", lambda gc: session.battle_state(gc).get("inBattle"), timeout=split.BATTLE_S, interval=0.25)
    assert session.drive_both_to_tactical(p.host, p.clients), f"setup: no battlescape: {p.describe()}"
    p.host.ok({"cmd": "set_option", "name": "battleAutoEnd", "value": True})
    units = session.battle_state(p.host)["units"]
    p.host.ok({"cmd": "battle_action", "action": "kill_units_real",
               "units": [u["id"] for u in units if u.get("faction") == 1 and not u.get("isOut")]})

    def debriefing(gc):
        if ending.top(gc) == "NextTurnState":
            gc.cmd({"cmd": "dismiss_popup", "keep": ["DebriefingState"]})
        return ending.top(gc) == "DebriefingState" and (gc is p.host or ending.record(gc).get("worldAdopted"))
    p.wait_all("the debriefing", debriefing, timeout=ending.DEBRIEF_S + 60, interval=0.2)
    for gc in p.all:
        assert p3.to_page2(gc), f"setup: {gc.name}: no recovered-items page: {ending.stack(gc)}"
    return sorted({u["coop"] for u in units if u.get("isPlayerSoldier")})


def price_of(gc, item):
    cell = next(r for r in p3.rows(gc)["rows"] if r.get("item") == item)["cells"][3]
    return p3.as_int("".join(c for c in cell if c.isdigit()))


def wallets_rose(p, before, want, what):
    got = {}

    def same():
        for gc in p.all:
            now = split.wallets(gc)
            got[gc.name] = {name: now[name] - before[name] for name in before}
        return all(g == want for g in got.values())
    ok, _ = ending.wait_until(same, split.SCREEN_S, 0.1)
    check(what, [] if ok else [f"the wallets changed by {got}, want {want}"])


def sell(p, sharers):
    """Each sharer adds to the list, the last one confirms."""
    for n in sharers:
        assert not split.open_sell(p.seat(n)), f"setup: seat {n}: SELL opens no list: {ending.stack(p.seat(n))}"
    screens, count = [p.seat(n) for n in sharers], len(sharers)
    bad = []
    for i, n in enumerate(sharers):
        p3.set_amount(p.seat(n), i + 1, item=CORPSE)
        bad += split.list_amount(screens, CORPSE, i + 1)
    # the last player adds a second item, and corpses if need be, so that the sum leaves dollars over
    last, have = sharers[-1], p3.counts(p.host, [CORPSE] + split.OTHERS)
    corpses, other, k, price = next(
        (c, t, k, price) for t in split.OTHERS if have.get(t) for price in [price_of(p.host, t)]
        for k in range(1, have[t] + 1) for c in range(count, have[CORPSE] + 1) if (c * split.CORPSE_PRICE + k * price) % count)
    if corpses != count:
        p3.set_amount(p.seat(last), corpses, item=CORPSE)
        bad += split.list_amount(screens, CORPSE, corpses)
    p3.set_amount(p.seat(last), k, item=other)
    bad += split.list_amount(screens, other, k)
    check("every screen has the same amounts", bad)
    marks.show(screens, CORPSE)
    shown = {gc.name: marks.marks(marks.rows(gc), CORPSE) for gc in screens}
    check("a sign for every player who changed the row", [] if all(v == sharers for v in shown.values()) else [shown])
    total = corpses * split.CORPSE_PRICE + k * price
    share, over = divmod(total, count)
    bad = []
    for n in sharers:
        for m in sharers:
            if m != n:
                bad += split.header(p.seat(n), total, share, p.names[m], m)
        if any(marks.names_in_colour(p.seat(n), p.names[m], m)[0] for m in range(p.players) if m not in sharers):
            bad.append(f"{p.names[n]}'s list names a player without a share")
    check("every screen has the value, the share and the others' names", bad)
    before = split.wallets(p.host)
    check(f"seat {last}'s OK closes its list", split.confirm(p.seat(last)))
    want = {name: 0 for name in before}
    want.update({p.names[n]: share + (1 if i < over else 0) for i, n in enumerate(sharers)})
    print(f"EVIDENCE {total} dollars for seats {sharers}: {want}", flush=True)
    wallets_rose(p, before, want, "equal shares, the dollars left over go to the first players")
    for n in sharers[:-1]:
        p3.click(p.seat(n), "Cancel")
    p.wait_all("the lists are closed", lambda gc: ending.top(gc) == "DebriefingState", seats=sharers)


def row(name, players, crew):
    with party.Party("salall" if name == "everybody" else "salwo", players=players, mods=(split.MOD,), options=split.OPTIONS) as p:
        sharers = crew(p.players)
        p.start_campaign("separate")
        p.slow_clock()
        board(p, sharers[1:])
        fly(p)
        seats = fight(p)
        assert seats == sharers, f"setup: the soldiers' seats are {seats}, want {sharers}"
        got = {n: split.offered(p.seat(n)) for n in range(p.players)}
        want = {n: [n in sharers, n == 0] for n in range(p.players)}
        check(f"{name}: SELL for each player with a soldier there, TRANSFER for the base's owner",
              [] if got == want else [f"[SELL, TRANSFER] {got}, want {want}"])
        if got == want:
            sell(p, sharers)
        for gc in p.clients + [p.host]:
            assert ending.press_ok(gc)["pressed"], f"setup: {gc.name}: no OK"
            assert ending.drain(gc, timeout=20, interval=0.1)[0], f"{gc.name}: not back on the globe: {ending.stack(gc)}"
        before = split.wallets(p.host)
        p.host.ok({"cmd": "sell", "item": CORPSE, "count": 1, "base": BASE})
        wallets_rose(p, before, {n: split.CORPSE_PRICE if n == p.names[0] else 0 for n in before},
                     f"{name}: a later sale at the base pays its owner alone")
        p.assert_worlds_equal(name)


def main():
    rows = {"everybody": lambda count: list(range(count)), "without": lambda count: [n for n in range(count) if n != 1]}
    asked = sys.argv[1:] or [r for r in rows if r == "everybody" or os.environ.get("OXC_PARTY_PLAYERS") != "2"]
    for name in asked:
        t0 = time.time()
        try:
            row(name, GAMES, rows[name])
        except (AssertionError, TimeoutError, RuntimeError, StopIteration) as e:
            check(f"{name}: the run", [f"{type(e).__name__}: {e}"])
        print(f"  ({name}: {time.time() - t0:.1f} s)", flush=True)
    if fails:
        print("FAILED: " + ", ".join(fails))
        sys.exit(1)
    print("PASS: the players of the battle share what is sold after it")


if __name__ == "__main__":
    main()
