"""PvP campaign with two X-COM players and one alien player: battles from either X-COM player's craft, and the page after
them.

Two campaigns. In the first one seats 0 and 1 play X-COM, seat 2 plays the aliens, and there are two battles. In the
second one the host plays the aliens, seats 1 and 2 play X-COM, and there is one battle, whose won mission brings an event
with money. All battles are at a landing site and won by X-COM.

Red before the change: the campaign holds one X-COM player only, so seat 1 has no craft and no wallet of its own.

Rows, each with the same cells:
  alone     seat 1's Skyranger lands with two soldiers of seat 1. Seat 0 has nobody there and watches
  together  seat 0's Skyranger lands with one soldier of each X-COM player
  event     second campaign: seat 2's Skyranger lands with two soldiers of seat 2. Seat 1 has nobody there and watches
Cells:
  asked   the landing question opens for the owner of the craft and for nobody else
  sides   every machine: each soldier is commanded by its owner's seat, every alien by seat 2
  page    each player with a soldier in the battle has SELL on the page of recovered items, the alien player has none
  sale    one of them sells everything: the sum goes in equal shares to the players who had a soldier in the battle, no
          other wallet changes, and all wallets are equal on every machine
  event   row event only: the event's window opens for the owner of the craft and for nobody else, and its money goes to
          that player's wallet on every machine
  equal   everybody back on the globe, every world equal to the host's
Exit 0 only when every cell passes, else 1.

Run:  py -3 tools/coop_test/test_pvp_party_battle.py [host_xcom] [host_aliens]   (default: both)
"""

import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import battle_end_helpers as BES  # noqa: E402
import pvp_party as PP  # noqa: E402
import session  # noqa: E402
import test_shared_page3 as P3  # noqa: E402
from test_pvp_host_aliens_battle_saves import kill_aliens  # noqa: E402

GAMES = 3
CELLS = ("asked", "sides", "page", "sale", "equal")
# name, the alien seats, rows: (row, the craft's owner, the owners of the two soldiers, cells)
CAMPAIGNS = (("host_xcom", (2,), (("alone", 1, (1, 1), CELLS), ("together", 0, (0, 1), CELLS))),
             ("host_aliens", (0,), (("event", 2, (2, 2), CELLS[:4] + ("event", "equal")),)))
EVENT, EVENT_MONEY = "STR_PVP_PARTY_EVENT", 70000
SITE = {"mission": "STR_ALIEN_RESEARCH", "deployment": "STR_MEDIUM_SCOUT", "race": "STR_SECTOID", "hours": 240}
EVENT_RULES = f"""\
events:
  - name: {EVENT}
    description: {EVENT}
    funds: {EVENT_MONEY}
    points: 0
alienDeployments:
  - type: {SITE['deployment']}
    successEvents:
      {EVENT}: 100
"""
FLY_S, PAGE_S, QUIET_S = 120, 60, 2
RESULTS = {}


def cell(row, name, bad, good):
    print(f"{'FAIL' if bad else 'PASS'} {row}.{name}: {'; '.join(bad) if bad else good}", flush=True)
    RESULTS[f"{row}.{name}"] = not bad


def evidence(row, **what):
    print(f"EVIDENCE {row}: {json.dumps(what, sort_keys=True, default=str)[:3000]}", flush=True)


def crew(p, owner, owners):
    """Two soldiers aboard the owner's Skyranger, one for each entry of owners. Returns {soldier id: its owner's seat}."""
    base, gc = p.bases[owner], p.seat(owner)
    craft = PP.skyranger(p.host, base)["id"]
    ids = [s["id"] for b in p.host.ok({"cmd": "get_soldiers"})["bases"] if b["name"] == base for s in b["soldiers"]
           if s["owner"] == owner]
    for sid in ids:
        gc.ok({"cmd": "craft_assign", "base": base, "craft_id": craft, "soldier_id": sid, "on": sid in ids[:len(owners)]})
    p.wait_all("the crew on every machine", lambda m: PP.skyranger(m, base)["soldiers"] == len(owners), timeout=30)
    for sid, seat in zip(ids, owners):
        if seat != owner:       # a soldier of the other X-COM player who is stationed at this base
            p.each({"cmd": "set_soldier_owner", "soldier_id": sid, "owner": seat, "base": base})
    return dict(zip(ids, owners))


