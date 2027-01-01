"""In a SHARED campaign the host's answer to an order counts only for the player who gave the order.

Every machine numbers its own orders from 1, so with several players two of them wait for an answer with the same
number. The host's yes (shared_ok) and no (shared_fail) name the player they are for in their field `for`. A machine
that gets an answer for somebody else leaves its own screens alone.

One SHARED boot. The host's game sends the answers for a player at seat 2 itself (send_peer_message), so two games are
enough. Messages arrive in the order they were sent.
  own_no        the client orders something the host refuses: the client gets the box with the reason, one refusal counted.
  other_no      the host sends a refusal for seat 2 and then, as a marker, one for seat 1 with another reason. The client
                shows exactly one box, the marker's.
  other_yes     the client presses Sell/Sack while the host does not work on orders yet: its screen waits for the answer.
                The host sends a yes for seat 2 for every order number that the client can have used, then a refusal for
                seat 2. The screen stays, nothing is sold. Then the host works on the order: the screen closes and one
                rifle is sold on both machines.
  no_address    an answer without `for`, as an older host sends it, counts for the client.

EVIDENCE line per row, then PASS / FAIL. ONE run; exit 0 iff every row passes, else 1.
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import harness  # noqa: E402
import session  # noqa: E402
import shared_fixture  # noqa: E402

TAG, PORTS = "shared_answer_for_player", (49783, 49784, 47782)
ITEM = "STR_RIFLE"
SELL_OK = "Sell/Sack"
CLIENT = harness.CLIENT_SEAT     # in the messages that the test writes itself
OTHER = 1 if CLIENT == 2 else 2
ANSWER_S, SCREEN_S = 10, 10   # a round trip or a screen change on this small world takes well under a second
STAY_S = 2.0                  # the client's screens look for their answer every frame
ORDER = ["own_no", "other_no", "other_yes", "no_address"]


def wait_until(pred, timeout):
    t0 = time.time()
    while not pred():
        if time.time() - t0 >= timeout:
            return False
        time.sleep(0.05)
    return True


def top(gc):
    st = session.states_stripped(gc)
    return st[-1] if st else None


def fails(gc):
    r = gc.ok({"cmd": "shared_stats"})
    return r["failCount"], r["lastFail"]


def box(gc):
    """The code and text of the open co-op box, None without one."""
    r = gc.ok({"cmd": "coop_dialog_info"})
    return (r.get("code"), r.get("title")) if r.get("present") else None


def boxes(gc):
    return sum(1 for s in session.states_stripped(gc) if s == "CoopState")


def close_boxes(gc):
    for _ in range(5):
        if not boxes(gc):
            return
        gc.cmd({"cmd": "coop_dialog_back"})
        time.sleep(0.2)
    raise AssertionError(("the boxes stay open", session.states_stripped(gc)))


def stock(gc):
    return gc.ok({"cmd": "geo_state"})["bases"][0]["items"].get(ITEM, 0)


class Rows:
    def __init__(self, js):
        self.host, self.client = js.host, js.client

    def answer(self, state, seq, seat=None, reason=None):
        """An answer from the host's game to the client's game, for the player at @p seat."""
        msg = {"state": state, "seq": seq}
        if seat is not None:
            msg["for"] = seat
        if reason is not None:
            msg["reason"] = reason
        self.host.ok({"cmd": "send_peer_message", "seat": 1, "message": msg})

    def own_no(self):
        n0 = fails(self.client)[0]
        self.client.ok({"cmd": "shared_cmd", "jcmd": "no_such_order", "baseId": 0})
        got = wait_until(lambda: fails(self.client)[0] > n0 and box(self.client), ANSWER_S)
        ev = {"refusals": fails(self.client)[0] - n0, "reason": fails(self.client)[1], "box": box(self.client)}
        print(f"EVIDENCE own_no: {json.dumps(ev)}", flush=True)
        assert got and ev["refusals"] == 1 and "no_such_order" in ev["reason"], ("the client got no refusal", ev)
        close_boxes(self.client)

    def other_no(self):
        n0 = fails(self.client)[0]
        self.answer("shared_fail", 1, OTHER, "for the other player")
        self.answer("shared_fail", 1, CLIENT, "for the client")
        got = wait_until(lambda: fails(self.client)[1] == "for the client" and boxes(self.client) >= 1, ANSWER_S)
        time.sleep(0.5)
        ev = {"refusals": fails(self.client)[0] - n0, "reason": fails(self.client)[1], "boxes": boxes(self.client)}
        print(f"EVIDENCE other_no: {json.dumps(ev)}", flush=True)
        close_boxes(self.client)
        assert got, ("fixture: the marker did not arrive", ev)
        assert ev["refusals"] == 1 and ev["boxes"] == 1, ("the client took a refusal for another player as its own", ev)

    def other_yes(self):
        before = stock(self.host)
        assert before >= 2 and stock(self.client) == before, ("fixture: rifles", before, stock(self.client))
        self.client.ok({"cmd": "open_screen", "screen": "sell"})
        assert wait_until(lambda: top(self.client) == "SellState"
                          and self.client.cmd({"cmd": "screen_rows"}).get("screen") is True, SCREEN_S), "no Sell screen"
        r = self.client.ok({"cmd": "screen_set_amount", "amount": 1, "item": ITEM})
        assert r["after"] == 1, ("fixture: the amount", r)
        assert wait_until(lambda: (self.host.ok({"cmd": "sel_state"})["keys"].get("sell|n|0|") or {})
                          .get("rows") == {"i:" + ITEM: 1}, ANSWER_S), "fixture: the host has the client's row"
        n0 = fails(self.client)[0]
        self.host.ok({"cmd": "shared_update_defer", "on": True})
        try:
            self.client.ok({"cmd": "click_widget", "match": SELL_OK})
            time.sleep(0.5)
            assert top(self.client) == "SellState", ("fixture: the screen does not wait for the answer", top(self.client))
            for seq in range(1, 61):
                self.answer("shared_ok", seq, OTHER)
            self.answer("shared_fail", 1, OTHER, "for the other player")
            closed = wait_until(lambda: "SellState" not in session.states_stripped(self.client), STAY_S)
            ev = {"client's screens after the other player's answers": session.states_stripped(self.client), "refusals": fails(self.client)[0] - n0,
                  "rifles host / client": [stock(self.host), stock(self.client)], "before": before}
        finally:
            self.host.ok({"cmd": "shared_update_defer", "on": False})
        done = wait_until(lambda: top(self.client) == "GeoscapeState" and stock(self.host) == before - 1
                          and stock(self.client) == before - 1, SCREEN_S)
        ev.update({"client's top after its own answer": top(self.client),
                   "rifles then": [stock(self.host), stock(self.client)]})
        print(f"EVIDENCE other_yes: {json.dumps(ev)}", flush=True)
        close_boxes(self.client)
        assert ev["rifles host / client"] == [before, before], ("fixture: the host worked on the order too early", ev)
        assert not closed, ("another player's answer closed the client's screen, nothing was sold yet", ev)
        assert ev["refusals"] == 0, ("another player's refusal counted for the client", ev)
        assert done, ("the client's own answer did not close its screen, or no sale", ev)

    def no_address(self):
        n0 = fails(self.client)[0]
        self.answer("shared_fail", 1, None, "without an address")
        got = wait_until(lambda: fails(self.client)[1] == "without an address" and boxes(self.client) == 1, ANSWER_S)
        ev = {"refusals": fails(self.client)[0] - n0, "reason": fails(self.client)[1], "boxes": boxes(self.client)}
        print(f"EVIDENCE no_address: {json.dumps(ev)}", flush=True)
        close_boxes(self.client)
        assert got and ev["refusals"] == 1, ("the client ignored an answer without an address", ev)


def main():
    results = {}
    js = shared_fixture.bring_up(TAG, PORTS)
    try:
        rows = Rows(js)
        for name in ORDER:
            try:
                getattr(rows, name)()
                results[name] = True
                print(f"PASS {name}", flush=True)
            except Exception as e:  # the next rows still run
                results[name] = False
                print(f"FAIL {name}: {type(e).__name__}: {e}", flush=True)
                for gc in (js.host, js.client):
                    gc.cmd({"cmd": "close_screens"})
        if all(results.values()):
            js.finish()
    finally:
        js.shutdown()
    failed = [n for n in ORDER if not results.get(n)]
    print(f"test_shared_answer_for_player: {len(ORDER) - len(failed)}/{len(ORDER)} passed (fail={failed})", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
