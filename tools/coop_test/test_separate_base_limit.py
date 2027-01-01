"""Separate campaign: the eight bases of a campaign go to whoever builds first, but one place stays free for each player
who has no base.

One boot, the second player's only base is destroyed at the start:
  kept     the host builds until seven bases stand. The host's open base screen then has no BUILD NEW BASE, and an order
           for an eighth base is refused with a message that says why: no base, no payment.
  used     the second player still has BUILD NEW BASE and builds the eighth base.
  full     with eight bases neither player has the button, and an order of either is refused with the game's own message.
  free     one of the host's bases falls. Everybody has a base, so both have the button, and the second player, who has a
           base, takes the place.

  * PASS (exit 0): every step holds.
  * FAIL (exit 1): a step failed or a game process crashed.

Run:  python tools/coop_test/test_separate_base_limit.py
"""
import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import geo  # noqa: E402
import separate_campaign_fixture as fixture  # noqa: E402
import session  # noqa: E402
import test_separate_campaign_base_loss as loss  # noqa: E402
import test_separate_new_base_after_loss as after_loss  # noqa: E402
from harness import LAND_LAT, LAND_LON  # noqa: E402

PORTS = (49648, 49649, 48644)
MAX_BASES = 8
MONEY = 50000000
KEPT = "One place is kept free for each player without a base."
FULL = "You cannot build more than eight bases."


class Limit(after_loss.Test):
    def spots(self):
        """Land for the extra bases, north of the first ones."""
        for y in range(6, 12):
            for x in range(-4, 5):
                lon, lat = LAND_LON + 0.05 * x, LAND_LAT - 0.05 * y
                if self.host.ok({"cmd": "globe_point", "lon": lon, "lat": lat})["land"]:
                    yield lon, lat

    def order(self, gc, name):
        """An order for a base through the build screens. Returns (it stands on both machines, the message or None)."""
        self.globe(gc)
        lon, lat = next(self.land)
        gc.ok({"cmd": "build_new_base", "lon": lon, "lat": lat, "name": name})

        def answered():
            return (all(name in loss.base_names(m) for m in self.both())
                    or gc.cmd({"cmd": "coop_dialog_info"}).get("code") == 556)
        assert loss.wait_until(answered, 15), f"{gc.name}: no answer to the order for {name}: {loss.states(gc)}"
        stands = all(name in loss.base_names(m) for m in self.both())
        said = None
        if gc.cmd({"cmd": "coop_dialog_info"}).get("code") == 556:
            said = " ".join(str(w["text"]) for w in after_loss.widgets(gc) if w.get("text") and w.get("visible"))
            session.press_back_when_shown(gc, f"{gc.name}'s refusal", codes=(556,))
        self.globe(gc)
        return stands, said

    def refused(self, gc, name, want):
        before = (after_loss.wallets(self.host), loss.base_names(self.host))
        stands, said = self.order(gc, name)
        now = (after_loss.wallets(self.host), loss.base_names(self.host))
        return [f"{gc.name}'s order for base {len(before[1]) + 1} was carried out" if stands else "",
                f"{gc.name}: the message is {said!r}, want {want!r}" if want not in " ".join((said or "").split()) else "",
                f"money and bases {before} -> {now}" if now != before else ""]

    def buttons(self, want):
        """Does BASES offer BUILD NEW BASE to each player? want = {machine: bool}"""
        got = {gc.name: "newBase" in self.open_bases(gc)["buttons"] for gc in self.both()}
        for gc in self.both():
            self.globe(gc)
        return f"{after_loss.BUILD} is offered: {got}, want {want}" if got != want else ""

    def run(self):
        host, client = self.both()
        self.slow()
        for gc in self.both():
            for player in ("HostPlayer", "ClientPlayer"):
                gc.ok({"cmd": "set_funds", "player": player, "value": MONEY})
        self.land = self.spots()
        self.lose_to_missiles(client, "ClientBase")
        self.cell("lost", ["the campaign ended" if loss.ending(host) else "",
                                         self.buttons({"host": True, "client": True})], "both may build")
        for i in range(MAX_BASES - 2 - len(fixture.silent_players())):
            stands, said = self.order(host, f"more{i}")
            assert stands, f"setup: more{i} was refused: {said}"
        assert len(loss.base_names(host)) + len(fixture.silent_players()) == MAX_BASES - 1, loss.base_names(host)

        self.cell("kept", [self.buttons({"host": False, "client": True}), *self.refused(host, "toomany", KEPT)],
                  f"base {MAX_BASES} is refused to the host while the second player has none")
        if "toomany" in loss.base_names(host):      # the host took the place: free it, so that the rest can run
            self.lose_to_missiles(host, "toomany")
        stands, said = self.order(client, "clientnew")
        owner = after_loss.bases(host).get("clientnew", {}).get("ownerPlayerName")
        self.cell("used", ["" if stands else f"the second player's order was refused: {said}",
                           f"the owner is {owner}" if owner != "ClientPlayer" else ""], "the second player has the kept place")
        self.cell("full", [self.buttons({"host": False, "client": False}), *self.refused(host, "ninth", FULL),
                           *self.refused(client, "ninth", FULL)], f"nobody builds with {MAX_BASES} bases")
        self.lose_to_missiles(host, "more0")
        offered = self.buttons({"host": True, "client": True})
        stands, said = self.order(client, "clientmore")
        self.cell("free", [offered, "" if stands else f"the second player's order was refused: {said}"],
                  "first come, first served while everybody has a base")
        fixture.assert_same_world(host, client, "at the end")


def main():
    root = tempfile.mkdtemp(prefix="coop_base_limit_mod_")
    session.HOST_LON, session.HOST_LAT = LAND_LON + 0.06, LAND_LAT + 0.03  # away from the second player's base
    failed, t0 = ["stopped"], time.time()
    try:
        js = fixture.bring_up("sep_base_limit", PORTS, mods=[loss.make_mod(root)])
        test = Limit(js.host, js.client)
        try:
            geo.slow_clock(js.host, js.client)
            test.run()
            failed = test.failed
        except (AssertionError, TimeoutError, RuntimeError) as exc:
            failed = test.failed + ["stopped"]
            print(f"FAIL stopped: {type(exc).__name__}: {exc}", flush=True)
        finally:
            js.shutdown()
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{time.time() - t0:.1f} s")
    if failed:
        print(f"FAILED: {failed}")
        sys.exit(1)
    print("PASS eight bases for whoever builds first, one place kept for each player without a base")


if __name__ == "__main__":
    main()
