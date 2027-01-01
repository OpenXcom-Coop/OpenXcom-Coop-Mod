"""Separate campaign of four players: of the eight bases one place stays free for each player who has no base.

The third and the fourth player lose their only base at the start.

  two without   the host builds until six bases stand. Then the host and the second player, who have bases, get no place any
                more: no BUILD NEW BASE, an order is refused with a message that says why, no base and no payment.
  one without   the third player builds. Seven bases stand, and the last place is still kept for the fourth player.
  everybody     the fourth player builds the eighth base. Every order is refused with the game's own message.

  * PASS (exit 0) or FAIL (exit 1) with what each machine shows.

Run:  python tools/coop_test/test_separate_base_limit_of_four.py
"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import party  # noqa: E402
import session  # noqa: E402
import test_separate_base_limit as limit  # noqa: E402
import test_separate_campaign_base_loss as loss  # noqa: E402
import test_separate_new_base_after_loss as after_loss  # noqa: E402

GAMES = 4
NOBODY = []


class Four(limit.Limit):
    def __init__(self, p):
        super().__init__(p.host, p.seat(1))
        self.p = p

    def both(self):
        return tuple(self.p.all)

    def slow(self):
        self.p.slow_clock()
        for gc in self.p.all:
            self.globe(gc)

    def lose(self, seat):
        """Alien missiles destroy this player's only base."""
        base = self.p.bases[seat]
        self.host.ok({"cmd": "spawn_base_assault", "base": base, "type": "STR_BATTLESHIP", "mission": "STR_ALIEN_RESEARCH"})

        def gone():
            for gc in self.p.all:
                loss.drain(gc)
                if geo.on_geoscape(gc):
                    gc.ok({"cmd": "geo_set_speed", "idx": 2})
            return all(base not in loss.base_names(gc) for gc in self.p.all)
        assert loss.wait_until(gone, 120, 0.3), f"setup: {base} still stands: {self.p.describe()}"
        self.slow()
        assert not any(loss.ending(gc) for gc in self.p.all), "the campaign ended"

    def offered(self, seats):
        """BUILD NEW BASE is offered to these players and to nobody else."""
        got = [n for n in range(self.p.players) if "newBase" in self.open_bases(self.p.seat(n))["buttons"]]
        for gc in self.p.all:
            self.globe(gc)
        return f"{after_loss.BUILD} is offered to the seats {got}, want {seats}" if got != seats else ""

    def build(self, seat, name):
        stands, said = self.order(self.p.seat(seat), name)
        owner = after_loss.bases(self.host).get(name, {}).get("ownerPlayerName")
        return "" if stands and owner == self.p.names[seat] else f"seat {seat}'s order for {name}: {stands}, {owner}, {said}"

    def run(self):
        for gc in self.p.all:
            for player in self.p.names:
                gc.ok({"cmd": "set_funds", "player": player, "value": limit.MONEY})
        self.land = self.spots()
        self.lose(2)
        self.lose(3)
        self.cell("lost", [self.offered([0, 1, 2, 3])], "with two bases everybody may build")
        for i in range(4):
            bad = self.build(0, f"more{i}")
            assert not bad, f"setup: {bad}"
        self.cell("two without", [self.offered([2, 3]), *self.refused(self.p.seat(0), "toomany", limit.KEPT),
                                  *self.refused(self.p.seat(1), "toomany", limit.KEPT)], "with six bases two places are kept")
        self.cell("one without", [self.build(2, "third"), self.offered([3]), *self.refused(self.p.seat(0), "toomany", limit.KEPT),
                                  *self.refused(self.p.seat(2), "toomany", limit.KEPT)], "with seven bases one place is kept")
        self.cell("everybody", [self.build(3, "fourth"), self.offered(NOBODY), *self.refused(self.p.seat(0), "ninth", limit.FULL),
                                *self.refused(self.p.seat(3), "ninth", limit.FULL)], "nobody builds with eight bases")
        self.p.assert_worlds_equal("at the end")


def main():
    root, t0, failed = tempfile.mkdtemp(prefix="coop_base_limit4_mod_"), time.time(), ["stopped"]
    try:
        with party.Party("limit4", players=GAMES, mods=(loss.make_mod(root),)) as p:
            p.start_campaign("separate")
            p.slow_clock()
            test = Four(p)
            try:
                test.run()
                failed = test.failed
            except (AssertionError, TimeoutError, RuntimeError) as e:
                failed = test.failed + ["stopped"]
                print(f"FAIL stopped: {type(e).__name__}: {e}", flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{time.time() - t0:.1f} s")
    if failed:
        print(f"FAILED: {failed}")
        sys.exit(1)
    print("PASS: one place is kept for each of several players without a base")


if __name__ == "__main__":
    main()
