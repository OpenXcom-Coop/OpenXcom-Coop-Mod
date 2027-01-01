"""The start of a Separate campaign with four players: four first bases, one world.

  waits        three players have placed their first base, the last one has not. The host's window has no BEGIN and says
               who is missing, and only who is missing.
  at once      in a second campaign all clients place their first base in the same moment. Each base is in the host's
               world once and belongs to the player who placed it.
  begin        after BEGIN every game holds the same world: a base, a full crew and a wallet for each player.
  money        each player starts with (the campaign's starting money - the upkeep of the own base without its people) /
               the number of players.
  roster       the campaign lists every player, in the order in which they joined.

Exit 0 = every check passed. Any other rc is a failure.

Run:  python tools/coop_test/test_separate_start_of_four.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import separate_party as sep  # noqa: E402
import session  # noqa: E402

GAMES = 4
UPLOAD_S = 120      # every client's first base is in the host's world
FAILS = []


def check(name, ok, detail=""):
    print(f"{'PASS' if ok else 'FAIL'} {name}{'' if ok else ': ' + str(detail)}", flush=True)
    if not ok:
        FAILS.append(name)


def window(gc):
    return gc.cmd({"cmd": "coop_dialog_info"})


def to_first_bases(p):
    p.lobby("separate")
    p.ready()
    p.press_start()


def waits(p):
    """All but the last player place their base."""
    last = p.players - 1
    to_first_bases(p)
    for n in range(last):
        p._place(n)
    p.host.wait_for("the bases of the others are in the host's world", lambda: set(p.bases[:last]) <= set(sep.owners(p.host))
                    or None, timeout=UPLOAD_S, interval=0.2)
    sep.quiet()
    w = window(p.host)
    check("waits: the host has no BEGIN while a base is missing", w.get("code") == party.WAIT_START
          and w.get("backVisible") is False, w)
    if p.players > 2:       # with two players it can only be the other one
        named = [name for name in p.names if name in (w.get("title") or "")]
        check("waits: the window names who is missing", named == [p.names[last]], f"{w.get('title')!r}")
        titles = {n: window(p.seat(n)).get("title") or "" for n in range(1, last)}
        check("waits: the windows of the others name the same player", all(
            [name for name in p.names if name in t] == [p.names[last]] for t in titles.values()), titles)
    p._place(last)
    p.host.wait_for("BEGIN", lambda: window(p.host).get("backVisible") or None, timeout=UPLOAD_S, interval=0.2)
    check("waits: BEGIN comes with the last base", window(p.host).get("backText") == "BEGIN", window(p.host))


def at_once(p):
    to_first_bases(p)
    p._place(0)
    for n in range(1, p.players):
        p.seat(n).wait_for("the first base of seat %d" % n, lambda n=n: session.has_state(p.seat(n), "BuildNewBaseState"),
                           timeout=UPLOAD_S)
    for n in range(1, p.players):       # no wait between them: the uploads run side by side
        lon, lat = party.PLACES[n]
        p.seat(n).ok({"cmd": "place_first_base", "lon": lon, "lat": lat, "name": p.bases[n]})
    p.host.wait_for("BEGIN", lambda: window(p.host).get("backVisible") or None, timeout=UPLOAD_S, interval=0.2)
    got = [(b["name"], b["ownerPlayerName"]) for b in sep.world(p.host)["bases"]]
    check("at once: every base is there once, with its owner", sorted(got) == sorted(zip(p.bases, p.names)), got)
    p.begin()


def begun(p):
    want = dict(zip(p.bases, p.names))
    got = {n: sep.owners(p.seat(n)) for n in range(p.players)}
    check("begin: every world holds every base with its owner", all(o == want for o in got.values()), got)
    crews = {n: {b: sorted({s["owner"] for s in sep.soldiers(p.seat(n), b)}) for b in p.bases} for n in range(p.players)}
    check("begin: the soldiers of a base are its owner's", all(
        c == {b: [seat] for seat, b in enumerate(p.bases)} for c in crews.values()), crews)
    ids = [s["id"] for b in p.bases for s in sep.soldiers(p.host, b)]
    aboard = {b: next(c["soldiers"] for c in p.host.ok({"cmd": "base_report", "base": b})["crafts"] if c["type"] == "STR_SKYRANGER")
              for b in p.bases}
    share = -(-14 // len(p.names))      # the places of a Skyranger are dealt in turn, its owner first
    check("begin: each owner's craft starts with the owner's share aboard", set(aboard.values()) == {share}, f"{aboard}, want {share}")
    check("begin: no soldier number twice", len(ids) == len(set(ids)), sorted(i for i in set(ids) if ids.count(i) > 1))
    rosters = p.each({"cmd": "campaign_roster"})
    check("roster: every player, in the order of joining", all(r.get("names") == list(p.names) for r in rosters.values()),
          {n: r.get("names", r) for n, r in rosters.items()})
    p.assert_worlds_equal("after BEGIN")


def money(p):
    start = p.host.ok({"cmd": "month_report"})["countryFunding"]        # a new game starts with one month of it
    got = {n: sep.wallets(p.seat(n)) for n in range(p.players)}
    want = {}
    for name, where in zip(p.names, p.bases):
        r = p.host.ok({"cmd": "base_report", "base": where})
        rest = start - (r["monthlyMaintenance"] - r["personnelMaintenance"])
        want[name] = rest // p.players if rest >= 0 else -(-rest // p.players)
    check("money: an equal part of the starting money for each player", all(w == want for w in got.values()),
          f"want {want}, got {got}")


def main():
    with party.Party("sep4wait", players=GAMES) as p:
        waits(p)
    with party.Party("sep4start", players=GAMES) as p:
        at_once(p)
        begun(p)
        money(p)
        p.finish()
    print("FAILED: %d check(s)" % len(FAILS) if FAILS else "PASS test_separate_start_of_four")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
