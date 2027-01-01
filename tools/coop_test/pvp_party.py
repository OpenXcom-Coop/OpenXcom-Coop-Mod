"""PvP campaigns with three and four players, on top of party.py: bring-up, reads, and the money rows every split of the
sides shares.

A player is named by seat. `aliens` is the tuple of the seats that play the aliens, every other seat plays X-COM. Each
X-COM player has a base, a wallet and a research list of its own, by the rules of a Separate campaign, and the shares are
counted over the X-COM players only. An alien player has none of them and is shown $1,000.

  start(p, aliens)      lobby, sides, START, one first base per X-COM player, BEGIN. Returns the X-COM seats, and p.aliens
                        names the alien seats from then on
  cell(), evidence()    one PASS / FAIL or EVIDENCE line. RESULTS keeps every cell of this run
  Rows(name, p, aliens) the rows of the tests test_pvp_party_two_xcom.py and test_pvp_party_four.py
"""

import json
import os
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import harness  # noqa: E402
import session  # noqa: E402
import test_lobby_details_line as details  # noqa: E402

XCOM, ALIEN = "XCOM", "Alien"                       # the team names of the lobby's rows
SITES = {0: (0.35, -0.85), 1: (harness.LAND_LON, harness.LAND_LAT), 2: (-1.7, -0.7), 3: (2.3, 0.45)}     # land, far apart
MOD_NAME = "Coop_Pvp_Party_Test"
METADATA = """\
name: "Coop PvP party test"
version: 1.0
description: "Test-only: a performance bonus."
author: coop harness

master: xcom1
"""
RULESET = "performanceBonusFactor: 100\n"
SHOWN = 1000                                        # the balance an alien player is shown
RIFLE, RIFLE_COST, RIFLES = "STR_RIFLE", 3000, 3
SKYRANGER = "STR_SKYRANGER"
PLACED_S, APPLY_S, DAY_S, MONTH_S, QUIET_S = 60, 20, 90, 180, 2
RESULTS = {}                                        # {"row.cell": passed}


def cell(row, name, bad, good):
    """One result. bad: the list of what is wrong, empty when the cell passed. good: what was seen then."""
    print(f"{'FAIL' if bad else 'PASS'} {row}.{name}: {'; '.join(bad) if bad else good}", flush=True)
    RESULTS[f"{row}.{name}"] = not bad


def evidence(row, **what):
    print(f"EVIDENCE {row}: {json.dumps(what, sort_keys=True, default=str)[:3000]}", flush=True)


def make_mod(root, rules=""):
    """The test mod, written into @a root, with the lines @a rules added to its rules. Returns its folder."""
    mod = os.path.join(root, MOD_NAME)
    os.makedirs(os.path.join(mod, "Ruleset"))
    for name, text in (("metadata.yml", METADATA), (os.path.join("Ruleset", "party.rul"), RULESET + rules)):
        with open(os.path.join(mod, name), "w", encoding="utf-8") as f:
            f.write(text)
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


def money(text):
    """The dollar sums in a text, in order. Digit groups may be split by commas or spaces."""
    return [int(re.sub(r"[^\d-]", "", m)) for m in re.findall(r"-?\$-?\d[\d,\u00a0 ]*\d|-?\$\d", text or "")]


def texts(gc):
    """The visible texts of the window on top, without the button captions."""
    return [str(w["text"]) for w in gc.ok({"cmd": "list_widgets"}).get("widgets") or []
            if w.get("text") and w.get("visible") is True and not str(w.get("type", "")).endswith("::TextButton")]


def line(rows, head):
    return next((t for t in rows if t.startswith(head)), None)


def wallets(gc):
    """{player: money} of every player who has a wallet in this machine's world."""
    return gc.ok({"cmd": "month_report"})["playerFunds"]


def shown_funds(gc):
    """The balance this machine shows its player."""
    return gc.ok({"cmd": "pvp_funds_shown"})["fundsShown"]


def bases(gc):
    return gc.ok({"cmd": "geo_state"})["bases"]


def base_report(gc, base):
    return gc.ok({"cmd": "base_report", "base": base})


def skyranger(gc, base):
    return next(c for c in base_report(gc, base)["crafts"] if c["type"] == SKYRANGER)