def fly(p, owner):
    """The owner's Skyranger reaches a landing site beside its base. Returns the seats that are asked whether to land."""
    base = next(b for b in PP.bases(p.host) if b["name"] == p.bases[owner])
    craft = next(c for c in base["crafts"] if c["type"] == PP.SKYRANGER)
    lon, lat = base["lon"] + 0.35, base["lat"] + 0.10
    site = p.host.ok(dict(SITE, cmd="spawn_mission_site", lon=lon, lat=lat))["site_id"]
    p.wait_all("the landing site on every machine",
               lambda gc: any(s["id"] == site for s in gc.ok({"cmd": "geo_state"})["missionSites"]), timeout=30)
    p.each({"cmd": "craft_force", "base": base["name"], "craft_id": craft["id"], "craft_type": craft["type"],
            "status": "STR_OUT", "fuel": 999999, "lowFuel": False, "lon": lon - 0.01, "lat": lat, "dest": f"site:{site}"})

    def asked():
        return [s for s in PP.seats(p) if session.has_state(p.seat(s), "ConfirmLandingState")]
    end = time.time() + FLY_S
    while time.time() < end and not asked():
        for gc in p.all:
            PP.close_windows(gc, keep=("ConfirmLandingState",))
            if PP.top(gc) == "GeoscapeState":
                gc.ok({"cmd": "geo_set_speed", "idx": 2})
        time.sleep(0.2)
    time.sleep(QUIET_S)
    return asked()


def fight(p, row, crewed):
    """The battle from its briefing to everybody's debriefing."""
    p.enter_battle()
    want, bad = {sid: seat for sid, seat in crewed.items()}, []
    alien = next((s for s in p.aliens if p.has_seat(s)), None)
    for s in PP.seats(p):
        units = session.battle_state(p.seat(s))["units"]
        got = {u["soldierId"]: u["coop"] for u in units if u.get("faction") == 0 and not u.get("isOut")}
        bad += [] if got == want else [f"seat {s} says the soldiers belong to {got}, want {want}"]
        aliens = sorted({u["coop"] for u in units if u.get("faction") == 1})
        bad += [] if alien is None or aliens == [alien] else [f"seat {s} says the aliens belong to {aliens}, want {alien}"]
    cell(row, "sides", bad, f"soldiers {want}, aliens on seat {alien}, on every machine")
    killed = kill_aliens(p.host, p.seat(1))
    for s in sorted(set(crewed.values())):
        p.seat(s).ok({"cmd": "battle_action", "action": "end_turn_button"})
    BES.close_host_nextturn(p.host)     # the clients' next-turn windows close with it
    PP.wait(lambda: all(P3.deb(gc).get("shown") for gc in p.all), PAGE_S)
    missing = [s for s in PP.seats(p) if not P3.deb(p.seat(s)).get("shown")]
    assert not missing, f"no debriefing for seats {missing} ({killed})"


def page_and_sale(p, row, crewed):
    fought = sorted(set(crewed.values()))
    pages = {s: P3.to_page2(p.seat(s)) and P3.deb(p.seat(s)) or {} for s in PP.seats(p)}
    evidence(f"{row}.page", **{str(s): {k: d.get(k) for k in ("displayOnly", "page", "sellVisible", "recovered")}
                               for s, d in pages.items()})
    bad = [f"seat {s} was there and has no SELL" for s in fought if pages[s].get("sellVisible") is not True]
    bad += [f"seat {s} plays the aliens and has SELL" for s in p.aliens if p.has_seat(s) and pages[s].get("sellVisible")]
    bad += [] if pages[0].get("recovered") else ["control: nothing was recovered"]
    cell(row, "page", bad, f"SELL for seats {fought}, none for the aliens")
    seller, before = p.seat(fought[-1]), PP.wallets(p.host)
    P3.click(seller, "SELL")
    assert PP.wait(lambda: P3.screen_up(seller, "SellState"), PAGE_S), f"SELL opened {PP.top(seller)}"
    for r, entry in enumerate(P3.rows(seller)["rows"]):
        P3.set_amount(seller, int(entry["cells"][1]), row=r)
    total = next((t for t in P3.rows(seller).get("texts") or [] if t.upper().startswith("VALUE OF SALES")), "")
    value = int(re.sub(r"\D", "", total) or 0)
    P3.click(seller, "Sell/Sack")
    part = value // len(fought)
    want = {n: w + (part if n in [p.names[s] for s in fought] else 0) for n, w in before.items()}
    PP.wait(lambda: all(PP.wallets(gc) == want for gc in p.all), PAGE_S)
    got = {s: PP.wallets(p.seat(s)) for s in PP.seats(p)}
    evidence(f"{row}.sale", value=value, before=before, wallets=got)
    bad = [] if value > 0 else [f"control: the list names no sum ({total!r})"]
    xcom = {p.names[s] for s in PP.seats(p) if s not in p.aliens}
    bad += [] if set(before) == xcom else [f"wallets of {sorted(before)}, want {sorted(xcom)}"]
    bad += [f"seat {s}: wallets {w}, want {want}" for s, w in got.items() if w != want]
    cell(row, "sale", bad, f"{value} in {len(fought)} equal shares, on every machine")


