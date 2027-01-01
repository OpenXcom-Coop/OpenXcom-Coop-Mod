"""test_abort_voters.py: who is asked when a player presses ABORT in a co-op battle.

Only players who still command a living unit are asked, and every one of them has to say YES. A player without a living
unit gets no window, on either side of the question: that player may ask, but has no vote.

Two boots of the classic parallel battle (test_battle_end.boot, both players with their own soldiers):
  watcher     the client's soldiers all die.
              watcher_asks: the client's ABORT asks the host alone. The client has no window and its own request is no
                vote. The host's NO: the battle goes on.
              asks_again: the same request once more opens at once, without a waiting time.
              last_player_leaves: the host's own ABORT ends the battle for both, nobody is asked.
  host_dead   the host's soldiers all die.
              last_client_leaves: the client's ABORT ends the battle for both, the host is not asked.

Every row prints "PASS <row>" or "FAIL <row>: <why>". One run, no skip. Exit 0 iff every row passes, else 2.
Run: python tools/coop_test/test_abort_voters.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import session  # noqa: E402
import test_battle_end as tbe  # noqa: E402
from harness import GameClient, make_user_dir, shutdown_clients  # noqa: E402
from session import battle_state, event_state  # noqa: E402

QUIET_S = 2.0       # how long "no window opens" is watched after the other machine has its answer
results = {}


def states(gc):
    return [s.split("::")[-1] for s in session.states(gc)]


def vote(gc):
    return gc.cmd({"cmd": "vote_state"})


def voting(gc):
    """This machine shows an open abort vote."""
    v = vote(gc)
    return bool(v.get("active") and v.get("action") == "abandon_mission" and v.get("menuOpen"))


def wait(what, pred, timeout=15.0, machines=()):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return
        time.sleep(0.05)
    raise AssertionError("%s: not within %.0f s. %s" % (what, timeout, json.dumps(
        {gc.name: {"states": states(gc), "vote": vote(gc)} for gc in machines})[:1500]))


def expect(ok, text):
    if not ok:
        raise AssertionError(text)


def answer(gc, text):
    """A real click, once the window has opened and the button can be pressed."""
    wait("%s can press %s" % (gc.name, text), lambda: any(
        w.get("text") == text and w.get("visible") and not w.get("hidden")
        for w in gc.cmd({"cmd": "list_widgets"}).get("widgets") or []), 10, (gc,))
    gc.ok({"cmd": "click_widget", "match": text})


def lose_all_soldiers(host, client, seat):
    """Every soldier of the player at `seat` dies in battle."""
    ids = [u["id"] for u in session.seat_units(host, seat) if not u.get("isOut")]
    expect(ids, "seat %d has no soldier in this battle" % seat)
    host.ok({"cmd": "battle_action", "action": "kill_units_real", "units": ids})
    session.wait_host_idle(host, client, timeout=60)
    for gc in (host, client):
        wait("the soldiers of seat %d are dead on %s" % (seat, gc.name), lambda gc=gc: all(
            u.get("isOut") for u in battle_state(gc)["units"] if u["id"] in ids), 30, (host, client))
        wait("%s sees the battle" % gc.name, lambda gc=gc: states(gc)[-1] == "BattlescapeState", 30, (host, client))


def press_abort(gc, both):
    """ABORT and OK in the window behind it."""
    gc.ok({"cmd": "battle_ui_press", "control": "abort"})
    wait("%s has the abort window" % gc.name, lambda: states(gc)[-1] == "AbortMissionState", 10, both)
    gc.ok({"cmd": "dismiss_popup"})


def both_left(host, client):
    """The battle ended on both machines, and no vote window was seen on the way."""
    seen, end = [], time.monotonic() + 60
    while time.monotonic() < end:
        tops = {gc: states(gc) for gc in (host, client)}
        seen += ["%s was asked" % gc.name for gc in tops if "VoteMenu" in tops[gc]]
        if seen or all(t[-1] in ("DebriefingState",) + tuple(tbe.CLIENT_END_TOPS) for t in tops.values()):
            break
        time.sleep(0.05)
    expect(not seen, "%s, votes %s" % (seen[:2], vote(host).get("votes")))
    record = event_state(host).get("battleEnd") or {}
    expect(record.get("reason") == "abort" and record.get("aborted") is True,
           "the battle did not end by the ABORT: %s, %s" % (json.dumps(record)[:300], [states(gc) for gc in (host, client)]))


def only_the_host_is_asked(host, client):
    press_abort(client, (host, client))
    wait("the host is asked", lambda: voting(host), 15, (host, client))
    end = time.monotonic() + QUIET_S
    while time.monotonic() < end:
        expect("VoteMenu" not in states(client), "the client without a living soldier has the vote window")
        time.sleep(0.05)
    v = vote(host)
    expect(v.get("votes") == [-1] or (v.get("votes") or [])[1:] == [-1], "the request counted as a vote: %s" % v)
    rows = v.get("menuRows") or ""
    expect("ClientPlayer" not in rows and "HostPlayer" in rows, "the window lists %r, want the host alone" % rows)
    expect(v.get("requiredYes") == 1, "votes needed: %s, want 1" % v.get("requiredYes"))


def the_host_says_no(host, client):
    answer(host, "NO")
    wait("the vote has failed", lambda: vote(host).get("finished") and vote(host).get("passed") is False, 10, (host, client))
    answer(host, "CLOSE")
    for gc in (host, client):
        wait("%s sees the battle again" % gc.name, lambda gc=gc: states(gc)[-1] == "BattlescapeState", 10, (host, client))
    expect((event_state(host).get("battleEnd") or {}).get("emitted") in (0, None), "the battle has ended after a NO")


def watcher_asks(host, client):
    lose_all_soldiers(host, client, 1)
    only_the_host_is_asked(host, client)
    the_host_says_no(host, client)


def asks_again(host, client):
    only_the_host_is_asked(host, client)
    the_host_says_no(host, client)


def last_player_leaves(host, client):
    press_abort(host, (host, client))
    both_left(host, client)


def last_client_leaves(host, client):
    lose_all_soldiers(host, client, 0)
    press_abort(client, (host, client))
    both_left(host, client)


def boot(tag, port, rows):
    host = GameClient("host", 49616, make_user_dir("abort_voters_%s_host" % tag))
    client = GameClient("client", 49617, make_user_dir("abort_voters_%s_client" % tag))
    stopped = ""
    try:
        try:
            tbe.boot(host, client, port)
        except Exception as e:      # noqa: BLE001 - the other boot still runs
            stopped = "boot: %s" % str(e)[:600]
        for fn in rows:
            why = stopped
            if not why:
                try:
                    fn(host, client)
                except Exception as e:      # noqa: BLE001 - the later rows need this one's end state
                    why = "%s: %s" % (type(e).__name__, str(e)[:1200])
                    stopped = "not reached, %s failed" % fn.__name__
            results[fn.__name__] = not why
            print("PASS %s" % fn.__name__ if not why else "FAIL %s: %s" % (fn.__name__, why), flush=True)
    finally:
        shutdown_clients(host, client)


def main():
    t0 = time.time()
    boot("watcher", "48660", (watcher_asks, asks_again, last_player_leaves))
    boot("host_dead", "48661", (last_client_leaves,))
    failed = [k for k, ok in results.items() if not ok]
    print("\ntest_abort_voters: %d/%d rows passed (fail=%s) in %.1f s" % (
        len(results) - len(failed), len(results), failed, time.time() - t0), flush=True)
    return 2 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