def share(whole, players, place):
    """The part of the player at @a place when @a whole is dealt out in turn: 14 for three players are 5, 5, 4."""
    return whole // players + (1 if place < whole % players else 0)


def close_windows(gc, keep=()):
    """Closes this player's windows through their buttons, the co-op boxes with an OK too, except those in keep."""
    if top(gc) == "CoopState" and gc.ok({"cmd": "coop_dialog_info"}).get("backVisible"):
        gc.cmd({"cmd": "coop_dialog_back"})
    geo.drain_popups(gc, interest=geo.popup(*keep) if keep else None)


def pick_sides(p, aliens):
    """The alien seats' rows on the Alien team, seen by every player in the lobby."""
    def teams(gc):
        lobby = gc.ok({"cmd": "lobby_state"})
        rows = list(zip(lobby.get("players") or [], lobby.get("playerTeams") or []))
        return {seat: next((t for n, t in rows if n.startswith(p.names[seat])), None) for seat in seats(p)}
    p.wait_all("everybody's row in every lobby", lambda gc: None not in teams(gc).values(), timeout=30)
    for seat in aliens:
        names = p.host.ok({"cmd": "lobby_state"})["players"]
        row = next(i for i, n in enumerate(names) if n.startswith(p.names[seat]))
        p.host.ok({"cmd": "lobby_set_team", "row": row, "team": ALIEN})
    want = {seat: ALIEN if seat in aliens else XCOM for seat in seats(p)}
    p.wait_all("the sides in every lobby", lambda gc: teams(gc) == want, timeout=30)


def seats(p):
    return [n for n in range(4) if p.has_seat(n)]


def place_base(p, seat):
    """This player's first base, through its own globe."""
    gc, (lon, lat) = p.seat(seat), SITES[seat]
    gc.wait_for(f"the base placement of {p.names[seat]}", lambda: session.has_state(gc, "BuildNewBaseState"),
                timeout=PLACED_S)
    gc.ok({"cmd": "place_first_base", "lon": lon, "lat": lat, "name": p.bases[seat]})


def start(p, aliens, before_last=None):
    """A new campaign up to the running globe. before_last() is called while the last X-COM player still has no base."""
    p.aliens = aliens = tuple(s for s in aliens if p.has_seat(s))
    xcom = [s for s in seats(p) if s not in aliens]
    p.lobby("separate")
    pick_sides(p, aliens)
    p.ready()
    p.press_start()
    for seat in xcom[:-1]:
        place_base(p, seat)
    if before_last:
        before_last(xcom[-1])
    place_base(p, xcom[-1])
    p.wait_all("a base of every X-COM player", lambda gc: gc is not p.host
               or {b["ownerPlayerName"] for b in bases(gc)} == {p.names[s] for s in xcom}, timeout=120)
    p.begin()
    p.slow_clock()
    return xcom


