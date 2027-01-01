"""A PvP campaign of two X-COM players against one alien player: X-COM builds all of its eight bases.

One of the eight places is kept for each player without a base. That is for X-COM's players only, an alien player never has
one.

  eight     the host builds until eight bases stand, the last one too. Nobody is offered BUILD NEW BASE any more
  full      an order for a ninth is refused with the game's own message, no base and no payment

  * PASS (exit 0) or FAIL (exit 1) with what each machine shows.

Run:  python tools/coop_test/test_pvp_party_base_limit.py
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import party  # noqa: E402
import pvp_party  # noqa: E402
import test_separate_base_limit as limit  # noqa: E402
import test_separate_base_limit_of_four as of_four  # noqa: E402
import test_separate_campaign_base_loss as loss  # noqa: E402

GAMES = 3
ALIENS = (2,)


class Pvp(of_four.Four):
    def offered(self, seats):
        """BUILD NEW BASE is offered to these X-COM players and to no other one. An alien player has no bases to open."""
        got = [n for n in (0, 1) if "newBase" in self.open_bases(self.p.seat(n))["buttons"]]
        for n in (0, 1):
            self.globe(self.p.seat(n))
        return f"BUILD NEW BASE is offered to the seats {got}, want {seats}" if got != seats else ""

    def run(self):
        for gc in self.p.all:
            for seat in (0, 1):
                gc.ok({"cmd": "set_funds", "player": self.p.names[seat], "value": limit.MONEY})
        self.land = self.spots()
        have = len(loss.base_names(self.host))
        bad = [self.build(0, f"more{i}") for i in range(limit.MAX_BASES - have)]
        self.cell("eight", [*bad, self.offered(of_four.NOBODY)], "every place is X-COM's")
        self.cell("full", self.refused(self.p.seat(1), "ninth", limit.FULL), "nobody builds with eight bases")
        self.p.assert_worlds_equal("at the end")


def main():
    t0, failed = time.time(), ["stopped"]
    with party.Party("pvp_limit", players=GAMES) as p:
        pvp_party.start(p, ALIENS)
        test = Pvp(p)
        try:
            test.run()
            failed = test.failed
        except (AssertionError, TimeoutError, RuntimeError) as e:
            failed = test.failed + ["stopped"]
            print(f"FAIL stopped: {type(e).__name__}: {e}", flush=True)
    print(f"{time.time() - t0:.1f} s")
    if failed:
        print(f"FAILED: {failed}")
        sys.exit(1)
    print("PASS: X-COM builds eight bases, no place is kept for an alien player")


if __name__ == "__main__":
    main()
