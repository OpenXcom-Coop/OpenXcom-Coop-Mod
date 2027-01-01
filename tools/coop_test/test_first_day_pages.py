"""The Ufopaedia pages that a mod's story scripts open on the first day open for every player who gets their topics, once.

In a solo game the topic of a story script opens its page. From the second month on a co-op campaign does the same for
every player, but on the first day the second player saw none in a Shared campaign and in a mod with factions. The test
mod has four scripts for the first day: two for everybody, and one each for the lowest and a high difficulty. Where a
difficulty has a first base of its own, it is a faction in a Separate campaign.

  shared    a Shared campaign: both players see the three pages of the campaign's difficulty
  friends   Separate, each player has its own research, one faction: both see the same three pages
  one_list  Separate with shared research: both see the same three pages
  factions  Separate, two factions: each player sees the two pages for everybody and that of its own faction
  chosen    as factions, but both choose the same faction: both see the same three pages

Cells per campaign:
  topics    both machines know the topics, in a Separate campaign by player
  pages     each page opened once on every machine where it belongs, and no other one
  worlds    both worlds are equal
Exit 0 only when every cell passes, else 1.

Run:  python tools/coop_test/test_first_day_pages.py [shared] [friends] [one_list] [factions] [chosen]
  (default: all)
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture  # noqa: E402
import shared_fixture  # noqa: E402
from harness import EXE  # noqa: E402

PORTS = (49902, 49903, 47902)
LATE_S = 2.0        # a page that comes after the campaign is ready would come within this time
ALL, LOW, HIGH = ("STR_FIRSTDAY_A", "STR_FIRSTDAY_B"), "STR_FIRSTDAY_LOW", "STR_FIRSTDAY_HIGH"
TOPICS = ALL + (LOW, HIGH)
CAMPAIGNS = {
    "shared": dict(campaign_mode="shared"),
    "friends": dict(campaign_mode="coop", sync=False),
    "one_list": dict(campaign_mode="coop", sync=True),
    "factions": dict(campaign_mode="coop", sync=False, host_difficulty=0, client_difficulty=3),
    "chosen": dict(campaign_mode="coop", sync=False, host_difficulty=3, client_difficulty=3),
}
METADATA = """\
name: "Coop first day test"
version: 1.0
description: "Test-only: story topics with a Ufopaedia page on the first day."
author: coop harness

master: xcom1
"""


def ruleset():
    text = "research:\n"
    for t in TOPICS:
        text += f"  - name: {t}_LOCK\n    cost: 1000\n  - name: {t}\n    cost: 1000\n    dependencies: [{t}_LOCK]\n"
    text += "ufopaedia:\n"
    for t in TOPICS:
        text += (f"  - id: {t}\n    type_id: 8\n    section: STR_ALIEN_RESEARCH_UC\n    requires: [{t}]\n    text: {t}\n")
    text += "arcScripts:\n"
    for t in TOPICS:
        low, high = {LOW: (0, 0), HIGH: (3, 4)}.get(t, (0, 4))
        text += (f"  - type: {t}_ARC\n    firstMonth: 0\n    lastMonth: 0\n    sequentialArcs: [{t}]\n"
                 f"    minDifficulty: {low}\n    maxDifficulty: {high}\n")
    return text


def high_base():
    """The standard first base once more, for the high difficulty: with a first base of its own it is a faction."""
    with open(os.path.join(os.path.dirname(EXE), "standard", "xcom1", "startingBase.rul"), encoding="utf-8") as f:
        text = f.read()
    return text[text.index("startingBase:"):].replace("startingBase:", "startingBaseGenius:", 1)


def make_mod(root, factions):
    mod = os.path.join(root, "Coop_FirstDay_Test")
    os.makedirs(os.path.join(mod, "Ruleset"))
    files = [("metadata.yml", METADATA), (os.path.join("Ruleset", "first_day.rul"), ruleset())]
    if factions:
        files.append((os.path.join("Ruleset", "first_base.rul"), high_base()))
    for name, text in files:
        with open(os.path.join(mod, name), "w", encoding="utf-8") as f:
            f.write(text)
    return mod


def knows(gc, private):
    """The topics this machine's world has: of each player, or the one list of all."""
    if private:
        return {x["name"]: sorted(set(x.get("completedResearch") or []) & set(TOPICS))
                for x in gc.ok({"cmd": "separate_profile_state"})["players"]}
    return {"all": [t for t in TOPICS if gc.ok({"cmd": "is_researched", "topic": t})["researched"]]}


def play(name, mod):
    how, results = dict(CAMPAIGNS[name]), []
    sync = how.pop("sync", None)
    options = None if sync is None else {"EnableResearchSync": sync}

    def cell(what, got, want):
        print(f"{'PASS' if got == want else 'FAIL'} {name}.{what}: {got}" + ("" if got == want else f", want {want}"),
              flush=True)
        results.append(got == want)

    js = shared_fixture.bring_up("firstday_" + name, PORTS, mods=[mod], host_options=options, client_options=options, **how)
    try:
        host, client = js.host, js.client
        time.sleep(LATE_S)
        late = geo.close_pages(host) + geo.close_pages(client)
        mine = {gc: sorted(ALL + ((HIGH,) if how.get(level) == 3 else (LOW,)))
                for gc, level in ((host, "host_difficulty"), (client, "client_difficulty"))}
        private = sync is False
        want = {"HostPlayer": mine[host], "ClientPlayer": mine[client]} if private else {"all": mine[host]}
        cell("topics", [knows(gc, private) for gc in (host, client)], [want, want])
        cell("pages", {"host": sorted(host.pages_closed), "second player": sorted(client.pages_closed), "late": late},
             {"host": mine[host], "second player": mine[client], "late": []})
        if name == "shared":
            js.assert_world_equal(name)
        else:
            separate_campaign_fixture.assert_same_world(host, client, name)
        cell("worlds", "equal", "equal")
    finally:
        js.shutdown()
    return results


def main():
    t0, results = time.time(), []
    with tempfile.TemporaryDirectory(prefix="oxc_first_day_") as root:
        for name in sys.argv[1:] or CAMPAIGNS:
            results += play(name, make_mod(os.path.join(root, name), "host_difficulty" in CAMPAIGNS[name]))
    print(f"\ntest_first_day_pages: {sum(results)}/{len(results)} cells PASS, {time.time() - t0:.1f} s")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
