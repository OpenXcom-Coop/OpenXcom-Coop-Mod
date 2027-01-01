"""A month of a Separate campaign with four players: orders, a battle, the month's end, a save, and a resume that waits for
everybody.

  orders    every player buys, builds and starts a research project in the own base, all at the same moment. Every world holds
            every order, and each player pays for the own ones.
  battle    the last player's craft lands with a soldier of every other player aboard. Everybody is in the battle, and
            comes back to the globe after it.
  month     the month ends. Each wallet changes by (what the countries pay - the upkeep of the player's own bases) / 4, cut
            to a whole number, and each player's report shows the own balance.
  save      the host saves, and all games end.
  missing   the save is loaded in new games. Three of the four players are in the lobby and ready: RESUME is not possible,
            and the lobby names the one who is missing.
  resume    the last player joins. The campaign goes on for everybody with the world of the save.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_month_of_four.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import separate_campaign_fixture as fixture  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 4
RIFLE, STORES, TOPIC = "STR_RIFLE", "STR_GENERAL_STORES", "STR_MEDI_KIT"
SAVE = "month_of_four.sav"
MONTH_S = 180
OPTIONS = {"coopAutoReport": 2}
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def cut(amount, parts):
    """amount / parts without the fraction, towards zero as the game's whole numbers divide."""
    return amount // parts if amount >= 0 else -(-amount // parts)


def orders(p):
    before = sep.wallets(p.host)
    for n in range(p.players):          # no wait between them: the orders reach the host together
        gc, where = p.seat(n), p.bases[n]
        gc.ok({"cmd": "buy", "base": where, "item": RIFLE, "count": n + 1})
        gc.ok({"cmd": "fac_build", "base": where, "facility": STORES, "x": 0, "y": 3})
        gc.ok({"cmd": "research_start", "base": where, "topic": TOPIC, "scientists": n + 1})

    def held(gc):
        out = {}
        for n, where in enumerate(p.bases):
            b = sep.base(gc, where)
            out[n] = (sep.under_way(gc, where, RIFLE), sum(f["type"] == STORES and (f["x"], f["y"]) == (0, 3) for f in b["facilities"]),
                      [r["assigned"] for r in b["research"] if r["name"] == TOPIC])
        return out
    want = {n: (n + 1, 1, [n + 1]) for n in range(p.players)}
    try:
        p.wait_all("every order is in every world", lambda gc: held(gc) == want, timeout=sep.NET_S)
    except TimeoutError:
        pass
    got = {n: held(p.seat(n)) for n in range(p.players)}
    check("orders: every world holds every player's orders", all(h == want for h in got.values()), f"want {want}, got {got}")
    paid = {name: before[name] - now for name, now in sep.wallets(p.host).items()}
    rifle = paid[p.names[1]] - paid[p.names[0]]
    check("orders: each player pays for the own orders", rifle > 0 and all(
        paid[name] == paid[p.names[0]] + n * rifle for n, name in enumerate(p.names)), paid)
    p.assert_worlds_equal("after the orders")


def battle(p):
    owner = p.players - 1
    crew = sep.seat_guests(p, owner, {n: 1 for n in range(owner)})
    sep.fly_to_site(p, owner)
    sep.wait_landing_question(p, owner)
    sep.land(p, owner)
    want = {sid: seat for seat, ids in crew.items() for sid in ids}
    got = {n: sep.battle_seats(p.seat(n)) for n in range(p.players)}
    check("battle: every soldier is commanded by its owner's game", all(b == want for b in got.values()), f"want {want}, got {got}")
    p.assert_battles_equal("turn 1")
    p.leave_battle()
    sep.close_windows(p)
    p.assert_worlds_equal("after the battle")