def after_event(p, row, owner, before):
    """The event's window is closed here. before: the wallets before the OKs."""
    def windows():
        return [s for s in PP.seats(p) if session.has_state(p.seat(s), "GeoscapeEventState")]
    seen = set()

    def over():
        seen.update(windows())
        for s in PP.seats(p):
            PP.close_windows(p.seat(s), keep=("GeoscapeEventState",))
        return owner in seen
    PP.wait(over, PAGE_S)
    end = time.time() + QUIET_S
    while time.time() < end:
        over()
        time.sleep(0.1)
    want = {n: w + (EVENT_MONEY if n == p.names[owner] else 0) for n, w in before.items()}
    PP.wait(lambda: all(PP.wallets(gc) == want for gc in p.all), PAGE_S)
    got = {s: PP.wallets(p.seat(s)) for s in PP.seats(p)}
    bad = [] if sorted(seen) == [owner] else [f"the window opened for seats {sorted(seen)}, want {owner}"]
    bad += [f"seat {s}: wallets {w}, want {want}" for s, w in got.items() if w != want]
    cell(row, "event", bad, f"the window for seat {owner} only, {EVENT_MONEY} for {p.names[owner]} on every machine")
    p.wait_all("the globe", lambda gc: PP.close_windows(gc) or PP.top(gc) == "GeoscapeState", timeout=PAGE_S)


def play(p, row, owner, owners, cells):
    crewed = crew(p, owner, owners)
    asked = fly(p, owner)
    cell(row, "asked", [] if asked == [owner] else [f"seats {asked} are asked, want {owner}"], f"only seat {owner}")
    assert owner in asked, "nobody can land"
    p.host.ok({"cmd": "set_seed", "seed": 1})
    p.seat(owner).ok({"cmd": "confirm_landing"})
    fight(p, row, crewed)
    page_and_sale(p, row, crewed)
    before = PP.wallets(p.host)
    for s in reversed(PP.seats(p)):
        BES.press_ok(p.seat(s))
    if "event" in cells:
        after_event(p, row, owner, before)
    p.wait_globe()
    p.assert_worlds_equal(f"after the battle {row}")
    cell(row, "equal", [], "every world equal to the host's")


def main():
    import party
    t0, names = time.time(), []
    for campaign, aliens, rows in CAMPAIGNS:
        if sys.argv[1:] and campaign not in sys.argv[1:]:
            continue
        error = None
        with tempfile.TemporaryDirectory(prefix="oxc_pvp_battle_") as root, \
                party.Party(f"pvp_battle_{campaign}", players=GAMES,
                            mods=[PP.make_mod(root, EVENT_RULES)] if campaign == "host_aliens" else []) as p:
            p.aliens = aliens
            try:
                PP.start(p, aliens)
                for row, owner, owners, cells in rows:
                    play(p, row, owner, owners, cells)
            except Exception as e:  # noqa: BLE001 - every cell that was not reached is reported below
                error = f"{type(e).__name__}: {str(e)[:500]}"
                print(f"CAPTURE {error}; {[(s, session.states_stripped(p.seat(s))) for s in PP.seats(p)]}", flush=True)
        names += [(row, name) for row, _, _, cells in rows for name in cells]
        for row, name in names:
            if f"{row}.{name}" not in RESULTS:
                cell(row, name, [f"blocked: {error or 'not reached'}"], "")
    passed = sum(RESULTS.values())
    print(f"\n==== battles of two X-COM players: {passed}/{len(names)} cells PASS, wall {time.time() - t0:.1f} s ====")
    sys.exit(0 if passed == len(names) else 1)


if __name__ == "__main__":
    main()
