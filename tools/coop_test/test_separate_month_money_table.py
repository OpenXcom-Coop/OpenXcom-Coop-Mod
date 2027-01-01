"""Month end of a Separate campaign with two, three and four players: every wallet against the formulas.

A month settles each player like a game of one, and the player keeps an equal part of the result, by the number of players
in the campaign (N):

  settlement   (what the countries pay - the upkeep of the player's own bases) / N, cut to a whole number. A loss is
               divided in the same way
  bonus        the performance bonus / N, cut to a whole number
  Player Costs the part of the settlement that the player does not get, as the monthly report shows it
  the world    income N times what the countries pay and N bonuses, expenditure the upkeep of all bases and everybody's
               Player Costs

One campaign with two games, where the second player has two bases. For the months with three and four players both machines list more players
(campaign_roster), each with a base of its own (add_base); the added players have no game. Each month starts from wallets
of odd amounts, so a rounded instead of a cut result shows. A mod made for the run pays a performance bonus of BONUS per
point of the monthly rating. It has a facility with an odd upkeep, and one whose upkeep is higher than what the countries
pay: its owner has a loss.
The rating is read from the monthly report's window, the upkeep from each base.

  <N> players <name>        the wallet after the month, on both machines
  <N> players report        both players' windows show their own Player Costs, bonus and balance
  <N> players world         the campaign's income and expenditure

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_month_money_table.py
"""

import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture as fixture  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = {2: "gives the campaign its own list of players, in which the client is player 2"}

PORTS = (49970, 49971, 48157)
PLAYERS = ["HostPlayer", "ClientPlayer", "Player3", "Player4"]
WALLETS = [1000001, 2000003, -500001, 3000007]
SCORE = 2001              # points of the month, so the rating is good; the aliens' doings in the month change it a little
BONUS = 7                 # performance bonus per point of the rating
COSTLY = "STR_COOP_COSTLY_FACILITY"
COSTLY_UPKEEP = 9000001   # more than the countries pay in a month
ODD = "STR_COOP_ODD_FACILITY"
ODD_UPKEEP = 30001
# one more base per player: name, place, id, facilities
ADDED = {
    "ClientPlayer": ("ClientBase2", 2.40, -0.55, 424242, ["STR_ACCESS_LIFT", ODD]),
    "Player3": ("Base3", 1.60, -0.30, 424243, ["STR_ACCESS_LIFT", "STR_LABORATORY", ODD]),
    "Player4": ("Base4", 4.80, -0.55, 424244, ["STR_ACCESS_LIFT", COSTLY]),
}
MONTH_S = 60.0            # the last day of a month passes and both reports open

MOD_NAME = "Coop_Month_Money_Test"
METADATA = """\
name: "Coop month money test"
version: 1.0
description: "Test-only: a performance bonus and two facilities with an odd and a very high upkeep."
author: coop harness

master: xcom1
"""
RULESET = f"""\
performanceBonusFactor: {BONUS}
facilities:
  - type: {COSTLY}
    spriteShape: 1
    spriteFacility: 25
    mapName: XBASE_08
    monthlyCost: {COSTLY_UPKEEP}
  - type: {ODD}
    spriteShape: 1
    spriteFacility: 25
    mapName: XBASE_08
    monthlyCost: {ODD_UPKEEP}
"""

FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def cut(amount, parts):
    """amount / parts without the fraction, towards zero as the game's whole numbers divide."""
    return amount // parts if amount >= 0 else -(-amount // parts)


def make_mod(root):
    mod = os.path.join(root, MOD_NAME)
    os.makedirs(os.path.join(mod, "Ruleset"))
    for path, text in (("metadata.yml", METADATA), (os.path.join("Ruleset", "money.rul"), RULESET)):
        with open(os.path.join(mod, path), "w", encoding="utf-8") as f:
            f.write(text)
    return mod


def upkeep(gc):
    """Every player's monthly upkeep, added up from the player's own bases."""
    costs = {}
    for base in fixture.geo(gc)["bases"]:
        info = gc.ok({"cmd": "base_report", "base": base["name"]})
        costs[info["ownerPlayerName"]] = costs.get(info["ownerPlayerName"], 0) + info["monthlyMaintenance"]
    return costs


def report_window(gc):
    """The figures of gc's open monthly report: {"Monthly Rating": 2001, "Balance": ...}."""
    session.wait_widget_ready(gc, "OK", timeout=20)
    figures = {}
    for w in gc.ok({"cmd": "list_widgets"})["widgets"]:
        text = re.sub(r"[\x00-\x1f]", "", w.get("text") or "")
        m = re.match(r"([A-Za-z ]+)>\s*(-?)\$?(-?\d[\d ,\u00a0]*)", text)
        if m and w["visible"]:
            figures[m.group(1)] = int(m.group(2) + re.sub(r"[ ,\u00a0]", "", m.group(3)))
    return figures


