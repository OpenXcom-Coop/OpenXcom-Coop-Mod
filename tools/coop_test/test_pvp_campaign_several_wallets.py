"""PvP campaign with two X-COM players: each has a wallet and a research list of its own, the alien player has none.

As soon as at least two players play X-COM, they play by the money rules of a Separate campaign, and every share is
counted over the X-COM players only. With one X-COM player the campaign keeps one wallet that nobody shares.

Two games. The third player is only a name in both machines' player list (campaign_roster): it has a base, a wallet and
a research list, and nobody plays it. pvp_fixture's start, a mod made at run time with performanceBonusFactor 100.

Layouts, one campaign each (user dirs pvp_wallets_<layout>_host / _client):
  two_xcom  the host plays the aliens, the client and the third player X-COM (game mode 3, lobby key 53465)
  one_xcom  the host plays X-COM, the client and the third player the aliens (game mode 2, lobby key 53467). Row start only

Rows and cells of two_xcom, in this order:
  start     wait_named    the client has placed its first base: the alien host's window names the third player, whose
                          base is missing, and has no BEGIN
            wait_begin    BEGIN comes with the last X-COM player's base. Nobody waits for the alien player's
            wallets       both machines: the two X-COM players have a wallet, the alien player has none
            opening       each wallet is (country funding - (upkeep of the player's base - pay of the staff)) / 2
            shown         the alien player is shown $1,000, the client its own wallet
  research  own_list      a finished project is on its owner's list only, on both machines
            windows       the client's machine shows the research window, the alien machine none
  warning   client        the client is short of money, the third player is not: the client's machine shows the warning,
                          with its own funds, the whole income, its own upkeep and its own missing amount
            alien         the alien machine shows no such window
  month     bonus_paid    control: the month's rating earned a performance bonus
            wallets       both machines, both wallets: before + (country funding - own upkeep) / 2 + bonus / 2
            series        the finance graphs of both machines: income = 2 x country funding + the shared bonus, spending =
                          the upkeep of all bases + both players' costs
            client        the client's report: own upkeep, its Player Costs, half the bonus, its wallet
            alien         the alien report shows X-COM as a whole: the whole income, the upkeep of all bases, the whole
                          bonus, no Player Costs line, a balance of $1,000
  save      file          the host's save loads with the same two wallets
Row start of one_xcom: `wallets` (nobody has one) and `opening` (undivided).

One PASS / FAIL line per cell, one EVIDENCE line per row. Every row runs after a failure; a cell whose step was not
reached FAILs "blocked: <why>". No skip path. Exit 0 only when every cell passes, else 2.

Run:  py -3 tools/coop_test/test_pvp_campaign_several_wallets.py [two_xcom] [one_xcom]   (default: both)
"""

import json
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import harness  # noqa: E402
import pvp_fixture as PF  # noqa: E402
import pvp_party as PP  # noqa: E402
import session  # noqa: E402

SILENT_SKIP = "writes a third and a fourth player into the game itself"

LAYOUTS = {"two_xcom": ("host", "53465", 3), "one_xcom": ("client", "53467", 2)}     # alien player, lobby key, game mode
PLAYERS = ["HostPlayer", "ClientPlayer", "Player3"]
THIRD, CLIENT = PLAYERS[2], PLAYERS[1]
BASE, THIRD_BASE = "XcomBase", "Base3"
FACILITIES = ["STR_ACCESS_LIFT", "STR_LABORATORY", "STR_WORKSHOP"]
SHOWN = PP.SHOWN
WAIT_WINDOW = 60             # the window of a host who waits for the first bases
SEED, EVENT_PUSH_MIN = 241, 60 * 24 * 90
SCORE = 2000                 # research points before the month end: a good rating, so a bonus is paid
SHORT = 150000               # how much of the client's own share the warning row leaves its month short of
ODD = 7                      # keeps the wallets from being round sums
APPLY_S, DAY_S, MONTH_S = 15, 60, 120

RESULTS = []


def half(amount):
    """amount / 2 without the fraction, towards zero as the game's whole numbers divide."""
    return amount // 2 if amount >= 0 else -(-amount // 2)


