"""The story topics of a campaign's first day reach every X-COM player, whoever builds the first base.

Three players, private research, the host plays the aliens and seats 1 and 2 play X-COM. A test mod has one story script
that gives its topic on the first day.

  in_order   seat 1 builds first
  last_first seat 2 builds first

Cells per layout:
  first_base  the campaign's first base belongs to the player who built first
  topics      on every machine both X-COM players have the topic
  pages       its Ufopaedia page opened once for both X-COM players, and not for the host
Exit 0 only when every cell passes, else 1.

Run:  python tools/coop_test/test_month_zero_topics.py [in_order] [last_first]   (default: both)
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import pvp_party  # noqa: E402

GAMES = 3
TOPIC = "STR_MONTH_ZERO_TOPIC"
LAYOUTS = {"in_order": (1, 2), "last_first": (2, 1)}
METADATA = """\
name: "Coop month zero test"
version: 1.0
description: "Test-only: a story topic on the first day."
author: coop harness

master: xcom1
"""
RULESET = f"""\
research:
  - name: {TOPIC}_LOCK
    cost: 1000
  - name: {TOPIC}
    cost: 1000
    dependencies: [{TOPIC}_LOCK]
ufopaedia:
  - id: {TOPIC}
    type_id: 8
    section: STR_ALIEN_RESEARCH_UC
    requires: [{TOPIC}]
    text: {TOPIC}
arcScripts:
  - type: STR_MONTH_ZERO_ARC
    firstMonth: 0
    lastMonth: 0
    sequentialArcs: [{TOPIC}]
"""


def make_mod(root):
    mod = os.path.join(root, "Coop_MonthZero_Test")
    os.makedirs(os.path.join(mod, "Ruleset"))
    for name, text in (("metadata.yml", METADATA), (os.path.join("Ruleset", "month_zero.rul"), RULESET)):
        with open(os.path.join(mod, name), "w", encoding="utf-8") as f:
            f.write(text)
    return mod


def knows(gc):
    """The players who have the topic, by this machine's world."""
    return sorted(x["name"] for x in gc.ok({"cmd": "separate_profile_state"})["players"]
                  if TOPIC in (x.get("completedResearch") or []))


def play(name, mod):
    order, results = LAYOUTS[name], []

    def cell(what, got, want):
        print(f"{'PASS' if got == want else 'FAIL'} {name}.{what}: {got}" + ("" if got == want else f", want {want}"),
              flush=True)
        results.append(got == want)

    with party.Party(f"mzero_{name}", players=GAMES, mods=[mod], options={"EnableResearchSync": False}) as p:
        p.lobby("separate")
        pvp_party.pick_sides(p, (0,))
        p.ready()
        p.press_start()
        for seat in order:
            pvp_party.place_base(p, seat)
            # the host has this base before the next player builds
            p.host.wait_for(f"the base of seat {seat} on the host",
                            lambda: p.names[seat] in [b["ownerPlayerName"] for b in pvp_party.bases(p.host)], timeout=60)
        owners = [p.names[seat] for seat in order]
        p.begin()
        p.slow_clock()
        cell("first_base", [b["ownerPlayerName"] for b in pvp_party.bases(p.host)], owners)
        want = {seat: sorted(owners) for seat in pvp_party.seats(p)}
        pvp_party.wait(lambda: {seat: knows(p.seat(seat)) for seat in want} == want, 10)
        cell("topics", {seat: knows(p.seat(seat)) for seat in want}, want)
        time.sleep(2)   # a page that comes late
        for seat in want:
            geo.close_pages(p.seat(seat))
        cell("pages", {seat: p.seat(seat).pages_closed for seat in want}, {seat: [TOPIC] * (seat in order) for seat in want})
    return results


def main():
    t0, results = time.time(), []
    with tempfile.TemporaryDirectory(prefix="oxc_month_zero_") as root:
        for name in sys.argv[1:] or LAYOUTS:
            results += play(name, make_mod(os.path.join(root, name)))
    print(f"\ntest_month_zero_topics: {sum(results)}/{len(results)} cells PASS, {time.time() - t0:.1f} s")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