def month(p):
    p.slow_clock()
    funding = p.host.ok({"cmd": "month_report"})["countryFunding"]
    before, passed = sep.wallets(p.host), sep.world(p.host)["monthsPassed"]
    upkeep = {}
    for where, name in sep.owners(p.host).items():
        upkeep[name] = upkeep.get(name, 0) + p.host.ok({"cmd": "base_report", "base": where})["monthlyMaintenance"]
    p.host.ok({"cmd": "set_geo_day", "day": 28, "hour": 0})
    end = time.monotonic() + MONTH_S

    def ended(gc):
        """This game's monthly report is open. The other windows of the last days are closed on the way."""
        geo.drain_popups(gc, interest=geo.popup("MonthlyReportState"))
        if geo.on_geoscape(gc):
            gc.cmd({"cmd": "geo_set_speed", "idx": 5})
        return sep.top(gc) == "MonthlyReportState"
    p.wait_all("everybody's monthly report", ended, timeout=end - time.monotonic(), interval=0.2)
    want = {name: before[name] + cut(funding - upkeep[name], p.players) for name in p.names}
    got = {n: sep.wallets(p.seat(n)) for n in range(p.players)}
    check("month: every wallet is as in the formula", all(w == want for w in got.values()), f"want {want}, got {got}")
    own = {n: p.seat(n).ok({"cmd": "month_report"})["funds"] for n in range(p.players)}
    check("month: each report shows the player's own balance", own == {n: want[name] for n, name in enumerate(p.names)}, own)
    p.slow_clock()
    sep.close_windows(p)
    check("month: one month for everybody", {sep.world(gc)["monthsPassed"] for gc in p.all} == {passed + 1}, passed)
    p.assert_worlds_equal("after the month")


def save(p):
    """The host's save file, as bytes, and the world in it."""
    p.host.ok({"cmd": "save_game", "file": SAVE})
    path = next(os.path.join(d, SAVE) for d, _, files in os.walk(p.dir(0)) if SAVE in files)
    with open(path, "rb") as f:
        return os.path.relpath(path, p.dir(0)), f.read(), fixture.canonical_world(p.host)


def missing_and_resume(p, saved):
    where, data, world = saved
    path = os.path.join(p.dir(0), where)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    h, last = p.host, p.players - 1
    p.kind = "separate"
    h.ok({"cmd": "load_save_menu", "file": SAVE})
    h.wait_for("the host window", lambda: session.has_state(h, "HostMenu"))
    p._host_lobby(True)
    for n in range(1, last):
        p.join(n)
    p.ready()       # everybody whose lobby has the button
    sep.quiet()
    lobby = h.ok({"cmd": "lobby_state"})
    check("missing: RESUME is not possible", lobby["startEligible"] is False, lobby)
    check("missing: the lobby names who is missing", p.names[last] in (lobby.get("detailsText") or "")
          and not any(n in lobby["detailsText"] for n in p.names[1:last]), lobby.get("detailsText"))
    p.join(last)
    p.ready()
    h.wait_for("RESUME is possible", lambda: h.cmd({"cmd": "lobby_state"}).get("startEligible") or None, timeout=30)
    h.ok({"cmd": "lobby_action"})
    p._come_in(p.clients)
    p.slow_clock()
    p.assert_worlds_equal("after the resume")
    now = fixture.canonical_world(h)
    differs = sorted(k for k in set(world) | set(now) if world.get(k) != now.get(k) and k != "time")
    check("resume: the world is the one of the save", not differs, {k: (world.get(k), now.get(k)) for k in differs})
    seats = {n: p.seat(n).ok({"cmd": "campaign_roster"})["localSeat"] for n in range(p.players)}
    check("resume: everybody has the same seat again", seats == {n: n for n in range(p.players)}, seats)
    p.seat(last).ok({"cmd": "buy", "base": p.bases[last], "item": RIFLE, "count": 9})
    p.wait_all("the last player's order after the resume", lambda gc: any(
        t["rule"] == RIFLE and t["qty"] == 9 for t in sep.base(gc, p.bases[last])["transfers"]), timeout=sep.NET_S)


def main():
    with party.Party("sep4month", players=GAMES, options=OPTIONS) as p:
        p.start_campaign("separate")
        p.slow_clock()
        orders(p)
        battle(p)
        month(p)
        p.assert_no_desync("the month")
        saved = save(p)
    with party.Party("sep4resume", players=GAMES, options=OPTIONS) as p:
        missing_and_resume(p, saved)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_month_of_four")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