class Layout:
    def __init__(self, name, mod):
        self.name = name
        self.alien_player, self.key, self.mode = LAYOUTS[name]
        self.host, self.client = (harness.GameClient(who, None, harness.make_user_dir(f"pvp_wallets_{name}_{who}", mods=[mod]))
                                  for who in ("host", "client"))

    def both(self):
        return self.host, self.client

    def cell(self, row, name, ok, detail):
        print(f"{'PASS' if ok else 'FAIL'} {self.name}.{row}.{name}: {detail}", flush=True)
        RESULTS.append((f"{self.name}.{row}.{name}", bool(ok)))

    def equal(self, row, name, got, want, what):
        self.cell(row, name, got == want, f"{what}: {got}" + ("" if got == want else f", want {want}"))

    def evidence(self, row, **what):
        print(f"EVIDENCE {self.name}.{row}: {json.dumps(what, sort_keys=True, default=str)[:3000]}", flush=True)

    def by_machine(self, read):
        return {gc.name: read(gc) for gc in self.both()}

    def same_wallets(self):
        """Both machines' wallets, read until they are equal."""
        PP.wait(lambda: PP.wallets(self.host) == PP.wallets(self.client), APPLY_S)
        return self.by_machine(PP.wallets)

    def run(self, until, seconds, speed, keep=()):
        """Runs both clocks until until() holds. Windows are closed through their buttons, except those in keep."""
        end = time.time() + seconds
        while time.time() < end and not until():
            for gc in self.both():
                PP.close_windows(gc, keep)
                if geo.on_geoscape(gc):
                    gc.ok({"cmd": "geo_set_speed", "idx": speed})
            time.sleep(0.1)
        geo.slow_clock(*self.both())
        return bool(until())

    def to_globe(self):
        for gc in self.both():
            PP.wait(lambda gc=gc: PP.close_windows(gc) or geo.on_geoscape(gc), 20)

    def boot(self):
        for gc in self.both():
            gc.spawn()
            gc.connect()
        steps = PF.start_pvp_campaign_steps(self.host, self.client, self.key, alien_player=self.alien_player)
        while True:
            try:
                step = next(steps)
                if step == "started":     # the campaign has its player list, no base and no month yet
                    self.host.ok({"cmd": "campaign_roster", "names": PLAYERS})
                elif step == "named" and self.name == "two_xcom":
                    self.first_bases()
            except StopIteration as done:
                assert done.value == self.mode, f"game mode {done.value}, want {self.mode}"
                break
        geo.slow_clock(*self.both())
        for gc in self.both():
            assert gc.ok({"cmd": "campaign_roster"})["names"] == PLAYERS, f"the player list of {gc.name}"
            gc.ok({"cmd": "set_seed", "seed": SEED})
        for ev in self.host.ok({"cmd": "geo_events"}).get("events", []):
            if not ev.get("over"):
                self.host.ok({"cmd": "set_event_countdown", "name": ev["name"], "minutes": EVENT_PUSH_MIN})

    def first_bases(self):
        """The client has placed its base, the third player's is put into the host's world here."""
        def window():
            w = self.host.ok({"cmd": "coop_dialog_info"})
            return [w.get("code"), " ".join((w.get("title") or "").split()), w.get("backVisible")]
        PP.wait(lambda: any(b["ownerPlayerName"] == CLIENT for b in self.host.ok({"cmd": "geo_state"}).get("bases", [])), 60)
        want = [WAIT_WINDOW, f"Waiting for {THIRD} to place a base...", False]
        PP.wait(lambda: window() == want, 5)
        self.equal("start", "wait_named", window(), want, "window, text, BEGIN")
        self.host.ok({"cmd": "add_base", "name": THIRD_BASE, "lon": PP.SITES[2][0], "lat": PP.SITES[2][1],
                      "coopbaseid": 424243, "ownerPlayerName": THIRD,
                      "facilities": [{"type": t, "x": i, "y": 0} for i, t in enumerate(FACILITIES)]})
        PP.wait(lambda: window()[2], 20)
        self.equal("start", "wait_begin", [window()[0], window()[2]], [WAIT_WINDOW, True], "window, BEGIN")

    def base(self, name, gc=None):
        return PP.base_report(gc or self.host, name)

    # ---- rows ------------------------------------------------------------------------------------------------------

    def row_start(self):
        base = self.base(BASE)
        funding = self.host.ok({"cmd": "month_report"})["countryFunding"]
        opening = funding - (base["monthlyMaintenance"] - base["personnelMaintenance"])
        self.evidence("start", funding=funding, upkeep=base["monthlyMaintenance"], staff=base["personnelMaintenance"])
        got = self.same_wallets()
        if self.name == "one_xcom":
            self.equal("start", "wallets", got, {"host": {}, "client": {}}, "wallets per player")
            self.equal("start", "opening", self.by_machine(lambda gc: gc.ok({"cmd": "geo_state"})["worldFunds"]),
                       {"host": opening, "client": opening}, "opening balance, undivided")
            return
        self.equal("start", "wallets", {m: sorted(w) for m, w in got.items()},
                   {m: sorted([CLIENT, THIRD]) for m in got}, "players with a wallet")
        third = self.base(THIRD_BASE)
        want = {CLIENT: half(opening), THIRD: half(funding - (third["monthlyMaintenance"] - third["personnelMaintenance"]))}
        self.equal("start", "opening", got, {m: want for m in got}, "opening balances")
        self.equal("start", "shown", self.by_machine(PP.shown_funds), {"host": SHOWN, "client": half(opening)},
                   "the balance each player sees")

    def row_research(self):
        topic = self.client.ok({"cmd": "available_research", "base": BASE})["topics"][0]

        def lists(gc):
            return {e["name"]: topic in (e.get("completedResearch") or [])
                    for e in gc.ok({"cmd": "separate_profile_state"})["players"]}
        self.client.ok({"cmd": "research_start", "topic": topic, "scientists": 1, "base": BASE})
        assert PP.wait(lambda: any(r["name"] == topic for b in PP.bases(self.host) for r in b["research"]), APPLY_S), \
            f"{topic} never reached the host's world"
        self.host.ok({"cmd": "set_research_cost", "topic": topic, "cost": 1, "base": BASE})
        cursor = self.by_machine(geo._log_cursor)

        def told(gc):
            return "ResearchCompleteState" in [t for op, t, _ in geo._read_coop_ui(gc, cursor[gc.name])[0] if op == "push"]
        assert self.run(lambda: told(self.client), DAY_S, 3), f"the client never read of the end of {topic}: {lists(self.host)}"
        want = {CLIENT: True, THIRD: False}
        PP.wait(lambda: lists(self.client) == want, APPLY_S)
        self.evidence("research", topic=topic)
        self.equal("research", "own_list", self.by_machine(lists), {"host": want, "client": want}, f"who has {topic}")
        time.sleep(PP.QUIET_S)
        self.equal("research", "windows", self.by_machine(told), {"host": False, "client": True}, "who saw the window")
        self.to_globe()

    def give(self, **sums):
        for gc in self.both():
            for player, value in sums.items():
                gc.ok({"cmd": "set_funds", "player": player, "value": value})

    def row_warning(self):
        funding = self.host.ok({"cmd": "month_report"})["countryFunding"]
        upkeep = self.base(BASE)["monthlyMaintenance"]
        short_of = -half(funding - upkeep) - SHORT
        self.give(**{CLIENT: short_of, THIRD: 3000000})
        self.host.ok({"cmd": "set_geo_day", "day": 30, "hour": 23})
        cursor = geo._log_cursor(self.host)

        def warned():
            return PP.top(self.client) == "CraftErrorState" and [t for t in PP.texts(self.client) if "maintenance" in t]
        assert self.run(warned, DAY_S, 2, keep=("CraftErrorState",)), \
            f"no economy warning (client {session.states_stripped(self.client)})"
        text = warned()[0]
        time.sleep(PP.QUIET_S)       # a notice for the other machine would have arrived by now
        alien = [t for op, t, _ in geo._read_coop_ui(self.host, cursor)[0] if op == "push"]
        self.evidence("warning", text=text, alienPushed=alien)
        self.equal("warning", "client", PP.money(text), [short_of, funding, upkeep, (SHORT // 100000 + 1) * 100000],
                   "funds, income, upkeep, missing")
        self.equal("warning", "alien", [t for t in alien if t == "CraftErrorState"], [], "warnings on the alien machine")
        self.to_globe()

    def row_month(self):
        before = {CLIENT: 1000000 + ODD, THIRD: 2000000 + ODD}
        self.give(**before)
        self.host.ok({"cmd": "add_research_score", "points": SCORE})
        self.host.ok({"cmd": "set_geo_day", "day": 31, "hour": 22})
        funding = self.host.ok({"cmd": "month_report"})["countryFunding"]
        upkeep = {CLIENT: self.base(BASE)["monthlyMaintenance"], THIRD: self.base(THIRD_BASE)["monthlyMaintenance"]}
        assert self.run(lambda: all(PP.top(gc) == "MonthlyReportState" for gc in self.both()), MONTH_S, 2,
                        keep=("MonthlyReportState",)), f"not both reports are open ({self.by_machine(session.states_stripped)})"
        for gc in self.both():
            session.wait_widget_ready(gc, "OK", timeout=5)
        report = self.by_machine(PP.texts)

        def sums(machine, head):
            text = PP.line(report[machine], head)
            return None if text is None else PP.money(text.split(" (")[0])
        rating = int((PP.line(report["host"], "Monthly Rating") or "> 0").split(">")[1].split()[0].strip("\x01\x02"))
        bonus = max(0, rating) * 100
        self.evidence("month", before=before, funding=funding, upkeep=upkeep, rating=rating, report=report)
        self.cell("month", "bonus_paid", bonus > 0, f"control: the whole bonus is {bonus}")
        part = {p: half(funding - upkeep[p]) for p in before}
        costs = {p: funding - upkeep[p] - part[p] for p in before}
        want = {p: before[p] + part[p] + bonus // 2 for p in before}
        self.equal("month", "wallets", self.same_wallets(), {"host": want, "client": want}, "wallets after the month")
        tails = self.by_machine(lambda gc: {k: gc.ok({"cmd": "geo_state"})[k] for k in ("incomeTail", "expenditureTail")})
        whole = {"incomeTail": 2 * funding + 2 * (bonus // 2), "expenditureTail": sum(upkeep.values()) + sum(costs.values())}
        self.equal("month", "series", tails, {"host": whole, "client": whole}, "income and spending of the graphs")
        heads = ("Maintenance", "Player Costs", "Performance Bonus", "Balance")
        self.equal("month", "client", [sums("client", h) for h in heads],
                   [[upkeep[CLIENT]], [costs[CLIENT]], [bonus // 2], [want[CLIENT]]], "upkeep, player costs, bonus, balance")
        self.equal("month", "alien", [sums("host", h) for h in ("Income",) + heads],
                   [sums("client", "Income"), [sum(upkeep.values())], None, [bonus], [SHOWN]],
                   "income, upkeep, player costs, bonus, balance")
        self.to_globe()

    def row_save(self):
        loaded = self.host.ok({"cmd": "reload_save_roundtrip"})
        got = [loaded["ownEconomies"], loaded["playerFunds"]]
        want = PP.wallets(self.client)
        self.cell("save", "file", got == [True, want] and sorted(want) == sorted([CLIENT, THIRD]),
                  f"own wallets, wallets in the loaded save: {got}, want {[True, want]}")


ROWS = {"two_xcom": (("start", ("wait_named", "wait_begin", "wallets", "opening", "shown")),
                     ("research", ("own_list", "windows")), ("warning", ("client", "alien")),
                     ("month", ("bonus_paid", "wallets", "series", "client", "alien")), ("save", ("file",))),
        "one_xcom": (("start", ("wallets", "opening")),)}


def run_layout(name, mod):
    print(f"\n--- {name} ---", flush=True)
    lay = Layout(name, mod)
    try:
        boot_error = None
        try:
            lay.boot()
        except Exception as e:  # noqa: BLE001 - every cell of this layout is reported below
            boot_error = f"boot: {type(e).__name__}: {str(e)[:300]}"
        for row, cells in ROWS[name]:
            error = boot_error
            if not error:
                try:
                    getattr(lay, "row_" + row)()
                except Exception as e:  # noqa: BLE001 - the next row still runs
                    error = f"{type(e).__name__}: {str(e)[:400]}"
                    geo.slow_clock(*lay.both())
                    lay.to_globe()
            for cell in cells:
                if f"{name}.{row}.{cell}" not in dict(RESULTS):
                    lay.cell(row, cell, False, f"blocked: {error or 'not reached'}")
    finally:
        harness.shutdown_clients(lay.host, lay.client)


def main():
    names = sys.argv[1:] or list(LAYOUTS)
    t0 = time.time()
    tmp = tempfile.mkdtemp(prefix="coop_pvp_wallets_")
    try:
        mod = PP.make_mod(tmp)
        for name in names:
            run_layout(name, mod)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    failed = [n for n, ok in RESULTS if not ok]
    print(f"\n==== two X-COM players, a wallet each: {len(RESULTS) - len(failed)}/{len(RESULTS)} cells PASS, "
          f"wall {time.time() - t0:.1f} s, cpu {harness.cpu_load()} ====")
    for n in failed:
        print(f"  FAIL {n}")
    sys.exit(0 if RESULTS and not failed else 2)


if __name__ == "__main__":
    main()