class Rows:
    """The rows of one campaign. One PASS / FAIL line per cell, a cell whose step was not reached FAILs "blocked"."""

    ROWS = (("start", ("waits", "bases", "wallets", "shown", "crews")),
            ("orders", ("own_wallet", "alien_refused")),
            ("lobby", ("own_money",)),
            ("research", ("own_list", "windows")),
            ("month", ("bonus_paid", "wallets", "report", "alien_report", "equal")))

    def __init__(self, name, p, aliens):
        self.name, self.p = name, p
        self.aliens = [s for s in aliens if p.has_seat(s)]
        self.xcom = [s for s in seats(p) if s not in self.aliens]

    # ---- output ----------------------------------------------------------------------------------------------------

    @property
    def results(self):
        """[(cell, passed)] of this campaign, in order."""
        return [(n, ok) for n, ok in RESULTS.items() if n.startswith(self.name + ".")]

    def cell(self, row, name, ok, detail):
        cell(f"{self.name}.{row}", name, [] if ok else [str(detail)], detail)

    def equal(self, row, name, got, want, what):
        self.cell(row, name, got == want, f"{what}: {got}" + ("" if got == want else f", want {want}"))

    def evidence(self, row, **what):
        evidence(f"{self.name}.{row}", **what)

    # ---- reads -----------------------------------------------------------------------------------------------------

    def by_seat(self, read, of=None):
        return {s: read(self.p.seat(s)) for s in (seats(self.p) if of is None else of)}

    def everywhere(self, value):
        return {s: value for s in seats(self.p)}

    def same_wallets(self):
        """Every machine's wallets, read until they are equal to the host's."""
        wait(lambda: len({json.dumps(wallets(gc), sort_keys=True) for gc in self.p.all}) == 1, APPLY_S)
        return self.by_seat(wallets)

    def run(self, until, seconds, speed, keep=()):
        """Runs every player's clock until until() holds. Windows are closed through their buttons, except keep."""
        end, done = time.time() + seconds, False
        while not done and time.time() < end:
            done = bool(until())
            for gc in self.p.all if not done else ():
                close_windows(gc, keep)
                if geo.on_geoscape(gc):
                    gc.ok({"cmd": "geo_set_speed", "idx": speed})
            time.sleep(0 if done else 0.1)
        self.p.slow_clock()
        return done or bool(until())

    # ---- rows ------------------------------------------------------------------------------------------------------

    def waits(self, last):
        """While the last X-COM player has no base yet, no other player's game has begun."""
        time.sleep(QUIET_S)
        early = {s: top(self.p.seat(s)) for s in seats(self.p) if s != last and top(self.p.seat(s)) == "GeoscapeState"}
        dialog = self.p.host.ok({"cmd": "coop_dialog_info"})
        self.evidence("start.waits", last=self.p.names[last], host=dialog, stacks=self.by_seat(session.states_stripped))
        self.cell("start", "waits", not early and not dialog.get("backVisible"),
                  f"on the globe before {self.p.names[last]} has a base: {early}, BEGIN shown {dialog.get('backVisible')}")

    def boot(self):
        start(self.p, self.aliens, before_last=self.waits)

    def row_start(self):
        p = self.p
        owners = self.by_seat(lambda gc: sorted([b["name"], b["ownerPlayerName"]] for b in bases(gc)))
        self.equal("start", "bases", owners, self.everywhere(sorted([p.bases[s], p.names[s]] for s in self.xcom)),
                   "bases and their owners")
        funding = p.host.ok({"cmd": "month_report"})["countryFunding"]
        want = {}
        for s in self.xcom:
            base = base_report(p.host, p.bases[s])
            want[p.names[s]] = (funding - (base["monthlyMaintenance"] - base["personnelMaintenance"])) // len(self.xcom)
        self.evidence("start", funding=funding, want=want)
        self.equal("start", "wallets", self.same_wallets(), self.everywhere(want), "opening balances")
        self.equal("start", "shown", self.by_seat(shown_funds),
                   {s: SHOWN if s in self.aliens else want[p.names[s]] for s in seats(p)}, "the balance each player sees")
        crews = self.by_seat(lambda gc: [skyranger(gc, p.bases[s])["soldiers"] for s in self.xcom])
        crew = [min(8, share(14, len(self.xcom), 0))] * len(self.xcom)      # a craft's places go to its own player first
        self.equal("start", "crews", crews, self.everywhere(crew), "soldiers aboard each player's first Skyranger")

    def row_orders(self):
        p = self.p
        want = dict(wallets(p.host))
        for s in reversed(self.xcom):       # the last player acts first
            p.seat(s).ok({"cmd": "buy", "item": RIFLE, "count": RIFLES, "base": p.bases[s]})
            want[p.names[s]] -= RIFLES * RIFLE_COST
            wait(lambda: wallets(p.host) == want, APPLY_S)
            if wallets(p.host) != want:
                break
        self.equal("orders", "own_wallet", self.same_wallets(), self.everywhere(want), "wallets after every purchase")
        answers = {}
        for s in self.aliens:
            before = p.seat(s).ok({"cmd": "shared_stats"})
            for index in range(len(self.xcom)):
                p.seat(s).ok({"cmd": "shared_cmd", "jcmd": "buy", "baseId": index,
                              "payload": {"items": [{"id": RIFLE, "qty": 1}]}})
            wait(lambda: p.seat(s).ok({"cmd": "shared_stats"})["failCount"] >= before["failCount"] + len(self.xcom), APPLY_S)
            after = p.seat(s).ok({"cmd": "shared_stats"})
            answers[s] = [after["failCount"] - before["failCount"], after["lastFail"]]
        time.sleep(QUIET_S)
        got = self.same_wallets()
        self.evidence("orders", alienAnswers=answers, wallets=got)
        self.cell("orders", "alien_refused", got == self.everywhere(want)
                  and all(a[0] == len(self.xcom) for a in answers.values()),
                  f"refusals per alien player {answers}, wallets {got}")
        self.to_globe()

    def row_lobby(self):
        p, last = self.p, self.xcom[-1]
        want = dict(wallets(p.host))
        want[p.names[last]] -= RIFLE_COST       # so that no two X-COM players have the same money
        p.seat(last).ok({"cmd": "buy", "item": RIFLE, "count": 1, "base": p.bases[last]})
        wait(lambda: wallets(p.host) == want, APPLY_S)
        for gc in p.all:
            details.coop_lobby(gc)

        def read(gc):
            lines = details.shown(gc)
            return {n: next((v[0] if isinstance(v, tuple) else v for k, v in lines.items() if k.startswith(n)), None)
                    for n in want}
        right = {s: want for s in self.xcom}
        wait(lambda: self.by_seat(read, self.xcom) == right, APPLY_S)
        self.equal("lobby", "own_money", self.by_seat(read, self.xcom), right, "the money in the lobby's lines")
        for gc in p.all:
            gc.ok({"cmd": "dismiss_popup"})
        self.to_globe()

    def row_research(self):
        p, owner = self.p, self.xcom[-1]
        gc, base, name = p.seat(owner), p.bases[owner], p.names[owner]
        topic = gc.ok({"cmd": "available_research", "base": base})["topics"][0]

        def lists(machine):
            """Who has the topic, by the private lists of this machine's world."""
            return {e["name"]: topic in (e.get("completedResearch") or [])
                    for e in machine.ok({"cmd": "separate_profile_state"})["players"]}
        gc.ok({"cmd": "research_start", "topic": topic, "scientists": 1, "base": base})

        def project():
            return any(r["name"] == topic for b in bases(p.host) if b["name"] == base for r in b["research"])
        assert wait(project, APPLY_S), f"{topic} never reached the host's world"
        p.host.ok({"cmd": "set_research_cost", "topic": topic, "cost": 1, "base": base})
        cursors = self.by_seat(geo._log_cursor)
        assert self.run(lambda: lists(p.host).get(name), DAY_S, 3), f"{topic} never ended"
        want = {p.names[s]: s == owner for s in self.xcom}
        wait(lambda: all(lists(m) == want for m in p.all), APPLY_S)
        self.equal("research", "own_list", self.by_seat(lists), self.everywhere(want), f"who has {topic}")

        def told(seat):
            return "ResearchCompleteState" in [t for op, t, _ in geo._read_coop_ui(p.seat(seat), cursors[seat])[0]
                                               if op == "push"]
        self.run(lambda: told(owner), 5, 0)
        time.sleep(QUIET_S)
        self.equal("research", "windows", {s: told(s) for s in seats(p)}, {s: s == owner for s in seats(p)},
                   "who saw the research window")
        self.to_globe()

    def to_globe(self):
        """Every player closes its windows, until all of them are on the globe."""
        self.p.wait_all("the globe", lambda gc: close_windows(gc) or geo.on_geoscape(gc), timeout=60)
        self.p.wait_globe()

    def near_month_end(self):
        """The clock stands in the last hours of the month."""
        # a client counts a delivery's hours from the clock, so nothing may be on its way when the clock jumps below
        assert self.run(lambda: not any(b["transfers"] for gc in self.p.all for b in bases(gc)), DAY_S, 3), "a delivery is late"
        self.p.host.ok({"cmd": "set_geo_day", "day": 31, "hour": 22})

    def row_month(self, row="month"):
        p, n = self.p, len(self.xcom)
        self.near_month_end()
        p.host.ok({"cmd": "add_research_score", "points": 2000 * n})
        before = self.same_wallets()[0]
        funding = p.host.ok({"cmd": "month_report"})["countryFunding"]
        upkeep = {s: base_report(p.host, p.bases[s])["ownerPlayerMaintenance"] for s in self.xcom}
        assert self.run(lambda: all(top(gc) == "MonthlyReportState" for gc in p.all), MONTH_S, 2,
                        keep=("MonthlyReportState",)), f"not every report is open ({self.by_seat(session.states_stripped)})"
        for gc in p.all:
            session.wait_widget_ready(gc, "OK", timeout=5)
        report = self.by_seat(texts)
        bonus = {s: (money(line(report[s], "Performance Bonus")) or [0])[0] for s in self.xcom}
        self.evidence(row, before=before, funding=funding, upkeep=upkeep, report=report)
        self.cell(row, "bonus_paid", all(bonus.values()) and len(set(bonus.values())) == 1,
                  f"control: every X-COM player's bonus is {bonus}")
        net = {s: funding - upkeep[s] for s in self.xcom}
        want = {p.names[s]: before[p.names[s]] + net[s] // n + bonus[s] for s in self.xcom}
        self.equal(row, "wallets", self.same_wallets(), self.everywhere(want), "wallets after the month")
        rows = {s: [money(line(report[s], head)) for head in ("Maintenance", "Player Costs", "Balance")] for s in self.xcom}
        self.equal(row, "report", rows, {s: [[upkeep[s]], [net[s] - net[s] // n], [want[p.names[s]]]]
                                         for s in self.xcom}, "own upkeep, player costs, balance")
        seen = {s: [line(report[s], "Player Costs"), money(line(report[s], "Balance"))] for s in self.aliens}
        self.equal(row, "alien_report", seen, {s: [None, [SHOWN]] for s in self.aliens}, "player costs, balance")
        self.to_globe()
        try:
            p.assert_worlds_equal(f"{self.name} after the month")
            self.cell(row, "equal", True, "every world equal to the host's")
        except AssertionError as e:
            self.cell(row, "equal", False, str(e)[:600])

    # ---- driver ----------------------------------------------------------------------------------------------------

    def play(self):
        """Every row, also after a failure. Returns True when every cell passed."""
        error = None
        try:
            self.boot()
        except Exception as e:  # noqa: BLE001 - the cells below say "blocked"
            error = f"start: {type(e).__name__}: {str(e)[:400]}"
        for row, cells in self.ROWS:
            why = error
            if not error:
                try:
                    getattr(self, f"row_{row}")()
                except Exception as e:  # noqa: BLE001
                    why = f"{type(e).__name__}: {str(e)[:400]}"
                    print(f"CAPTURE {self.name}.{row}: {why}; {self.p.describe()}"[:3000], flush=True)
                    try:
                        self.to_globe()
                    except Exception:  # noqa: BLE001 - no later row can begin
                        error = f"after {row}: {why}"
            done = {n for n, _ in self.results}
            if why and why != error and all(f"{self.name}.{row}.{name}" in done for name in cells):
                self.cell(row, "end", False, why)        # every cell was read, and then the row did not get back to the globe
            for name in cells:
                if f"{self.name}.{row}.{name}" not in done:
                    self.cell(row, name, False, f"blocked: {why or 'not reached'}")
        return all(ok for _, ok in self.results)


def run_layouts(tag, players, layouts, wanted, rows_of=Rows, **party_args):
    """One campaign per layout {name: alien seats}, played by rows_of. Exits 0 when every cell passed, else 1."""
    import party
    t0, results = time.time(), []
    with tempfile.TemporaryDirectory(prefix="oxc_pvp_party_") as root:
        for name in wanted or layouts:
            with party.Party(f"{tag}_{name}", players=players, mods=[make_mod(os.path.join(root, name))],
                             **party_args) as p:
                rows = rows_of(name, p, layouts[name])
                rows.play()
                results += rows.results
    failed = [n for n, ok in results if not ok]
    print(f"\n==== {tag}: {len(results) - len(failed)}/{len(results)} cells PASS, wall {time.time() - t0:.1f} s ====")
    for n in failed:
        print(f"  FAIL {n}")
    sys.exit(1 if failed else 0)
