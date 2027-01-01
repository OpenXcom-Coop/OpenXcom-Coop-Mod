"""In a battle with three players one player's copy goes wrong: that player gets the host's battle again, the others
wait and keep the battle they have.

  repaired  the last player's copy of one soldier is changed. After the next walk that machine finds the difference and
            gets a new copy. All copies are equal again, and everybody has explored the same places, the empty air too,
            which is in no copy
  others    the machines of the other players load nothing and write no report
  reports   the last player and the host have one report file each, with the same number, and the host's says whose
            machine it was
  goes_on   everybody walks, the turn ends, all copies are equal

Run:  python tools/coop_test/test_party_battle_repair.py
Exit 0 = pass, 1 = fail.
"""
import glob
import json
import os
import sys
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import party_battle as PB  # noqa: E402
import session  # noqa: E402

GAMES = 3
REPAIR_S = 60
EXPLORED_S = 15
COUNTS = ("desyncs", "teardowns", "loaded")


def counts(gc):
    r = gc.ok({"cmd": "resync_state"})["resync"]
    return {k: r.get(k) or 0 for k in COUNTS}


def reports(gc):
    """The desync-info.json of every report on this machine, oldest first."""
    out = []
    for path in sorted(glob.glob(os.path.join(gc.user_dir, "desync-reports", "*.zip"))):
        with zipfile.ZipFile(path) as z:
            out.append(json.loads(z.read("desync-info.json").decode("utf-8")))
    return out


def close_notice(gc):
    if session.top_state(gc) == "CoopReportState":
        gc.cmd({"cmd": "dismiss_popup"})
    return session.top_state(gc) == "BattlescapeState"


def same_places(p, c):
    """The explored places come with the next event behind the copy, so this waits for them."""
    end = time.monotonic() + EXPLORED_S
    while True:
        seen = [gc.ok({"cmd": "reveal_state", "bits": True}) for gc in p.all]
        alike = [s["playerBits"] == seen[0]["playerBits"] for s in seen]
        if all(alike) or time.monotonic() > end:
            break
        time.sleep(0.25)
    c.want("explored empty tiles", [s["discoveredVoid"] for s in seen], [seen[0]["discoveredVoid"]] * len(seen))
    c.want("the same places are explored", alike, [True] * len(seen))


def repair(p, c):
    seats = PB.seats_of(p)
    last, player = seats[-1], p.seat(seats[-1])
    before = {s: counts(p.seat(s)) for s in seats}
    victim = PB.soldiers(p.host, last)[-1]
    player.ok({"cmd": "battle_action", "action": "set_stat", "unit": victim, "stat": "reactions", "value": 77})
    uid = PB.soldiers(p.host, 0)[0]
    dest = PB.stage(p, uid, 0)
    PB.order_walk(p, 0, uid, dest)
    player.wait_for("the new copy is loaded", lambda: counts(player)["loaded"] > before[last]["loaded"] or None, timeout=REPAIR_S)
    p.wait_all("every player is on the map again", close_notice, timeout=REPAIR_S)
    p.wait_battle_idle()
    p.assert_battles_equal("after the repair")
    same_places(p, c)
    now = {s: counts(p.seat(s)) for s in seats}
    c.want("the last player: differences found, battles left, battles loaded",
           [now[last][k] - before[last][k] for k in COUNTS], [1, 1, 1])
    for s in seats[1:-1]:
        c.want("seat %d: the same numbers" % s, now[s], before[s])
        c.want("seat %d: report files" % s, len(reports(p.seat(s))), 0)
    mine, hosts = reports(player), reports(p.host)
    c.want("report files of the last player and of the host", [len(mine), len(hosts)], [1, 1])
    if mine and hosts:
        c.want("one number for both", mine[0]["desync"]["reportId"], hosts[0]["desync"]["reportId"])
        c.want("seats that wrote them", [mine[0]["session"]["seat"], hosts[0]["session"]["seat"]], [last, 0])
        c.want("the host's report names the seat whose copy was wrong", hosts[0]["desync"].get("seat"), last)
        c.want("one game", mine[0]["session"]["game"], hosts[0]["session"]["game"])


def goes_on(p, c):
    turn = session.battle_state(p.host).get("turn")
    for s in PB.seats_of(p):
        c.step("seat %d walks" % s, PB.walk, p, s, PB.soldiers(p.host, s)[0], s)
    for s in PB.seats_of(p):
        PB.press_end_turn(p.seat(s))
    PB.next_turn(p, turn)
    p.assert_battles_equal("the next turn")


def main():
    c = PB.Checks("test_party_battle_repair")
    with party.Party("prepair", players=GAMES, options={"battleAutoEnd": False}) as p:
        PB.begin(p, seats={s: 2 for s in range(1, len(p.all))})
        c.step("repair", repair, p, c)
        c.step("goes on", goes_on, p, c)
    return c.done()


if __name__ == "__main__":
    sys.exit(main())