def roll_month(host, client):
    """The rest of the month passes; both monthly reports stay open."""
    host.ok({"cmd": "set_geo_day", "day": 28, "hour": 0})
    end = time.time() + MONTH_S
    while time.time() < end:
        open_now = 0
        for gc in (host, client):
            geo.drain_popups(gc, interest=geo.popup("MonthlyReportState"))
            open_now += "MonthlyReportState" in geo.top_state(gc)
            if geo.on_geoscape(gc):
                gc.ok({"cmd": "geo_set_speed", "idx": 5})
        if open_now == 2:
            return
        time.sleep(0.2)
    raise AssertionError(f"setup: no monthly report on both machines: {geo.top_state(host)}, {geo.top_state(client)}")


def close_reports(host, client):
    for gc in (host, client):
        gc.ok({"cmd": "geo_set_speed", "idx": 0})
        geo.drain_popups(gc)


def add_base(host, client, name):
    base, lon, lat, key, facilities = ADDED[name]
    for gc in (host, client):
        gc.ok({"cmd": "add_base", "name": base, "lon": lon, "lat": lat, "coopbaseid": key, "ownerPlayerName": name,
               "facilities": [{"type": t, "x": i, "y": 0} for i, t in enumerate(facilities)]})


def month(host, client, count):
    players = PLAYERS[:count]
    row = f"{count} players"
    for gc in (host, client):
        assert gc.ok({"cmd": "campaign_roster", "names": players})["names"] == players
    add_base(host, client, players[-1])
    for gc in (host, client):
        for name, value in zip(players, WALLETS):
            gc.ok({"cmd": "set_funds", "player": name, "value": value})
    host.ok({"cmd": "add_research_score", "points": SCORE})
    paid = host.ok({"cmd": "month_report"})["countryFunding"]
    costs = upkeep(host)
    assert sorted(costs) == sorted(players) and len(set(costs.values())) >= 2, f"setup: the players' upkeep {costs}"

    roll_month(host, client)
    windows = {gc.name: report_window(gc) for gc in (host, client)}
    rating = windows["host"]["Monthly Rating"]
    bonus = cut(rating * BONUS, count)
    print(f"  {row}: countries pay {paid}, upkeep {costs}, rating {rating}, bonus each {bonus}, windows {windows}", flush=True)
    assert rating > 0, "setup: a rating without a bonus"

    reports = {gc.name: gc.ok({"cmd": "month_report"}) for gc in (host, client)}
    part, withheld = {}, {}
    for name, before in zip(players, WALLETS):
        part[name] = cut(paid - costs[name], count)
        withheld[name] = paid - costs[name] - part[name]
        want = before + part[name] + bonus
        got = {m: r["playerFunds"].get(name) for m, r in reports.items()}
        check(f"{row} {name}: {before} + ({paid} - {costs[name]}) / {count} + {rating * BONUS} / {count}",
              got == {"host": want, "client": want}, f"expected {want}, wallets {got}")
    for gc, name in ((host, players[0]), (client, players[1])):
        want = {"Player Costs": withheld[name], "Performance Bonus": bonus,
                "Balance": WALLETS[players.index(name)] + part[name] + bonus}
        shown = {k: windows[gc.name].get(k) for k in want}
        check(f"{row} report of {name}", shown == want, f"expected {want}, shown {shown}")
    world = fixture.geo(host)
    want = [(paid + bonus) * count, sum(costs.values()) + sum(withheld.values())]
    check(f"{row} world: income and expenditure", [world["incomeTail"], world["expenditureTail"]] == want,
          f"expected {want}, got {[world['incomeTail'], world['expenditureTail']]}")
    if count == 4:
        check(f"{row}: one of them has a loss in this month", min(part.values()) < 0, part)
    close_reports(host, client)


def main():
    root = tempfile.mkdtemp(prefix="oxc_month_money_")
    try:
        js = fixture.bring_up("sepmoney", PORTS, mods=(make_mod(root),))
        try:
            fixture.assert_fresh_named_world(js.host, js.client)
            for count in (2, 3, 4):
                month(js.host, js.client, count)
        finally:
            js.shutdown()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    if FAILS:
        print(f"{len(FAILS)} check(s) failed: {FAILS}")
        sys.exit(1)
    print("PASS separate_month_money_table")


if __name__ == "__main__":
    main()
