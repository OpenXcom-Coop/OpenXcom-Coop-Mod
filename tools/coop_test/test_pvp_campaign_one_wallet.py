"""PvP campaign with one X-COM player: one wallet that is never divided by the number of players.

A PvP campaign is stored as a Separate one, but its one X-COM player plays the money rules of the original game: the
whole opening balance, the whole country funding, the whole performance bonus, no "Player Costs" line. The alien player
has no wallet and is shown $1,000. Both machines hold the same funds the whole time.

Layouts, one campaign each (user dirs pvp_wallet_<layout>_host / _client):
  host_xcom    the host plays X-COM, the client the aliens (game mode 2, lobby key 53461)
  host_aliens  the host plays the aliens, the client X-COM (game mode 3, lobby key 53463)
Both machines load a mod made at run time in a temp dir: performanceBonusFactor 100 and a manufacture that needs no
research. pvp_fixture.start_pvp_campaign, the clock at its slowest step, set_seed 241 on both machines, every pending
Geoscape event of the host's world pushed 90 days out.

Rows and cells, in this order, one campaign:
  start       funds       both machines hold country funding - (base upkeep - pay of the staff)
              no_wallets  neither machine holds a wallet per player
  buy         charge      the X-COM player buys 3 rifles: both machines' funds fall by the whole price
  production  charge      the X-COM player makes 2 units: the first unit is paid with the order, the second when it
                          starts, both from the one wallet, and both machines agree
  research    one_list    the X-COM player's project ends: the topic is researched on both machines and no machine holds a
                          research list, a faction or a score of a single player
              windows     the X-COM machine shows the research window, the alien machine none
  warning     xcom        on the month's last day the X-COM machine shows the economy warning, and its four sums are
                          funds, whole income, whole upkeep and the whole missing amount
              alien       the alien machine shows no such window
  month       bonus_paid  control: the month's rating earned a performance bonus
              funds       both machines: funds before + country funding - upkeep + bonus, nothing divided
              series      the finance graphs of both machines: income = country funding + bonus, spending = upkeep
              report      Income, Maintenance and Performance Bonus lines are the whole sums and equal on both machines
              no_costs    neither report shows a "Player Costs" line
              balance     the X-COM report's balance is the funds, the alien report's is $1,000
              no_wallets  still no wallet per player
One PASS / FAIL line per cell, one EVIDENCE line per row. Every row runs after a failure; a cell whose step was not
reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_campaign_one_wallet.py [host_xcom] [host_aliens]   (default: both)
"""

import json
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from harness import GameClient, make_user_dir, cpu_load  # noqa: E402
import harness  # noqa: E402
import geo  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "expects one X-COM player against the aliens, a silent player is a second one with a base, money and research of its own"

LAYOUTS = {"host_xcom": ("client", "53461"), "host_aliens": ("host", "53463")}
BASE = "XcomBase"
MOD_NAME = "Coop_Pvp_One_Wallet_Test"
WIDGET, WIDGET_COST, WIDGET_TIME, WIDGET_QTY = "STR_COOP_WALLET_RIFLE", 1000, 5, 2
RIFLE, RIFLE_COST, RIFLES = "STR_RIFLE", 3000, 3
METADATA = """\
name: "Coop PvP one wallet test"
version: 1.0
description: "Test-only: a manufacture without research and a performance bonus."
author: coop harness

master: xcom1
"""
RULESET = f"""\
performanceBonusFactor: 100
manufacture:
  - name: {WIDGET}
    category: STR_WEAPON
    space: 1
    time: {WIDGET_TIME}
    cost: {WIDGET_COST}
    producedItems:
      {RIFLE}: 1
"""
SHOWN = 1000                 # the balance an alien player is shown
SEED, EVENT_PUSH_MIN = 241, 60 * 24 * 90
SCORE = 2000                 # research points before the month end: a good rating, so a bonus is paid
SHORT = 150000               # how much the warning row leaves the month short of
APPLY_S, HOURS_S, DAY_S, MONTH_S = 15, 60, 60, 120

RESULTS = []


def make_mod(root):
    mod = os.path.join(root, MOD_NAME)
    os.makedirs(os.path.join(mod, "Ruleset"))
    with open(os.path.join(mod, "metadata.yml"), "w", encoding="utf-8") as f:
        f.write(METADATA)
    with open(os.path.join(mod, "Ruleset", "one_wallet.rul"), "w", encoding="utf-8") as f:
        f.write(RULESET)
    return mod


def wait(pred, timeout, interval=0.2):
    end = time.time() + timeout
    while True:
        value = pred()
        if value or time.time() >= end:
            return value
        time.sleep(interval)


def top(gc):
    return session.states_stripped(gc)[-1]


def funds(gc):
    """The world's own funds, not what the machine's player is shown."""
    return gc.ok({"cmd": "geo_state"})["worldFunds"]


def base_of(gc):
    return next(b for b in gc.ok({"cmd": "geo_state"})["bases"] if b["name"] == BASE)


def money(text):
    """The dollar sums in a text, in order. Digit groups may be split by commas or spaces."""
    return [int(re.sub(r"[^\d-]", "", m)) for m in re.findall(r"-?\$-?\d[\d,\u00a0 ]*\d|-?\$\d", text)]


def texts(gc):
    """The visible texts of the window on top, without the button captions."""
    r = gc.ok({"cmd": "list_widgets"})
    return [str(w["text"]) for w in r.get("widgets") or [] if w.get("text") and w.get("visible") is True
            and not str(w.get("type", "")).endswith("::TextButton")]


def line(rows, head):
    return next((t for t in rows if t.startswith(head)), None)


class Layout:
    def __init__(self, name, mod):
        self.name = name
        self.alien_player, self.key = LAYOUTS[name]
        self.host = GameClient("host", None, make_user_dir(f"pvp_wallet_{name}_host", mods=[mod]))
        self.client = GameClient("client", None, make_user_dir(f"pvp_wallet_{name}_client", mods=[mod]))
        self.alien = self.host if self.alien_player == "host" else self.client
        self.xcom = self.client if self.alien_player == "host" else self.host

    def both(self):
        return (self.host, self.client)

    def cell(self, row, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {self.name}.{row}.{name}: {detail}", flush=True)
        RESULTS.append((f"{self.name}.{row}.{name}", bool(ok)))

    def equal(self, row, name, got, want, what):
        self.cell(row, name, got == want, f"{what}: {got}" + ("" if got == want else f", want {want}"))

    def evidence(self, row, **what):
        print(f"EVIDENCE {self.name}.{row}: {json.dumps(what, sort_keys=True, default=str)[:3000]}", flush=True)

    def by_machine(self, read):
        return {gc.name: read(gc) for gc in self.both()}

    def same_funds(self):
        """Both machines' funds, read until they are equal."""
        wait(lambda: funds(self.host) == funds(self.client), APPLY_S)
        return self.by_machine(funds)

    def stop_clock(self):
        geo.slow_clock(self.host, self.client)

    def run(self, until, seconds, speed, keep=()):
        """Runs both clocks until until() holds. Windows are closed through their buttons, except those in keep."""
        end = time.time() + seconds
        while time.time() < end:
            if until():
                self.stop_clock()
                return True
            for gc in self.both():
                geo.drain_popups(gc, interest=geo.popup(*keep) if keep else None)
                if geo.on_geoscape(gc):
                    gc.ok({"cmd": "geo_set_speed", "idx": speed})
            time.sleep(0.1)
        self.stop_clock()
        return bool(until())

    def to_globe(self):
        for gc in self.both():
            wait(lambda gc=gc: geo.drain_popups(gc) and geo.on_geoscape(gc), 20)

    def boot(self):
        for gc in self.both():
            gc.spawn()
            gc.connect()
        PF.start_pvp_campaign(self.host, self.client, self.key, alien_player=self.alien_player)
        self.stop_clock()
        for gc in self.both():
            gc.ok({"cmd": "set_seed", "seed": SEED})
        for ev in self.host.ok({"cmd": "geo_events"}).get("events", []):
            if not ev.get("over"):
                self.host.ok({"cmd": "set_event_countdown", "name": ev["name"], "minutes": EVENT_PUSH_MIN})

    # ---- rows ------------------------------------------------------------------------------------------------------

    def row_start(self):
        month = self.by_machine(lambda gc: gc.ok({"cmd": "month_report"}))
        base = self.by_machine(lambda gc: gc.ok({"cmd": "base_report", "base": BASE}))
        want = {n: month[n]["countryFunding"] - (base[n]["monthlyMaintenance"] - base[n]["personnelMaintenance"])
                for n in month}
        self.evidence("start", funding=month["host"]["countryFunding"], upkeep=base["host"]["monthlyMaintenance"],
                      staff=base["host"]["personnelMaintenance"])
        self.equal("start", "funds", self.same_funds(), want, "opening balance, undivided")
        self.no_wallets("start")

    def no_wallets(self, row):
        self.equal(row, "no_wallets", self.by_machine(lambda gc: gc.ok({"cmd": "month_report"})["playerFunds"]),
                   {"host": {}, "client": {}}, "wallets per player")

    def row_buy(self):
        before = funds(self.host)
        self.xcom.ok({"cmd": "buy", "item": RIFLE, "count": RIFLES, "base": BASE})
        wait(lambda: funds(self.host) != before, APPLY_S)
        want = before - RIFLES * RIFLE_COST
        self.equal("buy", "charge", self.same_funds(), {"host": want, "client": want}, f"funds after {RIFLES} rifles")

    def row_production(self):
        def project(gc):
            return next((p for p in base_of(gc)["productions"] if p["item"] == WIDGET), None)
        before, stock = funds(self.host), base_of(self.host)["items"].get(RIFLE, 0)
        self.xcom.ok({"cmd": "manufacture_start", "base": BASE, "item": WIDGET, "engineers": 5, "qty": WIDGET_QTY})
        assert wait(lambda: project(self.host), APPLY_S), "the production never reached the host's world"
        first = self.same_funds()
        assert self.run(lambda: project(self.host) is None, HOURS_S, 2), f"never finished: {project(self.host)}"
        wait(lambda: project(self.client) is None, APPLY_S)
        got = {"order": first, "end": self.same_funds(),
               "made": self.by_machine(lambda gc: base_of(gc)["items"].get(RIFLE, 0) - stock)}
        one, two = before - WIDGET_COST, before - WIDGET_QTY * WIDGET_COST
        self.equal("production", "charge", got, {"order": {"host": one, "client": one},
                                                 "end": {"host": two, "client": two},
                                                 "made": {"host": WIDGET_QTY, "client": WIDGET_QTY}},
                   "funds after the order and at the end, units made")

    def row_research(self):
        def researched(gc):
            return gc.ok({"cmd": "is_researched", "topic": topic})["researched"]
        topic = self.xcom.ok({"cmd": "available_research", "base": BASE})["topics"][0]
        self.xcom.ok({"cmd": "research_start", "topic": topic, "scientists": 1, "base": BASE})
        assert wait(lambda: any(p["name"] == topic for p in base_of(self.host)["research"]), APPLY_S), \
            f"{topic} never reached the host's world"
        self.host.ok({"cmd": "set_research_cost", "topic": topic, "cost": 1, "base": BASE})
        cursor = {gc.name: geo._log_cursor(gc) for gc in self.both()}
        assert self.run(lambda: researched(self.host), DAY_S, 3), f"{topic} never ended"
        wait(lambda: researched(self.client), APPLY_S)

        def windows(gc):
            return [t for op, t, _ in geo._read_coop_ui(gc, cursor[gc.name])[0]
                    if op == "push" and t in ("ResearchCompleteState", "NewPossibleResearchState")]
        self.run(lambda: windows(self.xcom), 5, 0)
        got = self.by_machine(lambda gc: [researched(gc), gc.ok({"cmd": "separate_profile_state"})["players"]])
        self.evidence("research", topic=topic, windows=self.by_machine(windows))
        self.equal("research", "one_list", got, {"host": [True, []], "client": [True, []]},
                   f"{topic} researched, players with an own record")
        self.cell("research", "windows", "ResearchCompleteState" in windows(self.xcom) and not windows(self.alien),
                  f"X-COM machine {windows(self.xcom)}, alien machine {windows(self.alien)}")
        self.to_globe()

    def row_warning(self):
        month = self.host.ok({"cmd": "month_report"})
        upkeep = self.host.ok({"cmd": "base_report", "base": BASE})["monthlyMaintenance"]
        short_of = upkeep - month["countryFunding"] - SHORT
        for gc in self.both():
            gc.ok({"cmd": "set_funds", "value": short_of})
        self.host.ok({"cmd": "set_geo_day", "day": 30, "hour": 23})
        cursor = {gc.name: geo._log_cursor(gc) for gc in self.both()}

        def warned(gc):
            return top(gc) == "CraftErrorState" and [t for t in texts(gc) if "maintenance" in t]
        shown = self.run(lambda: warned(self.xcom), DAY_S, 2, keep=("CraftErrorState",))
        assert shown, f"no economy warning (X-COM {session.states_stripped(self.xcom)}, " \
                      f"host at {self.host.ok({'cmd': 'geo_state'})['time']})"
        text = warned(self.xcom)[0]
        sums = money(text)
        time.sleep(1)       # a notice for the other machine would have arrived by now
        alien = [t for op, t, _ in geo._read_coop_ui(self.alien, cursor[self.alien.name])[0] if op == "push"]
        self.evidence("warning", text=text, sums=sums, alienPushed=alien)
        missing = abs(short_of + month["countryFunding"] - upkeep)
        self.equal("warning", "xcom", sums, [short_of, month["countryFunding"], upkeep, (missing // 100000 + 1) * 100000],
                   "funds, income, upkeep, missing")
        self.equal("warning", "alien", [t for t in alien if t == "CraftErrorState"], [], "warnings on the alien machine")
        self.to_globe()

    def row_month(self):
        for gc in self.both():
            gc.ok({"cmd": "set_funds", "value": 1000000})
        self.host.ok({"cmd": "add_research_score", "points": SCORE})
        self.host.ok({"cmd": "set_geo_day", "day": 31, "hour": 22})
        before = self.host.ok({"cmd": "month_report"})
        upkeep = self.host.ok({"cmd": "base_report", "base": BASE})["monthlyMaintenance"]
        income = before["countryFunding"]
        opened = self.run(lambda: all(top(gc) == "MonthlyReportState" for gc in self.both()), MONTH_S, 2,
                          keep=("MonthlyReportState",))
        assert opened, f"both reports not open ({self.by_machine(session.states_stripped)})"
        for gc in self.both():
            session.wait_widget_ready(gc, "OK", timeout=5)
        report = self.by_machine(texts)
        bonus_line = {n: line(t, "Performance Bonus") for n, t in report.items()}
        bonus = (money(bonus_line["host"] or "") or [0])[0]
        self.evidence("month", report=report, before=before["funds"], income=income, upkeep=upkeep, bonus=bonus)
        want = 1000000 + income - upkeep + bonus
        self.cell("month", "bonus_paid", bonus > 0, f"control: the bonus is {bonus}")
        self.equal("month", "funds", self.same_funds(), {"host": want, "client": want}, "funds after the month")
        tails = self.by_machine(lambda gc: {k: gc.ok({"cmd": "geo_state"})[k]
                                            for k in ("incomeTail", "expenditureTail", "maintenanceTail")})
        whole = {"incomeTail": income + bonus, "expenditureTail": upkeep, "maintenanceTail": upkeep}
        self.equal("month", "series", tails, {"host": whole, "client": whole}, "income and spending of the graphs")
        rows = {n: {"income": (line(t, "Income") or "").split(" (")[0], "upkeep": line(t, "Maintenance"),
                    "bonus": bonus_line[n]} for n, t in report.items()}
        sums = {n: [money(r["upkeep"] or ""), money(r["bonus"] or "")] for n, r in rows.items()}
        self.cell("month", "report", rows["host"] == rows["client"] and sums["host"] == [[upkeep], [bonus]]
                  and money(rows["host"]["income"]) == [self.host.ok({"cmd": "month_report"})["countryFunding"]],
                  f"host {rows['host']}, client {rows['client']}, upkeep {upkeep}, bonus {bonus}")
        self.equal("month", "no_costs", self.by_machine(lambda gc: line(report[gc.name], "Player Costs")),
                   {"host": None, "client": None}, "the Player Costs line")
        shown = {gc.name: money(line(report[gc.name], "Balance") or "") for gc in self.both()}
        self.equal("month", "balance", shown, {self.xcom.name: [want], self.alien.name: [SHOWN]}, "balance lines")
        self.no_wallets("month")
        self.to_globe()


ROWS = (("start", ("funds", "no_wallets")), ("buy", ("charge",)), ("production", ("charge",)),
        ("research", ("one_list", "windows")), ("warning", ("xcom", "alien")),
        ("month", ("bonus_paid", "funds", "series", "report", "no_costs", "balance", "no_wallets")))


def run_layout(name, mod):
    print(f"\n--- {name} ---", flush=True)
    lay = Layout(name, mod)
    try:
        boot_error = None
        try:
            lay.boot()
        except Exception as e:  # noqa: BLE001 - every cell of this layout is reported below
            boot_error = f"boot: {type(e).__name__}: {str(e)[:300]}"
        for row, cells in ROWS:
            error = boot_error
            if not error:
                try:
                    getattr(lay, "row_" + row)()
                except Exception as e:  # noqa: BLE001 - the next row still runs
                    error = f"{type(e).__name__}: {str(e)[:400]}"
                    lay.stop_clock()
                    lay.to_globe()
            for cell in cells:
                if f"{name}.{row}.{cell}" not in dict(RESULTS):
                    lay.cell(row, cell, False, f"blocked: {error or 'not reached'}")
    finally:
        harness.shutdown_clients(lay.host, lay.client)


def main():
    names = sys.argv[1:] or list(LAYOUTS)
    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="coop_pvp_wallet_")
    try:
        mod = make_mod(tmp)
        for name in names:
            run_layout(name, mod)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n==== one X-COM player, one wallet: {len(RESULTS) - len(failed)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {cpu_load()} ====")
    for n in failed:
        print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and not failed else 2)


if __name__ == "__main__":
    main()
